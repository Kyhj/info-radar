"""FULLTEXT ngram 索引（title+summary_zh）：MySQL 专属，SQLite 测试库直接跳过。

必须用 RunPython + vendor 守卫 + atomic=False（裸 RunSQL 在 SQLite 会炸且不可逆——细化 §4.5 防坑）。
"""
from django.db import migrations


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    schema_editor.execute(
        "ALTER TABLE catalog_item ADD FULLTEXT ft_title_summary "
        "(title, summary_zh) WITH PARSER ngram;")


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    schema_editor.execute("ALTER TABLE catalog_item DROP INDEX ft_title_summary;")


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("catalog", "0001_initial")]
    operations = [migrations.RunPython(forwards, backwards)]
