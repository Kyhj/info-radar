# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

当前唯一真实用户：创建者本人（owner，单账号登录态；收藏/已读写入仅 owner 可用，无外部注册）。重度信息消费者，需要每天用约 15 分钟读完 AI 情报、出海政策、跨境支付三块的要点；移动端是主要阅读形态。

第二阶段画像（AI/软件工程师、技术管理者/创业者、研究人员、投资人/分析师、政策研究员/外贸出海从业者）已在 doc/需求文档.md 定义，仅在架构上预留，尚未开放。

## Product Purpose

个人情报引擎：按版块自动搜索与抓取信息，经 LLM 管道完成筛选、中文摘要、分类与重要度分级，通过三种方式交付——网页看板（React SPA）、每日日报推送、REST API。成功 = 每天把数百条原始信息压缩成 15 分钟可读完的信号流，重要的事不漏。

## Positioning

「引擎而非 App」：版块化配置驱动（每个版块对应 `config/sections/<slug>/` 一套配置），同一引擎可复用于任意信息领域；LLM 全量中文摘要 + 可解释、可配置的筛选，区别于 RSS 阅读器（只聚合不筛选）、新闻聚合 App（算法黑箱）与人工日报（依赖作者、不稳定）。REST API 是一等公民，密钥端点契约冻结供外部程序消费。

## Operating Context

- 生产环境：https://kyin.site（腾讯轻量广州，Caddy 网关，ICP 已备案；服务器 docker 须 sudo、compose 双 -f；GitHub 内地不可达）
- 旧 HTMX 看板（v1.x）作回退保留至 P3 下线；SPA 切流后网关可约 1 分钟切回
- 日报/告警推送走飞书 webhook（已验证）；SMTP/Telegram 按需待接
- 技术基座：Django 5 + MySQL 8 + Elasticsearch 7.13 + Django Ninja；前端 React + Vite（frontend/）
- 术语唯一口径在 GLOSSARY.md；文档体系在 doc/（背景/需求/架构/开发流程/部署）
- 提交门禁「门禁五件事」：pytest → ruff → pnpm（lint + vitest + e2e）→ 程末自查 → owner 手动提交

## Capabilities and Constraints

- 三版块均已上线生产：AI 情报（ai）、出海政策（policy）、跨境支付（payment）。payment 仍为 RSS-only 变通（搜索端 disabled，CoinDesk 云上被墙禁用）
- 架构支持无限扩展版块；新版块接入按 doc/开发流程文档.md 的 SOP
- URL 全库判重 + 「先到先得」跨版块归属；payment 版块执行「行情排除线」（收事实与变化，排价格播报）
- 版块内标准路由：日报页 `/s/:slug/digests`、信源管理页 `/s/:slug/sources`、收藏页 `/s/:slug/favorites`；收藏/已读为 owner 个人化状态
- 外部契约冻结：`X-API-Key` 密钥端点组（items/detail/search）不得破坏；公开端点组 `/api/ui/…` 供 SPA 浏览器调用
- 显式未决项：payment 搜索是否接 google_cse；logo 未定稿

## Brand Commitments

- 名称绑定：InfoRadar / 资讯雷达（中英文名绑定使用）
- 页脚 ICP 备案号为合规要求，纯文字呈现，任何设计稿不可移除
- Logo 明确未定稿（探索中），不存在 logo 层面的视觉承诺

## Evidence on Hand

- 生产系统自 2026-10-08 起真实运行，三版块持续产出真实数据（日报、LLM 摘要、热度排序均已在生产验证）
- doc/prototypes/ 存量设计探索资产（看板原型、SPA 多向原型、出海政策多版布局、logo 探索）
- 不存在任何外部见证、媒体报道或第三方用户数据——后续工作不得虚构案例、评价或增长数据

## Product Principles

1. **信号优先**：宁可漏掉 10 条平庸内容，也不错推 1 条垃圾；信息密度高于信息数量
2. **摘要 + 链接**：平台只做筛选与转述，深度阅读回到原文（尊重版权，符合「情报」定位）
3. **配置驱动**：信源、分类、推送策略全部可配置，引擎能力与版块内容解耦
4. **先自用后开放**：第一版为单用户个人工具，架构预留多用户与对外服务的演进空间

## Accessibility & Inclusion

无既定正式标准。移动端阅读是主要使用形态：真机验收以 OPPO Find X7 Ultra + 夸克浏览器为准（国内壳浏览器自绘表单控件，不可依赖原生提示）。
