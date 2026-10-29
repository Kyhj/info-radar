"""extra 字段校验纯函数测试（M2-T5；TC-M2-25）。

口径（细化 §1.5）：未声明键丢弃；enum 越界/坏日期丢该字段；合法字段规范化为
ISO（datetime aware → UTC naive，喂 MySQL 生成列 CAST）；任何丢弃不进 human_review。
"""
from apps.pipeline.extra_fields import validate_extra

FIELDS = [
    {"name": "issuer", "type": "string", "title": "发文机关"},
    {"name": "doc_number", "type": "string", "title": "文号"},
    {"name": "level", "type": "enum", "title": "政策级别",
     "options": ["国家", "省", "市", "区县", "外国/国际"]},
    {"name": "effective_date", "type": "date", "title": "实施日期"},
    {"name": "deadline", "type": "datetime", "title": "申报截止日期"},
]


def test_cuts_undeclared_and_normalizes():
    """TC-M2-25：未声明键丢弃；合法字段全保留；datetime 带偏移 → UTC naive ISO。"""
    out = validate_extra(
        {"issuer": "商务部 ", "doc_number": "商商贸发〔2026〕1号", "level": "国家",
         "effective_date": "2026-01-05", "deadline": "2026-02-01T09:00:00+08:00",
         "未声明键": "丢弃"},
        FIELDS)
    assert out == {
        "issuer": "商务部",
        "doc_number": "商商贸发〔2026〕1号",
        "level": "国家",
        "effective_date": "2026-01-05",
        "deadline": "2026-02-01T01:00:00",   # +08:00 → UTC 01:00，naive 供生成列 CAST
    }


def test_enum_out_of_range_drops_field():
    """TC-M2-25：enum 越界 → 丢该字段（其余照常）。"""
    out = validate_extra({"issuer": "欧盟委员会", "level": "银河系"}, FIELDS)
    assert out == {"issuer": "欧盟委员会"}


def test_bad_date_time_drops_field():
    """TC-M2-25：date/datetime 解析失败 → 丢该字段。"""
    out = validate_extra(
        {"effective_date": "2026年1月5日", "deadline": "下个月底"}, FIELDS)
    assert out == {}
    assert validate_extra({"deadline": "2026-02-01T09:00:00Z"}, FIELDS) == {
        "deadline": "2026-02-01T09:00:00"}   # Z 后缀也认


def test_empty_string_and_empty_input():
    """TC-M2-25：空串视同缺省丢字段；空输入 → 空 dict。"""
    assert validate_extra({"issuer": "   "}, FIELDS) == {}
    assert validate_extra({}, FIELDS) == {}
    assert validate_extra({"issuer": "商务部"}, []) == {}   # schema 空 = 全丢


def test_naive_datetime_treated_as_beijing():
    """2026-10-24 审查裁定：naive 时间按北京时间 +08:00 转 UTC——LLM 丢偏移时
    不再原样入库（否则生成列早 8h）。"""
    assert validate_extra({"deadline": "2026-02-01T09:00:00"}, FIELDS) == {
        "deadline": "2026-02-01T01:00:00"}   # 北京 09:00 → UTC 01:00


# ---- TC-M3-07（v2.3 M3-T3）：region 枚举进 schema，AI 版块不声明 ----

def test_policy_region_enum_trims_out_of_enum():
    """TC-M3-07：policy schema.yaml 声明 region 枚举——"RW" 写入、"卢旺达"（非枚举码）
    丢弃不抛；options 与 models.Item.REGIONS 镜像（两处同步改的回归锚）。"""
    from apps.catalog.models import Item
    from apps.collector.core import load_section

    fields = load_section("policy").schema_fields
    region = next(f for f in fields if f["name"] == "region")
    assert tuple(region["options"]) == Item.REGIONS
    assert validate_extra({"region": "RW"}, fields) == {"region": "RW"}
    assert validate_extra({"region": "卢旺达"}, fields) == {}


def test_ai_schema_has_no_region():
    """TC-M3-07（定案 #12）：ai schema 未声明 region → LLM 输出含之也被裁剪。"""
    from apps.collector.core import load_section

    fields = load_section("ai").schema_fields
    assert all(f["name"] != "region" for f in fields)
    assert "region" not in validate_extra({"region": "US", "issuer": "x"}, fields)
