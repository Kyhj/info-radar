"""build_digest 命令 + cron 注册测试（M4-T4；TC-M4-11、13、14）。LLM/HTTP 全 mock。"""
import shutil
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.utils import timezone as dj_tz

from apps.catalog.models import Digest, Item, Section, Source
from apps.digests import builder, scheduling
from apps.digests.channels import REGISTRY

REPO_ROOT = Path(__file__).resolve().parent.parent


def _copy_section(tmp_path):
    dst = tmp_path / "sections" / "ai"
    shutil.copytree(REPO_ROOT / "config" / "sections" / "ai", dst)
    return tmp_path / "sections"


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源A", type="rss", url="http://e.com/a")
    return section, source


@pytest.fixture(autouse=True)
def mock_lead(monkeypatch):
    """命令走真实 config（lead_intro=true），LLM 必须 mock。"""
    monkeypatch.setattr(
        "apps.pipeline.llm.complete_text", lambda prompt: "测试导读")


@pytest.fixture
def push_log(monkeypatch):
    """替换 REGISTRY 里 feishu 实例的 push：记录被推的 digest.pk。"""
    pushed = []
    monkeypatch.setattr(REGISTRY["feishu"], "push", lambda d: pushed.append(d.pk))
    return pushed


def _item(section, source, title, **kw):
    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        title=title, hook=f"{title}的导读", content_snip="正文", category="模型发布",
        importance=5, published_at=dj_tz.now(), status=Item.Status.PROCESSED)
    defaults.update(kw)
    return Item.objects.create(**defaults)


def _run(*args):
    out = StringIO()
    call_command("build_digest", *args, stdout=out)
    return out.getvalue()


# ---- 命令编排 ----

def test_dry_run_prints_without_persist_or_push(env, push_log):
    """--dry-run：打印标题与正文；不落库、不推送。"""
    _item(env[0], env[1], "入选A")
    out = _run("ai", "--dry-run")

    assert "AI 情报雷达日报" in out and "## 模型发布" in out
    assert not Digest.objects.exists() and push_log == []


def test_send_full_chain_and_same_day_rerun_no_double_push(env, push_log):
    """DoD：--dry-run → --send 全链；同日重跑不重复推送。"""
    section, source = env
    _item(section, source, "入选A")

    assert not Digest.objects.exists()
    _run("ai", "--dry-run")
    assert not Digest.objects.exists()

    _run("ai", "--send")
    assert Digest.objects.count() == 1 and push_log == [Digest.objects.get().pk]

    _run("ai", "--send")  # 同日重跑：build 返回 None，不再推
    assert push_log == [Digest.objects.get().pk]
    assert "已存在" in _run("ai", "--send")


def test_default_no_args_pushes(env, push_log):
    """无参（cron 用）= 生成 + 推送。"""
    section, source = env
    _item(section, source, "入选A")

    _run("ai")
    assert Digest.objects.count() == 1 and len(push_log) == 1


def test_force_passthrough_replaces_unpushed(env, push_log):
    """--force 透传：未推送的当期可覆盖后照常推送。"""
    section, source = env
    _item(section, source, "入选A")
    first = builder.build_digest("ai")
    _item(section, source, "入选B")

    out = _run("ai", "--force")
    again = Digest.objects.get()
    assert again.pk == first.pk and "入选B" in again.content_md
    assert push_log == [first.pk]  # 前面 builder 直调默认不推；--force 命令推送一次
    assert "已生成" in out


# ---- cron 注册（TC-M4-11/13） ----

class FakeScheduler:
    def __init__(self):
        self.jobs = []

    def add_job(self, func, trigger=None, **kw):
        self.jobs.append((func, trigger, kw))


def test_cron_read_from_yaml(tmp_path):
    """TC-M4-11：CronTrigger 来自 digest.yaml（改 YAML 即变，不硬编码）。"""
    sections = _copy_section(tmp_path)
    p = sections / "ai" / "digest.yaml"
    p.write_text(
        p.read_text(encoding="utf-8").replace('cron: "0 8 * * *"', 'cron: "30 7 * * *"'),
        encoding="utf-8")

    sched = FakeScheduler()
    scheduling.register_digest_jobs(sched, base_dir=sections)

    assert len(sched.jobs) == 1
    _, trigger, kw = sched.jobs[0]
    text = str(trigger)
    assert "minute='30'" in text and "hour='7'" in text
    assert kw["id"] == "digest-ai"


def test_disabled_not_registered(tmp_path):
    """TC-M4-13：daily.enabled=false → 不注册。"""
    sections = _copy_section(tmp_path)
    p = sections / "ai" / "digest.yaml"
    p.write_text(
        p.read_text(encoding="utf-8").replace(
            "daily:\n  enabled: true", "daily:\n  enabled: false"),
        encoding="utf-8")

    sched = FakeScheduler()
    scheduling.register_digest_jobs(sched, base_dir=sections)
    assert sched.jobs == []


def test_registered_job_runs_build_and_push(tmp_path, db, push_log):
    """注册的 job 执行 = 生成 + 推送该版块（注册→执行闭环；走真实 YAML）。"""
    sections = _copy_section(tmp_path)
    section = Section.objects.create(slug="ai", name="AI 情报")
    Source.objects.create(section=section, name="源A", type="rss", url="http://e.com/a")
    Item.objects.create(
        section=section, url="http://e.com/a", url_hash="h1", title="入选A",
        hook="导读", importance=5, published_at=dj_tz.now(),
        status=Item.Status.PROCESSED)

    sched = FakeScheduler()
    scheduling.register_digest_jobs(sched, base_dir=sections)
    job = sched.jobs[0][0]
    job()  # 内部 call_command 走真实 sections 目录

    assert Digest.objects.count() == 1 and len(push_log) == 1


# ---- builder send 参数 ----

def test_empty_window_still_pushes(env, push_log):
    """TC-M4-16：空窗 + send → 「今日无重要动态」版照常走推送（不静默）。"""
    digest = builder.build_digest("ai", send=True)

    assert push_log == [digest.pk]
    assert "今日无重要动态" in digest.content_md


def test_build_digest_send_pushes_via_registry(db, monkeypatch):
    """build_digest(..., send=True) 按配置渠道推送；默认不推。"""
    section = Section.objects.create(slug="ai", name="AI 情报")
    Source.objects.create(section=section, name="源A", type="rss", url="http://e.com/a")
    Item.objects.create(
        section=section, url="http://e.com/a", url_hash="h1", title="入选A",
        hook="导读", importance=5, published_at=dj_tz.now(),
        status=Item.Status.PROCESSED)
    pushed = []
    monkeypatch.setattr(REGISTRY["feishu"], "push", lambda d: pushed.append(d.pk))

    builder.build_digest("ai")  # 默认 send=False
    assert pushed == []

    digest = builder.build_digest("ai", force=True, send=True)
    assert pushed == [digest.pk]
