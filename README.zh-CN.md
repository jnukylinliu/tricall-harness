# TriCall Harness

**A boundary-driven approach to AI agent harness design.**

[English](README.md) · [架构说明](docs/ARCHITECTURE.md) · [行为契约](docs/CONTRACTS.md) · [开发路线](docs/ROADMAP.md)

TriCall Harness 是一套**独立、可复用的 Python Agent Harness**，主要服务于**领域能力和业务范围已经由开发者预先设计**的专业数据分析、基于证据的专业推理与受约束决策支持场景。它不是能够无限制操作外部系统的全自主 Agent，也不只是只能处理简单问答的演示框架。

核心设计原则是：

> **让 LLM 处理语义的不确定性，让领域专家定义专业判断，让 Python 保证执行的确定性，并通过独立评估形成质量保障。**

TriCall 不宣称发明了 Agent Harness、Plan–Execute–Evaluate 模式或 LLM 语义路由。它强调的是**如何分配职责**：使领域开发者集中精力编写 Tools、Skills、Prompts、数据源和专业规则，而不必为每个专业应用重复开发编排主链。

**当前阶段：** 早期 Alpha（`0.1.0a1`）。模块化目录和三个独立的默认 Prompt 文件已经实现；真实 LLM 的复杂任务评测、跨领域复用验证以及量化对照实验尚未完成。

## 一、TriCall 的核心设计选择

- **第一问 Planner（LLM 语义入口）**：理解多样、模糊、隐含和复合的自然语言需求，从**已经注册、授权**的 Tool / Skill / Retriever 目录中选择和组合能力。它不是单纯的 `if/else` 或关键词路由，但尚未通过实验证明其在所有任务中优于其他路由方案。
- **领域专家定义专业智能**：专业数据标准、算法、时间窗口、时效要求、指标、质量条件和业务判断由 Domain 自己实现。一个 Skill 可以在内部组织多个业务步骤，但对 Harness 仍表现为职责清楚的可调用能力。
- **Python 确定性控制**：能力注册、Scope、参数准入、重复检查、执行预算、可信步骤 ID、Runtime 执行、重试和 Replanner 都由 Python 控制。
- **第二问 Evaluator（后验质量保险）**：在实际结果出现后，检查现有证据是否可用、是否有时效或一致性问题、是否足以支持回答。它的价值不局限于发现 Planner 漏选 Tool；若建议补充，也只能建议已注册且授权的能力，最终由 Python 准入。
- **第三问 Answer（证据约束的回答）**：基于已经执行的结果组织表达，明确不确定性。`sufficient=True` 是一次 LLM 评估结果，**不代表数学证明或事实绝对正确**。

RAG/知识库与 TriCall 并不矛盾：Retriever 可以作为注册能力提供证据。需要比较的是**不同的能力选择机制**，而不是假定所有 RAG 系统都没有 LLM 语义理解能力。

## 二、三问执行主链

```text
用户问题 + 最近对话历史
            │
            ▼
    Planner（LLM）           理解语义、选择现有专业能力、提出 StepProposal
            │
            ▼
 Plan Admission（Python）    检查 Catalog、Scope、参数、去重、预算和 step_id
            │
            ▼
    Runtime（Python）        顺序执行获准的只读 Tool / Skill / Retriever
            │
            ▼
   Evaluator（LLM）         检查实际执行证据及充分性
         ┌──┴─────────────────────────────┐
         │ 充分                           │ 不充分
         ▼                                ▼
   Answer（LLM）              是否存在合法补充步骤？
         │                     │有             │没有 / 达到限制
         │                     ▼               │
         │              Replanner（Python）     │
         │                     │准入            │
         │                     └→ Runtime ──────┤
         │                                     ▼
         └───────────────────────────→ Answer（LLM）
                                               │
                                               ▼
                                         RunResult / Trace
```

**“三问”是三种 LLM 语义职责，不是固定三次 API 调用。** 首轮不充分且有合法补充步骤时，可以再次执行 Runtime 和 Evaluator。Replanner 始终是 Python 控制机制，不是第四个 LLM。

## 三、当前源码目录

```text
src/tricall_harness/
├── __init__.py                 对外公开 API
├── engine.py                   顶层 TriCallHarness 编排引擎
├── py.typed
├── core/
│   ├── models.py               数据结构、执行结果与状态契约
│   ├── ports.py                阶段与模型调用 Protocol
│   ├── errors.py               框架异常
│   ├── context.py              历史、Catalog、证据的有界组织
│   ├── trace.py                结构化运行事件
│   └── phase_json.py           LLM 阶段共享的严格 JSON 解析
├── planner/llm_planner.py      第一问：LLM 语义规划
├── evaluator/llm_evaluator.py 第二问：真实证据评估
├── answer/llm_answerer.py     第三问：证据约束回答
├── control/
│   ├── admission.py            Python 准入和 Replanner
│   └── policies.py             步骤、轮数、重试策略
├── runtime/executor.py        顺序执行已获准能力
├── capabilities/registry.py  能力注册、Catalog 与 Scope
├── prompts/
│   ├── planner.md              已独立打包的默认阶段 Prompt
│   ├── evaluator.md
│   └── answer.md
└── adapters/
    └── openai_compatible.py  基础 HTTPS 模型适配器
```

