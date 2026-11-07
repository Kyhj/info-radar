-- v2.4 数仓分层 DDL（细化 §4）。库名占位符 {ods}/{dim}/{dwd}/{dws}/{ads} 由
-- ddl.ensure_ddl() 运行期以 dw_names() 填充（测试库 test_* 同机制），本文件零硬编码库名。
-- 全部 CREATE TABLE IF NOT EXISTS（幂等）。M1 仅 ODS 两表，M2+ 逐层追加。
-- 约束：除占位符外不得出现花括号（.format 会吞）；字符串字面量内不得出现 ASCII
-- 分号（按 ';' 切分）——注释行先剥再切，注释里的分号无此限。

-- ============ ODS（细化 §4.1） ============

CREATE TABLE IF NOT EXISTS {ods}.item_df (
  item_id          BIGINT        NOT NULL,
  section_id       BIGINT        NOT NULL,
  source_id        BIGINT        NULL,
  url              VARCHAR(768)  NOT NULL,
  url_hash         CHAR(64)      NOT NULL,
  title            VARCHAR(512)  NOT NULL,
  hook             VARCHAR(256)  NOT NULL DEFAULT '',
  summary_zh       TEXT          NOT NULL,
  content_snip     TEXT          NOT NULL,
  category         VARCHAR(32)   NOT NULL DEFAULT '',
  entities         JSON          NOT NULL,
  importance       SMALLINT      NULL,
  heat_score       DECIMAL(8,2)  NULL,
  simhash          BIGINT        NULL,
  published_at     DATETIME      NOT NULL,
  fetched_at       DATETIME      NOT NULL,
  updated_at       DATETIME      NOT NULL,
  llm_attempts     SMALLINT      NOT NULL DEFAULT 0,
  status           VARCHAR(16)   NOT NULL,
  relevant         TINYINT       NULL,
  duplicate_of_id  BIGINT        NULL,
  starred          TINYINT       NOT NULL DEFAULT 0,
  read_at          DATETIME      NULL,
  extra            JSON          NOT NULL,
  deadline         DATETIME      NULL,
  region           VARCHAR(8)    NULL,
  effective_date   DATE          NULL,
  dt               DATE          NOT NULL,
  etl_time         DATETIME      NOT NULL,
  PRIMARY KEY (item_id, dt),
  KEY idx_item_df_dt (dt),
  KEY idx_item_df_section (section_id, dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='条目每日快照（贴源全列）：dt >= 上线日 = 当日全量快照；dt < 上线日 = 按 fetched_at 投影（当日入库行集，可变字段为回填时点值）';

CREATE TABLE IF NOT EXISTS {ods}.fetch_log_di (
  fetch_log_id  BIGINT         NOT NULL,
  source_id     BIGINT         NOT NULL,
  section_id    BIGINT         NOT NULL,
  status        VARCHAR(16)    NOT NULL,
  items_new     SMALLINT       NOT NULL DEFAULT 0,
  items_dup     SMALLINT       NOT NULL DEFAULT 0,
  duration_ms   INT            NOT NULL DEFAULT 0,
  error         VARCHAR(1024)  NOT NULL DEFAULT '',
  created_at    DATETIME       NOT NULL,
  dt            DATE           NOT NULL,
  etl_time      DATETIME       NOT NULL,
  PRIMARY KEY (fetch_log_id, dt),
  KEY idx_fld_source (source_id, dt),
  KEY idx_fld_dt (dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='抓取日志日增量：行集=当日 FetchLog 行（created_at 北京窗切日）；section_id 为同步时 source.section_id 技术冗余（免 DWD 拉链猜归属，定案 #22）';

-- ============ DIM（细化 §4.2） ============

CREATE TABLE IF NOT EXISTS {dim}.section (
  section_id            BIGINT        NOT NULL,
  dt                    DATE          NOT NULL,
  slug                  VARCHAR(32)   NOT NULL,
  name                  VARCHAR(64)   NOT NULL,
  layout                VARCHAR(32)   NOT NULL DEFAULT 'default',
  enabled               TINYINT       NOT NULL DEFAULT 1,
  heat_half_life_hours  INT           NOT NULL DEFAULT 36,
  default_source_weight DECIMAL(3,2)  NOT NULL DEFAULT 1.00,
  weight_min            DECIMAL(3,2)  NOT NULL DEFAULT 0.50,
  weight_max            DECIMAL(3,2)  NOT NULL DEFAULT 2.00,
  etl_time              DATETIME      NOT NULL,
  PRIMARY KEY (section_id, dt),
  KEY idx_dim_section_dt (dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='版块每日全量小维表（无拉链）：dt 分区=当日 catalog_section 全量快照（SCD2 仅 source 维）';

CREATE TABLE IF NOT EXISTS {dim}.date (
  date_sk       INT           NOT NULL,
  date_value    DATE          NOT NULL,
  year          SMALLINT      NOT NULL,
  quarter       TINYINT       NOT NULL,
  month         TINYINT       NOT NULL,
  day           TINYINT       NOT NULL,
  week_of_year  TINYINT       NOT NULL,
  weekday       TINYINT       NOT NULL,
  is_weekend    TINYINT       NOT NULL,
  `year_month`   CHAR(7)       NOT NULL,
  etl_time      DATETIME      NOT NULL,
  PRIMARY KEY (date_sk),
  UNIQUE KEY uk_dim_date_value (date_value)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='日期维（程序生成）：探测全局最早行年份 → 生成至 max(最早年,当前年) 次年 12-31，幂等补齐；weekday 1=周一（isoweekday）；空库不生成（定案 #21）';

CREATE TABLE IF NOT EXISTS {dim}.region (
  region_code  CHAR(8)      NOT NULL,
  name_cn      VARCHAR(32)  NOT NULL,
  geo_group    VARCHAR(8)   NOT NULL,
  etl_time     DATETIME     NOT NULL,
  PRIMARY KEY (region_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='辖区码表：region=Item.REGIONS；geo_group=后端 REGION_GROUP_CODES 反查（单码组 CN/US/EU=自身）；name_cn 手工同源前端 geo/shared.ts REGION_CN（定案 #20；GEO_GROUPS 分组结构不落表）';

CREATE TABLE IF NOT EXISTS {dim}.source (
  source_sk      BIGINT        NOT NULL AUTO_INCREMENT,
  source_id      BIGINT        NOT NULL,
  section_id     BIGINT        NOT NULL,
  name           VARCHAR(64)   NOT NULL,
  type           VARCHAR(16)   NOT NULL,
  url            VARCHAR(768)  NOT NULL,
  parser         VARCHAR(32)   NOT NULL DEFAULT '',
  config         JSON          NOT NULL,
  weight         DECIMAL(3,2)  NOT NULL DEFAULT 1.00,
  enabled        TINYINT       NOT NULL DEFAULT 1,
  note           VARCHAR(256)  NOT NULL DEFAULT '',
  effective_from DATE          NOT NULL,
  effective_to   DATE          NULL,
  etl_time       DATETIME      NOT NULL,
  PRIMARY KEY (source_sk),
  UNIQUE KEY uk_dim_source_from (source_id, effective_from),
  KEY idx_dim_source_to (source_id, effective_to)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='信源 SCD2 拉链：九业务字段比对集变更即关旧开新；effective_to NULL=当前版本，区间 [from,to) 左闭右开（坑 5）；OLTP 删源=关闭留史；运行态七字段不进维表（定案 #24）；回填须日期升序（坑 10）';

-- ============ DWD（细化 §4.3） ============

CREATE TABLE IF NOT EXISTS {dwd}.fetch_event_di (
  fetch_log_id  BIGINT        NOT NULL,
  dt            DATE          NOT NULL,
  source_sk     BIGINT        NULL,
  source_id     BIGINT        NOT NULL,
  section_id    BIGINT        NOT NULL,
  section_slug  VARCHAR(32)   NOT NULL,
  source_name   VARCHAR(64)   NULL,
  source_type   VARCHAR(16)   NULL,
  date_sk       INT           NOT NULL,
  status        VARCHAR(16)   NOT NULL,
  items_new     SMALLINT      NOT NULL DEFAULT 0,
  items_dup     SMALLINT      NOT NULL DEFAULT 0,
  duration_ms   INT           NOT NULL DEFAULT 0,
  error         VARCHAR(1024) NOT NULL DEFAULT '',
  created_at    DATETIME      NOT NULL,
  etl_time      DATETIME      NOT NULL,
  PRIMARY KEY (fetch_log_id),
  KEY idx_fed_dt (dt),
  KEY idx_fed_section (section_id, dt),
  KEY idx_fed_source (source_id, dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='抓取事件日事实（粒度=一次抓取尝试，PK=fetch_log_id 业务键）：source_sk=SCD2 as-of D + date_sk 双轨；section 自然键 + slug 冗余；source 属性取 as-of D 版本，拉链不中回退最早版本（理论不发生）';

CREATE TABLE IF NOT EXISTS {dwd}.item_event_di (
  item_id         BIGINT        NOT NULL,
  dt              DATE          NOT NULL,
  section_id      BIGINT        NOT NULL,
  section_slug    VARCHAR(32)   NOT NULL,
  source_id       BIGINT        NULL,
  source_sk       BIGINT        NULL,
  source_name     VARCHAR(64)   NULL,
  date_sk         INT           NOT NULL,
  category        VARCHAR(32)   NOT NULL DEFAULT '',
  region          VARCHAR(8)    NULL,
  importance      SMALLINT      NULL,
  status          VARCHAR(16)   NOT NULL,
  relevant        TINYINT       NULL,
  duplicate_of_id BIGINT        NULL,
  published_at    DATETIME      NOT NULL,
  fetched_at      DATETIME      NOT NULL,
  etl_time        DATETIME      NOT NULL,
  PRIMARY KEY (item_id),
  KEY idx_ied_dt (dt),
  KEY idx_ied_section (section_id, dt),
  KEY idx_ied_category (category, dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='条目事件日事实（粒度=一条资讯入库，PK=item_id）：dt=D 且 fetched_at ∈ [D,D+1) 北京窗收敛为当日入库（E1 v1.1：稳态快照/回填投影同一句）；status/relevant/duplicate_of 为降维属性（稳态=当日值/回填=回填时点值）；source 维 as-of D 解析；title/url 等文本不进事实表（ODS 可查）';

-- ============ DWS（细化 §4.4，分子分母军规：任何比率不落表） ============

CREATE TABLE IF NOT EXISTS {dws}.section_stat_1d (
  dt               DATE         NOT NULL,
  section_id       BIGINT       NOT NULL,
  section_slug     VARCHAR(32)  NOT NULL,
  fetch_cnt        INT          NOT NULL,
  fetch_ok_cnt     INT          NOT NULL,
  fetch_notmod_cnt INT          NOT NULL,
  fetch_err_cnt    INT          NOT NULL,
  items_new_sum    INT          NOT NULL,
  items_dup_sum    INT          NOT NULL,
  item_cnt         INT          NOT NULL,
  ok_src_cnt       INT          NOT NULL,
  duration_sum_ms  BIGINT       NOT NULL,
  etl_time         DATETIME     NOT NULL,
  PRIMARY KEY (dt, section_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='版块×天聚合（军规：纯计数/和，任何比率不落表——比率只在 ADS）：item_cnt 来自 dwd.item_event_di 计数（item 链独立度量，非 fetch 表 items_new）；ok_src_cnt=当日 status 为 ok/not_modified 的 distinct source 数（计数非比率）';

CREATE TABLE IF NOT EXISTS {dws}.source_stat_1d (
  dt               DATE         NOT NULL,
  source_id        BIGINT       NOT NULL,
  source_name      VARCHAR(64)  NULL,
  section_id       BIGINT       NOT NULL,
  section_slug     VARCHAR(32)  NOT NULL,
  fetch_cnt        INT          NOT NULL,
  fetch_ok_cnt     INT          NOT NULL,
  fetch_notmod_cnt INT          NOT NULL,
  fetch_err_cnt    INT          NOT NULL,
  items_new_sum    INT          NOT NULL,
  items_dup_sum    INT          NOT NULL,
  duration_sum_ms  BIGINT       NOT NULL,
  etl_time         DATETIME     NOT NULL,
  PRIMARY KEY (dt, source_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='源×天聚合（军规：纯计数/和，任何比率不落表）：source_name/section 冗余取 dwd.fetch_event_di 已解析值（as-of D，不回查 dim）；成功口径含 304（not_modified 独立列，细化 §5）';

-- ============ ADS（细化 §4.5，比率在此才算） ============

CREATE TABLE IF NOT EXISTS {ads}.overview_1d (
  dt            DATE         NOT NULL,
  section_slug  VARCHAR(32)  NOT NULL,
  captured      INT          NOT NULL,
  merged        INT          NOT NULL,
  kept          INT          NOT NULL,
  sources       INT          NOT NULL,
  etl_time      DATETIME     NOT NULL,
  PRIMARY KEY (dt, section_slug)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='总览日表（四数字自 dws.section_stat_1d 派生）：captured=new+dup / merged=dup / kept=new / sources=ok_src_cnt，与 today_overview 逐字段同口径（DQC 校验一对账，细化 §7）';

CREATE TABLE IF NOT EXISTS {ads}.section_trend_7d (
  dt            DATE          NOT NULL,
  section_slug  VARCHAR(32)   NOT NULL,
  captured_7d   INT           NOT NULL,
  merged_7d     INT           NOT NULL,
  kept_7d       INT           NOT NULL,
  item_cnt_7d   INT           NOT NULL,
  fetch_cnt_7d  INT           NOT NULL,
  ok_rate_7d    DECIMAL(5,4)  NULL,
  etl_time      DATETIME      NOT NULL,
  PRIMARY KEY (dt, section_slug)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='版块七日趋势（dt=窗口末日；窗 (D-7,D] Python 侧参数化——坑 4 不用 SQL 日期算术）：ok_rate_7d=(ok+notmod)/fetch 为全版唯一落表比率，除零→NULL（S2）';

CREATE TABLE IF NOT EXISTS {ads}.source_health_7d (
  dt             DATE          NOT NULL,
  source_id      BIGINT        NOT NULL,
  source_name    VARCHAR(64)   NULL,
  section_slug   VARCHAR(32)   NOT NULL,
  fetch_cnt_7d   INT           NOT NULL,
  success_cnt_7d INT           NOT NULL,
  err_cnt_7d     INT           NOT NULL,
  ok_rate_7d     DECIMAL(5,4)  NULL,
  items_new_7d   INT           NOT NULL,
  etl_time       DATETIME      NOT NULL,
  PRIMARY KEY (dt, source_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  COMMENT='源健康七日窗（dt=窗口末日）：success_cnt=ok+not_modified（成功口径含 304，与四数字 sources 同基）；ok_rate_7d 除零→NULL（S2）';
