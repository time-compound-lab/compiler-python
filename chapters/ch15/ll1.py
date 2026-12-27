# ll1.py
EPS = "ε"       # 何もない
END = "$"       # 入力の終わり


def read_grammar(text):
    """「A → x y | z」の行を、規則の一覧にする"""
    rules = []
    for line in text.splitlines():
        # 空の行と、# の注の行は飛ばす
        if not line.strip() or line[0] == "#":
            continue
        left, right = line.split("→")
        for one in right.split(" | "):
            body = [s for s in one.split() if s != EPS]
            rules.append((left.strip(), body))
    return rules


def first_of(seq, first):
    """記号のならび seq の FIRST"""
    out = set()
    for s in seq:
        # 終端記号
        if s not in first:
            return out | {s}
        out |= first[s] - {EPS}
        if EPS not in first[s]:
            return out
    # 全部が消えうる
    return out | {EPS}


def copy(sets):
    return {a: set(s) for a, s in sets.items()}


def first_sets(rules):
    """FIRST と、1 巡ごとの途中経過"""
    first, rounds = {a: set() for a, _ in rules}, []
    while True:
        before = copy(first)
        for a, body in rules:
            first[a] |= first_of(body, first)
        if first == before:
            return first, rounds
        rounds.append(copy(first))


def follow_sets(rules, first):
    """FOLLOW と、1 巡ごとの途中経過"""
    follow, rounds = {a: set() for a, _ in rules}, []
    follow[rules[0][0]].add(END)
    while True:
        before = copy(follow)
        for a, body in rules:
            for i, s in enumerate(body):
                if s not in follow:
                    continue
                rest = first_of(body[i + 1:], first)
                follow[s] |= rest - {EPS}
                if EPS in rest:
                    follow[s] |= follow[a]
        if follow == before:
            return follow, rounds
        rounds.append(copy(follow))


def ll1_table(rules, first, follow):
    """(非終端記号, 次の語) → 使う規則。重なりも返す"""
    table, clash = {}, []
    for a, body in rules:
        look = first_of(body, first)
        if EPS in look:
            look = look - {EPS} | follow[a]
        for word in sorted(look):
            if (a, word) in table:
                clash.append((a, word))
            table[a, word] = body
    return table, clash


def ll1_trace(rules, table, words):
    """表だけを見て読む。途中を 1 行ずつ返す"""
    stack, rest = [END, rules[0][0]], words + [END]
    lines = []
    while stack:
        shown = " ".join(reversed(stack))
        here = (shown, " ".join(rest))
        top = stack.pop()
        if top == rest[0]:
            lines.append((*here, f"{top} を読む"))
            rest = rest[1:]
        elif (top, rest[0]) in table:
            body = table[top, rest[0]]
            text = " ".join(body) or EPS
            lines.append((*here, f"{top} → {text}"))
            stack += reversed(body)
        else:
            lines.append((*here, "エラー"))
            break
    return lines
