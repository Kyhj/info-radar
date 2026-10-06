"""URL 归一化测试（M0-T5；TC-M0-01~09、26、27）——全项目第一个必测核心函数。

规则顺序：urlsplit → scheme/host 小写 → 剔默认端口 → 去 fragment →
parse_qsl 剔跟踪参数（utm_ 前缀 + fbclid/spm/from/ref 精确）→ 参数名排序 →
urlunparse → path 非根去尾斜杠。不做 path 大小写转换与百分号重编码（细化 T5）。
"""
import pytest

from apps.pipeline.normalize import normalize_url


@pytest.mark.parametrize(
    "raw, expected",
    [
        # TC-M0-01：scheme+host 小写，path 保留原样
        ("HTTPS://WWW.Example.COM/China/AI", "https://www.example.com/China/AI"),
        # TC-M0-02：去默认端口
        ("http://e.com:80/a", "http://e.com/a"),
        ("https://e.com:443/a", "https://e.com/a"),
        # TC-M0-03：非默认端口保留
        ("http://e.com:8080/a", "http://e.com:8080/a"),
        # TC-M0-04：去 fragment
        ("http://e.com/a#sec-2", "http://e.com/a"),
        # TC-M0-05：去尾斜杠（根路径除外）
        ("http://e.com/a/", "http://e.com/a"),
        ("http://e.com/", "http://e.com/"),
        # TC-M0-06：剔除跟踪参数
        (
            "http://e.com/a?utm_source=x&fbclid=y&spm=z&from=j&ref=r&keep=1",
            "http://e.com/a?keep=1",
        ),
        # TC-M0-07：其余 query 按参数名排序
        ("http://e.com/a?b=2&a=1", "http://e.com/a?a=1&b=2"),
        # TC-M0-26：无特殊字符 URL 归一化后不变
        ("http://e.com/a?x=1", "http://e.com/a?x=1"),
    ],
)
def test_normalize_rules(raw, expected):
    assert normalize_url(raw) == expected


def test_combined_rules_real_world():
    """TC-M0-08：真实资讯 URL 一次断言全规则。"""
    raw = ("HTTPS://WWW.Example.COM/China/AI/"
           "?utm_source=rss&utm_medium=feed&id=42&lang=zh")
    assert normalize_url(raw) == "https://www.example.com/China/AI?id=42&lang=zh"


@pytest.mark.parametrize(
    "raw",
    [
        "https://www.jiqizhixin.com/articles/2026-10-01?utm_source=x",
        "http://e.com:8080/a/?b=2&a=1#frag",
        "http://e.com/",
    ],
)
def test_normalize_idempotent(raw):
    """TC-M0-09：归一化幂等。"""
    assert normalize_url(normalize_url(raw)) == normalize_url(raw)


def test_encoded_value_roundtrip():
    """TC-M0-26：query 值含 %26 类编码经 parse_qsl roundtrip 不破坏。"""
    out = normalize_url("http://e.com/search?q=ai%26ml&b=2")
    assert out == "http://e.com/search?b=2&q=ai%26ml"


@pytest.mark.parametrize(
    "param", ["utm_campaign", "utm_term", "utm_content", "UTM_CAMPAIGN"]
)
def test_utm_prefix_family_removed(param):
    """TC-M0-27：utm 前缀族全剔（前缀规则非精确清单，大小写不敏感）。"""
    out = normalize_url(f"http://e.com/a?{param}=x&keep=1")
    assert out == "http://e.com/a?keep=1"
