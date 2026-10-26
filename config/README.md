# config/ 目录说明

## 版块八件套（`sections/<slug>/`）

一个版块 = 一个配置目录：七个必配文件 + `pages/` 站点抓取规则目录（每站一个 YAML，按需——版块含 html/playwright 信源时必配，信源经 `config.rules` 引用规则名）。**引擎与版块解耦：新增版块只加目录，不改代码。**

| 文件 | 职责 |
|------|------|
| `section.yaml` | 元信息：slug、名称、启停、热度参数 |
| `sources.yaml` | 订阅信源清单（rss/api/html/search/playwright） |
| `pages/*.yaml` | 站点抓取规则（第八件，按需）：html/playwright 源的列表/详情页解析规则 |
| `search.yaml` | 搜索关键词与站点限定（订阅制之外的第二条通道） |
| `taxonomy.yaml` | 分类体系 + 判定说明（约束 LLM 归类） |
| `prompt.md` | 版块专属 LLM 提示词 |
| `schema.yaml` | 版块专属扩展字段定义（items.extra JSON） |
| `digest.yaml` | 推送计划：时间、渠道、入选规则 |

> 采集礼貌默认值：html/playwright 源遵守 robots.txt（全局 `INFORADAR_RESPECT_ROBOTS`，prod 默认开、dev 默认关；按源 `config: {respect_robots: false}` 可覆盖逃生）；全类型按域名限速（`INFORADAR_MIN_REQUEST_INTERVAL`，默认 3 秒）。rss/search 不套 robots（发布协议/引擎顺延体系），口径见 `apps/collector/robots.py`。

## 修改规则

- **结构性变更**（增删信源、改分类、改推送时间）：改 YAML → `python manage.py seed_sections`
- **运行时微调**（临时停一个源、调间隔）：Django Admin 直接改，下次 seed 不覆盖运行时状态（etag、退避等）
- 新版块目录用 `ai/` 复制起步；`policy/`（出海政策版块）规划见 doc/feature/feature-policy/版本计划.md，暂不创建
