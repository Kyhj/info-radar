# hotfix-20261116 geo「全部」视图低热度组面板缺失

现象：policy 版块「全部」模式下，日韩·澳 chip 计数 1，但列表无该分组面板；点 chip 选组后面板才出现（owner 真机截图报障，2026-11-16）。

## 根因

主列表单页取数：`GET /ui/policy/items?h=168&page_size=100` 页码恒 1（geo 无 Pager，review-5），热度序截断在 100 条；辖区 chips 计数来自 region_stats（近 7 天自然日，不受分页影响）。prod 实测（2026-11-16）：7 天总量 143 > 100，第 1 页 100 条 = CN38/US47/EU8/OTHER5/MX1/NULL1，JP/KR 条目热度序均落在第 2 页 → 「全部」视图 PAC 组 0 条 → RegionPanels 空组不渲染；选组走 `region=PAC` 服务端过滤、单组全量返回 → 面板出现。与 hotfix-20261030「中东 1 空态」同类：列表与 chips 数据完备性不一致。

## 修复（仅前端）

`GeoActionLayout` 主列表 queryFn：按响应 `total/page_size` 补拉剩余页拼接（≤10 页封顶；>千条的 h=all 极端量级不再补拉，量级上来再换每组 top-N 端点——代码内 `ponytail:` 标注）。

## 验证

- 新增回归锚：`GeoActionLayout.test.tsx`「全部模式补拉剩余页」——第 2 页的 JP 条目必须渲染出日韩·澳面板，且发出 `page=2` 请求。
- vitest 95/95 全绿、`tsc -b` 通过、eslint 零告警；e2e geo 为实况结构锚不受影响（随提交门禁完整跑）。

## 备注

chips = 近 7 天**自然日**窗（region_stats，[今-6日 00:00, 明)）vs 列表 h=168**滚动**窗；列表窗下界恒 ≤ chips 窗下界（最多早 24h），故 chips 数到的条目必在列表窗内，但反之不成立：面板条数可能略多于 chip 数（prod 实况 PAC 面板 2 条 vs chip 1——JP 条落在滚动窗多出的尾巴里）。窗口口径系既定设计（hotfix-20261030「同窗」近似），非本次缺陷。

## 追补（同日）：11-13 新组撞色令牌缺失

补拉修复上线后 owner 报障：全部视图「日韩·澳/拉美/全球·多边」三面板同灰无区分。根因：index.css `--geo-*` 撞色令牌只覆盖 11-13 重定前的旧七组，新组键 **PAC/SAS/EA/LAM/GLB 全部漏配**（11-13「同步面七处」清单不含 index.css——该清单应补为第八处），`geoAccent` 兜底 `--geo-ot` 灰。此前未暴露是因为这些面板在全部视图根本渲染不出来，被上面的补拉修复现形。

修复：index.css 明暗双主题按 GEO_GROUPS 行序补配——PAC 品红(#c026d3/#e879f9)、SAS 橙(#ea580c/#fb923c)、EA 天蓝(#0284c7/#38bdf8)、LAM 黄绿(#65a30d/#a3e635)、GLB 承旧 OTHER 中性灰(#64748b/#94a3b8，多边=中性语义)；shared.ts 过期「七分组」注释同步。新增镜像锚测试：每个组键在 index.css 明暗两块均有 `--geo-<key>:` 定义（vitest 本配置 css `?raw` 恒空、`import.meta.url` 非 file 协议，走 fs 直读 + 三斜线引 node 类型）。vitest 96/96、tsc、eslint 全绿。

## 上线记录·追补（2026-11-16，随 41a3226）

纯前端改动：dist（md5 `6f218c10…`）+ 代码包（md5 `7ecf79e6…`）scp 双端一致，解包照旧排除 compose 差异文件，未 restart。线上直证：index.html 引 `index-DecUHbc6.js`/`index-DaVvYAkM.css`，**线上 CSS 内 `--geo-pac/sas/ea/lam/glb` 明暗十值全在**，healthz/stats 200。回退锚不变（710293b）。

## 上线记录（2026-11-16，随 c38c9a8）

纯前端改动、后端零变更：archive（18.7MB，md5 `15055a89…`）+ dist（601KB，md5 `0ba8f018…`）scp 双端一致；解包照旧排除 `docker-compose.yml`/`override`；**未 restart 容器**（gateway Caddy 直读 `frontend-dist/` 挂载，dist 覆盖即生效；web/worker 代码无变化）。线上验证：healthz 200（/healthz/ 补斜杠 301 历来如此）、stats 200、index.html 引新包 `index-CuFKxv8Z.js` 且 200；新旧包 grep 对照 `Math.min(Math.ceil` 0→1、`flatMap` 2→3——补拉循环确在产物内。**回退锚 = `710293b`**（退法：重传 fd56005 期 dist `index-JP-ENjHq.js` 并还原 index.html，或 git archive 710293b 重打包）。
