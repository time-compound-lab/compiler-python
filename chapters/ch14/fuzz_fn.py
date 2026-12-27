# fuzz_fn.py
"""関数も書かせる"""
import fuzz
from fuzz import *

PLAIN = ["area", "total", "step", "half"]
# コンパイラが、内側で使っている名前
INNER = [*HOST, *(f.name for f in RUNTIME)]


class Maker(Maker):
    def __init__(self, seed):
        super().__init__(seed)
        # 名前 → (引数の型, 戻り値)
        self.fns = {}

    def fn(self):
        r, types = self.r, ["int", "float", "bool"]
        pool = INNER if r.random() < 0.2 else PLAIN
        name_ = r.choice(
            [n for n in pool if n not in self.fns])
        *want, out = [r.choice(types) for _ in range(3)]
        self.vars = [("a", want[0]), ("b", want[1])]
        body = self.expr(out, 2)
        self.vars = []
        self.fns[name_] = want, out
        a, b = want
        return (f"fn {name_}(a: {a}, b: {b})"
                f" -> {out} {{\n"
                f"  return {body};\n}}\n")

    def expr(self, t, deep):
        fits = [n for n, f in self.fns.items()
                if f[1] == t]
        if deep and fits and self.r.random() < 0.3:
            name_ = self.r.choice(fits)
            x, y = [self.expr(s, deep - 1)
                    for s in self.fns[name_][0]]
            return f"{name_}({x}, {y})"
        return super().expr(t, deep)


def make_program(seed):
    m = Maker(seed)
    head = m.fn() + m.fn()
    return head + m.stmts(8) + "".join(
        f"print({n});\n" for n, _ in m.vars)


# hunt にも、こちらを使わせる
fuzz.make_program = make_program
