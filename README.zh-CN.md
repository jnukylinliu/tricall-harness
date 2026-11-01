# TriCall Harness

**A boundary-based Harness philosophy**

[English](README.md) · [架构说明](docs/ARCHITECTURE.md) · [行为契约](docs/CONTRACTS.md) · [开发路线](docs/ROADMAP.md)

TriCall Harness 是一个**全新、独立的 Python 开源项目起点**。它探索的核心思想是：明确语言模型与确定性执行系统之间的职责边界，使不同领域能够复用同一套 Harness 编排机制。

项目不声称发明全新的 Agent 架构，也不依赖 SentimentX、Crypto 业务、Django 或 Redis。

## 三问主链

```text
用户问题 / 历史
     ↓
LLM Planner  ──→  Plan 提案
                       ↓
                Python 验证、分配 step_id
                       ↓
                Python RuntimeLoop
                Tool / Skill / Retriever
                       ↓
LLM Evaluator ── 判断证据是否充分？
     ├─ 充分 ─────────────────────→ LLM Answer
     └─ 不充分 + 合法补充步骤 ──→ Python Replanner
                                        ↓
                                 下一轮 RuntimeLoop
```

- **Planner（LLM）**：选择能力、生成计划，不负责执行。
- **Runtime（Python）**：执行合法步骤、记录状态、捕获异常与受控重试。
- **Evaluator（LLM）**：判断已有证据是否足以回答；必要时提出补充步骤。
- **Replanner（Python）**：校验、去重、追加步骤；不是第四个 LLM。
- **Answer（LLM）**：基于实际证据回答，不能把未执行的步骤当成结果。

三问表示三种 LLM **职责阶段**，不意味着每次请求固定只有三次模型调用。多轮补充时 Evaluator 会再次执行。

## 快速运行（完全离线）

要求 Python 3.10 及以上：

```bash
cd tricall-harness
python -m pip install -e .
python examples/basic_demo.py
python -m unittest discover -s tests -v
```

演示代码使用模拟数据和 Scripted Planner/Evaluator/Answer，不需要真实 API Key 或网络。它会先执行一个 Tool，Evaluator 判断证据不足后，通过 Python Replanner 加入第二个 Tool，最后生成结果和 Trace。

## 目录与核心能力

- `src/tricall_harness/engine.py`：三问与 Replan 的主链。
- `models.py`：Plan、Step、Evaluation、RunResult、TokenUsage 等契约。
- `registry.py`：Tool / Skill / Retriever 独立注册表及 Scope 边界。
- `replanner.py`：Python 校验、去重、预算控制和 step_id 分配。
- `runtime.py` / `policies.py`：顺序执行、受控重试、异常处理。
- `context.py`：历史筛选、Catalog 投影、执行证据片段整理。
- `phases.py`：可替换的 LLM 三问阶段、JSON 契约解析。
- `adapters/openai_compatible.py`：基础 HTTPS Chat Completions 接口。
- `examples/`：离线示例与可选的真实模型示例。
- `tests/`：不需要互联网的回归测试。

## 版本与 GitHub

首次上传步骤见 [GitHub 发布指南](docs/GITHUB_SETUP.zh-CN.md)。

对外名称始终是 **TriCall Harness**。`pyproject.toml` 中保留 Python 打包技术上所需的内部版本字段，但不需要每次 Git push 都修改，也不必立即创建 GitHub Release。

## 当前边界

这是可运行的早期工程骨架，不是已经完成生产级验证的框架。第一版只允许执行开发者明确注册为只读的能力，并通过 Scope 限定暴露给模型的 Catalog。没有并行图、持久化恢复、完整审批机制或强制中断同步 Tool 的机制。后续优先扩展结构化 Trace、可靠性、数据新鲜度和上下文工程。

**SentimentX 保持独立**。这个仓库不包含 SentimentX 的源码、数据库、行情采集、业务 Skills 或 Git 历史，也不要求 SentimentX 改造后才能运行。
