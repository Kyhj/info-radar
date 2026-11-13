"""backfill_region（v2.3 M3-T4）：存量 extra.region 回填——规则表 → LLM → OTHER 三步。

幂等：只补 extra 无 region 的条目（与列表同基：processed + 非重复 + 非 irrelevant），
二跑 todo 为空零变更。--dry-run 只出报告不写库；报告=覆盖率 / 各值分布 / 抽样对照表，
交 owner 过目后才实跑（任务卡 M3-T4）。一次性运维命令，不进运行链路（SRP）。
"""
import re
from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.catalog.models import Item, Section
from apps.pipeline import llm
from apps.pipeline.schemas import parse_items

# 高置信锚点（顺序即优先级）：美国相关必须在 CN 之前——「美国商务部」含「商务部」。
# 只锚 extra.issuer；命不中交 LLM，不硬猜。
RULES: list[tuple[str, str]] = [
    (r"BIS|USTR|美国|联邦公报|Federal Register|白宫|美贸易代表", "US"),
    (r"欧盟|欧委会|欧洲委员会|欧盟理事会|欧洲议会|European Commission|欧洲央行", "EU"),
    (r"东盟|ASEAN|WTO|世界贸易组织|RCEP|IMF|国际货币基金|世界银行", "INT"),
    (r"卢旺达|Rwanda", "RW"),
    (r"肯尼亚|Kenya", "KE"),
    (r"埃塞俄比亚|Ethiopia", "ET"),
    (r"南非|South Africa", "ZA"),
    (r"尼日利亚|Nigeria", "NG"),
    (r"越南|Vietnam", "VN"),
    (r"泰国|Thailand", "TH"),
    (r"印尼|印度尼西亚|Indonesia", "ID"),
    (r"马来西亚|Malaysia", "MY"),
    (r"沙特|Saudi", "SA"),
    (r"阿联酋|UAE|United Arab Emirates", "AE"),
    (r"阿根廷|Argentina", "AR"),
    (r"巴西|Brazil", "BR"),
    (r"哈萨克|Kazakhstan", "KZ"),
    (r"巴基斯坦|Pakistan", "PK"),
    (r"俄罗斯|Russia", "RU"),
    (r"印度(?!尼西)|India", "IN"),
    (r"日本|Japan|経済産業省|METI", "JP"),
    (r"韩国|Korea|KOTRA", "KR"),
    (r"英国|Britain|HM Treasury|OFSI|英国商业贸易", "GB"),
    (r"澳大利亚|Australia|DFAT", "AU"),
    (r"墨西哥|Mexico", "MX"),
    (r"gov\.cn|中国|国务院|商务部|海关总署|税务总局|发展改革委|工信部|财政部|人民银行|证监会",
     "CN"),
]
_RULES = [(re.compile(p), r) for p, r in RULES]

# 复用 llm.complete_batch（entries=[{index,title,content}]，prompt 含 {taxonomy} 占位符
# 且必须含 "json" 字样走 JSON mode）；content 位放 issuer，taxonomy 位放辖区枚举
PROMPT = """你是政策情报编辑，为存量政策条目补辖区标注。对每条输入（编号 index）输出一个
对象组成 JSON：{"items": [{"index": 0, "region": "US"}]}，不要输出其他文字。
region 按标题与发文机关所属辖区从下方枚举中选一个代码；跨国/判定不了用 OTHER。

{taxonomy}"""


def _rule_region(issuer: str) -> str | None:
    for pattern, region in _RULES:
        if pattern.search(issuer):
            return region
    return None


