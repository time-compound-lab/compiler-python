# fuzz.py
import suzu
from suzu import *


class Maker:
    """型の合ったプログラムを、でたらめに作る"""
    def __init__(self, seed):
        self.r = random.Random(seed)
        # (名前, 型)
        self.vars = []
        self.count = 0

    def expr(self, t, deep):
        r = self.r
        names = [n for n, k in self.vars if k == t]
        if deep == 0 or r.random() < 0.2:
            if names and r.random() < 0.6:
                return r.choice(names)
            return self.leaf(t)
        ways = [key for key, out in RULES.items()
                if out[0] == t and "str" not in key]
        op, a, b = r.choice(ways)
        left = self.expr(a, deep - 1)
        right = self.expr(b, deep - 1)
        if op in ("/", "%") and r.random() < 0.9:
            right = "7" if b == "int" else "2.5"
        pick = r.random()
        if t != "bool" and pick < 0.1:
            if a != t:
                return self.leaf(t)
            return f"(-{left})"
        if t == "float" and pick < 0.2:
            inner = self.expr("int", deep - 1)
            return f"float({inner})"
        if t == "int" and pick < 0.2:
            inner = self.expr("float", deep - 1)
            return f"int({inner})"
        return f"({left} {op} {right})"


class Maker(Maker):
    def leaf(self, t):
        r = self.r
        if t == "int":
            return str(r.choice(
                [0, 1, 2, 3, 7, 10, 65536, 2147483647]))
        if t == "float":
            return r.choice([
                "0.0", "1.0", "0.5",
                "3.25", "1000000.0"])
        return r.choice(["true", "false"])


class Maker(Maker):
    def stmts(self, n, pad=""):
        return "".join(self.stmt(pad) for _ in range(n))

    def stmt(self, pad):
        r = self.r
        t = r.choice(["int", "float", "bool"])
        way = r.random()
        if way < 0.4 or not self.vars:
            value = self.expr(t, 3)
            self.count += 1
            name_ = f"v{self.count}"
            self.vars.append((name_, t))
            return f"{pad}let {name_} = {value};\n"
        if way < 0.6:
            name_, t = r.choice(self.vars)
            value = self.expr(t, 3)
            return f"{pad}{name_} = {value};\n"
        if way < 0.75:
            return f"{pad}print({self.expr(t, 3)});\n"
        kept = list(self.vars)
        cond = self.expr("bool", 2)
        body = self.stmts(2, pad + "  ")
        self.vars = kept
        if way < 0.9:
            return (f"{pad}if {cond} {{\n"
                    f"{body}{pad}}}\n")
        self.count += 1
        i = f"i{self.count}"
        return (f"{pad}let {i} = 0;\n"
                f"{pad}while {i} < 3 {{\n"
                f"{pad}  {i} = {i} + 1;\n"
                f"{body}{pad}}}\n")


def make_program(seed):
    m = Maker(seed)
    body = m.stmts(8)
    return body + "".join(
        f"print({n});\n" for n, _ in m.vars)


def same_line(a, b):
    """数は、書き方の違いを許して値で比べる"""
    if a == b:
        return True
    try:
        return float(a) == float(b)
    except ValueError:
        return False


def agree(a, b):
    a, b = a.splitlines(), b.splitlines()
    stop = ("止まりました", "RuntimeError", "Error")
    if a and b and a[-1].startswith(stop) \
            and b[-1].startswith(stop):
        # 止まった理由は比べない
        a, b = a[:-1], b[:-1]
    return len(a) == len(b) and all(map(same_line, a, b))


def differs(src):
    """2 つの答えが食い違うか"""
    try:
        wasm = suzu.compile_suzu(src)
    except SuzuErrors:
        # 縮めすぎて、壊れた
        return False
    except Exception:
        # コンパイラのほうが落ちた
        return True
    mine = suzu.interpret(src)
    if "長すぎます" in mine:
        # 終わらない。動かさない
        return False
    return not agree(mine, run(wasm, 1))


def shrink(src):
    """食い違ったまま、行を減らせるだけ減らす"""
    lines, before = src.splitlines(), None
    while lines != before:
        before = lines
        for size in (8, 4, 2, 1):
            i = 0
            while i < len(lines):
                less = lines[:i] + lines[i + size:]
                text = "\n".join(less)
                if differs(text):
                    lines = less
                else:
                    i += 1
    return "\n".join(lines)


def hunt(limit):
    """食い違う種を探す。無ければ None"""
    for seed in range(limit):
        if differs(make_program(seed)):
            return seed


class Maker(Maker):
    """境目の数、not、止まりそうな計算も混ぜる"""
    def __init__(self, seed):
        super().__init__(seed)
        self.risk = self.r.choice([0, 0, 0.1, 0.4])

    def expr(self, t, deep):
        if t == "bool" and deep \
                and self.r.random() < 0.15:
            inner = self.expr(t, deep - 1)
            return f"(not {inner})"
        return super().expr(t, deep)

    def leaf(self, t):
        r = self.r
        danger = r.random() < self.risk
        if t == "float" and danger:
            return "(0.0 / 0.0)"
        if t == "bool" and danger:
            return "(1 / 0 == 1)"
        if t == "int" and r.random() < 0.5:
            power = 2 ** r.choice([6, 7, 13, 14, 20, 27])
            return str(power - r.randrange(2))
        return super().leaf(t)
