"""分词器回归测试。

基线缺陷：tokenize 只按空白切，中文没有空格，整句变成一个巨型 token，
BM25 对中文查询完全失配。这里锁定“中文二元组 + 英文整词”的行为。
"""

from __future__ import annotations

from kbqa.tokenizer import content_tokens, tokenize


def test_chinese_bigrams():
    assert tokenize("外卖订单") == ["外卖", "卖订", "订单"]


def test_single_cjk_char_is_own_token():
    assert tokenize("6月") == ["6", "月"]


def test_latin_words_kept_whole():
    assert tokenize("Salmon Poke") == ["salmon", "poke"]


def test_mixed_cjk_and_latin():
    tokens = tokenize("牛肉poke")
    assert "牛肉" in tokens
    assert "poke" in tokens


def test_numbers_survive():
    assert "500" in tokenize("单笔充值500元")


def test_query_and_document_overlap():
    """同一件事的问句与文档表述不完全相同时，二元组必须能交上。"""
    query = tokenize("外卖订单多久内可以申请退款")
    document = tokenize("外卖订单在订单送达后24小时内可以申请退款")
    assert set(query) & set(document), "问句与文档没有一个公共词，检索必然失配"


def test_content_tokens_drop_stop_words():
    assert "的" not in content_tokens("我的订单")
    assert "订单" in content_tokens("我的订单")
