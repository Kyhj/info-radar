# Hotfix 2026-10-30：policy 版块地区筛选「中东有计数无数据」

> 状态：**已修复**（分支 `hotfix-20261030-policy地区筛选`，前后端单测全绿，待提交/部署）。
> 生产环境（kyin.site，prod=790788e）2026-10-30 实测复现。

## 现象

`/s/policy` geo 布局：

1. 辖区 chips 显示「中东 1」，点击后列表空态「当前筛选条件下没有内容」。
2. 该中东条目在现有 UI **任何筛选组合下都不可达**：时间窗「近 3 天」不够旧（条目 6 天前）、「全部」又因截断看不到（见根因 2）。
3. 附带同源现象：「全部 123」chip 与列表实际条数（24h 内 10 条）对不上——计数 7 天、列表 24 小时，口径分裂影响所有 chip。

## 根因（两层）

### 1. 计数窗口 ≠ 列表窗口

- chips 计数：`region_stats`（[apps/catalog/query_services.py:112](../../apps/catalog/query_services.py:112)）固定**近 7 天**窗口按 `Item.region` 分组。
- 列表：geo 布局 items 请求不带 `h`，后端缺省 **近 24 小时**（[apps/api/api.py:191](../../apps/api/api.py:191) `_read_window`）；时间窗 seg 藏在「筛选」浮层（FilterPopover），默认 24h。
- 中东唯一条目 = 2026-10-24 雨果跨境 AE《人均GDP极高、税率仅5%！中东VAT凭什么受跨境圈追捧？》，不在 24h 列表 → 客户端组筛（SA/AE）得 0。

### 2. 多码组客户端过滤只看第一页 20 条

- 多码组（AF/SEA/ME/OTHER）组键后端不认：`_ui_filters` 的 region 校验只收 `Item.REGIONS` 单码（[apps/api/api.py:204](../../apps/api/api.py:204)），传 `region=ME` 直接 400。
- 前端因此不传 region（[GeoActionLayout.tsx:26](../../frontend/src/features/feed/layouts/GeoActionLayout.tsx:26) `apiRegion` 单码组才传），拉第一页（page_size 缺省 20，geo 未传）后在客户端 `groupOf(extra.region)` 筛（GeoActionLayout.tsx:70-72）。
- 实测 `h=all` 第一页 20 条按热度排，最老到 09-28，AE 条目（10-24）热度不进前 20 → 客户端筛仍 0。

代码注释已预留口径（GeoActionLayout.tsx 头注「多码组……v2.4 后端扩多值再联动」）——v2.3 M4 已知口径债，非新回归。

## 生产实测数据（2026-10-30）

- `GET /api/ui/policy/stats`：regions 含 `AE n=1`（即「中东 1」）；非洲组（RW/ET/KE/ZA/NG）、东南亚组（VN/TH/ID/MY）**7 天 0 条**。
- `GET /api/ui/policy/items`（缺省 24h）：total 10，无中东。
- `GET /api/ui/policy/items?h=all`：total 162，第一页 20 条无 ME；全量 162 条中非洲组历史 0 条、东南亚组历史 0 条。
- 全量分布：CN 88 / US 38 / OTHER 14 / EU 10 / BR 4 / AR 2 / INT 2 / JP 1 / AE 1 / NULL 2（100+62 两条页合计）。

## 另案处理（非 bug）：卢旺达 0 条

非洲组历史 0 条是**源覆盖缺口**：policy 现有 3 源（商务部政策发布、政策搜索、雨果跨境）无一覆盖非洲方向；辖区枚举支持 RW，但无源喂入即无打标。效果图（doc/prototypes 五版）中「卢旺达」为设计演示文案。要卢旺达数据需产品决策加非洲方向源（如商务部驻外经商处/使馆经商处发布页）。

## 修复方案（建议）

1. 后端：`_ui_filters` region 校验放行组键（ME/AF/SEA/OTHER），在 `list_items` 映射为 `region__in=组内码列表`；校验错误文案同步。
2. 前端：`GeoActionLayout` 多码组直传组键（`apiRegion` 不再区分单/多码），删客户端 `shown` 过滤。
3. 窗口对齐：geo 列表默认窗口与 chips 一致——恒传 `h=all`（162 条需配合 page_size=100+分页遍历）或后端提供 7 天窗口参数；二选一，倾向后者（与 `region_stats` 同窗，口径闭合，数据量可控）。
4. 回归：GeoActionLayout.test 补多码组选中断言（服务端 region 参数、空态不再误报）。

## 修复实施（2026-10-30，本分支）

**后端**
- `apps/api/api.py`：`_read_window` 新增 `h=168`（近 7 天滚动窗，纯增量，dashboard 侧不受影响）；新增 `REGION_GROUP_CODES`（AF/SEA/ME/OTHER → 成员码表，锚前端 `geo/shared.ts` GEO_GROUPS 手工同源）；`_ui_filters` 放行组键并展开成码列表（items/counts 共用，一并联动）。
- `apps/catalog/query_services.py`：`list_items` 与 `_filtered_items` 的 region 过滤改 `region__in`（兼容单码与码列表）。

**前端**
- `filters.ts`：`TimeWindow` 增 `168`；`Filters` 增 `page_size`（仅 items 请求查询串消费）。
- `GeoActionLayout.tsx`：region 单/多码组统一直传组键；删客户端 `shown` 组筛；主列表缺省 `h=168 & page_size=100`；counts 同窗同 region（分类 chips 在辖区筛选下口径随之联动修复）。
- `FilterPopover.tsx`：时间窗 seg 增「近 7 天」，缺省选中近 7 天；dirty 判定随之改 168 基准。

**行为变化（知会）**
- geo 主列表缺省从「近 24 小时」变「近 7 天」——与辖区 chips 计数同窗，「全部 123」与列表总数可对上。
- 「其他」组不再含未打标（region NULL）条目：服务端按码表过滤，NULL 与 chips 计数口径一致（stats 本就排除 NULL）；未打标条目仅在「全部」视图经 groupOf 兜底显示于其他面板。
- 「全部」视图周条数 >100 时展示热度 Top 100（面板头「N 条动态」为实际渲染数；geo 无 Pager 是既定设计，量级上来再议）。

**验证**
- 后端：`pytest tests/` 全量 296 passed（新增 `test_region_group_key_expands_server_side`、`test_window_h168_seven_days`——后者同时锚住「缺省 24h 窗下组内条目为空」的线上 bug 形态）。
- 前端：`tsc -b` 0 错误；`vitest run` 18 文件 92 passed（geo 布局 AF/OTHER 用例翻转为直传契约 + 新增缺省口径/时间窗 seg 用例）；eslint 0 警告。

## 验收口径

- 选中「中东」：列表出现 10-24 AE 条目；chips 计数与列表口径一致。
- 「全部 123」与列表总数可解释（同窗或显式标注口径）。
- 单码组（CN/US/EU）行为不回归。
