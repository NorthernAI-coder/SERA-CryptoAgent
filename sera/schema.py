"""Utility for converting Python tool functions into OpenAI tool-call schemas."""

import inspect
import types
import typing

from openai.types.chat import ChatCompletionToolParam

_PRIMITIVE_TYPE_MAP = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    list: "array",
    dict: "object",
    type(None): "null",
}


def _annotation_to_schema(annotation) -> dict:
    """Convert a Python type annotation into a JSON Schema fragment.

    Handles primitives, `list[X]`, `dict[K, V]`, `Optional[X]`, and `Union[...]`
    (including PEP-604 `X | None`). Unknown types fall back to `"string"`.
    """
    if annotation is inspect.Parameter.empty:
        return {"type": "string"}

    if annotation in _PRIMITIVE_TYPE_MAP:
        return {"type": _PRIMITIVE_TYPE_MAP[annotation]}

    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)

    if origin is typing.Union or origin is types.UnionType:
        non_none = [a for a in args if a is not type(None)]
        nullable = len(non_none) != len(args)
        if len(non_none) == 1:
            inner = _annotation_to_schema(non_none[0])
            if nullable:
                inner_type = inner.get("type")
                if isinstance(inner_type, str):
                    inner["type"] = [inner_type, "null"]
                elif isinstance(inner_type, list) and "null" not in inner_type:
                    inner["type"] = inner_type + ["null"]
            return inner
        any_of = [_annotation_to_schema(a) for a in non_none]
        if nullable:
            any_of.append({"type": "null"})
        return {"anyOf": any_of}

    if origin in (list, typing.List):
        item_schema = _annotation_to_schema(args[0]) if args else {"type": "string"}
        return {"type": "array", "items": item_schema}

    if origin in (dict, typing.Dict):
        return {"type": "object", "additionalProperties": False}

    return {"type": "string"}


def function_to_schema(func, strict: bool = False) -> ChatCompletionToolParam:
    """Convert a Python function's signature into an OpenAI tool schema.

    Args:
        func: The tool function. Its docstring becomes the tool description.
        strict: When True, sets `"strict": True` on the function block and
                marks every parameter as required (OpenAI strict-mode requirement).

    Returns a dict with keys:
    {
        'type': 'function',
        'function': {
            'name': func_name,
            'description': ...,
            'strict': bool (only present when strict=True),
            'parameters': {
                'type': 'object',
                'properties': { param_name: { 'type': ... } },
                'required': [...],
                'additionalProperties': False,
            },
        },
    }
    """
    sig = inspect.signature(func)
    properties: dict[str, dict] = {}
    required: list[str] = []
    for param in sig.parameters.values():
        schema = _annotation_to_schema(param.annotation)
        schema["description"] = f"Argument: {param.name}"
        properties[param.name] = schema
        # In strict mode every property is required (OpenAI spec).
        # In non-strict mode, only parameters without defaults are required.
        if strict or param.default is inspect.Parameter.empty:
            required.append(param.name)

    function_block: dict = {
        "name": func.__name__,
        "description": (func.__doc__ or "").strip(),
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }
    if strict:
        function_block["strict"] = True

    return {"type": "function", "function": function_block}
