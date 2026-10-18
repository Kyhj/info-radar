"""版块配置核心：加载器（唯一读 YAML）与 seed 同步。"""
from .loader import (  # noqa: F401
    SectionConfig,
    SectionConfigError,
    load_all_sections,
    load_page_rule,
    load_section,
)
