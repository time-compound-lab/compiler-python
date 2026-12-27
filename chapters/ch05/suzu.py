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


NODE_JS = """
const b64 = require("fs").readFileSync(0, "utf8");
start(Buffer.from(b64, "base64"), console.log)
  .catch(e => console.log(String(e)));
"""


PAGE = """<!doctype html>
<meta charset="utf-8">
<title>Suzu</title>
<pre id="out"></pre>
<script>
const out = document.getElementById("out");
const say = x => out.append(x + "\\n");
@HOST@
const bytes = Uint8Array.from(
  atob("@WASM@"), c => c.charCodeAt(0));
start(bytes, say).catch(say);
</script>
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

TOKEN = re.compile(r"""
  (?P<skip>  \s+ | \#[^\n]* )
| (?P<float> [0-9]+\.[0-9]+ (?![\w.]) )
| (?P<int>   [0-9]+ (?![\w.]) )
| (?P<bad>   [0-9][\w.]* )
| (?P<name>  [^\W\d]\w* )
| (?P<op>    -> | [=!<>]= | [-+*/%<>=(){}\[\],;:] )
""", re.VERBOSE)


def lex(src):
    toks, i = [], 0
    while i < len(src):
        m = TOKEN.match(src, i)
        if m is None:
            raise SuzuError(i, unreadable(src[i]))
        kind, text = m.lastgroup, m.group()
        if kind == "bad":
            raise SuzuError(
                i, f"数の書き方がおかしい: {text}")
        if text in KEYWORDS:
            kind = "key"
        if kind != "skip":
            toks.append(Token(kind, text, i))
        i = m.end()
    toks.append(Token("eof", "", len(src)))
    return toks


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


def parse_unary(p):
    op = p.accept("-")
    if op:
        return Unary(op.pos, "-", parse_unary(p))
    return parse_primary(p)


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


def gen_Unary(f, n):
    f.emit("i32.const", 0)
    gen(f, n.right)
    f.emit("i32.sub")


def gen_Binary(f, n):
    gen(f, n.left)
    gen(f, n.right)
    f.emit(INT_OP[n.op])


def compile_expr(src):
    f = Code()
    gen(f, parse_only_expr(src))
    return f.ins


def encode(ins):
    """命令のならびを、バイト列にする"""
    out = b""
    for op, *args in ins:
        out += bytes([OP[op]])
        out += b"".join(ARG[op](a) for a in args)
    return out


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


def stmt_let(p, t):
    who = parse_name(p)
    p.expect("=")
    value = parse_expr(p)
    p.expect(";")
    return Let(who.pos, who.text, None, value)


def parse_program(src):
    p = Parser(src)
    stmts = []
    while p.tok.kind != "eof":
        stmts.append(parse_stmt(p))
    return stmts


@dataclass
class Slot:
    """変数 1 つの置き場所"""
    index: int
    type: str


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


def check(c, n):
    return globals()["check_" + type(n).__name__](c, n)


def check_Int(c, n):
    if n.value > 2**31 - 1:
        raise SuzuError(n.pos, "大きすぎる数です")


def check_Unary(c, n):
    check(c, n.right)


def check_Binary(c, n):
    check(c, n.left)
    check(c, n.right)


def check_Var(c, n):
    n.slot = c.find(n.pos, n.name)


def check_Call(c, n):
    if n.name != "print":
        raise SuzuError(
            n.pos, f"関数 {n.name} がありません")
    if len(n.args) != 1:
        raise SuzuError(n.pos, "print に渡す値は 1 つです")
    check(c, n.args[0])


def check_Let(c, n):
    # 値が先。名前はあと
    check(c, n.value)
    n.slot = c.declare(n.pos, n.name, "int")


def check_Assign(c, n):
    if not isinstance(n.target, Var):
        raise SuzuError(n.pos, "= の左は変数だけです")
    check(c, n.target)
    check(c, n.value)


def check_ExprStmt(c, n):
    check(c, n.expr)


OP |= {"call": 0x10, "local.get": 0x20,
       "local.set": 0x21}
ARG |= {"call": uleb, "local.get": uleb,
        "local.set": uleb}


def gen_Int(f, n):
    f.emit("i32.const", n.value)


def gen_Var(f, n):
    f.emit("local.get", n.slot.index)


def gen_Call(f, n):
    for a in n.args:
        gen(f, a)
    f.emit("call", "print_int")


def gen_Let(f, n):
    gen(f, n.value)
    f.emit("local.set", n.slot.index)


def gen_Assign(f, n):
    gen(f, n.value)
    f.emit("local.set", n.target.slot.index)


def gen_ExprStmt(f, n):
    gen(f, n.expr)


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


def link(funcs):
    """関数を集めて、1 つのモジュールにする"""
    number = {n: i for i, n in enumerate(HOST)}
    for func in funcs:
        number[func.name] = len(number)
    types = [functype(*sig) for sig in HOST.values()]
    types += [functype(f.params, f.result)
              for f in funcs]
    imports = [name("host") + name(n) + b"\x00" + uleb(i)
               for i, n in enumerate(HOST)]
    exports = [name(f.name) + b"\x00"
               + uleb(number[f.name]) for f in funcs]
    return (MAGIC
            + section(1, types)
            + section(2, imports)
            + section(3, [uleb(number[f.name])
                          for f in funcs])
            + section(7, exports)
            + section(10, [code_entry(f, number)
                           for f in funcs]))


def compile_funcs(src):
    stmts = parse_program(src)
    c, f = Checker(), Code()
    for s in stmts:
        check(c, s)
        gen(f, s)
    return [Func("main", [], "void", c.locals, f.ins)]


def compile_suzu(src):
    return link(compile_funcs(src))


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


def main(argv):
    """szc.py から呼ばれる入口"""
    path = argv[1]
    with open(path, encoding="utf-8") as fp:
        src = fp.read()
    try:
        wasm = compile_suzu(src)
    except SuzuError as err:
        print(show_error(src, err))
        return 1
    page = path.removesuffix(".suzu") + ".html"
    write_page(wasm, page)
    out = run(wasm)
    if out:
        print(out)
    print(f"（{len(wasm)} バイト。{page} を書きました）")
    return 0
