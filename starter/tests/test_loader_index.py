"""知识库加载与索引的回归测试。

基线缺陷：
1. `.txt` / `.html` 文件根本不进索引；
2. build_index 用 doc_id 当字典键去重，一篇文档只保留最后一个 chunk；
3. 缓存键只哈希版本号，知识库内容变了缓存照样命中（契约 §5 违规）。
"""

from __future__ import annotations

import json

from kbqa.chunker import chunk_documents, chunk_document
from kbqa.index import INDEX_VERSION, build_index, content_key, load_index
from kbqa.loader import load_knowledge_base

LONG_DOC = "# 政策\n\n" + "\n".join(
    "第%d条：本条说明一个足够长的段落，用来让切块器切出一个以上的片段，"
    "避免所有内容都挤在一个块里影响检索质量。" % i
    for i in range(1, 40)
)


def _kb(tmp_path):
    kb = tmp_path / "knowledge_base"
    kb.mkdir()
    (kb / "KB-900_手册.md").write_text(
        "---\ndoc_id: KB-900\ntitle: 手册\ntype: 手册\n---\n\n# 手册\n\n外卖退款要快。\n",
        encoding="utf-8",
    )
    (kb / "KB-901_通知.txt").write_text(
        "KB-901 老OA导出的纯文本通知。台风天提前到 18:00 闭店。", encoding="utf-8"
    )
    (kb / "KB-902_faq.html").write_text(
        "<html><head><title>常见问题</title></head>"
        "<body><p>发票可以在小程序里开具。</p></body></html>",
        encoding="utf-8",
    )
    (kb / "README.md").write_text("这不是知识库文档。", encoding="utf-8")
    return kb


def test_txt_and_html_documents_loaded(tmp_path):
    docs, _warnings = load_knowledge_base(_kb(tmp_path))
    ids = {d.doc_id for d in docs}
    assert ids == {"KB-900", "KB-901", "KB-902"}, "md/txt/html 三种格式必须都能进索引"
    assert all(d.fmt in ("md", "txt", "html") for d in docs)


def test_html_visible_text_extracted(tmp_path):
    docs, _warnings = load_knowledge_base(_kb(tmp_path))
    by_id = {d.doc_id: d for d in docs}
    by_id = {d.doc_id: d for d in docs}
    assert "发票" in by_id["KB-902"].text


def test_long_document_has_multiple_chunks(tmp_path):
    from kbqa.loader import load_document

    path = tmp_path / "KB-903_长文档.md"
    path.write_text(LONG_DOC, encoding="utf-8")
    chunks = chunk_document(load_document(path))
    assert len(chunks) > 1, "长文档必须切成多个片段，只留一个会丢掉绝大部分可检索内容"


def test_build_index_keeps_every_chunk(tmp_path):
    kb = _kb(tmp_path)
    (kb / "KB-903_长文档.md").write_text(LONG_DOC, encoding="utf-8")
    index = build_index(kb)
    per_doc = {}
    for chunk in index.chunks:
        per_doc[chunk.doc_id] = per_doc.get(chunk.doc_id, 0) + 1
    assert per_doc["KB-903"] > 1, "索引必须保留一篇文档的全部片段，不能按 doc_id 去重"


def test_content_key_changes_with_kb_content(tmp_path):
    kb = _kb(tmp_path)
    key_before = content_key(kb)
    (kb / "KB-901_通知.txt").write_text(
        "KB-901 内容更新了，闭店时间改成 17:00。", encoding="utf-8"
    )
    key_after = content_key(kb)
    assert key_before != key_after, "知识库内容变了，缓存键必须跟着变"
    assert content_key(tmp_path / "不存在") != key_after  # 目录不存在也不许炸


def test_load_index_notices_kb_change(tmp_path):
    """契约 §5：索引必须感知知识库变化。改了文件之后 load_index 必须重建。"""
    kb = _kb(tmp_path)
    cache = tmp_path / "index.json"
    index = load_index(kb, cache)
    assert "KB-900" in index.docs_meta

    (kb / "KB-904_新增.md").write_text(
        "---\ndoc_id: KB-904\ntitle: 新增\n---\n\n# 新增\n\n新增的文档。\n", encoding="utf-8"
    )
    fresh = load_index(kb, cache)
    assert "KB-904" in fresh.docs_meta, "知识库新增文档后，缓存命中的旧索引仍然在用"


def test_saved_index_payload_matches_version(tmp_path):
    kb = _kb(tmp_path)
    cache = tmp_path / "index.json"
    load_index(kb, cache)
    payload = json.loads(cache.read_text(encoding="utf-8"))
    assert payload["version"] == INDEX_VERSION
