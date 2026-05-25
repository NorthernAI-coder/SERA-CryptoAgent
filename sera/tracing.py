"""Langfuse tracing via OpenTelemetry.

If LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are set in the environment
and config.TRACING.enabled is True, this module wires the OpenTelemetry
SDK to push spans to Langfuse's OTLP endpoint, and auto-instruments the
OpenAI SDK so every chat.completions.create call is traced.

Session grouping (Langfuse Sessions):
  Use ``trace_session(chat_id, ...)`` at the start of each agent turn.
  It sets ``session.id`` / ``langfuse.session.id`` on the root span and
  copies them to every child span (including auto-instrumented LLM calls)
  via OpenTelemetry baggage + :class:`LangfuseBaggageSpanProcessor`.

If keys are missing or tracing is disabled, context managers become no-ops
so the agent still runs normally.
"""

from __future__ import annotations

import base64
import json
import os
from contextlib import contextmanager
from typing import Any, Iterator

import structlog
from opentelemetry import baggage, context
from opentelemetry.sdk.trace import SpanProcessor

from sera import config

logger = structlog.stdlib.get_logger(__name__)

_tracer: Any = None
_initialized: bool = False

# Langfuse OTEL attribute names (see langfuse.com/docs/integrations/native/opentelemetry)
LANGFUSE_SESSION_ID = "langfuse.session.id"
LANGFUSE_TRACE_NAME = "langfuse.trace.name"
LANGFUSE_TRACE_INPUT = "langfuse.trace.input"
LANGFUSE_TRACE_OUTPUT = "langfuse.trace.output"
LANGFUSE_OBSERVATION_INPUT = "langfuse.observation.input"
LANGFUSE_OBSERVATION_OUTPUT = "langfuse.observation.output"
LANGFUSE_OBSERVATION_MODEL = "langfuse.observation.model.name"
GEN_AI_REQUEST_MODEL = "gen_ai.request.model"

# Baggage keys copied onto every span in a trace context.
_BAGGAGE_KEYS = ("session.id", LANGFUSE_SESSION_ID, LANGFUSE_TRACE_NAME)


class LangfuseBaggageSpanProcessor(SpanProcessor):
    """Copy Langfuse trace-level baggage entries onto every span."""

    def on_start(self, span, parent_context=None) -> None:
        ctx = parent_context or context.get_current()
        bag = baggage.get_all(context=ctx)
        for key in _BAGGAGE_KEYS:
            value = bag.get(key)
            if value is not None:
                span.set_attribute(key, str(value))


class SessionIntermediateSpanProcessor(SpanProcessor):
    """Mark nested LLM generations as DEBUG so session presets stay readable."""

    def on_start(self, span, parent_context=None) -> None:
        if not span.attributes:
            return
        attrs = span.attributes
        is_llm = attrs.get("openinference.span.kind") in ("LLM", "llm")
        is_root_turn = attrs.get("langfuse.observation.metadata.is_session_turn") == "true"
        if is_llm and not is_root_turn:
            span.set_attribute("langfuse.observation.level", "DEBUG")

    def on_end(self, span) -> None:
        pass

    def shutdown(self) -> None:
        pass

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