class Command(BaseCommand):
    help = "存量 extra.region 回填（规则表→LLM→OTHER；--dry-run 只报告不写库）"

    def add_arguments(self, parser):
        parser.add_argument("--section", default="policy", help="目标版块 slug")
        parser.add_argument("--dry-run", action="store_true", help="只出报告不写库")
        parser.add_argument("--sample", type=int, default=100, help="抽样对照表条数")

    def handle(self, *args, **opts):
        section = Section.objects.filter(slug=opts["section"]).first()
        if section is None:
            raise CommandError(f"版块不存在：{opts['section']}")
        try:  # 防 --section 打进未声明 region 的版块（跨版块打标会绕过 validate_extra）
            from apps.collector.core import load_section
            fields = [f["name"] for f in load_section(section.slug).schema_fields]
        except Exception as e:
            raise CommandError(f"版块配置加载失败：{e}") from e
        if "region" not in fields:
            raise CommandError(f"版块 {section.slug} 的 schema 未声明 region 字段，拒绝打标")
        base = Item.objects.filter(
            section=section, status=Item.Status.PROCESSED,
            duplicate_of__isnull=True).exclude(relevant=False).order_by("id")
        rows = list(base.only("id", "title", "extra"))
        labeled = [it for it in rows if it.extra.get("region")]
        todo = [it for it in rows if not it.extra.get("region")]

        # 第 1 步：规则表高置信
        assigned: list[tuple[Item, str, str]] = []  # (item, region, 来源步)
        rest: list[Item] = []
        for it in todo:
            region = _rule_region(it.extra.get("issuer") or "")
            if region:
                assigned.append((it, region, "rule"))
            else:
                rest.append(it)

        # 第 2 步：LLM 批量（标题+机关 → 枚举单选）；失败批次整批落 OTHER（第 3 步兜底）
        llm_err = 0
        while rest:
            batch, rest = rest[:settings.LLM_BATCH], rest[settings.LLM_BATCH:]
            entries = [{"index": i, "title": it.title[:200],
                        "content": it.extra.get("issuer") or "（机关缺失，依标题判定）"}
                       for i, it in enumerate(batch)]
            taxonomy = {c: f"{c}（辖区码）" for c in Item.REGIONS}
            try:
                rows_out = parse_items(llm.complete_batch(entries, PROMPT, taxonomy))
            except (llm.LLMError, ValueError) as e:
                llm_err += len(batch)
                self.stderr.write(f"LLM 批次失败（{len(batch)} 条落 OTHER）：{e}")
                assigned.extend((it, "OTHER", "other") for it in batch)
                continue
            # index 收编 int（主链路 Pydantic 同款兜底）：LLM 回字符串型索引时
            # 不整批误落 OTHER（实跑后幂等跳过，无法自愈）
            by_index: dict[int, str | None] = {}
            for r in rows_out:
                if not isinstance(r, dict):
                    continue
                try:
                    by_index[int(r.get("index"))] = r.get("region")
                except (TypeError, ValueError):
                    continue
            for i, it in enumerate(batch):
                region = by_index.get(i)
                if region in Item.REGIONS:
                    assigned.append((it, region, "llm"))
                else:  # 越界/漏答 → OTHER 兜底
                    assigned.append((it, "OTHER", "other"))

        step_counts = Counter(step for _, _, step in assigned)
        dist = Counter(r for _, r, _ in assigned) + Counter(
            it.extra["region"] for it in labeled)
        covered = len(labeled) + len(assigned)
        self.stdout.write(f"== backfill_region[{section.slug}] "
                          f"{'dry-run' if opts['dry_run'] else '实跑'} ==")
        self.stdout.write(
            f"基线 {len(rows)} 条：已打标 {len(labeled)}，本次待补 {len(todo)}"
            f"（规则命中 {step_counts['rule']} / LLM {step_counts['llm']}"
            f" / OTHER {step_counts['other']}，LLM 失败 {llm_err} 批次条数）")
        self.stdout.write(f"覆盖率（含 OTHER）：{covered}/{len(rows)}"
                          f" = {covered * 100 // max(len(rows), 1)}%")
        self.stdout.write("分布：" + " ".join(
            f"{r}×{n}" for r, n in sorted(dist.items())))
        self.stdout.write(f"抽样对照（前 {min(opts['sample'], len(assigned))} 条）：")
        for it, region, step in assigned[:opts["sample"]]:
            self.stdout.write(
                f"  [{step:>5}] {region:<5} {it.title[:40]}｜{it.extra.get('issuer', '')[:24]}")

        if opts["dry_run"]:
            self.stdout.write("更新 0 条（dry-run 不写库）")
            return
        updated = 0
        for it, region, _ in assigned:
            # 写前重读 extra：LLM 批次期间 processor 可能覆写整 JSON，陈旧快照回写
            # 会吞掉新值且幂等重跑不再校正；顺带手补 update() 绕过的 auto_now
            fresh = Item.objects.filter(pk=it.pk).values_list("extra", flat=True).first()
            if fresh is None:
                continue  # 行已被删
            fresh["region"] = region
            updated += Item.objects.filter(pk=it.pk).update(
                extra=fresh, updated_at=timezone.now())
        self.stdout.write(self.style.SUCCESS(f"更新 {updated} 条"))
