"""推送渠道测试（M4-T3/T5；TC-M4-06~10、15 + 20261010 补推 hotfix）。httpx 全 mock，无真实网络。"""

import django.db
import httpx
import pytest

from apps.catalog.models import Digest, PushLog, Section
from apps.digests import scheduling as digest_scheduling
from apps.digests.channels import email as email_mod
from apps.digests.channels import feishu as feishu_mod
from apps.digests.channels import telegram as telegram_mod


class FakeScheduler:
    """捕获 add_job 的假调度器（补推断言用）。"""

    def __init__(self):
        self.jobs = []

    def add_job(self, fn, trigger, **kw):
        self.jobs.append({"fn": fn, "trigger": trigger, **kw})


@pytest.fixture
def fake_sched(monkeypatch):
    sched = FakeScheduler()
    monkeypatch.setattr(digest_scheduling, "_scheduler", sched)
    return sched


def http_error(status: int) -> httpx.HTTPStatusError:
    """带真实 response 的 HTTPStatusError（FeishuChannel 按状态码分级）。"""
    req = httpx.Request("POST", "https://open.feishu.cn/hook/test-token")
    return httpx.HTTPStatusError(
        f"server error ({status})", request=req, response=httpx.Response(status, request=req))


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    return Digest.objects.create(
        section=section, period="daily", period_key="2026-10-07",
        title="AI 情报日报 · 2026-10-07", lead="今日导读",
        content_md="## 模型发布\n- [甲](http://e.com/a)——hook【模型发布】★4",
        item_ids=[])


@pytest.fixture(autouse=True)
def webhook_url(settings):
    """测试环境默认给一个假 URL；缺 URL 行为有专门测试覆盖。"""
    settings.FEISHU_WEBHOOK_URL = "https://open.feishu.cn/hook/test-token"


class FakeResp:
    def __init__(self, code=0, msg="success", status_code=200):
        self._body = {"code": code, "msg": msg}
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("http err", request=None, response=None)

    def json(self):
        return self._body


@pytest.fixture
def post_log(monkeypatch):
    """替换 httpx.post：记录调用，按需返回响应或抛异常。"""
    calls = []

    def install(resp=None, error=None):
        def fake_post(url, json=None, timeout=None):
            calls.append({"url": url, "json": json})
            if error is not None:
                raise error
            return resp

        monkeypatch.setattr(feishu_mod.httpx, "post", fake_post)
        return calls

    return install


@pytest.mark.django_db
def test_send_success_writes_sent_log(env, post_log):
    """TC-M4-08：body code=0 → PushLog=sent；payload 是 interactive 卡片（导读+分组正文）。"""
    calls = post_log(FakeResp(code=0))
    log = feishu_mod.FeishuChannel().push(env)

    assert log.status == PushLog.Status.SENT and log.error == ""
    assert len(calls) == 1
    payload = calls[0]["json"]
    assert payload["msg_type"] == "interactive"
    assert "AI 情报日报" in payload["card"]["header"]["title"]["content"]
    card_md = payload["card"]["elements"][0]["text"]["content"]
    assert "今日导读" in card_md and "## 模型发布" in card_md and "e.com/a" in card_md


@pytest.mark.django_db
def test_body_code_not_zero_is_failure(env, post_log, fake_sched):
    """TC-M4-07：HTTP 200 但 body code≠0（关键词不匹配，永久错误）→ failed 且不排补推。"""
    calls = post_log(FakeResp(code=19001, msg="key words not found"))
    log = feishu_mod.FeishuChannel().push(env)

    assert log.status == PushLog.Status.FAILED
    assert "19001" in log.error and len(calls) == 1
    assert fake_sched.jobs == []


@pytest.mark.django_db
def test_rate_limited_code_is_failure_no_retry(env, post_log, fake_sched):
    """TC-M4-15：限流 code=9499（不在可重试码集）→ failed，本次不重试、不排补推。"""
    post_log(FakeResp(code=9499, msg="too many requests"))
    log = feishu_mod.FeishuChannel().push(env)

    assert log.status == PushLog.Status.FAILED and "9499" in log.error
    assert fake_sched.jobs == []


@pytest.mark.django_db
def test_exception_recorded_not_raised(env, post_log):
    """TC-M4-09：网络异常 → PushLog=failed，异常不抛顶层（不影响次日任务）。"""
    post_log(error=httpx.ConnectError("connection refused"))
    log = feishu_mod.FeishuChannel().push(env)  # 不抛

    assert log.status == PushLog.Status.FAILED and "connection refused" in log.error


@pytest.mark.django_db
def test_missing_webhook_url_records_failure(env, post_log, settings):
    """URL 未配置 → 走 failed 记账（不静默、不崩溃、不发请求）。"""
    settings.FEISHU_WEBHOOK_URL = ""
    calls = post_log(FakeResp(code=0))
    log = feishu_mod.FeishuChannel().push(env)

    assert log.status == PushLog.Status.FAILED
    assert "FEISHU_WEBHOOK_URL" in log.error and calls == []


@pytest.mark.django_db
def test_idempotent_second_push_skips_http(env, post_log):
    """TC-M4-06：已 sent 的 (digest, channel) 再 push → 直接跳过，不发请求。"""
    PushLog.objects.create(digest=env, channel="feishu", status=PushLog.Status.SENT)
    calls = post_log(FakeResp(code=0))

    assert feishu_mod.FeishuChannel().push(env) is None
    assert calls == []


