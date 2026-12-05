"""Safe arithmetic evaluator for the AI chat tools."""

from __future__ import annotations

import ast
import math
from typing import Any

ALLOWED_FUNCS: dict[str, Any] = {
    "abs": abs,
    "round": round,
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "pow": pow,
    "floor": math.floor,
    "ceil": math.ceil,
}
ALLOWED_CONSTS = {"pi": math.pi, "e": math.e, "tau": math.tau}
ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod, ast.FloorDiv)
ALLOWED_UNARYOPS = (ast.UAdd, ast.USub)


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        raise ValueError("Only numeric constants are allowed")
    if isinstance(node, ast.BinOp):
        if not isinstance(node.op, ALLOWED_BINOPS):
            raise ValueError("Operator not allowed")
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            return left**right
        if isinstance(node.op, ast.Mod):
            return left % right
        return left // right
    if isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, ALLOWED_UNARYOPS):
            raise ValueError("Unary operator not allowed")
        value = _eval(node.operand)
        return +value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_FUNCS:
            raise ValueError("Function not allowed")
        if node.keywords:
            raise ValueError("Keyword arguments are not allowed")
        return float(ALLOWED_FUNCS[node.func.id](*[_eval(arg) for arg in node.args]))
    if isinstance(node, ast.Name):
        if node.id in ALLOWED_CONSTS:
            return float(ALLOWED_CONSTS[node.id])
        raise ValueError(f"Unknown symbol: {node.id}")
    raise ValueError("Expression contains unsupported syntax")


def safe_eval_math(expression: str, precision: int = 10) -> str:
    try:
        precision = max(1, min(int(precision), 16))
        parsed = ast.parse(expression.strip(), mode="eval")
        result = _eval(parsed)
        if isinstance(result, float) and result.is_integer():
            return str(int(result))
        return f"{result:.{precision}g}"
    except Exception as exc:
        return f"Error: {exc}"
