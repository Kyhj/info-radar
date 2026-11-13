"""catalog 七模型（字段级设计：架构设计文档 §6.2/§6.3，含细化文档 §3 定案 #7/#8 补充）。

通用约定（架构 §6.1）：时间一律 UTC DateTimeField；定义在 YAML、状态在 DB。
每个字段必须带 verbose_name 与 help_text（开发流程 §3.3 硬性要求）；
help_text 经模块尾部的循环同步为 MySQL 列注释（db_comment），表注释见各 Meta.db_table_comment。
"""
from decimal import Decimal

from django.db import models
from django.db.models import CharField, DateField, DateTimeField, Index
from django.db.models.fields.json import KeyTextTransform, KeyTransform
from django.db.models.functions import Cast


class Section(models.Model):
    """版块：一个版块 = 一个配置目录（config/sections/<slug>/），定义经 seed_sections 同步入库。"""

    slug = models.CharField(
        "版块标识", max_length=32, unique=True,
        help_text="路由 /s/{slug}/ 与 API /api/{slug}/ 使用，须与配置目录名一致")
    name = models.CharField("显示名", max_length=64, help_text="看板 Tab 与 Admin 展示名")
    description = models.CharField(
        "简介", max_length=256, blank=True, default="", help_text="一句话说明版块定位，可空")
    layout = models.CharField(
        "版块布局", max_length=32, default="default",
        help_text="前端布局注册名（v2.3 布局库）；未注册值由前端回退 default")
    enabled = models.BooleanField(
        "启用", default=True, help_text="版块总开关；关闭后不抓取、不处理、不推送")
    heat_half_life_hours = models.IntegerField(
        "热度半衰期（小时）", default=36,
        help_text="热度公式 2^(-Δt/半衰期) 的时间衰减参数，新闻类约 36，政策类约 720")
    default_source_weight = models.DecimalField(
        "信源默认权重", max_digits=3, decimal_places=2, default=Decimal("1.00"),
        help_text="信源未配置 weight 或 weight 为空时采用")
    weight_min = models.DecimalField(
        "信源权重下限", max_digits=3, decimal_places=2, default=Decimal("0.50"),
        help_text="信源权重允许范围下界")
    weight_max = models.DecimalField(
        "信源权重上限", max_digits=3, decimal_places=2, default=Decimal("2.00"),
        help_text="信源权重允许范围上界")
    created_at = models.DateTimeField(
        "创建时间", auto_now_add=True, help_text="首次 seed 入库时间（UTC）")

    class Meta:
        verbose_name = "版块"
        verbose_name_plural = "版块"
        db_table_comment = ("版块定义表：与 config/sections/<slug>/ 配置目录一一对应，"
                            "经 seed_sections 幂等同步")

    def __str__(self):
        return f"{self.name}({self.slug})"


