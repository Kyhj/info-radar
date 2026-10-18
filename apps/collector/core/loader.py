"""版块加载器：全项目唯一读 YAML 的地方（铁律，架构 §5.2）。

七件套 → SectionConfig（dataclass + 手工校验，pydantic 留给 LLM 输出校验）。
校验失败抛 SectionConfigError，信息格式 `[<文件名> 第 N 行] <哪里坏、期望什么>`，
行号取 PyYAML mark.line+1（细化 M0-T3）。
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from django.conf import settings

REQUIRED_FILES = (
    "section.yaml", "sources.yaml", "search.yaml",
    "taxonomy.yaml", "prompt.md", "schema.yaml", "digest.yaml",
)
VALID_SOURCE_TYPES = ("rss", "api", "html", "search", "playwright")
MIN_INTERVAL_MINUTES = 5


class SectionConfigError(Exception):
    """版块配置缺失/非法；message 携带 [文件名 第 N 行] 定位。"""


@dataclass
class SectionConfig:
    slug: str
    section: dict  # section.yaml 全量：元信息 + heat 参数 + processing 参数
    sources: list  # sources.yaml 的 sources 列表，config 原样透传
    taxonomy: dict  # 分类名 → guide
    prompt: str  # prompt.md 模板文本
    schema_fields: list  # schema.yaml fields（版块扩展字段定义）
    digest: dict  # digest.yaml 全量
    search: dict  # search.yaml 全量


def _load_node(text: str):
    """yaml 文本 → (值, 根节点)；根节点保留 mark 供行号定位。"""
    root = yaml.compose(io.StringIO(text))
    return yaml.safe_load(text), root


def _node(root, *path):
    """按路径取节点（映射按键、序列按下标），只为行号定位服务。"""
    node = root
    for key in path:
        if node is None:
            return None
        if isinstance(node, yaml.MappingNode):
            node = next((v for k, v in node.value if k.value == str(key)), None)
        elif isinstance(node, yaml.SequenceNode):
            try:
                node = node.value[int(key)]
            except (IndexError, ValueError):
                return None
    return node


def _line(node) -> int:
    return node.start_mark.line + 1 if node is not None else 1


def _err(filename: str, line: int, msg: str) -> str:
    return f"[{filename} 第 {line} 行] {msg}"


def _read_yaml(directory: Path, filename: str):
    """读单个 YAML（utf-8），语法错误同样带定位。返回 (值, 根节点)。"""
    try:
        return _load_node((directory / filename).read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        raise SectionConfigError(
            _err(filename, mark.line + 1 if mark else 1, f"YAML 语法错误：{e}")) from e


def _default_dir() -> Path:
    return Path(settings.INFORADAR_SECTIONS_DIR)


def load_page_rule(slug: str, key: str, base_dir=None) -> dict:
    """读 config/sections/<slug>/pages/<key>.yaml 返回原始 dict（八件套之八，v1.1）。

    轻校验沿主加载器口径：规则名白名单（拼路径前，防穿越）、文件存在、顶层映射；
    字段结构深校验归 page_rules.py（pydantic）。pages/ 按需存在，缺文件即报错。
    """
    if not re.fullmatch(r"[a-z0-9_-]+", key or ""):
        raise SectionConfigError(
            f"[pages/{key}.yaml] 规则名 {key!r} 非法（只允许 [a-z0-9_-]+）")
    directory = (Path(base_dir) if base_dir else _default_dir()) / slug
    path = directory / "pages" / f"{key}.yaml"
    if not path.is_file():
        raise SectionConfigError(f"[{key}.yaml] 规则文件不存在：{path}")
    doc, root = _read_yaml(directory / "pages", f"{key}.yaml")
    if not isinstance(doc, dict):
        raise SectionConfigError(_err(
            f"{key}.yaml", _line(root), "顶层必须是映射"))
    return doc


def load_section(slug: str, base_dir=None) -> SectionConfig:
    """读 config/sections/<slug>/ 七件套并校验；base_dir 供测试注入临时目录。"""
    directory = (Path(base_dir) if base_dir else _default_dir()) / slug
    if not directory.is_dir():
        raise SectionConfigError(f"[{slug}] 版块目录不存在：{directory}")

    for filename in REQUIRED_FILES:
        if not (directory / filename).is_file():
            raise SectionConfigError(f"[{filename}] 缺少必需文件（七件套必须齐全）")

    sec, sec_node = _read_yaml(directory, "section.yaml")
    if not isinstance(sec, dict):
        raise SectionConfigError(_err("section.yaml", 1, "顶层必须是映射"))
    if sec.get("slug") != slug:
        raise SectionConfigError(_err(
            "section.yaml", _line(_node(sec_node, "slug")),
            f"slug 与目录名不一致：yaml 里是 {sec.get('slug')!r}，目录名是 {slug!r}"))

    src_doc, src_node = _read_yaml(directory, "sources.yaml")
    sources = src_doc.get("sources") if isinstance(src_doc, dict) else None
    if not isinstance(sources, list):
        raise SectionConfigError(
            _err("sources.yaml", _line(_node(src_node, "sources")), "sources 必须是列表"))
    seen_names: set = set()
    for i, s in enumerate(sources):
        if not isinstance(s, dict) or not s.get("name") or not s.get("url"):
            raise SectionConfigError(_err(
                "sources.yaml", _line(_node(src_node, "sources", i)),
                "每个信源必须带 name 与 url"))
        name = s["name"]
        if name in seen_names:
            raise SectionConfigError(_err(
                "sources.yaml", _line(_node(src_node, "sources", i, "name")),
                f"信源名 {name!r} 在版块内重复（seed 以 name 为身份键）"))
        seen_names.add(name)
        stype = s.get("type")
        if stype not in VALID_SOURCE_TYPES:
            raise SectionConfigError(_err(
                "sources.yaml", _line(_node(src_node, "sources", i, "type")),
                f"type 取值 {stype!r}，期望 {'、'.join(VALID_SOURCE_TYPES)} 之一"))
        if stype == "api" and not s.get("parser"):
            raise SectionConfigError(_err(
                "sources.yaml", _line(_node(src_node, "sources", i)),
                "type=api 的信源必须带 parser 字段"))
        cfg = s.get("config")
        if not isinstance(cfg, dict):  # config 手写成标量/列表时按缺省报错，不炸 AttributeError
            cfg = {}
        if stype in ("html", "playwright") and not cfg.get("rules"):
            raise SectionConfigError(_err(
                "sources.yaml", _line(_node(src_node, "sources", i)),
                f"type={stype} 的信源 {name!r} 必须带非空 config.rules"
                f"（指向 pages/<key>.yaml）"))
        interval = s.get("interval_minutes")
        if not isinstance(interval, int) or isinstance(interval, bool) \
                or interval < MIN_INTERVAL_MINUTES:
            raise SectionConfigError(_err(
                "sources.yaml",
                _line(_node(src_node, "sources", i, "interval_minutes")),
                f"interval_minutes 期望 ≥{MIN_INTERVAL_MINUTES} 的整数（礼貌下限），"
                f"现在是 {interval!r}"))

    tax_doc, tax_node = _read_yaml(directory, "taxonomy.yaml")
    categories = tax_doc.get("categories") if isinstance(tax_doc, dict) else None
    if not isinstance(categories, list) or not categories:
        raise SectionConfigError(_err(
            "taxonomy.yaml", _line(_node(tax_node, "categories")),
            "categories 必须是非空列表"))
    taxonomy: dict = {}
    for j, c in enumerate(categories):
        name = c.get("name") if isinstance(c, dict) else None
        if not name:
            raise SectionConfigError(_err(
                "taxonomy.yaml", _line(_node(tax_node, "categories", j)),
                "每个分类必须带 name（与 guide）"))
        if name in taxonomy:
            raise SectionConfigError(_err(
                "taxonomy.yaml", _line(_node(tax_node, "categories", j, "name")),
                f"分类名 {name!r} 重复"))
        taxonomy[name] = c.get("guide", "")

    prompt = (directory / "prompt.md").read_text(encoding="utf-8")
    if not prompt.strip():
        raise SectionConfigError("[prompt.md 第 1 行] 文件为空，至少要含输出格式说明")

    schema_doc, _ = _read_yaml(directory, "schema.yaml")
    schema_fields = schema_doc.get("fields", []) if isinstance(schema_doc, dict) else []
    digest_doc, _ = _read_yaml(directory, "digest.yaml")
    if not isinstance(digest_doc, dict):
        raise SectionConfigError(_err("digest.yaml", 1, "顶层必须是映射"))
    search_doc, _ = _read_yaml(directory, "search.yaml")
    if not isinstance(search_doc, dict):
        raise SectionConfigError(_err("search.yaml", 1, "顶层必须是映射"))

    return SectionConfig(
        slug=slug, section=sec, sources=sources, taxonomy=taxonomy,
        prompt=prompt, schema_fields=schema_fields, digest=digest_doc, search=search_doc)


def load_all_sections(base_dir=None):
    """遍历 sections 目录逐个加载；目录内坏一个版块即报错（fail fast）。"""
    root_dir = Path(base_dir) if base_dir else _default_dir()
    for child in sorted(root_dir.iterdir()):
        if child.is_dir():
            yield load_section(child.name, base_dir)