子包中还有相应的 `__init__.py`。真正的业务 Domain 应当保留在第三方开发者自己的应用中，不应导入到 `tricall_harness` 通用 Core。完整依赖和职责边界见 [ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 四、快速运行：不需要 API Key

要求 Python **3.10 及以上**：

```powershell
python -m pip install -e .
python examples/basic_demo.py
python -m unittest discover -s tests -v
```

离线 Demo 使用模拟的天气数据，以及由 Python 编写的 Planner、Evaluator、Answer 阶段，通过一次合法补充执行第二个 Tool，验证实际 Runtime、Replanner、Trace 主链。**它没有调用真实 LLM，不能用来证明 LLM 的语义路由准确率。**

在 2026-11-03，重构版本的 Windows 本地测试输出显示 **26 项单元测试全部通过**，离线 Demo 运行成功；真实模型的端到端测试尚未确认通过。

## 五、第三方开发者如何接入专业能力

模块内部目录虽然发生变化，但以下包级导入方式仍然可用：

```python
import os
from tricall_harness import (
    CapabilityRegistry, PromptAnswerer, PromptEvaluator,
    PromptPlanner, TriCallHarness,
)
from tricall_harness.adapters import OpenAICompatibleChatModel


def get_demo_inventory(product: str) -> dict:
    # 虚构库存。实际应用中由开发者实现可信的只读业务能力。
    return {"product": product, "stock": 12, "unit": "pcs"}


registry = CapabilityRegistry()
registry.register_tool(
    "get_demo_inventory", get_demo_inventory,
    description="Return simulated inventory. Argument: product (string).",
)

model = OpenAICompatibleChatModel(
    base_url=os.environ["TRICALL_BASE_URL"],
    model=os.environ["TRICALL_MODEL"],
    api_key=os.environ["TRICALL_API_KEY"],
)
harness = TriCallHarness(
    planner=PromptPlanner(model),
    evaluator=PromptEvaluator(model),
    answerer=PromptAnswerer(model),
    registry=registry,
)
result = harness.run("虚构键盘现在有多少库存？")
print(result.answer)
print(result.stop_reason, result.sufficient)
print(result.usage.total_tokens, result.duration_ms)
```

这个示例需要真正兼容 Chat Completions 的模型 API，可能产生费用；部分服务商对 JSON 模式和 Usage 字段的支持不同。项目现有的 `examples/live_openai_compatible.py` 提供基础真实模型接入示例，`.env.example` 列出了所需环境变量；**框架不会自动读取 `.env` 文件**。

开发者也可以用 `register_skill(...)` 注册自己实现的专业分析 Skill，用 `register_retriever(...)` 注册检索能力。复杂业务算法、采集标准、数据质量条件都应由 Domain 实现，不应该塞进通用 Runtime。

## 六、默认 Prompt 与业务 Prompt

本次重构已将三问的默认系统 Prompt 从旧 `phases.py` 拆出，分别保存在：

- `src/tricall_harness/prompts/planner.md`
- `src/tricall_harness/prompts/evaluator.md`
- `src/tricall_harness/prompts/answer.md`

它们作为 Python 包资源加载并被纳入打包配置。**“Prompt 文件独立化”不等于“业务 Prompt 注入接口已实现”。** 目前默认 `PromptPlanner`、`PromptEvaluator`、`PromptAnswerer` 使用包内模板；开发者可以通过 `core/ports.py` 定义的接口自行实现、注入阶段组件。更方便的领域 Prompt 配置接口仍在后续计划中。

框架 Prompt 负责阶段职责和输出契约；专业阈值、业务算法和数据质量标准属于 Domain。当前默认 Evaluator **不会自动校验任意领域的时效阈值**。

## 七、当前能力与边界

- `RunResult` 提供 `answer`、`sufficient`、`stop_reason`、Steps、Evaluations、Trace、实际上报的 Token Usage 和耗时；有回答文字不等于执行成功。
- 只有开发者明确注册、Scope 授权且声明 `read_only=True` 的能力才可以执行。只读声明不是沙箱，也不能从源码证明没有副作用。
- 当前按顺序执行步骤，只对特定异常进行有限的只读重试；不能强制中断任意同步业务 Handler。
- 当前能力目录主要依靠描述文本，尚未提供完整的 Planner 可见输入 JSON Schema；Python 会在可检查时校验函数签名。
- Context 做的是确定性限制和截断，不是 LLM 历史总结，也不是自动证据相关性排序。
- 默认 Trace 不记录原始问题、Tool 参数和输出，但 `RunResult.to_dict()` 包含业务结果，分享时需要做敏感信息检查。
- 尚未交付通用持久化恢复、并行 DAG、写动作审批、复杂 Multi-Agent、生产级强制超时及大规模真实模型质量评测。

外部系统接入前应阅读 [CONTRACTS.md](docs/CONTRACTS.md) 和 [SECURITY.md](SECURITY.md)。

## 八、下一步开发重点

1. 新增一个**独立、可运行的虚构专业分析 Example**，使用真实 LLM 测试隐含意图、复合问题、能力选择、超出范围的请求，以及过期/冲突/不足证据的评估。
2. 根据真实示例的失败案例，再有依据地改进领域 Prompt 注入、Catalog 元数据和输入 Schema、Evaluator Prompt 与测试。
3. 记录可复现的能力选择正确率、证据覆盖、无依据回答、延迟与 Token 成本，避免未经实测就宣称框架准确率更高。

以上专业 Example 和评测仍是**开发计划**，不是本次重构已完成的功能。详见 [ROADMAP.md](docs/ROADMAP.md)。

## 九、开源与独立性

TriCall Harness 独立开发；**SentimentX 不是依赖、源码来源、子模块或发布目标**。不要将私有业务代码、Prompt、策略、数据、密钥或 Git 历史带入公共仓库。贡献前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)、[AGENTS.md](AGENTS.md) 和 [SECURITY.md](SECURITY.md)。

`0.1.0a1` 是 Python 打包所需的技术版本号；普通 Git 提交不要求升级版本或创建 Release。许可证见 [MIT](LICENSE)。
