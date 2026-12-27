# ---- 第1章 ----

import base64
import shutil
import subprocess
import webbrowser
from pathlib import Path


def uleb(n):
    """0 以上の整数を LEB128 で書く"""
    out = bytearray()
    while True:
        low, n = n & 0x7F, n >> 7
        if n == 0:
            return bytes(out + bytes([low]))
        # まだ続く印
        out.append(low | 0x80)


def sleb(n):
    """負にもなる整数を LEB128 で書く"""
    out = bytearray()
    while True:
        low, n = n & 0x7F, n >> 7
        if n == (-1 if low & 0x40 else 0):
            return bytes(out + bytes([low]))
        out.append(low | 0x80)


def vec(items):
    """個数を書いてから、中身を並べる"""
    return uleb(len(items)) + b"".join(items)


def section(number, items):
    body = vec(items)
    return bytes([number]) + uleb(len(body)) + body


def name(text):
    data = text.encode("utf-8")
    return uleb(len(data)) + data


MAGIC = b"\0asm" + b"\x01\0\0\0"
I32 = b"\x7f"


def module_of(body):
    """本体が body の関数 main だけのモジュール"""
    functype = b"\x60" + vec([]) + vec([I32])
    export = name("main") + b"\x00" + uleb(0)
    code = vec([]) + body + b"\x0b"
    return (MAGIC
            + section(1, [functype])
            + section(3, [uleb(0)])
            + section(7, [export])
            + section(10, [uleb(len(code)) + code]))


HOST_JS = """
async function start(bytes, say) {
  const { instance } =
    await WebAssembly.instantiate(bytes, {});
  say(instance.exports.main());
}
"""
NODE_JS = """
const b64 = require("fs").readFileSync(0, "utf8");
start(Buffer.from(b64, "base64"), console.log)
  .catch(e => console.log(String(e)));
"""


def write_page(wasm, path):
    """ダブルクリックで開ける HTML を 1 枚書く"""
    data = base64.b64encode(wasm)
    b64 = data.decode("ascii")
    page = PAGE.replace("@HOST@", HOST_JS)
    page = page.replace("@WASM@", b64)
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)


