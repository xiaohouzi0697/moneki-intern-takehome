"""分词：中文按二元组（bigram）切，英文按整词切，数字保持原样。

中文没有空格，直接按空白切会把整句话变成一个巨型 token，
BM25 对中文查询会完全失配。二元组是简单又稳健的中文检索分词：
“外卖订单”切成“外卖 / 卖订 / 订单”，问句与文档只要措辞相近就能交上词。
"""

from __future__ import annotations

import re
import unicodedata

#: 分词规则变了，索引缓存必须失效。
TOKENIZER_VERSION = "tokenizer-3"

#: CJK 表意文字与假名。全角字符先经 NFKC 归一，标点不参与组词。
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

#: 中文里几乎不携带信息的字。只用在“查询覆盖率”上，索引照常保留全部词。
STOP_CHARS = frozenset("的了吗呢是在有和与及或就都也还把被给对从向于个些这那哪什么怎样如何多少几请帮我你他它可以能要想会一下少吧啊呀们么样过得着为所")
STOP_WORDS = frozenset("the a an of to in is are and or for on at it this that how what".split())


def normalise(text: str) -> str:
    """全角转半角、统一大小写，比较与分词都走这一层。"""
    return unicodedata.normalize("NFKC", text or "").lower()


def _bigrams(run: str) -> list[str]:
    """连续 CJK 段切成二元组；单字自成一词。"""
    if len(run) == 1:
        return [run]
    return [run[i : i + 2] for i in range(len(run) - 1)]


def _tokenize_word(word: str) -> list[str]:
    """一个不含空白的片段：CJK 连续段切二元组，字母数字连续段保持整词。"""
    tokens: list[str] = []
    cjk_run = ""
    ascii_run = ""
    for char in word:
        if _CJK.match(char):
            if ascii_run:
                tokens.append(ascii_run)
                ascii_run = ""
            cjk_run += char
        elif char.isalnum():
            if cjk_run:
                tokens.extend(_bigrams(cjk_run))
                cjk_run = ""
            ascii_run += char
        else:  # 标点：两侧断开
            if cjk_run:
                tokens.extend(_bigrams(cjk_run))
                cjk_run = ""
            if ascii_run:
                tokens.append(ascii_run)
                ascii_run = ""
    if cjk_run:
        tokens.extend(_bigrams(cjk_run))
    if ascii_run:
        tokens.append(ascii_run)
    return tokens


def tokenize(text: str) -> list[str]:
    """先按空白切，再对每个片段做 CJK/拉丁分流。"""
    tokens: list[str] = []
    for word in normalise(text).split():
        tokens.extend(_tokenize_word(word))
    return tokens


def content_tokens(text: str) -> list[str]:
    """去掉虚词之后的查询词，用来算“这个问题被文档覆盖了多少”。"""
    kept = []
    for token in tokenize(text):
        if token in STOP_WORDS:
            continue
        if all(char in STOP_CHARS for char in token):
            continue
        kept.append(token)
    return kept