class LLMSystemPromptSpanProcessor(SpanProcessor):
    """Rename auto-instrumented LLM spans based on system prompt content."""

    def _descriptive_name(self, system_prompt: str | None, user_prompt: str | None) -> str | None:
        if system_prompt:
            if "CRYPTO TOKEN HANDLING" in system_prompt:
                return "Rephraser"
            if "You are a coin identifier" in system_prompt:
                return "Coin Resolver"
            if "You are a context-aware query rephraser" in system_prompt:
                return "Search Rephraser"
            if "You are a DATA FETCHER" in system_prompt:
                return "Tool Caller/Data Fetcher"
            if "# 🔄 2ND STAGE TOOL CALLER" in system_prompt:
                return "Tool Caller/Data Fetcher - 2nd Stage"
            if (
                "You are a cryptocurrency query analyzer that determines whether "
                "additional data processing is needed."
            ) in system_prompt:
                return "2nd Stage Classifier"
            if (
                "You are a CALCULATOR ASSISTANT in a multi-stage cryptocurrency "
                "analysis pipeline."
            ) in system_prompt:
                return "Calculator Assistant - 2nd Stage"
            if "You are a response formatter." in system_prompt:
                return "Response Formatter"
            if "# Crypto Analysis Response System" in system_prompt:
                return "Crypto Final Response"
            if (
                "You are a cryptocurrency data analyst synthesizing a final answer "
                "for the user."
            ) in system_prompt:
                return "Crypto Final Response"
        if user_prompt:
            if "Analyze if this evidence completely" in user_prompt:
                return "Gap Analyser"
            if "You are performing SELECTIVE coin extraction from search results" in user_prompt:
                return "Selective Coin Extractor - 2nd Stage"
        return None

    def on_start(self, span, parent_context=None) -> None:
        if not span.attributes:
            return
        span_attrs = span.attributes
        if not (
            span_attrs.get("openinference.span.kind") == "LLM"
            or span_attrs.get("openinference.span.kind") == "llm"
        ):
            return

        system_prompt = None
        user_prompt = None
        raw_input = span_attrs.get("input.value")
        if isinstance(raw_input, str):
            try:
                messages_data = json.loads(raw_input)
                if isinstance(messages_data, dict) and "messages" in messages_data:
                    for msg in messages_data["messages"]:
                        if not isinstance(msg, dict):
                            continue
                        if msg.get("role") == "system" and not system_prompt:
                            system_prompt = msg.get("content")
                        elif msg.get("role") == "user" and not user_prompt:
                            user_prompt = msg.get("content")
            except (json.JSONDecodeError, TypeError):
                pass

        name = self._descriptive_name(system_prompt, user_prompt)
        if name:
            span.update_name(name)

    def on_end(self, span) -> None:
        pass

    def shutdown(self) -> None:
        pass

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


def init_tracing() -> bool:
    """Call once at startup. Returns True if tracing is active, False otherwise."""
    global _tracer, _initialized

    if _initialized:
        return _tracer is not None

    _initialized = True

    if not config.TRACING.enabled:
        logger.info("Tracing disabled in config")
        return False

    if not (
        config.TRACING.langfuse_public_key and config.TRACING.langfuse_secret_key
    ):
        logger.info("Langfuse keys not set — tracing disabled")
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        auth = base64.b64encode(
            f"{config.TRACING.langfuse_public_key}:{config.TRACING.langfuse_secret_key}".encode()
        ).decode()

        os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = (
            f"{config.TRACING.langfuse_host}/api/public/otel"
        )
        os.environ["OTEL_EXPORTER_OTLP_HEADERS"] = f"Authorization=Basic {auth}"

        provider = TracerProvider(
            resource=Resource.create({"service.name": config.TRACING.service_name})
        )
        provider.add_span_processor(LLMSystemPromptSpanProcessor())
        provider.add_span_processor(SessionIntermediateSpanProcessor())
        provider.add_span_processor(LangfuseBaggageSpanProcessor())
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)

        try:
            from openinference.instrumentation.openai import OpenAIInstrumentor

            OpenAIInstrumentor().instrument(tracer_provider=provider)
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.warning("OpenAI auto-instrumentation unavailable", error=str(e))

        _tracer = trace.get_tracer("sera")
        logger.info(
            "Langfuse tracing initialized",
            host=config.TRACING.langfuse_host,
            service=config.TRACING.service_name,
        )
        return True
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("Tracing init failed — continuing without traces", error=str(e))
        _tracer = None
        return False


def _attach_session_baggage(session_id: str, trace_name: str) -> Any:
    """Attach Langfuse session/trace baggage to the current context."""
    ctx = context.get_current()
    ctx = baggage.set_baggage("session.id", session_id, context=ctx)
    ctx = baggage.set_baggage(LANGFUSE_SESSION_ID, session_id, context=ctx)
    ctx = baggage.set_baggage(LANGFUSE_TRACE_NAME, trace_name, context=ctx)
    return context.attach(ctx)


