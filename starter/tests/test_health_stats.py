"""/api/health 统计口径的回归测试。

契约：kb_docs 是“实际进入索引的文档数”，不是目录里的文件数。
基线缺陷：service.health 用 rglob 数文件，把 README 等非文档也数进去了。
"""

from __future__ import annotations

from pathlib import Path

from kbqa.config import load_settings
from kbqa.loader import load_knowledge_base


def test_health_kb_docs_counts_indexed_documents(client):
    settings = load_settings()
    body = client.get("/api/health").json()
    expected = len(load_knowledge_base(Path(settings.kb_dir))[0])
    file_count = sum(1 for p in Path(settings.kb_dir).rglob("*") if p.is_file())
    assert body["kb_docs"] == expected, (
        "kb_docs 必须等于实际进索引的文档数 %d，而不是目录文件数 %d" % (expected, file_count)
    )
    assert expected < file_count, "知识库里必须有非文档文件（README），这个前提不成立请改题库"


def test_health_reports_index_numbers(client):
    body = client.get("/api/health").json()
    assert body["kb_chunks"] > body["kb_docs"], (
        "长文档会切成多个片段，kb_chunks 不应等于 kb_docs；"
        "相等说明索引又退化成一篇文档只留一个片段"
    )