@pytest.mark.django_db
def test_concurrent_integrity_error_silently_skipped(env, post_log, monkeypatch):
    """细则：exists() 放行后仍撞唯一约束（并发竞态）→ 按已处理静默跳过，不抛。"""
    calls = post_log(FakeResp(code=0))

    def boom(**kw):
        raise django.db.IntegrityError("uniq_push_digest_channel")

    monkeypatch.setattr(PushLog.objects, "create", boom)
    assert feishu_mod.FeishuChannel().push(env) is None  # 不抛
    assert len(calls) == 1  # 请求已发（竞态窗口），记账让位给先到者


@pytest.mark.django_db
def test_failed_log_updated_to_sent_on_retry(env, post_log):
    """终审 I2：failed 行同日重试成功 → 同一行更新为 sent（owner 恢复流承重分支）。"""
    row = PushLog.objects.create(
        digest=env, channel="feishu", status=PushLog.Status.FAILED, error="旧错误")
    calls = post_log(FakeResp(code=0))

    log = feishu_mod.FeishuChannel().push(env)

    assert log.pk == row.pk and log.status == PushLog.Status.SENT and log.error == ""
    assert PushLog.objects.count() == 1 and len(calls) == 1


# ---- M4-T5：空壳渠道与失败口径 ----

@pytest.mark.django_db
def test_stub_channels_raise_not_implemented(env):
    """TC-M4-10：Email/Telegram 空壳 send 抛 NotImplementedError。"""
    with pytest.raises(NotImplementedError):
        email_mod.EmailChannel().send(env)
    with pytest.raises(NotImplementedError):
        telegram_mod.TelegramChannel().send(env)


@pytest.mark.django_db
def test_error_truncated_to_512(env, post_log):
    """细则口径：PushLog.error = str(e)[:512]。"""
    post_log(error=RuntimeError("x" * 2000))
    log = feishu_mod.FeishuChannel().push(env)
    assert len(log.error) == 512


@pytest.mark.django_db
def test_channel_failure_does_not_block_next_channel(env, post_log):
    """失败不传染：渠道序列里前一个 failed，后续渠道照常发送（不影响本期推送）。"""
    calls = post_log(FakeResp(code=0))

    from apps.digests import builder
    builder._push(env, {"channels": ["email", "feishu"]})

    rows = {r.channel: r for r in PushLog.objects.all()}
    assert rows["email"].status == PushLog.Status.FAILED
    assert rows["feishu"].status == PushLog.Status.SENT
    assert len(calls) == 1


# ---- 20261010 hotfix：瞬时失败分级 + 延后补推 ----

@pytest.mark.django_db
def test_11232_frequency_limited_schedules_retry(env, post_log, fake_sched):
    """2026-10-10 实测故障：body code=11232 频控 → failed 且排 5 分钟后补推 job。"""
    post_log(FakeResp(code=11232, msg="frequency limited"))
    log = feishu_mod.FeishuChannel().push(env)

    assert log.status == PushLog.Status.FAILED
    assert len(fake_sched.jobs) == 1
    job = fake_sched.jobs[0]
    assert job["id"] == f"push-retry-feishu-{env.pk}-2"
    from datetime import timedelta

    from django.utils import timezone as dj_tz
    assert timedelta(minutes=4) < job["trigger"].run_date - dj_tz.now() < timedelta(minutes=6)


@pytest.mark.django_db
def test_network_error_schedules_retry(env, post_log, fake_sched):
    """网络瞬断（ConnectError）→ failed 且排补推。"""
    post_log(error=httpx.ConnectError("connection refused"))
    log = feishu_mod.FeishuChannel().push(env)

    assert log.status == PushLog.Status.FAILED
    assert len(fake_sched.jobs) == 1
    assert fake_sched.jobs[0]["id"].endswith("-2")


@pytest.mark.django_db
def test_http_429_and_5xx_schedules_retry(env, post_log, fake_sched):
    """HTTP 429 / 500 → 瞬时，failed 且排补推。"""
    for status in (429, 500):
        post_log(error=http_error(status))
        log = feishu_mod.FeishuChannel().push(env)
        assert log.status == PushLog.Status.FAILED
        assert len(fake_sched.jobs) == 1
        fake_sched.jobs.clear()


@pytest.mark.django_db
def test_http_404_does_not_schedule_retry(env, post_log, fake_sched):
    """HTTP 404（webhook 坏了，永久错误）→ failed 且不排补推。"""
    post_log(error=http_error(404))
    log = feishu_mod.FeishuChannel().push(env)

    assert log.status == PushLog.Status.FAILED
    assert fake_sched.jobs == []


@pytest.mark.django_db
def test_retry_attempt_cap(env, post_log, fake_sched):
    """补推上限：attempt=2 失败排 attempt=3；attempt=3 失败不再排（当日最多 3 次）。"""
    post_log(FakeResp(code=11232, msg="frequency limited"))

    log2 = feishu_mod.FeishuChannel().push(env, attempt=2)
    assert log2.status == PushLog.Status.FAILED
    assert [j["id"] for j in fake_sched.jobs] == [f"push-retry-feishu-{env.pk}-3"]

    fake_sched.jobs.clear()
    feishu_mod.FeishuChannel().push(env, attempt=3)
    assert fake_sched.jobs == []


@pytest.mark.django_db
def test_retry_success_updates_failed_log(env, post_log):
    """补推成功路径复用既有记账：failed 行更新为 sent（同日重试成功语义的 attempt 版）。"""
    row = PushLog.objects.create(
        digest=env, channel="feishu", status=PushLog.Status.FAILED, error="旧错误")
    calls = post_log(FakeResp(code=0))

    log = feishu_mod.FeishuChannel().push(env, attempt=2)

    assert log.pk == row.pk and log.status == PushLog.Status.SENT
    assert PushLog.objects.count() == 1 and len(calls) == 1