def run(wasm, limit=60):
    """動かして、表示された文字を返す"""
    if shutil.which("node") is None:
        page = Path("run.html").absolute()
        write_page(wasm, page)
        webbrowser.open(page.as_uri())
        return "（ブラウザに表示しました）"
    data = base64.b64encode(wasm)
    try:
        done = subprocess.run(
            ["node", "-e", HOST_JS + NODE_JS],
            input=data,
            capture_output=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return "時間切れです"
    text = done.stdout + done.stderr
    return text.decode("utf-8").rstrip("\n")


# ---- 第2章 ----

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass
class Token:
    # int float name key op eof
    kind: str
    text: str       # 元の文字
    pos: int        # 何文字目か（0 から）


class SuzuError(Exception):
    def __init__(self, pos, message):
        super().__init__(message)
        self.pos = pos
        self.message = message


KEYWORDS = set()


def unreadable(ch):
    half = unicodedata.normalize("NFKC", ch)
    if half != ch and half.isascii():
        return f"全角の {ch} は使えません。{half} と書きます"
    return f"読めない文字: {ch}"


def line_of(src, pos):
    """pos は何行目か（1 から）"""
    return src.count("\n", 0, pos) + 1


def cells(text):
    """端末での幅。全角は 2 文字分"""
    wide = unicodedata.east_asian_width
    return sum(2 if wide(c) in "WF" else 1
               for c in text)


def show_error(src, err):
    begin = src.rfind("\n", 0, err.pos) + 1
    end = src.find("\n", err.pos)
    line = src[begin:end if end >= 0 else len(src)]
    before = src[begin:err.pos]
    where = f"{line_of(src, err.pos)} 行目"
    where += f" {len(before) + 1} 文字目"
    return (f"{where}: {err.message}\n"
            f"  {line}\n"
            f"  {' ' * cells(before)}^")


# ---- 第3章 ----

@dataclass
class Int:
    pos: int
    value: int


@dataclass
class Unary:
    pos: int
    op: str
    right: object


@dataclass
class Binary:
    pos: int
    op: str
    left: object
    right: object


class Parser:
    def __init__(self, src):
        self.toks = lex(src)
        self.i = 0

    @property
    def tok(self):
        return self.toks[self.i]

    def next(self):
        t = self.tok
        if t.kind != "eof":
            self.i += 1
        return t

    def accept(self, text):
        """次が text なら読んで進む。違えば None"""
        if self.tok.text == text:
            return self.next()
        return None

    def expect(self, text):
        """次は text のはず。違えばエラー"""
        t = self.accept(text)
        if t is None:
            raise SuzuError(
                self.tok.pos,
                f"{text} があるはずの所に"
                f" {self.what()} があります")
        return t

    def what(self):
        if self.tok.kind == "eof":
            return "ファイルの終わり"
        return self.tok.text


LEVEL = {"+": 5, "-": 5, "*": 6, "/": 6, "%": 6}


def parse_expr(p, least=1):
    """強さが least 以上の演算子だけを読む"""
    left = parse_unary(p)
    while LEVEL.get(p.tok.text, 0) >= least:
        op = p.next()
        right = parse_expr(p, LEVEL[op.text] + 1)
        left = Binary(op.pos, op.text, left, right)
    return left


def parse_only_expr(src):
    p = Parser(src)
    tree = parse_expr(p)
    if p.tok.kind != "eof":
        raise SuzuError(
            p.tok.pos,
            f"式のあとに {p.what()} が残っています")
    return tree


def show_tree(n, indent=0):
    """木を、字下げで表示する"""
    pad = "  " * indent
    if isinstance(n, Binary):
        print(pad + n.op)
        show_tree(n.left, indent + 1)
        show_tree(n.right, indent + 1)
    elif isinstance(n, Unary):
        print(pad + n.op + "（符号）")
        show_tree(n.right, indent + 1)
    else:
        print(pad + str(n.value))


# ---- 第4章 ----

OP = {
    "i32.const": 0x41,
    "i32.add": 0x6A, "i32.sub": 0x6B,
    "i32.mul": 0x6C, "i32.div_s": 0x6D,
    "i32.rem_s": 0x6F,
}
# 命令に付く数の書き方
ARG = {"i32.const": sleb}

INT_OP = {"+": "i32.add", "-": "i32.sub",
          "*": "i32.mul", "/": "i32.div_s",
          "%": "i32.rem_s"}


class Code:
    """関数 1 つ分の命令をためる"""
    def __init__(self):
        self.ins = []

    def emit(self, op, *args):
        self.ins.append((op, *args))


def gen(f, n):
    """節の種類の名前で、担当の関数を呼ぶ"""
    globals()["gen_" + type(n).__name__](f, n)


def compile_expr(src):
    f = Code()
    gen(f, parse_only_expr(src))
    return f.ins


SIG = {"i32.const": ([], ["i32"])}
for op in INT_OP.values():
    SIG[op] = (["i32", "i32"], ["i32"])


def gate(ins, result):
    """動かさずに、スタックの型だけを追う検査"""
    stack = []
    for at, (op, *_) in enumerate(ins):
        takes, gives = SIG[op]
        for want in reversed(takes):
            if not stack:
                return f"{at} 番 {op}: スタックが空です"
            got = stack.pop()
            if got != want:
                return f"{at} 番 {op}: 型が違います"
        stack += gives
    if stack != result:
        return f"終わり: {result} のはずが {stack}"
    return "通ってよし"


# ---- 第5章 ----

@dataclass
class Var:
    pos: int
    name: str


@dataclass
class Call:
    pos: int
    name: str
    args: list


@dataclass
class Let:
    pos: int
    name: str
    # 書いてあれば型（第6章）
    kind: object
    value: object


@dataclass
class Assign:
    pos: int
    target: object
    value: object


@dataclass
class ExprStmt:
    pos: int
    expr: object


KEYWORDS |= {"let"}


# 式の頭になれる語
ATOMS = {"int", "name"}


def parse_primary(p):
    t = p.tok
    what = t.text if t.kind == "key" else t.kind
    if what in ATOMS:
        return globals()["atom_" + what](p, p.next())
    if p.accept("("):
        inside = parse_expr(p)
        p.expect(")")
        return inside
    raise SuzuError(
        p.tok.pos,
        f"式があるはずの所に {p.what()} があります")


def atom_int(p, t):
    # Python の int( ) は、長すぎる数字を断る
    if len(t.text) > 99:
        raise SuzuError(t.pos, "数字が長すぎます")
    return Int(t.pos, int(t.text))


def atom_name(p, t):
    if not p.accept("("):
        return Var(t.pos, t.text)
    args = []
    while p.tok.text != ")":
        args.append(parse_expr(p))
        if not p.accept(","):
            break
    p.expect(")")
    return Call(t.pos, t.text, args)


def parse_stmt(p):
    """文を 1 つ読む。頭の語で担当を選ぶ"""
    if p.tok.kind == "key":
        rule = globals().get("stmt_" + p.tok.text)
        if rule:
            return rule(p, p.next())
    left = parse_expr(p)
    eq = p.accept("=")
    if eq:
        right = parse_expr(p)
        p.expect(";")
        return Assign(eq.pos, left, right)
    p.expect(";")
    return ExprStmt(left.pos, left)


def parse_name(p):
    if p.tok.kind != "name":
        raise SuzuError(
            p.tok.pos,
            f"名前があるはずの所に {p.what()} があります")
    return p.next()


class Checker:
    def __init__(self):
        # 内側ほど後ろ
        self.scopes = [{}]
        # 変数の型。番号の順
        self.locals = []

    def declare(self, pos, name, type_):
        if name in self.scopes[-1]:
            raise SuzuError(
                pos, f"{name} はもう宣言されています")
        slot = Slot(len(self.locals), type_)
        self.locals.append(type_)
        self.scopes[-1][name] = slot
        return slot

    def find(self, pos, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        raise SuzuError(pos, f"{name} が宣言されていません")


OP |= {"call": 0x10, "local.get": 0x20,
       "local.set": 0x21}
ARG |= {"call": uleb, "local.get": uleb,
        "local.set": uleb}


def gen_Int(f, n):
    f.emit("i32.const", n.value)


@dataclass
class Func:
    name: str
    params: list        # 引数の型
    result: str         # 戻り値の型
    # 引数のあとに続く変数の型
    locals: list
    ins: list


VALTYPE = {"int": b"\x7f"}
HOST = {"print_int": (["int"], "void")}


def functype(params, result):
    gives = [] if result == "void" else [VALTYPE[result]]
    return (b"\x60" + vec([VALTYPE[t] for t in params])
            + vec(gives))


def code_entry(func, number):
    """関数 1 つの本体。名前の call を番号に直す"""
    ins = [("call", number[i[1]])
           if i[0] == "call" else i for i in func.ins]
    groups = [uleb(1) + VALTYPE[t] for t in func.locals]
    code = vec(groups) + encode(ins) + b"\x0b"
    return uleb(len(code)) + code


HOST_JS = """
function makeHost(say) {
  return {
    print_int: x => say(String(x)),
  };
}
async function start(bytes, say) {
  const host = makeHost(say);
  const { instance } =
    await WebAssembly.instantiate(bytes, { host });
  instance.exports.main();
}
"""


# ---- 第6章 ----

import struct


@dataclass
class Float:
    pos: int
    value: float


@dataclass
class Bool:
    pos: int
    value: bool


KEYWORDS |= {"true", "false", "not"}
LEVEL |= {"==": 4, "!=": 4}
LEVEL |= {"<": 4, "<=": 4, ">": 4, ">=": 4}
TYPES = {"int", "float", "bool"}
ATOMS |= {"float", "true", "false"}


def atom_float(p, t):
    return Float(t.pos, float(t.text))


def atom_true(p, t):
    return Bool(t.pos, t.text == "true")


atom_false = atom_true


def stmt_let(p, t):
    who = parse_name(p)
    kind = parse_type(p) if p.accept(":") else None
    p.expect("=")
    value = parse_expr(p)
    p.expect(";")
    return Let(who.pos, who.text, kind, value)


# (演算子, 左の型, 右の型) → (結果の型, 命令)
RULES = {}
for op, ins in {"+": "add", "-": "sub", "*": "mul",
                "/": "div_s", "%": "rem_s"}.items():
    RULES[op, "int", "int"] = "int", "i32." + ins
for op, ins in {"+": "add", "-": "sub", "*": "mul",
                "/": "div"}.items():
    RULES[op, "float", "float"] = "float", "f64." + ins
for op, ins in {"==": "eq", "!=": "ne", "<": "lt",
                "<=": "le", ">": "gt",
                ">=": "ge"}.items():
    tail = "" if op in ("==", "!=") else "_s"
    RULES[op, "int", "int"] = "bool", "i32." + ins + tail
    RULES[op, "float", "float"] = "bool", "f64." + ins
RULES["==", "bool", "bool"] = "bool", "i32.eq"
RULES["!=", "bool", "bool"] = "bool", "i32.ne"


# (名前, 引数の型…) → (結果の型, 命令)
BUILTIN = {
    ("print", "int"): ("void", ("call", "print_int")),
    ("print", "float"):
        ("void", ("call", "print_float")),
    ("print", "bool"): ("void", ("call", "print_bool")),
    ("float", "int"): ("float", ("f64.convert_i32_s",)),
    ("int", "float"): ("int", ("i32.trunc_f64_s",)),
    ("sqrt", "float"): ("float", ("f64.sqrt",)),
}


def check(c, n):
    """節の型を調べて、節に書き込む"""
    n.type = globals()["check_" + type(n).__name__](c, n)
    return n.type


def check_Int(c, n):
    if n.value > 2**31 - 1:
        raise SuzuError(n.pos, "大きすぎる数です")
    return "int"


def check_Float(c, n):
    return "float"


def check_Bool(c, n):
    return "bool"


def check_Var(c, n):
    n.slot = c.find(n.pos, n.name)
    return n.slot.type


def check_Let(c, n):
    t = check(c, n.value)
    if n.kind:
        need(n.value.pos, n.kind, t)
    if t == "void":
        raise SuzuError(n.value.pos, "値を返さない式です")
    n.slot = c.declare(n.pos, n.name, t)
    return "void"


def check_ExprStmt(c, n):
    check(c, n.expr)
    return "void"


def f64(x):
    # 小さい桁から 8 バイト
    return struct.pack("<d", x)


OP |= {
    "drop": 0x1A, "f64.const": 0x44, "i32.eqz": 0x45,
    "i32.eq": 0x46, "i32.ne": 0x47, "i32.lt_s": 0x48,
    "i32.gt_s": 0x4A, "i32.le_s": 0x4C,
    "i32.ge_s": 0x4E,
    "f64.eq": 0x61, "f64.ne": 0x62, "f64.lt": 0x63,
    "f64.gt": 0x64, "f64.le": 0x65, "f64.ge": 0x66,
    "f64.neg": 0x9A, "f64.sqrt": 0x9F, "f64.add": 0xA0,
    "f64.sub": 0xA1, "f64.mul": 0xA2, "f64.div": 0xA3,
    "i32.trunc_f64_s": 0xAA, "f64.convert_i32_s": 0xB7,
}
ARG["f64.const"] = f64
VALTYPE |= {"float": b"\x7c", "bool": b"\x7f"}
HOST |= {"print_float": (["float"], "void"),
         "print_bool": (["bool"], "void")}


def gen_Float(f, n):
    f.emit("f64.const", n.value)


def gen_Bool(f, n):
    f.emit("i32.const", int(n.value))


def gen_Unary(f, n):
    if n.op == "not":
        gen(f, n.right)
        f.emit("i32.eqz")
    elif n.type == "float":
        gen(f, n.right)
        f.emit("f64.neg")
    else:
        f.emit("i32.const", 0)
        gen(f, n.right)
        f.emit("i32.sub")


def gen_Call(f, n):
    for a in n.args:
        gen(f, a)
    f.emit(*n.ins)


def gen_ExprStmt(f, n):
    gen(f, n.expr)
    if n.expr.type != "void":
        # 使わない値を捨てる
        f.emit("drop")


HOST_JS = """
function makeHost(say) {
  return {
    print_int: x => say(String(x)),
    print_float: x => say(
      Number.isInteger(x) ? x.toFixed(1) : String(x)),
    print_bool: x => say(x ? "true" : "false"),
  };
}
async function start(bytes, say) {
  const host = makeHost(say);
  const { instance } =
    await WebAssembly.instantiate(bytes, { host });
  instance.exports.main();
}
"""


# ---- 第7章 ----

@dataclass
class If:
    pos: int
    cond: object
    then: list
    other: list


@dataclass
class While:
    pos: int
    cond: object
    body: list


@dataclass
class Break:
    pos: int


@dataclass
class Continue:
    pos: int


KEYWORDS |= {"if", "else", "while", "break", "continue",
             "and", "or"}
LEVEL |= {"or": 1, "and": 2}


def stmt_if(p, t):
    cond = parse_expr(p)
    then, other = parse_block(p), []
    if p.accept("else"):
        again = p.accept("if")
        other = ([stmt_if(p, again)] if again
                 else parse_block(p))
    return If(t.pos, cond, then, other)


def stmt_while(p, t):
    return While(t.pos, parse_expr(p), parse_block(p))


def stmt_break(p, t):
    p.expect(";")
    return Break(t.pos)


def stmt_continue(p, t):
    p.expect(";")
    return Continue(t.pos)


class Checker(Checker):
    # いま何重のループの中か
    loops = 0

    def block(self, stmts):
        """中で宣言した名前は、外に出たら忘れる"""
        self.scopes.append({})
        for s in stmts:
            check(self, s)
        self.scopes.pop()


def check_If(c, n):
    need(n.cond.pos, "bool", check(c, n.cond))
    c.block(n.then)
    c.block(n.other)
    return "void"


def check_While(c, n):
    need(n.cond.pos, "bool", check(c, n.cond))
    c.loops += 1
    c.block(n.body)
    c.loops -= 1
    return "void"


def check_Break(c, n):
    if c.loops == 0:
        raise SuzuError(n.pos, "ループの外では使えません")
    return "void"


check_Continue = check_Break

RULES["and", "bool", "bool"] = "bool", "and"
RULES["or", "bool", "bool"] = "bool", "or"


OP |= {"unreachable": 0x00, "block": 0x02, "loop": 0x03,
       "if": 0x04, "else": 0x05, "end": 0x0B,
       "br": 0x0C, "br_if": 0x0D}


def blocktype(t):
    return b"\x40" if t == "void" else VALTYPE[t]


ARG |= {"block": blocktype, "loop": blocktype,
        "if": blocktype, "br": uleb, "br_if": uleb}


class Code(Code):
    def __init__(self):
        super().__init__()
        # いま何重の囲みの中か
        self.depth = 0
        # (break の先, continue の先)
        self.loops = []

    def open(self, op, type_="void"):
        self.emit(op, type_)
        self.depth += 1
        return self.depth

    def close(self):
        self.emit("end")
        self.depth -= 1

    def jump(self, op, target):
        """外へ何枚目の囲みか、に直して飛ぶ"""
        self.emit(op, self.depth - target)


def gen_block(f, stmts):
    for s in stmts:
        gen(f, s)


def gen_While(f, n):
    out = f.open("block")
    top = f.open("loop")
    gen(f, n.cond)
    f.emit("i32.eqz")
    f.jump("br_if", out)
    f.loops.append((out, top))
    gen_block(f, n.body)
    f.loops.pop()
    f.jump("br", top)
    f.close()
    f.close()


def gen_Break(f, n):
    f.jump("br", f.loops[-1][0])


def gen_Continue(f, n):
    f.jump("br", f.loops[-1][1])


def gen_short(f, n):
    """and と or。左だけで決まれば、右は計算しない"""
    gen(f, n.left)
    f.open("if", "bool")
    if n.op == "and":
        gen(f, n.right)
        f.emit("else")
        f.emit("i32.const", 0)
    else:
        f.emit("i32.const", 1)
        f.emit("else")
        gen(f, n.right)
    f.close()


# ---- 第8章 ----

@dataclass
class Fn:
    pos: int
    name: str
    # (名前, 型, 位置)
    params: list
    result: str
    body: list


@dataclass
class Return:
    pos: int
    value: object       # なければ None


KEYWORDS |= {"fn", "return"}


def stmt_fn(p, t):
    who = parse_name(p)
    p.expect("(")
    params = []
    while p.tok.text != ")":
        x = parse_name(p)
        p.expect(":")
        params.append((x.text, parse_type(p), x.pos))
        if not p.accept(","):
            break
    p.expect(")")
    result = parse_type(p) if p.accept("->") else "void"
    body = parse_block(p)
    return Fn(who.pos, who.text, params, result, body)


def stmt_return(p, t):
    value = None if p.tok.text == ";" else parse_expr(p)
    p.expect(";")
    return Return(t.pos, value)


class Checker(Checker):
    def __init__(self, funcs, result=None):
        super().__init__()
        # 名前 → (引数の型, 戻り値)
        self.funcs = funcs
        # いま調べている関数の戻り値
        self.result = result


def check_Return(c, n):
    if c.result is None:
        raise SuzuError(n.pos, "return は関数の中だけです")
    if n.value is None:
        need(n.pos, c.result, "void")
    else:
        t = check(c, n.value)
        need(n.value.pos, c.result, t)
    return "void"


def check_Fn(c, n):
    raise SuzuError(n.pos, "関数は、いちばん外側に書きます")


def returns(stmts):
    """最後まで行かずに、必ず return するか"""
    for s in stmts:
        if isinstance(s, Return):
            return True
        if isinstance(s, If) and returns(s.then) \
                and returns(s.other):
            return True
    return False


OP["return"] = 0x0F


def gen_Return(f, n):
    if n.value is not None:
        gen(f, n.value)
    f.emit("return")


# ---- 第9章 ----

@dataclass
class New:
    pos: int
    elem: str           # 中身の型
    count: object


@dataclass
class Index:
    pos: int
    array: object
    index: object


KEYWORDS |= {"new"}
SIZE = {"int": 4, "float": 8, "bool": 4}  # 1 個のバイト数


def parse_type(p):
    begin = p.accept("[")
    if begin:
        inside = parse_type(p)
        p.expect("]")
        if inside not in SIZE:
            raise SuzuError(
                begin.pos,
                "配列の中身は int float bool です")
        return f"[{inside}]"
    t = parse_name(p)
    if t.text not in TYPES:
        raise SuzuError(
            t.pos, f"{t.text} という型はありません")
    return t.text


def parse_unary(p):
    op = p.accept("-")
    if op:
        return Unary(op.pos, "-", parse_unary(p))
    op = p.accept("not")
    if op:
        return Unary(op.pos, "not", parse_expr(p, 3))
    left = parse_primary(p)
    # a[i] a[i][j] …
    while p.tok.text == "[":
        t = p.next()
        left = Index(t.pos, left, parse_expr(p))
        p.expect("]")
    return left


ATOMS |= {"new"}


def atom_new(p, t):
    elem = parse_type(p)
    p.expect("[")
    count = parse_expr(p)
    p.expect("]")
    return New(t.pos, elem, count)


for t in SIZE:
    # 配列は番地で表す
    VALTYPE[f"[{t}]"] = b"\x7f"
    BUILTIN["len", f"[{t}]"] = "int", ("i32.load", 2, 0)


def check_New(c, n):
    need(n.count.pos, "int", check(c, n.count))
    if n.elem not in SIZE:
        raise SuzuError(
            n.pos, "配列の中身は int float bool です")
    return f"[{n.elem}]"


class Unit:
    """プログラム全体で 1 つだけ持つもの"""
    def __init__(self, src):
        self.src = src
        # 番地 0〜7 は使わない
        self.data = bytearray(8)
        # 0 番は、次の空き番地
        self.globals = ["int"]


class Code(Code):
    def __init__(self, unit):
        super().__init__()
        self.unit = unit

    def line(self, pos):
        number = line_of(self.unit.src, pos)
        self.emit("i32.const", number)


OP |= {
    "local.tee": 0x22,
    "global.get": 0x23, "global.set": 0x24,
    "i32.load": 0x28, "f64.load": 0x2B,
    "i32.store": 0x36, "f64.store": 0x39,
    "memory.size": 0x3F, "memory.grow": 0x40,
    "i32.gt_u": 0x4B, "i32.ge_u": 0x4F,
    "i32.and": 0x71, "i32.shl": 0x74, "i32.shr_u": 0x76,
}
ARG |= {op: uleb for op in (
    "local.tee", "global.get", "global.set", "i32.load",
    "f64.load", "i32.store", "f64.store",
    "memory.size", "memory.grow")}


def asm(text):
    """1 行に 1 命令の文字を、命令のならびにする"""
    ins = []
    for line in text.splitlines():
        words = line.split("#")[0].split()
        if words:
            ins.append(tuple(
                int(w) if w.lstrip("-").isdigit() else w
                for w in words))
    return ins


# new(個数, 1 個の大きさ, 行) → 番地
NEW = asm("""
local.get 0
# 個数の上限。負の数もここで弾く
i32.const 67108864
i32.gt_u
if void
  i32.const 0
  local.get 2
  call fail
end
global.get 0
local.set 3             # ここに置く
local.get 3
local.get 0
local.get 1
i32.mul
# 頭の 8 バイトと、切り上げ
i32.const 15
i32.add
i32.const -8
i32.and
i32.add
global.set 0            # 次の空き番地
""")


NEW += asm("""
global.get 0
memory.size 0
i32.const 16
i32.shl
i32.gt_u
# 足りなければ増やす
if void
  global.get 0
  memory.size 0
  i32.const 16
  i32.shl
  i32.sub
  i32.const 65535
  i32.add
  i32.const 16
  i32.shr_u
  memory.grow 0
  i32.const -1
  i32.eq
  if void
    i32.const 1
    local.get 2
    call fail
  end
end
local.get 3
local.get 0
i32.store 2 0           # 頭に個数を書く
local.get 3
""")


# at(配列, 番号, 1 個の大きさ, 行) → 中身の番地
AT = asm("""
local.get 1
local.get 0
i32.load 2 0
# 負の番号は、大きな数に見える
i32.ge_u
if void
  i32.const 2
  local.get 3
  call fail
end
local.get 0
i32.const 8
i32.add
local.get 1
local.get 2
i32.mul
i32.add
""")


HOST["fail"] = (["int", "int"], "void")
RUNTIME = [
    Func("new", ["int"] * 3, "int", ["int"], NEW),
    Func("at", ["int"] * 4, "int", [], AT),
]


def gen_New(f, n):
    gen(f, n.count)
    f.emit("i32.const", SIZE[n.elem])
    f.line(n.pos)
    f.emit("call", "new")


def global_entry(type_, start):
    op = "f64.const" if type_ == "float" else "i32.const"
    return (VALTYPE[type_] + b"\x01"
            + encode([(op, start)]) + b"\x0b")


def link(funcs, unit):
    funcs = everything(funcs)
    number = {n: i for i, n in enumerate(HOST)}
    for func in funcs:
        number[func.name] = len(number)
    types = [functype(*sig) for sig in HOST.values()]
    types += [functype(f.params, f.result)
              for f in funcs]
    imports = [name("host") + name(n) + b"\x00" + uleb(i)
               for i, n in enumerate(HOST)]
    exports = [name("memory") + b"\x02" + uleb(0)]
    exports += [name(f.name) + b"\x00"
                + uleb(number[f.name])
                for f in funcs if exported(f)]
    heap = (len(unit.data) + 7) // 8 * 8
    pages = heap // 65536 + 1
    starts = [heap] + [0] * (len(unit.globals) - 1)
    return (MAGIC
            + section(1, types)
            + section(2, imports)
            + section(3, [uleb(number[f.name])
                          for f in funcs])
            + section(5, [b"\x01" + uleb(pages)
                          + uleb(16384)])
            + section(6, [global_entry(t, s) for t, s
                          in zip(unit.globals, starts)])
            + section(7, exports)
            + section(10, [code_entry(f, number)
                           for f in funcs])
            + section(11, [b"\x00\x41\x00\x0b"
                           + uleb(len(unit.data))
                           + bytes(unit.data)]))


def compile_suzu(src):
    unit = Unit(src)
    return link(compile_funcs(src, unit), unit)


HOST_JS = """
const FAIL = ["配列の個数がおかしい",
              "メモリが足りません",
              "配列の番号が範囲の外です"];
function makeHost(say) {
  return {
    print_int: x => say(String(x)),
    print_float: x => say(
      Number.isInteger(x) ? x.toFixed(1) : String(x)),
    print_bool: x => say(x ? "true" : "false"),
    fail: (kind, line) => {
      throw new Error(`${line} 行目: ${FAIL[kind]}`);
    },
  };
}
async function start(bytes, say) {
  const host = makeHost(say);
  const { instance } =
    await WebAssembly.instantiate(bytes, { host });
  instance.exports.main();
}
"""


# ---- 第10章 ----

@dataclass
class Str:
    pos: int
    value: bytes


TYPES |= {"str"}
ATOMS |= {"str"}
VALTYPE["str"] = b"\x7f"

TOKEN = re.compile(r"""
  (?P<skip>  \s+ | \#[^\n]* )
| (?P<str>   "(?: [^"\\\n] | \\. )*" )
| (?P<open>  "[^\n]* )
| (?P<float> [0-9]+\.[0-9]+ (?![\w.]) )
| (?P<int>   [0-9]+ (?![\w.]) )
| (?P<bad>   [0-9][\w.]* )
| (?P<name>  [^\W\d]\w* )
| (?P<op>    -> | [=!<>]= | [-+*/%<>=(){}\[\],;:] )
""", re.VERBOSE)
WRONG = {"bad": "数の書き方がおかしい",
         "open": '文字列が " で閉じていません'}


ESCAPE = {"n": "\n", '"': '"', "\\": "\\"}


def atom_str(p, t):
    out, chars = "", iter(t.text[1:-1])
    for ch in chars:
        if ch == "\\":
            ch = next(chars)
            if ch not in ESCAPE:
                raise SuzuError(
                    t.pos, f"\\{ch} は使えません")
            ch = ESCAPE[ch]
        out += ch
    return Str(t.pos, out.encode("utf-8"))


RULES["+", "str", "str"] = "str", "concat"
RULES["==", "str", "str"] = "bool", "same"
BUILTIN["print", "str"] = "void", ("call", "print_str")
BUILTIN["len", "str"] = "int", ("i32.load", 2, 0)
BUILTIN["chr", "int"] = "str", ("call", "chr")


def check_Str(c, n):
    return "str"


def check_Assign(c, n):
    if not isinstance(n.target, (Var, Index)):
        raise SuzuError(n.pos, "= の左は変数か a[i] です")
    need(n.value.pos, check(c, n.target),
         check(c, n.value))
    if isinstance(n.target, Index) \
            and n.target.array.type == "str":
        raise SuzuError(n.pos, "文字列の中身は変えられません")
    return "void"


class Unit(Unit):
    def __init__(self, src):
        super().__init__(src)
        self.strings = {}

    def string(self, value):
        """文字列を置いて番地を返す。同じ中身は 1 度だけ"""
        if value not in self.strings:
            while len(self.data) % 8:
                self.data.append(0)
            self.strings[value] = len(self.data)
            size = len(value)
            self.data += struct.pack("<ii", size, 0)
            self.data += value
        return self.strings[value]


def gen_Str(f, n):
    f.emit("i32.const", f.unit.string(n.value))


def gen_Binary(f, n):
    if n.op in ("and", "or"):
        return gen_short(f, n)
    gen(f, n.left)
    gen(f, n.right)
    if "." in n.ins:
        f.emit(n.ins)
    else:
        # 1 命令ではできない計算
        f.emit("call", n.ins)


def gen_address(f, n):
    gen(f, n.array)
    gen(f, n.index)
    text = n.array.type == "str"
    f.emit("i32.const", 1 if text else SIZE[n.type])
    f.line(n.pos)
    f.emit("call", "at")


def gen_Index(f, n):
    gen_address(f, n)
    if n.array.type == "str":
        f.emit("i32.load8_u", 0, 0)
    elif n.type == "float":
        f.emit("f64.load", 3, 0)
    else:
        f.emit("i32.load", 2, 0)


OP |= {"i32.load8_u": 0x2D, "i32.store8": 0x3A}
ARG |= {"i32.load8_u": uleb, "i32.store8": uleb,
        "memory.copy": uleb}


def encode(ins):
    out = b""
    for op, *args in ins:
        if op == "memory.copy":
            # 2 段の番号を持つ命令
            out += b"\xfc\x0a"
        else:
            out += bytes([OP[op]])
        out += b"".join(ARG[op](a) for a in args)
    return out


# concat(a, b) → つないだ新しい文字列
CONCAT = asm("""
local.get 0
i32.load 2 0
local.get 1
i32.load 2 0
i32.add
i32.const 1
i32.const 0
call new
local.set 2
local.get 2
i32.const 8
i32.add                 # 写す先
local.get 0
i32.const 8
i32.add                 # 写す元
local.get 0
i32.load 2 0            # 長さ
memory.copy 0 0
local.get 2
i32.const 8
i32.add
local.get 0
i32.load 2 0
i32.add                 # a のすぐ後ろ
local.get 1
i32.const 8
i32.add
local.get 1
i32.load 2 0
memory.copy 0 0
local.get 2
""")


# chr(番号) → 1 文字の文字列
CHR = asm("""
local.get 0
i32.const 128
i32.ge_u
if void
  i32.const 3
  i32.const 0
  call fail
end
i32.const 1
i32.const 1
i32.const 0
call new
local.set 1
local.get 1
local.get 0
i32.store8 0 8
local.get 1
""")
RUNTIME += [
    Func("concat", ["str"] * 2, "str", ["int"], CONCAT),
    Func("chr", ["int"], "str", ["int"], CHR),
]
HOST["print_str"] = (["str"], "void")


PRELUDE = """
fn same(a: str, b: str) -> bool {
  if len(a) != len(b) { return false; }
  let i = 0;
  while i < len(a) {
    if a[i] != b[i] { return false; }
    i = i + 1;
  }
  return true;
}
# n は 0 以下
fn digits(n: int) -> str {
  let last = chr(48 - n % 10);
  if n > -10 { return last; }
  return digits(n / 10) + last;
}
fn text(n: int) -> str {
  if n < 0 { return "-" + digits(n); }
  return digits(-n);
}
"""


HOST_JS = """
const FAIL = ["配列の個数がおかしい",
              "メモリが足りません",
              "番号が範囲の外です",
              "chr に渡せるのは 0 から 127 です"];
let memory;
function readText(at) {
  const view = new DataView(memory.buffer);
  const n = view.getInt32(at, true);
  return new TextDecoder().decode(
    new Uint8Array(memory.buffer, at + 8, n));
}
function makeHost(say) {
  return {
    print_int: x => say(String(x)),
    print_float: x => say(
      Number.isInteger(x) ? x.toFixed(1) : String(x)),
    print_bool: x => say(x ? "true" : "false"),
    print_str: at => say(readText(at)),
    fail: (kind, line) => {
      const where = line ? `${line} 行目: ` : "";
      throw new Error(where + FAIL[kind]);
    },
  };
}
async function start(bytes, say) {
  const host = makeHost(say);
  const { instance } =
    await WebAssembly.instantiate(bytes, { host });
  memory = instance.exports.memory;
  instance.exports.main();
}
"""


# ---- 第11章 ----

@dataclass
class Slot:
    index: int
    type: str
    # local か global
    where: str = "local"


class Checker(Checker):
    def __init__(self, funcs, unit, result=None,
                 top=None):
        super().__init__(funcs, result)
        self.unit = unit
        # 関数の中を調べるとき
        if top is not None:
            self.scopes = [top, {}]

    def declare(self, pos, name, type_):
        inner = len(self.scopes) > 1
        if self.result is not None or inner:
            return super().declare(pos, name, type_)
        if name in self.scopes[0]:
            raise SuzuError(
                pos, f"{name} はもう宣言されています")
        slot = Slot(len(self.unit.globals), type_,
                    "global")
        self.unit.globals.append(type_)
        self.scopes[0][name] = slot
        return slot


def gen_Var(f, n):
    f.emit(n.slot.where + ".get", n.slot.index)


def gen_Let(f, n):
    gen(f, n.value)
    f.emit(n.slot.where + ".set", n.slot.index)


def gen_Assign(f, n):
    if isinstance(n.target, Var):
        slot = n.target.slot
        gen(f, n.value)
        f.emit(slot.where + ".set", slot.index)
        return
    gen_address(f, n.target)
    gen(f, n.value)
    if n.target.type == "float":
        f.emit("f64.store", 3, 0)
    else:
        f.emit("i32.store", 2, 0)


def check_body(funcs, fn, unit, top):
    c = Checker(funcs, unit, fn.result, top)
    for name_, type_, pos in fn.params:
        c.declare(pos, name_, type_)
    c.block(fn.body)
    if fn.result != "void" and not returns(fn.body):
        raise SuzuError(
            fn.pos, f"{fn.name} には、return しないで"
                    "終わる道があります")
    return c.locals[len(fn.params):]


def add_host(name_, params, result):
    HOST[name_] = (params, result)
    BUILTIN[(name_, *params)] = result, ("call", name_)


add_host("canvas", ["int"] * 2, "void")
add_host("rect", ["int"] * 5, "void")
add_host("key", ["str"], "bool")
add_host("random", [], "float")

PRELUDE += """
fn rgb(r: int, g: int, b: int) -> int {
  return r * 65536 + g * 256 + b;
}
"""


HOST_JS = HOST_JS.replace("makeHost(say) {", """\
makeHost(say, screen) {
  const keys = new Set();
  let pen = null;
  if (screen) {
    addEventListener("keydown", e => keys.add(e.key));
    addEventListener("keyup", e => keys.delete(e.key));
  }""", 1).replace("    fail:", """\
    canvas: (w, h) => {
      if (!screen) return;
      [screen.width, screen.height] = [w, h];
      pen = screen.getContext("2d");
    },
    rect: (x, y, w, h, color) => {
      if (!pen) return;
      pen.fillStyle =
        "#" + color.toString(16).padStart(6, "0");
      pen.fillRect(x, y, w, h);
    },
    key: at => keys.has(readText(at)) ? 1 : 0,
    random: () => Math.random(),
    fail:""", 1)


HOST_JS = HOST_JS.split("async function start")[0] + """\
async function start(bytes, say, screen) {
  const host = makeHost(say, screen);
  const { instance } =
    await WebAssembly.instantiate(bytes, { host });
  const { main, frame } = instance.exports;
  memory = instance.exports.memory;
  main();
  if (!frame || !screen) return;
  const step = () => {
    try { frame(); } catch (e) { say(e); return; }
    requestAnimationFrame(step);
  };
  step();
}
"""


PAGE = """<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Suzu</title>
<canvas id="screen" width="1" height="1"
  style="max-width: 100%"></canvas>
<pre id="out"></pre>
<script>
const out = document.getElementById("out");
const say = x => out.append(x + "\\n");
const screenEl = document.getElementById("screen");
@HOST@
const bytes = Uint8Array.from(
  atob("@WASM@"), c => c.charCodeAt(0));
start(bytes, say, screenEl).catch(say);
</script>
"""


# ---- 第12章 ----

import difflib


class SuzuErrors(Exception):
    """見つかったエラーを、まとめて持つ"""
    def __init__(self, errors):
        super().__init__(f"エラー {len(errors)} 個")
        self.errors = sorted(errors, key=lambda e: e.pos)


@dataclass
class Hole:
    """読めなかった所に、代わりに置く節"""
    pos: int


ATOMS |= {"hole"}


def atom_hole(p, t):
    return Hole(t.pos)


def check_Hole(c, n):
    return "?"


# 続いた全角の数字か、続いた全角の記号
WIDE = re.compile(
    r"[\uff10-\uff19]"
    r"[0-9\uff10-\uff19.\uff0e]*"
    r"|[\uff01-\uff0f\uff1a-\uff1f"
    r"\uff3b-\uff3d\uff5b-\uff5e]+")


def lex(src, errors):
    """読めない所は記録して、最後まで読む"""
    toks, i = [], 0
    while i < len(src):
        m = TOKEN.match(src, i)
        if m is None:
            wide = WIDE.match(src, i)
            end = wide.end() if wide else i + 1
            ch = src[i:end]
            errors.append(SuzuError(i, unreadable(ch)))
            half = unicodedata.normalize("NFKC", ch)
            if wide and TOKEN.match(half):
                # 半角に直して、同じ所から読む
                src = src[:i] + half + src[end:]
            else:
                i = end
            continue
        kind, text = m.lastgroup, m.group()
        if kind in WRONG:
            errors.append(SuzuError(i, WRONG[kind]))
            kind = "hole"
        if text in KEYWORDS:
            kind = "key"
        if kind != "skip":
            toks.append(Token(kind, text, i))
        i = m.end()
    toks.append(Token("eof", "", len(src)))
    return toks


class Parser(Parser):
    def __init__(self, src):
        self.src = src
        self.errors = []
        self.toks = lex(src, self.errors)
        self.i = 0

    def expect(self, text):
        if text != ";" or self.tok.text == ";":
            return super().expect(text)
        last = self.toks[self.i - 1]
        end = last.pos + len(last.text)
        err = SuzuError(end, "; がありません")
        if "\n" not in self.src[end:self.tok.pos]:
            raise err
        # 行末なら、あったことに
        self.errors.append(err)

    def recover(self, begin):
        """次の文の頭らしい所まで、語を読み捨てる"""
        self.i = begin
        depth = 0
        while self.tok.kind != "eof":
            t = self.tok.text
            if depth == 0 and self.i > begin \
                    and (t in STARTS or t == "}"):
                return
            self.next()
            depth += (t == "{") - (t == "}")
            if depth <= 0 and t in (";", "}"):
                return


STARTS = {"let", "if", "while", "fn", "return",
          "break", "continue"}


def near(word, words):
    """つづりの近い名前があれば、尋ねる文を返す"""
    best = difflib.get_close_matches(word, words, 1)
    return f"。{best[0]} のことですか" if best else ""


def parse_many(p, stop):
    """stop まで文を読む。エラーが出ても続ける"""
    stmts = []
    while p.tok.kind != "eof" and p.tok.text != stop:
        begin = p.i
        try:
            stmts.append(parse_stmt(p))
        except SuzuError as err:
            head = p.toks[begin]
            hint = near(head.text, STARTS) \
                if head.kind == "name" else ""
            if hint:
                err = SuzuError(
                    head.pos,
                    f"{head.text} で始まる文は"
                    f"ありません{hint}")
            read = p.toks[begin:p.i + 1]
            known = any(t.kind == "hole" for t in read)
            # とばっちりは黙っておく
            if not known:
                p.errors.append(err)
            if head.text == "let" and \
                    p.toks[begin + 1].kind == "name":
                # 名前だけは覚える
                stmts.append(Let(
                    head.pos, p.toks[begin + 1].text,
                    None, Hole(head.pos)))
            p.recover(begin)
    return stmts


def parse_block(p):
    p.expect("{")
    stmts = parse_many(p, "}")
    p.expect("}")
    return stmts


def parse_program(src, errors=None):
    p = Parser(src)
    stmts = parse_many(p, None)
    if errors is None and p.errors:
        raise SuzuErrors(p.errors)
    if errors is not None:
        errors += p.errors
    return stmts


def need(pos, want, got):
    if want != got and "?" not in (want, got):
        raise SuzuError(
            pos, f"{want} が要る所に {got} があります")


class Checker(Checker):
    def __init__(self, funcs, unit, result=None,
                 top=None):
        super().__init__(funcs, unit, result, top)
        self.errors = unit.errors

    def stmt(self, s):
        try:
            check(self, s)
        except SuzuError as err:
            self.errors.append(err)
            seen = self.scopes[-1]
            if isinstance(s, Let) and s.name not in seen:
                self.declare(s.pos, s.name, "?")

    def block(self, stmts):
        self.scopes.append({})
        for s in stmts:
            self.stmt(s)
        self.scopes.pop()

    def find(self, pos, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        if name in self.unit.unknown:   # もう知らせた
            return Slot(0, "?")
        self.unit.unknown.add(name)
        known = [n for s in self.scopes for n in s]
        hint = near(name, known)
        raise SuzuError(
            pos, f"{name} が宣言されていません{hint}")


class Unit(Unit):
    def __init__(self, src):
        super().__init__(src)
        self.errors = []
        self.unknown = set()


def check_Unary(c, n):
    t = check(c, n.right)
    ok = ("bool",) if n.op == "not" else ("int", "float")
    if t not in ok and t != "?":
        raise SuzuError(
            n.pos, f"{n.op} は {t} に使えません")
    return t


def check_Binary(c, n):
    a, b = check(c, n.left), check(c, n.right)
    if "?" in (a, b):
        # もう知らせたエラーの余波
        return "?"
    if (n.op, a, b) not in RULES:
        why = "という計算はありません"
        if {a, b} == {"int", "float"}:
            why = "はできません。float( ) が要ります"
        raise SuzuError(n.pos, f"{a} {n.op} {b} {why}")
    result, n.ins = RULES[n.op, a, b]
    return result


def check_Index(c, n):
    t = check(c, n.array)
    need(n.index.pos, "int", check(c, n.index))
    if t in ("str", "?"):
        return {"str": "int"}.get(t, "?")
    if t[0] != "[":
        raise SuzuError(n.pos, f"{t} に [ ] は使えません")
    return t[1:-1]


def check_Call(c, n):
    types = [check(c, a) for a in n.args]
    if (n.name, *types) in BUILTIN:
        result, n.ins = BUILTIN[(n.name, *types)]
        return result
    if n.name in c.funcs:
        want, result = c.funcs[n.name]
        if len(want) != len(types):
            raise SuzuError(
                n.pos,
                f"{n.name} に渡す値は {len(want)} 個です"
                f"（{len(types)} 個あります）")
        for a, w, t in zip(n.args, want, types):
            need(a.pos, w, t)
        n.ins = ("call", n.name)
        return result
    if "?" in types:
        return "?"
    ready = {key[0] for key in BUILTIN}
    hint = "" if n.name in ready \
        else near(n.name, [*ready, *c.funcs])
    shown = ", ".join(types)
    raise SuzuError(
        n.pos, f"{n.name}({shown}) はありません{hint}")


def check_program(src, unit):
    """調べ終えた木を返す。エラーがあればまとめて投げる"""
    stmts = parse_program(src, unit.errors)
    fns = [s for s in stmts if isinstance(s, Fn)]
    rest = [s for s in stmts if not isinstance(s, Fn)]
    prelude = parse_program(PRELUDE)
    funcs = signatures(prelude)
    for fn in fns:
        try:
            funcs |= signatures([fn], funcs)
        except SuzuError as err:
            unit.errors.append(err)
    fns = parse_program(PRELUDE) + fns
    c = Checker(funcs, unit)
    for s in rest:
        c.stmt(s)
    main_fn = Fn(0, "main", [], "void", rest)
    main_fn.locals = c.locals
    for fn in fns:
        try:
            fn.locals = check_body(funcs, fn, unit,
                                   c.scopes[0])
        except SuzuError as err:
            unit.errors.append(err)
    if unit.errors:
        raise SuzuErrors(unit.errors)
    return [main_fn] + fns


def compile_funcs(src, unit):
    try:
        fns = check_program(src, unit)
        return [compile_fn(fn, unit) for fn in fns]
    except RecursionError:
        raise SuzuErrors([SuzuError(
            0, "式や文の入れ子が深すぎます")]) from None


def main(argv):
    path = argv[1]
    with open(path, encoding="utf-8") as fp:
        src = fp.read()
    try:
        wasm = compile_suzu(src)
    except SuzuErrors as bad:
        for err in bad.errors:
            print(show_error(src, err))
        print(bad)
        return 1
    page = path.removesuffix(".suzu") + ".html"
    write_page(wasm, page)
    out = run(wasm)
    if out:
        print(out)
    print(f"（{len(wasm)} バイト。{page} を書きました）")
    return 0


# ---- 第13章 ----

import math
import operator


def wrap32(x):
    """32 ビットに収まるように、はみ出しを折り返す"""
    return (x + 2**31) % 2**32 - 2**31


COMPARE = {"==": operator.eq, "!=": operator.ne,
           "<": operator.lt, "<=": operator.le,
           ">": operator.gt, ">=": operator.ge}


def calc_int(op, a, b):
    """int の計算。止まる計算なら None"""
    if op in "/%":
        if b == 0:
            return None
        # 0 の側へ切り捨て
        q = abs(a) // abs(b)
        q = q if (a < 0) == (b < 0) else -q
        if op == "%":
            return a - q * b
        return None if q == 2**31 else q
    return wrap32({"+": a + b, "-": a - b,
                   "*": a * b}[op])


def calc_float(op, a, b):
    if op == "/":
        if b == 0.0:
            if a == 0.0 or math.isnan(a):
                return math.nan
            sign = math.copysign(1.0, a)
            return sign * math.copysign(math.inf, b)
        return a / b
    return {"+": a + b, "-": a - b, "*": a * b}[op]


def calc(op, a, b):
    """定数どうしの計算。できなければ None"""
    if op in COMPARE:
        return COMPARE[op](a, b)
    if type(a) is int:
        return calc_int(op, a, b)
    return calc_float(op, a, b)


LITERAL = (Int, Float, Bool)


def literal(old, value):
    """計算した値を、もとの場所のまま節にする"""
    kind = {int: Int, float: Float, bool: Bool}
    new = kind[type(value)](old.pos, value)
    new.type = old.type
    return new


def is_node(x):
    return hasattr(x, "pos")


def fold(n):
    """木を下から順に、先に計算できる所だけ計算する"""
    for key, x in list(vars(n).items()):
        if is_node(x):
            setattr(n, key, fold(x))
        elif isinstance(x, list):
            setattr(n, key, [fold(y) if is_node(y) else y
                             for y in x])
    act = globals().get("fold_" + type(n).__name__)
    return act(n) if act else n


def fold_Unary(n):
    if not isinstance(n.right, LITERAL):
        return n
    x = n.right.value
    if n.op == "not":
        return literal(n, not x)
    return literal(n, wrap32(-x) if n.type == "int"
                   else -x)


def fold_Binary(n):
    a, b = n.left, n.right
    if n.op in ("and", "or"):
        if not isinstance(a, Bool):
            return n
        if n.op == "and":
            return b if a.value else a
        return a if a.value else b
    if isinstance(a, LITERAL) and isinstance(b, LITERAL):
        value = calc(n.op, a.value, b.value)
        if value is not None:
            return literal(n, value)
    return n


def gen_If(f, n):
    # 行く道が決まっている
    if isinstance(n.cond, Bool):
        return gen_block(
            f, n.then if n.cond.value else n.other)
    gen(f, n.cond)
    f.open("if")
    gen_block(f, n.then)
    if n.other:
        f.emit("else")
        gen_block(f, n.other)
    f.close()


OPPOSITE = {}
for a, b in [("i32.eq", "i32.ne"), ("f64.eq", "f64.ne"),
             ("i32.lt_s", "i32.ge_s"),
             ("i32.gt_s", "i32.le_s")]:
    OPPOSITE[a], OPPOSITE[b] = b, a
LEAVES = {"br", "return", "unreachable"}


def peephole(ins):
    """となり合う命令だけを見て、短く書き換える"""
    # skip: 捨てている囲みの深さ
    out, skip = [], None
    for now in ins:
        if skip is not None:
            if now[0] in ("block", "loop", "if"):
                skip += 1
            elif now[0] == "end" and skip:
                skip -= 1
            elif now[0] in ("else", "end") and not skip:
                skip = None
            if skip is not None or now[0] not in (
                    "else", "end"):
                continue
        last = out[-1] if out else ("",)
        if now[0] == "local.get" \
                and last == ("local.set", now[1]):
            out[-1] = ("local.tee", now[1])
        elif now[0] == "i32.eqz" and last[0] in OPPOSITE:
            out[-1] = (OPPOSITE[last[0]],)
        else:
            out.append(now)
        if now[0] in LEAVES:
            skip = 0
    return out


def everything(funcs):
    """main と frame から、呼ばれうる関数だけを残す"""
    table = {f.name: f for f in funcs + RUNTIME}
    todo = [n for n in ("main", "frame") if n in table]
    seen = set(todo)
    while todo:
        for op, *args in table[todo.pop()].ins:
            if op == "call" and args[0] in table \
                    and args[0] not in seen:
                seen.add(args[0])
                todo.append(args[0])
    return [f for f in funcs + RUNTIME if f.name in seen]


def exported(func):
    return func.name in ("main", "frame")


def compile_fn(fn, unit):
    fn, f = fold(fn), Code(unit)
    gen_block(f, fn.body)
    if fn.result != "void":
        f.emit("unreachable")
    return Func(fn.name, [p[1] for p in fn.params],
                fn.result, fn.locals, peephole(f.ins))


# ---- 第14章 ----

import random
import sys


class Stop(Exception):
    """実行時エラー"""


class BreakLoop(Exception):
    pass


class ContinueLoop(Exception):
    pass


class ReturnValue(Exception):
    def __init__(self, value):
        self.value = value


class World:
    """動いているプログラムの状態"""
    def __init__(self, src):
        self.unit = Unit(src)
        fns = check_program(src, self.unit)
        self.fns = {f.name: f for f in fns}
        types = self.unit.globals
        self.globals = [zero(t) for t in types]
        self.out = []
        self.steps = 0


def zero(type_):
    return {"int": 0, "float": 0.0, "bool": False,
            "str": b""}.get(type_, [])


def call_fn(w, name_, args):
    fn = w.fns[name_]
    env = args + [zero(t) for t in fn.locals]
    try:
        do_block(w, env, fn.body)
    except ReturnValue as r:
        return r.value


def ev(w, env, n):
    """式の値を求める"""
    return globals()["ev_" + type(n).__name__](w, env, n)


def tick(w):
    w.steps += 1
    if w.steps > 20000:
        raise Stop("長すぎます")


def do(w, env, n):
    """文を 1 つ実行する"""
    tick(w)
    globals()["do_" + type(n).__name__](w, env, n)


def do_block(w, env, stmts):
    for s in stmts:
        do(w, env, s)


def ev_Int(w, env, n):
    return n.value


ev_Float = ev_Bool = ev_Str = ev_Int


def home(w, env, slot):
    """変数の置いてある表"""
    return w.globals if slot.where == "global" else env


def ev_Var(w, env, n):
    return home(w, env, n.slot)[n.slot.index]


def ev_Unary(w, env, n):
    x = ev(w, env, n.right)
    if n.op == "not":
        return not x
    return wrap32(-x) if n.type == "int" else -x


def ev_Binary(w, env, n):
    a = ev(w, env, n.left)
    if n.op == "and":
        return a and ev(w, env, n.right)
    if n.op == "or":
        return a or ev(w, env, n.right)
    b = ev(w, env, n.right)
    if type(a) is bytes and n.op == "+":
        return a + b
    value = calc(n.op, a, b)
    if value is None:
        raise Stop("計算できません")
    return value


def ev_New(w, env, n):
    count = ev(w, env, n.count)
    if not 0 <= count <= 2**26:
        raise Stop("配列の個数がおかしい")
    return [zero(n.elem)] * count


def place(w, env, n):
    a, i = ev(w, env, n.array), ev(w, env, n.index)
    if not 0 <= i < len(a):
        raise Stop("番号が範囲の外です")
    return a, i


def ev_Index(w, env, n):
    a, i = place(w, env, n)
    return a[i]


def ev_Call(w, env, n):
    args = [ev(w, env, a) for a in n.args]
    if n.name in w.fns:
        return call_fn(w, n.name, args)
    work = globals().get("do_" + n.name)
    if work is None:
        raise Stop(f"{n.name} は、ここでは動きません")
    return work(w, *args)


def do_print(w, x):
    w.out.append(show(x))


def show(x):
    if type(x) is bool:
        return "true" if x else "false"
    if type(x) is bytes:
        return x.decode("utf-8", "replace")
    if type(x) is float:
        if math.isnan(x):
            return "NaN"
        if math.isinf(x):
            return "Infinity" if x > 0 else "-Infinity"
        if x.is_integer() and abs(x) < 1e21:
            return f"{x:.1f}"
    return str(x)


def do_len(w, a):
    return len(a)


def do_float(w, x):
    return float(x)


def do_sqrt(w, x):
    return math.sqrt(x) if x >= 0 else math.nan


def do_int(w, x):
    if not -2**31 - 1 < x < 2**31:
        raise Stop("int に入りません")
    return int(x)


def do_chr(w, x):
    if not 0 <= x < 128:
        raise Stop("chr に渡せるのは 0 から 127 です")
    return bytes([x])


def do_Let(w, env, n):
    value = ev(w, env, n.value)
    home(w, env, n.slot)[n.slot.index] = value


def do_Assign(w, env, n):
    if isinstance(n.target, Var):
        slot = n.target.slot
        value = ev(w, env, n.value)
        home(w, env, slot)[slot.index] = value
    else:
        a, i = place(w, env, n.target)
        a[i] = ev(w, env, n.value)


def do_ExprStmt(w, env, n):
    ev(w, env, n.expr)


def do_If(w, env, n):
    do_block(w, env,
             n.then if ev(w, env, n.cond) else n.other)


def do_While(w, env, n):
    while ev(w, env, n.cond):
        tick(w)
        try:
            do_block(w, env, n.body)
        except BreakLoop:
            return
        except ContinueLoop:
            pass


def do_Break(w, env, n):
    raise BreakLoop


def do_Continue(w, env, n):
    raise ContinueLoop


def do_Return(w, env, n):
    value = n.value and ev(w, env, n.value)
    raise ReturnValue(value)


def interpret(src):
    """Suzu のプログラムを、Python の上で直に動かす"""
    w = World(src)
    try:
        call_fn(w, "main", [])
    except Stop as err:
        w.out.append(f"止まりました: {err}")
    return "\n".join(w.out)


def signatures(fns, before=()):
    table = {}
    taken = {key[0] for key in BUILTIN} | {"main"}
    # 内側で使う名前も、付けさせない
    taken |= {*HOST, *(f.name for f in RUNTIME)}
    for fn in fns:
        if fn.name in taken or fn.name in table \
                or fn.name in before:
            raise SuzuError(
                fn.pos, f"関数 {fn.name} はもうあります")
        if fn.name == "frame" and (
                fn.params or fn.result != "void"):
            raise SuzuError(
                fn.pos, "frame は引数も戻り値もなしです")
        table[fn.name] = ([p[1] for p in fn.params],
                          fn.result)
    return table
