"""コンパイラにわざと 8 つの穴をあけ、でたらめなプログラム何本目で見つかるかを数える（14.4・14.5 節）。

    python3 holes.py          境目へ行かせた Maker（14.5 節の「今度」の列）
    python3 holes.py plain    はじめの Maker（14.4 節の表）

種は 0 から数えるので、本の「何本目」は、ここに出る数に 1 を足したもの。数分かかる。
"""
import sys

import fuzz
import suzu
from fuzz import *


def sleb_short(n):          # 符号のビットを確かめない
    out = b""
    while True:
        low, n = n & 0x7F, n >> 7
        if n in (0, -1):
            return out + bytes([low])
        out += bytes([low | 0x80])


def both_sides(f, n):       # and でも右を必ず計算
    gen(f, n.left)
    gen(f, n.right)
    f.emit("i32.and" if n.op == "and" else "i32.or")


plain_fold, plain_calc = suzu.fold_Binary, suzu.calc_int


def times_zero(n):          # x * 0 を 0 にする
    b = n.right
    if n.op == "*" and isinstance(b, LITERAL) \
            and b.value == 0:
        return literal(n, b.value)
    return plain_fold(n)


def floor_calc(op, a, b):   # 割り算を Python のまま
    if op in "/%" and b:
        return a // b if op == "/" else a % b
    return plain_calc(op, a, b)


OP["i32.or"] = 0x72
names = vars(suzu)          # suzu.py の中の名前の表
HOLES = [
    ("sleb の終わり方", ARG, "i32.const", sleb_short),
    ("and の右を必ず計算", names, "gen_short", both_sides),
    ("x * 0 を 0 に", names, "fold_Binary", times_zero),
    ("割り算が Python のまま", names, "calc_int",
     floor_calc),
    ("float の < を裏返す", OPPOSITE, "f64.lt", "f64.ge"),
    ("< が符号なし", OP, "i32.lt_s", 0x49),
    ("32 ビットで折り返さない", names, "wrap32",
     lambda x: x),
    ("break と continue が逆", names, "gen_Break",
     gen_Continue),
]

if __name__ == "__main__":
    if "plain" in sys.argv:
        fuzz.Maker = Maker.__bases__[0]
    for title, table, key, wrong in HOLES:
        right = table.get(key)
        table[key] = wrong
        print(title, hunt(600))
        table[key] = right
        if right is None:
            del table[key]
