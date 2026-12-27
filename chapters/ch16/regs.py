# regs.py
"""三番地コードの、生存解析とレジスタ割り当て"""


def next_lines(code, i):
    """i 行目の次に動きうる行"""
    op, *rest = code[i]
    if op == "goto":
        return [rest[0]]
    if op == "if":
        return [rest[1], i + 1]
    return [] if op == "ret" else [i + 1]


def use_def(line):
    """(読む変数, 書く変数)"""
    op, *rest = line
    if op == "goto":
        return set(), set()
    if op in ("if", "ret"):
        return {rest[0]}, set()
    read = {x for x in rest if str(x).isidentifier()}
    return read, {op}


def live_out(code, live, i):
    """i 行目が終わった時に、まだ要る変数"""
    out = set()
    for j in next_lines(code, i):
        out |= live[j]
    return out


def liveness(code):
    """行の頭で生きている変数と、1 巡ごとの途中経過"""
    live, rounds = [set() for _ in code], []
    while True:
        before = [set(s) for s in live]
        for i in reversed(range(len(code))):
            use, wrote = use_def(code[i])
            out = live_out(code, live, i)
            live[i] = use | (out - wrote)
        if live == before:
            return live, rounds
        rounds.append([set(s) for s in live])


def conflicts(code, live):
    """同じレジスタに置けない変数の組"""
    # 入力どうしは、入口で同時に生きている
    pairs = {frozenset((a, b)) for a in live[0]
             for b in live[0] if a != b}
    for i, line in enumerate(code):
        for a in use_def(line)[1]:
            others = live_out(code, live, i) - {a}
            pairs |= {frozenset((a, b)) for b in others}
    return pairs


def color(names, pairs, k):
    """k 本に割り当てる。あふれた変数も返す"""
    near = {a: {b for p in pairs if a in p
                for b in p - {a}} for a in names}
    left, stack = list(names), []
    while left:
        def lines(a):
            return len(near[a] & set(left))
        easy = [a for a in left if lines(a) < k]
        pick = easy[0] if easy else max(left, key=lines)
        left.remove(pick)
        stack.append(pick)
    where, spill = {}, []
    while stack:
        a = stack.pop()
        taken = {where.get(b) for b in near[a]}
        free = [r for r in range(k) if r not in taken]
        if free:
            where[a] = free[0]
        else:
            spill.append(a)
    return where, spill
