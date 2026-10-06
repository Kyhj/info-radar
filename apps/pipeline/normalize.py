"""URL 归一化（M0-T5）——判重的地基，全项目第一个必测核心函数。

规则顺序（细化 M0-T5）：urlsplit → scheme/host 小写 → 剔默认端口 → 去 fragment →
parse_qsl 剔跟踪参数（utm_ 前缀 + fbclid/spm/from/ref 精确）→ 参数名排序 →
urlunparse → path 非根去尾斜杠。
不做：path 大小写转换、百分号解码重编码（规则越少越稳）。
"""
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_URL_LENGTH = 768  # 与 Item.url / Source.url 的 CharField 上限对齐
_DEFAULT_PORTS = {"http": 80, "https": 443}
_TRACKING_EXACT = {"fbclid", "spm", "from", "ref"}
_TRACKING_PREFIX = "utm_"


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    if port is not None and _DEFAULT_PORTS.get(scheme) == port:
        port = None
    netloc = host if port is None else f"{host}:{port}"

    cleaned = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(_TRACKING_PREFIX)
        and k.lower() not in _TRACKING_EXACT
    )

    path = parts.path
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return urlunsplit((scheme, netloc, path, urlencode(cleaned), ""))