class Source(models.Model):
    """信源：定义字段来自 YAML（seed 同步），运行状态字段只由采集调度写（铁律 #2）。"""

    class Type(models.TextChoices):
        RSS = "rss", "RSS"
        API = "api", "API"
        HTML = "html", "HTML"
        SEARCH = "search", "搜索"
        PLAYWRIGHT = "playwright", "Playwright"

    section = models.ForeignKey(
        Section, verbose_name="所属版块", on_delete=models.CASCADE, related_name="sources",
        help_text="信源归属的版块")
    name = models.CharField("显示名", max_length=64, help_text="卡片来源与 Admin 展示名")
    type = models.CharField(
        "类型", max_length=16, choices=Type.choices,
        help_text="采集器分派依据；新增类型须在 collector REGISTRY 注册")
    url = models.CharField(
        "订阅地址", max_length=768, help_text="RSS 地址或 API 端点（768 与 Item.url 上限对齐）")
    parser = models.CharField(
        "解析器", max_length=32, blank=True, default="",
        help_text="type=api 时的解析器名（hn_algolia/arxiv_atom/hf_papers…），其余类型留空")
    config = models.JSONField(
        "类型私有配置", default=dict, blank=True,
        help_text="请求头、关键词、分页等采集器自解释参数")
    interval_minutes = models.IntegerField(
        "抓取间隔（分钟）", default=30, help_text="礼貌下限 5 分钟，加载器校验")
    weight = models.DecimalField(
        "信源权重", max_digits=3, decimal_places=2, default=Decimal("1.00"),
        help_text="热度公式乘数，范围 [weight_min, weight_max]")
    enabled = models.BooleanField(
        "启用", default=True,
        help_text="连续失败 5 次自动置 false；运行状态字段，seed 不覆盖")
    etag = models.CharField(
        "ETag", max_length=128, blank=True, default="",
        help_text="HTTP 增量协商（If-None-Match），采集器回写")
    last_modified = models.CharField(
        "Last-Modified", max_length=128, blank=True, default="",
        help_text="HTTP 增量协商（If-Modified-Since），采集器回写")
    last_run_at = models.DateTimeField(
        "上次抓取时间", null=True, blank=True, help_text="本轮抓取开始时刻（UTC）")
    next_run_at = models.DateTimeField(
        "下次抓取时间", null=True, blank=True, help_text="调度扫描依据：到期即抓（UTC）")
    consecutive_failures = models.SmallIntegerField(
        "连续失败次数", default=0, help_text="≥5 自动禁用；成功或 304 清零")
    backoff_until = models.DateTimeField(
        "退避截止", null=True, blank=True,
        help_text="指数退避 2^n×interval 封顶 24h；到期由下轮扫描接住")
    note = models.CharField(
        "备注", max_length=256, blank=True, default="",
        help_text="如「依赖 RSSHub」「需配置 Token」")

    class Meta:
        verbose_name = "信源"
        verbose_name_plural = "信源"
        db_table_comment = ("信源表：定义字段来自 YAML（seed 同步），"
                            "运行状态（etag/退避/启用）只由采集调度写")
        indexes = [Index(fields=["section", "enabled", "next_run_at"])]

    def __str__(self):
        return self.name


