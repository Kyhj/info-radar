"""M3-T2 生成列与索引落库验证（TC-M3-06，测试用例 §3.2）。

information_schema 断言：region/effective_date 两个新生成列存在（deadline 既有），
且三列（region/effective_date/deadline）各有二级索引——Q8-B 补齐先例缺口。
"""
import pytest
from django.db import connection

pytestmark = pytest.mark.django_db

THREE = ("region", "effective_date", "deadline")


def _columns() -> dict:
    with connection.cursor() as cur:
        cur.execute(
            "SELECT COLUMN_NAME, EXTRA FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catalog_item' "
            "AND COLUMN_NAME IN (%s, %s, %s)", THREE)
        return dict(cur.fetchall())


def _indexed_columns() -> set:
    with connection.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT COLUMN_NAME FROM information_schema.STATISTICS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catalog_item' "
            "AND COLUMN_NAME IN (%s, %s, %s)", THREE)
        return {r[0] for r in cur.fetchall()}


def test_generated_columns_exist():
    """TC-M3-06：region/effective_date/deadline 三生成列在表上（EXTRA 含 GENERATED）。"""
    cols = _columns()
    assert set(cols) == set(THREE)
    for name, extra in cols.items():
        assert "GENERATED" in (extra or ""), f"{name} 不是生成列：{extra!r}"


def test_secondary_indexes_exist():
    """TC-M3-06：三列各挂二级索引（Q8-B：region/effective_date 新建 + deadline 补建）。"""
    assert _indexed_columns() == set(THREE)


def test_indexes_are_section_prefix_composites():
    """裁决落锁（ledger T2）：三索引均 (section_id, 目标列) 双列复合——单列索引不满足。"""
    with connection.cursor() as cur:
        cur.execute(
            "SELECT INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME FROM information_schema.STATISTICS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catalog_item' "
            "AND COLUMN_NAME IN ('section_id', %s, %s, %s)", THREE)
        idx: dict[str, dict[int, str]] = {}
        for name, seq, col in cur.fetchall():
            idx.setdefault(name, {})[seq] = col
    composites = {cols[2] for cols in idx.values()
                  if cols.get(1) == "section_id" and len(cols) == 2}
    assert composites == set(THREE)
