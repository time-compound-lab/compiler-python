# lr.py
from ll1 import *


def closure(items, rules):
    """点のすぐ後ろの記号の規則を、増えなくなるまで足す"""
    items = set(items)
    while True:
        more = set()
        for r, dot in items:
            body = rules[r][1]
            if dot < len(body):
                more |= {(k, 0) for k, (a, _)
                         in enumerate(rules)
                         if a == body[dot]}
        if more <= items:
            return frozenset(items)
        items |= more


def step(items, symbol, rules):
    """symbol を 1 つ読んだあとの状態"""
    moved = {(r, dot + 1) for r, dot in items
             if rules[r][1][dot:dot + 1] == [symbol]}
    return closure(moved, rules)


def states_of(rules):
    """状態の一覧と、行き先の表"""
    states, moves = [closure({(0, 0)}, rules)], {}
    for i, state in enumerate(states):  # 増えながら回る
        symbols = []
        for r, dot in sorted(state):
            symbols += rules[r][1][dot:dot + 1]
        for s in dict.fromkeys(symbols):
            new = step(state, s, rules)
            if new not in states:
                states.append(new)
            moves[i, s] = states.index(new)
    return states, moves


def show_item(item, rules):
    r, dot = item
    a, body = rules[r]
    words = body[:dot] + ["・"] + body[dot:]
    return f"{a} → {' '.join(words)}"


def slr_table(rules):
    """(状態, 語) → ("積む", 状態) か ("還元", 規則)"""
    first, _ = first_sets(rules)
    follow, _ = follow_sets(rules, first)
    states, moves = states_of(rules)
    table = {key: ("積む", to) for key, to
             in moves.items() if key[1] not in follow}
    clash = []
    for i, state in enumerate(states):
        for r, dot in sorted(state):
            a, body = rules[r]
            if dot < len(body):
                continue
            for word in sorted(follow[a]):
                if (i, word) in table:
                    clash.append((i, word))
                table[i, word] = ("還元", r)
    return moves, table, clash


def lr_trace(rules, words):
    moves, table, _ = slr_table(rules)
    stack, seen, rest = [0], [], words + [END]
    lines = []
    while True:
        here = (" ".join(seen) or "-", " ".join(rest))
        what, k = table.get((stack[-1], rest[0]),
                            ("エラー", 0))
        if what == "積む":
            stack.append(k)
            seen.append(rest.pop(0))
            lines.append((*here, what))
            continue
        if what == "エラー" or k == 0:
            end = "受理" if what == "還元" else what
            return lines + [(*here, end)]
        a, body = rules[k]
        right = " ".join(body) or "ε"
        lines.append((*here, f"{a} → {right}"))
        # 右辺が ε なら、何も取り除かない
        for _ in body:
            stack.pop()
            seen.pop()
        stack.append(moves[stack[-1], a])
        seen.append(a)
