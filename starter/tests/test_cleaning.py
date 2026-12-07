"""清洗规则的回归测试（KB-001 §2、§3、§4）。

针对基线代码的三个已知缺陷：
1. 多行订单（同 order_id 不同商品）被误当重复行剔除；
2. 重复行判断只看 order_id，不是七个字段全等；
3. 退款行（amount < 0）必须保留并标记 is_refund。
"""

from __future__ import annotations

from kbqa.cleaning import (
    build_clean_db,
    clean_rows,
    normalise_id,
    parse_amount,
    parse_date,
    parse_qty,
)


def _row(order_id, date, store_id, product_id, qty, amount, payment="wechat"):
    # pos.db 的字段都是 TEXT，这里保持一致
    return {
        "order_id": order_id,
        "date": date,
        "store_id": store_id,
        "product_id": product_id,
        "qty": str(qty),
        "amount": amount,
        "payment": payment,
    }


STORES = {"S01"}
PRODUCTS = {"P01", "P02"}


def test_multiline_order_kept():
    """KB-001 §3.6：一张订单点了两个不同商品是合法多行订单，必须全部保留。"""
    rows = [
        _row("A1", "2026-06-01", "S01", "P01", 1, "38.00"),
        _row("A1", "2026-06-01", "S01", "P02", 2, "50.00"),
    ]
    kept, report = clean_rows(rows, STORES, PRODUCTS)
    assert len(kept) == 2, "多行订单被误删：%s" % report.removed
    assert report.removed["6_duplicate_row"] == 0


def test_exact_duplicate_removed():
    """七个字段完全一致的行才算重复，只保留一条。"""
    rows = [
        _row("A1", "2026-06-01", "S01", "P01", 1, "38.00"),
        _row("A1", "2026-06-01", "S01", "P01", 1, "38.00"),
    ]
    kept, report = clean_rows(rows, STORES, PRODUCTS)
    assert len(kept) == 1
    assert report.removed["6_duplicate_row"] == 1


def test_same_order_different_fields_not_duplicate():
    """同 order_id 但数量/金额/商品任一不同，都不是重复行。"""
    rows = [
        _row("A1", "2026-06-01", "S01", "P01", 1, "38.00"),
        _row("A1", "2026-06-01", "S01", "P01", 2, "76.00"),
    ]
    kept, report = clean_rows(rows, STORES, PRODUCTS)
    assert len(kept) == 2
    assert report.removed["6_duplicate_row"] == 0


def test_refund_row_kept_and_marked():
    """KB-001 §4：amount < 0 的行是退款行，保留且 is_refund = 1。"""
    rows = [
        _row("A1", "2026-06-01", "S01", "P01", 1, "38.00"),
        _row("R1", "2026-06-02", "S01", "P01", 1, "-12.00"),
    ]
    kept, report = clean_rows(rows, STORES, PRODUCTS)
    assert report.kept_rows == 2
    assert report.kept_refund_rows == 1
    assert kept[-1][-1] == 1


def test_yuan_prefix_is_recoverable():
    """KB-001 §2.3：`¥38.00` 与 `38.00` 是同一个金额，不能剔除。"""
    cents, status = parse_amount("¥38.00")
    assert status == "ok"
    assert cents == 3800


def test_day_first_date():
    """KB-001 §2.2：`DD-MM-YYYY` 日在前，`25-07-2026` 是 7 月 25 日。"""
    assert parse_date("25-07-2026").isoformat() == "2026-07-25"
    assert parse_date("07-06-2026").isoformat() == "2026-06-07"
    assert parse_date("2026/6/5").isoformat() == "2026-06-05"


def test_id_normalisation():
    assert normalise_id(" s01 ") == "S01"


def test_bad_qty_removed():
    rows = [_row("A1", "2026-06-01", "S01", "P01", "x", "38.00")]
    kept, report = clean_rows(rows, STORES, PRODUCTS)
    assert kept == []
    assert report.removed["3_qty_le_zero"] == 1


def test_build_clean_db_counts(tmp_path):
    """端到端：同单多商品 + 退款 + 一条完全重复，清洗台账数字要对。"""
    import sqlite3

    src = tmp_path / "src.db"
    conn = sqlite3.connect(src)
    conn.executescript(
        """
        CREATE TABLE stores (store_id TEXT, store_name TEXT, category TEXT, district TEXT);
        CREATE TABLE products (product_id TEXT, product_name TEXT, product_category TEXT, unit_price REAL);
        CREATE TABLE sales (order_id TEXT, date TEXT, store_id TEXT, product_id TEXT,
                            qty TEXT, amount TEXT, payment TEXT);
        INSERT INTO stores VALUES ('S01', '一店', 'A', 'd1');
        INSERT INTO products VALUES ('P01', '菜一', 'cat', 38), ('P02', '菜二', 'cat', 25);
        """
    )
    sales = [
        ("A1", "2026-06-01", "S01", "P01", "1", "38.00", "wechat"),
        ("A1", "2026-06-01", "S01", "P02", "2", "50.00", "wechat"),
        ("A1", "2026-06-01", "S01", "P02", "2", "50.00", "wechat"),  # 完全重复
        ("R1", "2026-06-02", "S01", "P01", "1", "-12.00", "refund"),
        ("B2", "bad-date", "S01", "P01", "1", "38.00", "cash"),  # 日期解析不了
    ]
    conn.executemany("INSERT INTO sales VALUES (?,?,?,?,?,?,?)", sales)
    conn.commit()
    conn.close()

    target = tmp_path / "clean.db"
    report = build_clean_db(src, target)
    assert report.kept_rows == 3  # 两条多行订单 + 一条退款
    assert report.kept_sales_rows == 2
    assert report.kept_refund_rows == 1
    assert report.removed["6_duplicate_row"] == 1
    assert report.removed["1_unparseable_date"] == 1
