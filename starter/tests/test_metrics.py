"""指标口径回归测试（KB-001 §4）。

针对基线代码的缺陷：query_metrics 排除退款行、用明细行数当订单数、
客单价分母错误、销量没有减退款。
"""

from __future__ import annotations

import sqlite3

from kbqa.tools import DataTools

SCHEMA = """
CREATE TABLE stores (store_id TEXT PRIMARY KEY, store_name TEXT, category TEXT, district TEXT);
CREATE TABLE products (product_id TEXT PRIMARY KEY, product_name TEXT,
                       product_category TEXT, unit_price REAL);
CREATE TABLE sales_clean (
    order_id TEXT, date TEXT, store_id TEXT, product_id TEXT,
    qty INTEGER, amount_cents INTEGER, payment TEXT, is_refund INTEGER
);
"""


def _tools(tmp_path, rows):
    db = tmp_path / "clean.db"
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO sales_clean VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return DataTools(db)


def test_metrics_match_kb001(tmp_path):
    # 订单 A 是多行订单：两个商品共 150 元，算 1 单；
    # R1 是退款 -30 元；R2 也是退款 -12 元但当天没有销售。
    rows = [
        ("A1", "2026-06-01", "S01", "P01", 2, 10000, "wechat", 0),
        ("A1", "2026-06-01", "S01", "P02", 3, 5000, "wechat", 0),
        ("R1", "2026-06-02", "S01", "P01", 1, -3000, "refund", 1),
        ("R2", "2026-06-02", "S01", "P02", 2, -1200, "refund", 1),
    ]
    tools = _tools(tmp_path, rows)
    result = tools.query_metrics("2026-06-01", "2026-06-30")
    assert result["net_revenue"] == 108.0  # 150 - 30 - 12：退款计入净营业额
    assert result["refund_amount"] == 42.0
    assert result["orders"] == 1  # 有效订单数 = 销售行不同 order_id 数；退款不算
    assert result["aov"] == 108.0  # 客单价 = 净营业额 / 有效订单数
    assert result["qty"] == 2  # (2+3) - (1+2)：销量要减退款数量


def test_metrics_empty_range(tmp_path):
    tools = _tools(tmp_path, [])
    result = tools.query_metrics("2030-01-01", "2030-01-31")
    assert result["net_revenue"] == 0
    assert result["refund_amount"] == 0
    assert result["orders"] == 0
    assert result["aov"] is None
    assert result["qty"] == 0


def test_metrics_store_filter_normalises_id(tmp_path):
    rows = [("A1", "2026-06-01", "S01", "P01", 1, 3800, "wechat", 0)]
    tools = _tools(tmp_path, rows)
    assert tools.query_metrics("2026-06-01", "2026-06-30", store_id="s01")["orders"] == 1


def test_daily_metrics_refund_attribution(tmp_path):
    """退款按退款行自己的日期归属，不回溯原单日期（KB-001 §4 末条）。"""
    rows = [
        ("A1", "2026-06-01", "S01", "P01", 1, 3800, "wechat", 0),
        ("R1", "2026-06-03", "S01", "P01", 1, -800, "refund", 1),
    ]
    tools = _tools(tmp_path, rows)
    days = tools.daily_metrics("2026-06-01", "2026-06-04")["days"]
    by_date = {d["date"]: d for d in days}
    assert by_date["2026-06-01"]["net_revenue"] == 38.0
    assert by_date["2026-06-03"]["net_revenue"] == -8.0  # 退款计入当日净额
    assert by_date["2026-06-02"]["net_revenue"] == 0.0  # 没有数据的日期也要出现
    assert by_date["2026-06-02"]["aov"] is None
    assert by_date["2026-06-03"]["orders"] == 0  # 退款不计订单数
