"""schema.sql 幂等执行（细化 §2/§4.0）。

读 sql/schema.sql → dw_names() 填库名占位符 → 先剥 '--' 注释行再按 ';' 切分逐条执行
（先切后剥会让注释里的 ASCII 分号切坏语句——OCR 审查 #4）。
DDL 隐式提交（坑 2），故 ensure_ddl 独立于装数事务，且不在语句间开事务。
"""
from pathlib import Path

from django.db import connection

from .dbnames import dw_names

SCHEMA_PATH = Path(__file__).resolve().parent / "sql" / "schema.sql"


def ensure_ddl() -> None:
    """对五库执行 schema.sql；全部 IF NOT EXISTS，可重复执行。"""
    sql = SCHEMA_PATH.read_text(encoding="utf-8").format(**dw_names())
    no_comments = "\n".join(
        ln for ln in sql.splitlines() if not ln.lstrip().startswith("--"))
    with connection.cursor() as cur:
        for stmt in no_comments.split(";"):
            if stmt.strip():
                cur.execute(stmt)
