# 『プログラミング言語を作る　Pythonで書くコンパイラ入門』のコード

字句解析・構文解析・型検査から WebAssembly のコード生成まで　ブラウザで動くところまで作る

Time & Compound Lab の本『プログラミング言語を作る　Pythonで書くコンパイラ入門』（コール・デュケイド）に載っているコードの全部です。

## 手に入れ方

- 緑の「Code」ボタン →「Download ZIP」で、まとめて手に入ります。
- git を使うなら：`git clone https://github.com/time-compound-lab/compiler-python.git`

## 動かし方

必要なもの：Python 3.10 以上（標準ライブラリだけ。3.12 で全部動かして確かめました）。動かした結果を端末で見るには Node.js（26 で確かめました）。Node.js が無くても、書き出した HTML をブラウザで開けば動きます

例：

```
cd chapters/ch14
python3 szc.py fib.suzu
```

## フォルダ

`chapters/ch01`〜`ch16` は、各章の終わりのコンパイラです。どのフォルダも、それだけで動きます。

## 使ってよい範囲

MIT ライセンスです。自由に写し、直し、使ってください。