class Item(models.Model):
    """条目：核心模型。ingest 唯一落库入口，LLM 消费状态机围绕 status 运转（细化 §2.6）。"""

    class Status(models.TextChoices):
        NEW = "new", "新入库（待粗筛）"
        LLM_PENDING = "llm_pending", "待 LLM 处理"
        PROCESSING = "processing", "LLM 处理中"
        PROCESSED = "processed", "已处理"
        LLM_FAILED = "llm_failed", "LLM 请求失败（自动重拾）"
        HUMAN_REVIEW = "human_review", "待人工审核"

    section = models.ForeignKey(
        Section, verbose_name="所属版块", on_delete=models.CASCADE,
        help_text="标题判重按版块进行，列表查询按版块隔离")
    source = models.ForeignKey(
        Source, verbose_name="来源信源", on_delete=models.SET_NULL, null=True, blank=True,
        help_text="抓到本条的信源；信源删除不删条目")
    url = models.CharField(
        "原文链接", max_length=768, help_text="归一化后的 URL（去跟踪参数/fragment 等）")
    url_hash = models.CharField(
        "URL 指纹", max_length=64, unique=True,
        help_text="sha256(归一化 URL)，全局判重的唯一键地基")
    title = models.CharField(
        "标题", max_length=512, help_text="源提供原标题；判重前先 normalize_title")
    hook = models.CharField(
        "一句话导读", max_length=256, blank=True, default="",
        help_text="LLM 生成，≤30 字，看板卡片用")
    summary_zh = models.TextField(
        "中文摘要", blank=True, default="",
        help_text="LLM 生成 100~200 字；英文源自动翻译改写")
    content_snip = models.TextField(
        "正文引文", blank=True, default="",
        help_text="ingest 落库时截 raw_content 前 4000 字符（合规「少量引文」），"
                  "LLM 组装直接用（定案 #8）")
    category = models.CharField(
        "分类", max_length=32, blank=True, default="",
        help_text="LLM 从所属版块 taxonomy 中选择")
    entities = models.JSONField(
        "实体", default=dict, blank=True,
        help_text="LLM 抽取：{companies:[], people:[], products:[]}")
    importance = models.SmallIntegerField(
        "重要度", null=True, blank=True, help_text="LLM 评分 1~5；入库时尚未评定故可空")
    heat_score = models.DecimalField(
        "热度分", max_digits=8, decimal_places=2, null=True, blank=True,
        help_text="来源权重×重要度×2^(-Δt/半衰期)，两位小数；每小时对近 7 天 processed 重算")
    simhash = models.BigIntegerField(
        "标题指纹", null=True, blank=True, help_text="v1.x SimHash 判重预留，MVP 不填")
    published_at = models.DateTimeField(
        "发布时间", help_text="源提供的发布时间，缺失时 ingest 回退为抓取时刻（UTC）")
    fetched_at = models.DateTimeField(
        "入库时间", auto_now_add=True, help_text="判重 7 天窗口按此字段切（定案 #9）")
    updated_at = models.DateTimeField(
        "更新时间", auto_now=True,
        help_text="状态机滞留判定依据（processing >10min 重置）；"
                  "queryset .update() 不触发，需手动写")
    llm_attempts = models.SmallIntegerField(
        "LLM 重试次数", default=0, help_text="llm_failed 自动重拾计数，≥3 停在 llm_failed 等人工")
    status = models.CharField(
        "状态", max_length=16, choices=Status.choices, default=Status.NEW,
        help_text="MVP 粗筛关闭，ingest 显式写 llm_pending；new 留给 v1.x 粗筛")
    relevant = models.BooleanField(
        "与版块相关", null=True, blank=True,
        help_text="LLM 判定：null=未判定，False=无关（留库可审计，看板默认过滤，定案 #2）")
    duplicate_of = models.ForeignKey(
        "self", verbose_name="重复指向", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="duplicates",
        help_text="标题判重命中时指向同版块窗口内 id 最小的最早来源；默认视图过滤")
    starred = models.BooleanField(
        "已收藏", default=False, help_text="M5 收藏功能用")
    read_at = models.DateTimeField(
        "已读时间", null=True, blank=True, help_text="经 /go 跳转时写入，保留首次阅读时间")
    extra = models.JSONField(
        "版块扩展字段", default=dict, blank=True,
        help_text="按所属版块 schema.yaml 定义（如政策文号/申报截止），通用字段之外一律进这里")

    # Django 5 生成列。日期/时间目标：KeyTransform+Cast（CAST AS DATETIME/DATE 不吃 JSON 引号，
    # MySQL 方言有效——KeyTextTransform 的 ->> 换算为文本，反丢类型）。
    deadline = models.GeneratedField(
        expression=Cast(KeyTransform("deadline", "extra"), output_field=DateTimeField()),
        output_field=DateTimeField(),
        db_persist=False,
        verbose_name="申报截止",
        help_text="extra.deadline 的生成列（政策版块刚需样板）；AI 版块为 NULL，可忽略")

    # M3 数据层。文本目标必须 KeyTextTransform（->> 即 JSON_UNQUOTE）：
    # KeyTransform+Cast(CHAR) 会把 JSON 引号一起 CAST 进来（实测列值='"US"'）——
    # datetime/date 目标无此问题（见上）。辖区枚举见 REGIONS。
    region = models.GeneratedField(
        expression=KeyTextTransform("region", "extra"),
        output_field=CharField(max_length=8),
        db_persist=False,
        verbose_name="辖区",
        help_text="extra.region 的生成列（REGIONS 枚举单值）；未打标为 NULL")
    effective_date = models.GeneratedField(
        expression=Cast(KeyTransform("effective_date", "extra"), output_field=DateField()),
        output_field=DateField(),
        db_persist=False,
        verbose_name="实施日期",
        help_text="extra.effective_date 的生成列（ISO 日期）；order=effective_date 排序键")

    # M3 辖区码枚举(Q9 定稿;2026-11-13 owner 重定:新增 GB/MX/AU,policy schema.yaml
    # options 与此镜像——加国家两处同步改)
    REGIONS = ("CN", "US", "EU", "GB", "RW", "ET", "KE", "ZA", "NG", "VN", "TH", "ID", "MY",
               "SA", "AE", "AR", "BR", "MX", "KZ", "PK", "RU", "IN", "INT", "JP", "KR", "AU",
               "OTHER")

    class Meta:
        verbose_name = "条目"
        verbose_name_plural = "条目"
        db_table_comment = (
            "条目主表（唯一事实源）：pipeline.ingest 唯一落库入口，"
            "LLM 消费状态机围绕 status 运转；ES 为其派生索引"
        )
        indexes = [
            Index(fields=["section", "-heat_score"]),
            Index(fields=["section", "-published_at"]),
            Index(fields=["section", "status"]),
            # M3 三列二级索引（Q8-B，deadline 补建）：section 前缀复合——
            # 列表/stats 查询恒带 section 过滤，单列索引派不上用场
            Index(fields=["section", "region"]),
            Index(fields=["section", "deadline"]),
            Index(fields=["section", "effective_date"]),
        ]

    def __str__(self):
        return self.title[:50]


