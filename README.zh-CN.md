# TriCall Harness

**一种面向通用 Agent Harness 的基础设计思想。**

[English](README.md) · [安装与独立接入](docs/INSTALLATION.md) · [架构说明](docs/ARCHITECTURE.md) · [行为契约](docs/CONTRACTS.md) · [开发路线](docs/ROADMAP.md) · [英文技术文章](https://dev.to/sentimentxai/tricall-harness-separating-llm-planning-execution-control-and-evidence-evaluation-in-python-11p9)

本仓库提供可复用、与领域业务解耦的 Python 实现。应用开发者提供可信的 Tools、Skills、Retrievers、数据源、业务算法与专业标准，Harness 负责共用的执行主链。

> **让 LLM 处理语义的不确定性，让领域专家定义专业智能，让 Python 控制执行，并由独立的 Evaluator 在实际证据出现后进行评估，再交给 Answer。**

**当前阶段：** 早期 Alpha。`0.1.0a1` 仍是未发布的打包版本号。本文描述的工作区实现与验证结果不代表新的 Release，也不证明生产级质量。

## 一、三问职责与执行后的证据评估

```mermaid
flowchart TD
    P["Planner（LLM）"] --> C["Admission（Python）：初始提议准入"]
    C --> R["Runtime：已注册能力"]
    R --> E["Evaluator（LLM）"]
    E -->|提出补充步骤| RP["PythonReplanner：补充步骤准入"]
    RP -->|获准的补充步骤| R
    RP -->|没有可执行的步骤| A["Answer（LLM）"]
    E -->|证据充分或无补充步骤| A
```

**不存在简单问题绕过三问的捷径。** 正常完成的运行保留三种语义职责：Planner 与 Answer 各执行一次，每轮执行后调用 Evaluator，即使该轮没有获准步骤也会评估。三问并不意味着固定三次 API 调用。

- **Planner** 理解意图，选择或组合现有、已授权的能力；不能发明 Handler、业务算法、事实或可信步骤 ID。
- **Admission（Python）与 Runtime** 先对 Planner 的初始提议进行准入校验、可信步骤 ID 分配、Scope、参数、去重和预算检查，再按顺序执行获准步骤。
- **PythonReplanner（Python）** 是 Evaluator 之后可选的补充执行分支，对 Evaluator 提出的 `additional_steps` 复用相同的 Python 准入规则，并非额外的 LLM 规划阶段。当前实现对初始与补充提议均复用 `PythonReplanner.admit()`。
- **Evaluator** 接收有界的最近对话历史与真实执行证据。`StepOutcome.arguments` 保存获准的实际输入，与状态和输出一起供评估。Evaluator 可以根据前序执行返回的值提出后续步骤，仍须通过 Python 准入；Handler 的 `completed` 状态不自动等于业务证据充分。
- **Domain** 定义数据标准、专业算法、质量标记与完成标准。Skill 内部可以包含复杂的数据获取、计算和校验，对 Harness 暴露一个明确的调用接口。
- **Answer** 基于执行证据组织表达并说明缺口。应同时查看 `result.sufficient` 与 `result.stop_reason`，不能只看回答文字。

Retriever 可以在这一设计中提供 RAG 证据。目前没有实验证明该设计普遍具有准确率、成本或延迟优势。

## 二、当前实现与示例

`PromptPlanner`、`PromptEvaluator`、`PromptAnswerer` **均已支持 `domain_prompt=`**。框架职责与响应契约保存在三个打包的 Markdown Prompt 中，Domain 指令补充专业任务要求；wheel 包含这些资源与 `py.typed`。

| 示例 | 已实现范围 |
| --- | --- |
| [Retail v1](examples/retail_inventory/README.md) | 三个只读 Tool、一个缺货风险 Skill；固定合成数据、质量标记、scripted/live 案例与补充执行路径。 |
| [Excel v0.2](examples/excel_agent/README.md) | 对宿主明确选定的 `.xlsx` 文件提供五个读取 Tool、两个写入 Skill；支持英文自由任务 `--question`、连续交互 `--interactive`、保存版本与有界历史，每个任务仍经过三问。 |

`examples/` 是演示代码的位置，**不是第三方应用必须放置的位置**。业务 Domain 可以保留在自己的项目中，通过安装后的包接入。详见[安装与独立应用接入](docs/INSTALLATION.md)。

| 包内位置 | 职责 |
| --- | --- |
| `engine.py`、`core/` | 主链、类型化结果、有界 Context、Trace 与阶段契约 |
| `planner/`、`evaluator/`、`answer/` | 默认三问语义阶段 |
| `control/`、`runtime/`、`capabilities/` | 准入、策略、执行与能力注册 |
| `prompts/`、`adapters/` | 打包的框架 Prompt 与可选模型适配器 |

## 三、离线快速运行

要求 **Python 3.10+**，从仓库根目录执行。完整的 **125 项测试要求在同一 Python 环境安装项目与 Excel requirements**；仅执行 `pip install -e .` 不会安装 Excel 依赖。

```powershell
python -m pip install -e .
python -m pip install -r examples/excel_agent/requirements.txt
python examples/basic_demo.py
python -m examples.retail_inventory.run --mode scripted --case replan --details
python -m examples.excel_agent.run --init-demo
python -m examples.excel_agent.run --mode scripted --case inspect --details
python -m unittest discover -s tests -v
```

Core 没有必需的第三方运行依赖；Excel requirements 增加 `openpyxl` 与 `defusedxml`。初始化会将合成输入复制到 `excel_workspace/input`，上面的 `inspect` 案例只读取它们。需要演示已明确授权的离线写入时，可运行：

```powershell
python -m examples.excel_agent.run --mode scripted --case batch_report --allow-write --details
```

该命令会生成新的工作簿副本。基础 Demo 使用确定性的阶段实现；Retail 与 Excel 的 scripted 案例通过真实公开阶段类消费固定模型回复。这些运行验证执行与集成，**不验证真实模型的语言理解或推理能力**。

## 四、通过公共 API 组装应用

下面是使用既有 Retail Domain 的完整离线代码，安装完成后可从仓库根目录运行：

```python
from tricall_harness import (
    HarnessConfig, PromptAnswerer, PromptEvaluator, PromptPlanner, TriCallHarness,
)
from examples.retail_inventory.cases import CASES
from examples.retail_inventory.domain import build_registry
from examples.retail_inventory.prompts import (
    ANSWER_PROMPT, EVALUATOR_PROMPT, PLANNER_PROMPT,
)
from examples.retail_inventory.run import ScriptedChatModel

case = CASES["replan"]
model = ScriptedChatModel(case.replies)
harness = TriCallHarness(
    planner=PromptPlanner(model, domain_prompt=PLANNER_PROMPT),
    evaluator=PromptEvaluator(model, domain_prompt=EVALUATOR_PROMPT),
    answerer=PromptAnswerer(model, domain_prompt=ANSWER_PROMPT),
    registry=build_registry(),
    config=HarnessConfig(max_replans=2, max_steps_per_round=5, max_total_steps=10),
)
result = harness.run(
    case.question, history=(), allowed_scopes=(), allow_side_effects=False,
)
print([(step.name, step.arguments, step.status) for step in result.steps])
print([(item.sufficient, item.reason) for item in result.evaluations])
print(result.answer)
print(result.sufficient, result.stop_reason)
```

`register_tool`、`register_skill`、`register_retriever` 的参数形式为 `(name, handler, *, description, scope="public", read_only=True)`；三个阶段构造器接受 `(model, context=None, *, domain_prompt=None)`。`history` 接收 `ChatMessage` 对象。Domain Prompt 不替代 Python 授权，也不会引入强制的 Core 业务否决层。

独立应用可将示例导入替换为自己的 Domain 模块。wheel 安装、资源校验与仓库外 Retail 使用方式见[安装指南](docs/INSTALLATION.md)。

## 五、真实模型与英文 Excel 任务

沿用已经配置的 `TRICALL_API_KEY`、`TRICALL_BASE_URL`、`TRICALL_MODEL` 环境变量。可选的 `OpenAICompatibleChatModel` 适配器要求 HTTPS Chat Completions，并为 Planner/Evaluator 请求 JSON-object 响应；不同服务商的支持可能不同，框架不会自动读取 `.env`。live 会调用服务商 API，可能产生费用；Excel 会将所选工作簿的相关证据发送给该服务商。

初始化样例工作簿后，可执行以下命令；Excel 任务文字保持英文：

```powershell
python -m examples.retail_inventory.run --mode live --case stockout --details
python -m examples.excel_agent.run --mode live --files "input/sales_north.xlsx" --question "Inspect sales_north and list the worksheet names and headers. Do not modify files."
python -m examples.excel_agent.run --mode live --files "input/sales_north.xlsx" --interactive
```

Excel 默认只读，宿主增加 `--allow-write` 才授权写入。在连续交互进程中，该标志对整个会话的已注册写入 Skill 生效。所选文件范围保持固定，后续轮次沿用保存版本和最近对话历史。写任务和会话命令见 [Excel 说明](examples/excel_agent/README.md)。

## 六、执行边界与当前限制

- 默认 `run(..., allow_side_effects=False)`。`read_only=False` 的能力必须同时获得 `allow_side_effects=True` 与可见 Scope；`public` 总是包含在范围中，其他 Scope 必须精确出现在 `allowed_scopes` 序列内，例如 `("excel.write",)`。Scope 与只读元数据是应用的可信声明，不是操作系统沙箱、用户认证或逐动作审批系统。
- Runtime 以宿主进程权限调用可信 Handler，按顺序执行；有限重试仅适用于声明为只读的能力。尚未实现任意同步 Handler 的强制取消或持久化恢复。
- Catalog 描述尚不提供完整输入 JSON Schema。Context 按确定性字符预算组织信息，历史与证据可能被截断。业务算法、质量标准由 Domain 负责，Evaluator 仍可能误判。
- `RunResult` 包含步骤、评估、答案、停止原因、Trace、模型上报 Usage 与耗时。默认 Trace 不包含原始问题、参数和输出；`RunResult.to_dict()` 包含实际参数与输出。
- Excel 能写入公式文本，但不重算公式缓存。文件已保存且能重新打开，不等于公式已得到数值计算。

精确边界见[行为契约](docs/CONTRACTS.md)与[安全说明](SECURITY.md)。

## 七、验证记录

截至 **2026-11-04** 的记录：

| 环境／证据 | 已通过内容 | 范围 |
| --- | --- | --- |
| 维护者较早提供的 Windows 输出，解释器未记录 | 125/125 项测试 | 历史完整测试记录，不能据此归属为 Python 3.10.9。 |
| Linux、Python 3.12.14 | 针对修复后源代码分发包所构建并安装的 wheel，125/125 项离线测试通过 | 打包与确定性回归覆盖。 |
| 维护者 Windows、Python 3.10.9 | 普通 wheel 安装，仓库外 Retail `verify_install.py` 与 CLI `replan` 通过 | 导入来源、公共 API、三个框架 Prompt、`py.typed` 与 scripted 补充路径；并非该环境完整运行了 125 项测试。 |

示例评测文档记录了少量历史真实模型运行，其中有失败案例。Excel 公式任务曾被误判为充分，随后在**未修改 Prompt**的情况下独立复测成功。这些观察不能形成自由任务或连续交互的成功率结论。当前暂停调 Prompt，本次文档同步不新增真实模型验证结论。可复现的模型质量评测仍属于后续工作，见[开发路线](docs/ROADMAP.md)。

## 八、贡献与许可证

TriCall 独立开发；私有 SentimentX 的代码、Prompt、数据与历史不作为依赖或公共项目输入。贡献前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)、[AGENTS.md](AGENTS.md) 和 [SECURITY.md](SECURITY.md)。普通提交不要求升级版本号或发布 Release。许可证为 [MIT](LICENSE)。
