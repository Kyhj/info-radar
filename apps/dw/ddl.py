"""schema.sql 幂等执行（细化 §2/§4.0）。

读 sql/schema.sql → dw_names() 填库名占位符 → split ';' 去注释空句逐条执行。
DDL 隐式提交（坑 2），故 ensure_ddl 独立于装数事务，且不在语句间开事务。
"""
from pathlib import Path

from django.db import connection

from .dbnames import dw_names

SCHEMA_PATH = Path(__file__).resolve().parent / "sql" / "schema.sql"


def ensure_ddl() -> None:
    """对五库执行 schema.sql；全部 IF NOT EXISTS，可重复执行。"""
    sql = SCHEMA_PATH.read_text(encoding="utf-8").format(**dw_names())
    with connection.cursor() as cur:
        for raw in sql.split(";"):
            stmt = "\n".join(
                ln for ln in raw.splitlines() if not ln.lstrip().startswith("--")
            ).strip()
            if stmt:
                cur.execute(stmt)