class Digest(models.Model):
    """日报：每天/每周一期，全文 Markdown 存库；(section, period, period_key) 唯一保幂等。"""

    class Period(models.TextChoices):
        DAILY = "daily", "日报"
        WEEKLY = "weekly", "周报"

    section = models.ForeignKey(
        Section, verbose_name="所属版块", on_delete=models.CASCADE, related_name="digests",
        help_text="日报归属版块")
    period = models.CharField(
        "周期类型", max_length=8, choices=Period.choices, help_text="daily / weekly")
    period_key = models.CharField(
        "期号", max_length=16, help_text="如 2026-10-01 或 2026-W40，唯一约束的一部分")
    title = models.CharField(
        "期标题", max_length=128, help_text="按 digest.yaml title_template 渲染")
    lead = models.CharField(
        "今日导读", max_length=512, blank=True, default="",
        help_text="LLM 生成的一段导读")
    content_md = models.TextField(
        "日报全文", help_text="Markdown：导读 + 按分类分组的条目列表")
    item_ids = models.JSONField(
        "入选条目", default=list, blank=True, help_text="入选条目 id 列表，便于回溯")

    class Meta:
        verbose_name = "日报"
        verbose_name_plural = "日报"
        db_table_comment = ("日报表：每天/每周一期，全文 Markdown 存库；"
                            "(section, period, period_key) 唯一保幂等")
        constraints = [
            models.UniqueConstraint(
                fields=["section", "period", "period_key"], name="uniq_digest_period")
        ]

    def __str__(self):
        return self.title


class PushLog(models.Model):
    """推送记录：(digest, channel) 唯一——防重推幂等的落点（细化 §8.2）。"""

    class Channel(models.TextChoices):
        FEISHU = "feishu", "飞书"
        EMAIL = "email", "邮件"
        TELEGRAM = "telegram", "Telegram"

    class Status(models.TextChoices):
        SENT = "sent", "已发送"
        FAILED = "failed", "发送失败"

    digest = models.ForeignKey(
        Digest, verbose_name="所属日报", on_delete=models.CASCADE, related_name="push_logs",
        help_text="本期推送归属的日报")
    channel = models.CharField(
        "推送渠道", max_length=16, choices=Channel.choices, help_text="feishu / email / telegram")
    target = models.CharField(
        "推送目标", max_length=128, blank=True, default="",
        help_text="收件地址或渠道标识（如飞书群名）")
    status = models.CharField(
        "推送状态", max_length=8, choices=Status.choices, help_text="sent / failed")
    error = models.CharField(
        "失败原因", max_length=512, blank=True, default="",
        help_text="失败摘要（str(e)[:512]）")
    sent_at = models.DateTimeField(
        "推送时间", auto_now_add=True, help_text="发起推送的时刻（UTC）")

    class Meta:
        verbose_name = "推送记录"
        verbose_name_plural = "推送记录"
        db_table_comment = "推送记录表：(digest, channel) 唯一——日报渠道防重推的幂等落点"
        constraints = [
            models.UniqueConstraint(fields=["digest", "channel"], name="uniq_push_digest_channel")
        ]

    def __str__(self):
        return f"{self.digest_id}/{self.channel}:{self.status}"


