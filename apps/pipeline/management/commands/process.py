"""process 命令（M2-T6）：手动跑 LLM 消费批——调试、补账、human_review 重跑。

只编排，业务在 processor.consume_once（与 worker 消费循环共用同一函数，细化 §6.5）。
"""
from django.core.management.base import BaseCommand

from apps.pipeline import queue
from apps.pipeline.processor import consume_once


class Command(BaseCommand):
    help = "手动跑一轮 LLM 消费（--retry 先把 human_review 重置回队列再消费）"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="本轮最多处理多少条")
        parser.add_argument(
            "--retry", action="store_true",
            help="先执行 human_review → llm_pending 且 attempts=0（重置不是跳过）")

    def handle(self, *args, **options):
        if options["retry"]:
            n = queue.retry_human_reviews()
            self.stdout.write(self.style.SUCCESS(f"--retry：{n} 条 human_review 重置回队列"))
        done = consume_once(limit=options["limit"])
        self.stdout.write(self.style.SUCCESS(f"本轮处理 {done} 条"))
