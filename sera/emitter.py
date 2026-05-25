"""ConsoleEmitter — structured stdout output for SERA's CLI.

Usage:
    emitter = ConsoleEmitter()
    await emitter.emit_plan("Resolving coins...")
    await emitter.emit_tool_call("cg_markets_data", {"coin_ids": "bitcoin"})
    await emitter.emit_chunk("Bitcoin is currently ")
"""

from __future__ import annotations

from typing import Any

try:
    from rich.console import Console

    _console: Console | None = Console()
except ImportError:  # pragma: no cover
    _console = None


def _print(prefix: str, msg: str, style: str | None = None) -> None:
    line = f"{prefix} {msg}"
    if _console is not None and style:
        _console.print(line, style=style)
    elif _console is not None:
        _console.print(line)
    else:
        print(line)


class ConsoleEmitter:
    """Lightweight emitter for SERA's CLI."""

    def __init__(self, verbose: bool = True):
        self.verbose = verbose

    async def emit_plan(self, text: str) -> None:
        if self.verbose:
            _print("[plan]", text, style="cyan")

    async def emit_step(self, header: str, detail: str = "") -> None:
        if self.verbose:
            msg = f"{header}{' — ' + detail if detail else ''}"
            _print("[step]", msg, style="blue")

    async def emit_tool_call(self, name: str, args: dict[str, Any]) -> None:
        if self.verbose:
            _print("[tool]", f"{name}({args})", style="magenta")

    async def emit_tool_result(self, name: str, success: bool) -> None:
        if self.verbose:
            status = "ok" if success else "fail"
            style = "green" if success else "red"
            _print("[tool-result]", f"{name}: {status}", style=style)

    async def emit_error(self, msg: str) -> None:
        _print("[error]", msg, style="red")

    async def emit_info(self, msg: str) -> None:
        if self.verbose:
            _print("[info]", msg, style="dim")

    async def emit_chunk(self, text: str) -> None:
        """Stream a chunk of the final response to stdout (no prefix, no newline)."""
        if _console is not None:
            _console.print(text, end="", markup=False, highlight=False)
        else:
            print(text, end="", flush=True)

    async def emit_sources(self, sources: list[dict[str, Any]]) -> None:
        if not self.verbose or not sources:
            return
        _print("[sources]", f"{len(sources)} cited", style="dim")
        for s in sources[:5]:
            url = s.get("url", "")
            title = s.get("title", "")
            _print("  •", f"{title} — {url}", style="dim")