class FetchLog(models.Model):
    """抓取日志：每源每轮一行；看板「今日概览四数字」由 items_new/items_dup 累计（定案 #3）。保留 90 天。"""  # noqa: E501

    class Status(models.TextChoices):
        OK = "ok", "成功"
        NOT_MODIFIED = "not_modified", "无更新（304）"
        ERROR = "error", "失败"

    source = models.ForeignKey(
        Source, verbose_name="信源", on_delete=models.CASCADE, related_name="fetch_logs",
        help_text="本轮抓取的信源（FetchLog 经 source 间接归属版块）")
    status = models.CharField(
        "抓取状态", max_length=16, choices=Status.choices,
        help_text="ok / not_modified / error（架构文档写 Char(8) 容不下 not_modified，取 16）")
    items_new = models.SmallIntegerField(
        "净新增条数", default=0, help_text="本次 ingest 净新增（已剔除重复）")
    items_dup = models.SmallIntegerField(
        "判重条数", default=0,
        help_text="URL 重复 + 标题相似合计；看板「去重合并」取此累计（定案 #3）")
    duration_ms = models.IntegerField(
        "耗时（毫秒）", default=0, help_text="本轮抓取+落库总耗时")
    error = models.CharField(
        "错误摘要", max_length=1024, blank=True, default="",
        help_text="status=error 时的原因链摘要")
    created_at = models.DateTimeField(
        "日志时间", auto_now_add=True, help_text="本轮完成时刻（UTC）；90 天保留期按此清理")

    class Meta:
        verbose_name = "抓取日志"
        verbose_name_plural = "抓取日志"
        db_table_comment = "抓取日志表：每源每轮一行，看板「今日概览」数字来源；保留 90 天"
        indexes = [Index(fields=["source", "created_at"])]

    def __str__(self):
        return f"{self.source_id}:{self.status}+{self.items_new}/={self.items_dup}"


class LLMUsage(models.Model):
    """LLM 用量：每批一行，只记账不拦截（2026-10-02 定案）。保留 90 天。"""

    section = models.ForeignKey(
        Section, verbose_name="所属版块", on_delete=models.SET_NULL, null=True, blank=True,
        help_text="可空：批内条目跨版块或版块已删时不归属")
    model = models.CharField("模型名", max_length=64, help_text="如 deepseek-chat")
    prompt_tokens = models.IntegerField(
        "输入 tokens", default=0, help_text="响应 usage.prompt_tokens")
    completion_tokens = models.IntegerField(
        "输出 tokens", default=0, help_text="响应 usage.completion_tokens")
    cost_cny = models.DecimalField(
        "成本（元）", max_digits=8, decimal_places=4, default=Decimal("0"),
        help_text="按 DeepSeek 单价常量折算，Decimal(8,4)")
    items_count = models.SmallIntegerField(
        "本批条数", default=0, help_text="本请求处理的条目数")
    created_at = models.DateTimeField(
        "记账时间", auto_now_add=True, help_text="UTC；日累计成本统计按此查询")

    class Meta:
        verbose_name = "LLM 用量"
        verbose_name_plural = "LLM 用量"
        db_table_comment = "LLM 用量表：每批一行，只记账不拦截（成本观测用）；保留 90 天"
        indexes = [Index(fields=["created_at"])]

    def __str__(self):
        return f"{self.model}×{self.items_count}:{self.cost_cny}元"


# help_text 同步为 MySQL 列注释（db_comment）：verbose_name/help_text 只进 Admin/表单，
# DB 工具里看不到；有了列注释，HeidiSQL 等工具里每列含义可直接读（开发流程 §3.3 的落库形态）。
# 新字段只要写了 help_text 就自动获得注释；个别字段想另写注释就显式传
# db_comment 并置 help_text 为空。
# 生成列（Item.deadline）除外：MySQL 不支持 ALTER 生成列，注释只能建表时给，事后补会报 3106。
from django.db.models import GeneratedField  # noqa: E402

for _model in (Section, Source, Item, Digest, PushLog, FetchLog, LLMUsage):
    for _field in _model._meta.local_fields:
        if isinstance(_field, GeneratedField):
            continue
        if _field.help_text and not _field.db_comment:
            _field.db_comment = str(_field.help_text)
