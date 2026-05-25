"""Safe arithmetic calculator tool — used when the LLM needs to compute
percentages, returns, ratios, etc. with prior tool data.

Avoids `eval` — uses ast walking + safe operators only.
"""

from __future__ import annotations

import ast
import operator
from typing import Any

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _evaluate(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_evaluate(node.left), _evaluate(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_evaluate(node.operand))
    raise ValueError(f"Unsupported expression node: {type(node).__name__}")


async def calculate_expression(expression: str) -> dict[str, Any]:
    """Evaluate a numeric arithmetic expression safely.

    Supports +, -, *, /, %, **, parentheses, unary minus. No variables, no
    function calls, no comparisons — purely arithmetic on numbers.

    Args:
        expression: An arithmetic expression as a string (e.g., "(50000 - 42000) / 42000 * 100"). REQUIRED.

    Returns:
        {"success": true, "response": {"result": <float>, "expression": "..."}}
    """
    try:
        tree = ast.parse(expression, mode="eval")
        result = _evaluate(tree)
        return {
            "success": True,
            "response": {"result": result, "expression": expression},
        }
    except Exception as e:  # pylint: disable=broad-exception-caught
        return {"success": False, "error": str(e), "expression": expression}
