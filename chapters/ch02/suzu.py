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
