-- v2.4 数仓分层 DDL（细化 §4）。库名占位符 {ods}/{dim}/{dwd}/{dws}/{ads} 由
-- ddl.ensure_ddl() 运行期以 dw_names() 填充（测试库 test_* 同机制），本文件零硬编码库名。
-- 全部 CREATE TABLE IF NOT EXISTS（幂等）。M1 仅 ODS 两表，M2+ 逐层追加。
-- 约束：除占位符外不得出现花括号（.format 会吞）。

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
