# 架构图目录

**要看图：直接双击本目录下的 7 个 `.html`**（浏览器打开，可缩放/搜索/追踪关系）。

| 文件 | 内容 | 对应章节 |
|------|------|---------|
| e2e-lifecycle.sequence.html | 一条信息的生命周期（时序） | 细化文档 §2.1 |
| milestones.workflow.html | 里程碑推进顺序 | 细化文档 §2.3 |
| deployment.architecture.html | 部署组件图 | 细化文档 §2.4 |
| item-status.lifecycle.html | Item 状态机 | 细化文档 §2.6 |
| fetch-backoff.lifecycle.html | 采集调度与退避状态机 | 细化文档 §5.6 |
| llm-batch.workflow.html | LLM 单批处理流程 | 细化文档 §6.5 |
| web-collector.architecture.html | v1.1 网页采集器：规则驱动双通道接入既有管道 | [feature-playwright 细化文档](../feature/feature-playwright/开发细化文档.md) §1.2/§1.5 |

`src/` 存放图源 JSON（archify 规格源，改图改它再重新 deliver）与 visual-check 验证证据（截图/回执），平时不用看。