def _chat_message_json(role: str, content: str, *, max_len: int = 8000) -> str:
    """Format a single chat turn for Langfuse trace input/output."""
    return json.dumps({"messages": [{"role": role, "content": content[:max_len]}]})


def format_trace_input(query: str) -> str:
    """User message JSON for trace-level input (session + trace views)."""
    return _chat_message_json("user", query)


def format_trace_output(response: str) -> str:
    """Assistant message JSON for trace-level output (session + trace views)."""
    return _chat_message_json("assistant", response)


@contextmanager
def trace_session(
    session_id: str,
    trace_name: str = "sera.assist",
    *,
    input_value: str = "",
    agent_name: str = "sera",
) -> Iterator[Any]:
    """Open a root agent span with Langfuse session propagation.

    Langfuse Session detail defaults to the *first GENERATION* in each trace
    (``__langfuse_first_generation__``). We therefore export this root span
    as a generation whose input/output are the user query and final answer.
    Intermediate LLM calls are marked DEBUG so they stay in the trace tree
    but do not dominate the session replay.
    """
    if _tracer is None:
        yield None
        return

    token = _attach_session_baggage(session_id, trace_name)
    try:
        trace_input = format_trace_input(input_value) if input_value else ""
        attrs: dict[str, Any] = {
            "session.id": session_id,
            LANGFUSE_SESSION_ID: session_id,
            LANGFUSE_TRACE_NAME: trace_name,
            "openinference.span.kind": "agent",
            "agent.name": agent_name,
            # Session view picks the first GENERATION — this root turn must be it.
            "langfuse.observation.type": "generation",
            "langfuse.observation.metadata.is_session_turn": "true",
            GEN_AI_REQUEST_MODEL: agent_name,
            LANGFUSE_OBSERVATION_MODEL: agent_name,
        }
        if trace_input:
            attrs["input.value"] = trace_input
            attrs[LANGFUSE_TRACE_INPUT] = trace_input
            attrs[LANGFUSE_OBSERVATION_INPUT] = trace_input
        with _tracer.start_as_current_span(trace_name) as s:
            for k, v in attrs.items():
                try:
                    s.set_attribute(k, v)
                except Exception:  # pylint: disable=broad-exception-caught
                    pass
            yield s
    finally:
        context.detach(token)


@contextmanager
def span(name: str, **attrs: Any) -> Iterator[Any]:
    """Open a child span. No-op if tracing isn't initialized."""
    if _tracer is None:
        yield None
        return
    with _tracer.start_as_current_span(name) as s:
        for k, v in attrs.items():
            try:
                s.set_attribute(k, v)
            except Exception:  # pylint: disable=broad-exception-caught
                pass
        yield s


def set_attr(span_obj: Any, key: str, value: Any) -> None:
    """Set an attribute on a span obtained from ``span(...)``. No-op if None."""
    if span_obj is None:
        return
    try:
        span_obj.set_attribute(key, value)
    except Exception:  # pylint: disable=broad-exception-caught
        pass


def set_trace_output(span_obj: Any, response: str) -> None:
    """Set trace-level output on the root span (session replay + trace summary)."""
    if span_obj is None:
        return
    trace_output = format_trace_output(response)
    set_attr(span_obj, "output.value", trace_output)
    set_attr(span_obj, LANGFUSE_TRACE_OUTPUT, trace_output)
    set_attr(span_obj, LANGFUSE_OBSERVATION_OUTPUT, trace_output)


def set_output(span_obj: Any, value: str, *, max_len: int = 4000) -> None:
    """Set ``output.value`` on an observation span (truncated)."""
    set_attr(span_obj, "output.value", value[:max_len])


def shutdown_tracing() -> None:
    """Flush and shut down the OpenTelemetry provider (call before exit)."""
    global _tracer, _initialized
    if _tracer is None:
        return
    try:
        from opentelemetry import trace

        provider = trace.get_tracer_provider()
        if hasattr(provider, "force_flush"):
            provider.force_flush(timeout_millis=10000)
        if hasattr(provider, "shutdown"):
            provider.shutdown()
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("Tracing shutdown failed", error=str(e))
    finally:
        _tracer = None
        _initialized = False
