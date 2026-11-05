"""五库库名派生 + ensure_databases（细化 §4.0）。

库名一律运行期从 default 连接取 NAME 再拼后缀——pytest 的 test_* 测试库与
生产库同机制派生（R7/R1 关键），SQL 内不出现硬编码库名。生产账号若无
CREATE DATABASE 权限见上线事项 R1 预核。
"""
from django.db import connection

# 层序 = STAGES 序（细化 §6）；装数 SQL 的全限定 库名.表名 由此拼
SUFFIXES = ("ods", "dim", "dwd", "dws", "ads")


def dw_names() -> dict:
    """{'ods': '<default库名>_ods', ...}；每次现取（测试进程内库名会切换）。"""
    name = connection.settings_dict["NAME"]
    return {s: f"{name}_{s}" for s in SUFFIXES}


def ensure_databases() -> None:
    """五库幂等存在（CREATE DATABASE IF NOT EXISTS，utf8mb4）。"""
    with connection.cursor() as cur:
        for db in dw_names().values():
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{db}` CHARACTER SET utf8mb4")
