# trees.py
import ast
from suzu import *

SIGN = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*",
        ast.FloorDiv: "/", ast.Mod: "%"}


def ours(n):
    if isinstance(n, Int):
        return str(n.value)
    if isinstance(n, Unary):
        return f"(-{ours(n.right)})"
    left = ours(n.left)
    right = ours(n.right)
    return f"({left}{n.op}{right})"


def pythons(n):
    if isinstance(n, ast.Constant):
        return str(n.value)
    if isinstance(n, ast.UnaryOp):
        return f"(-{pythons(n.operand)})"
    op = SIGN[type(n.op)]
    left = pythons(n.left)
    right = pythons(n.right)
    return f"({left}{op}{right})"
