# TriCall Harness

[English](README.md) · [安装与独立接入](docs/INSTALLATION.md) · [架构说明](docs/ARCHITECTURE.md) · [行为契约](docs/CONTRACTS.md) · [耗时与追踪](docs/OBSERVABILITY.md) · [开发路线](docs/ROADMAP.md) · [英文技术文章](https://dev.to/sentimentxai/tricall-harness-separating-llm-planning-execution-control-and-evidence-evaluation-in-python-11p9)

**让 Agent 在看到工具的执行结果后，决定下一步该做什么。** 你提供模型、业务规则和 Python 函数。TriCall 检查调用权限、执行函数，并把结果交给模型。模型据此判断能否回答、还需补查什么，或者哪些信息目前无法获得。

TriCall 提供一套通用的 Agent 执行框架设计，本仓库是它的 Python 参考实现。目前处于早期 Alpha 阶段（`0.1.0a1`），核心包仅依赖 Python 标准库。

## 先跑通离线示例

使用 Python 3.10 或更高版本，在仓库根目录运行。示例无需 API 密钥，也无需下载模型。

```bash
python -m pip install -e .
python examples/basic_demo.py
```

你会看到 **`Record A totals 5.`** 和一份耗时报告。[示例](examples/basic_demo.py)使用预设的模型回复，实际调用 Python 函数。用户只提供了标签 `sample`，想知道对应记录的数值之和。

| 轮次 | 实际调用 | Evaluator 根据结果作出的判断 |
| --- | --- | --- |
| 1 | 检索器 `find_records` | 找到编号 `A`，还需读取这条记录。 |
| 2 | 工具 `read_record` | 得到数值 `[2, 3]`，还需求和。 |
| 3 | 技能 `total` | 得到结果 `5`，可以回答。 |

第一轮查到记录编号，第二轮才取得数值。此时，Evaluator 就能提出参数完整的求和请求。每次执行前，Python 都会检查该请求能否执行。

## 三问如何协作

```mermaid
flowchart TD
    P["Planner"] --> C["Python 准入检查"]
    C --> R["Runtime"]
    R --> E["Evaluator"]
    E -->|提出补查| D["Python 准入检查"]
    D -->|获准执行| R
    D -->|没有可执行步骤| A["Answer"]
    E -->|证据充分或无法补查| A
```

- **Planner 负责规划。** 理解用户意图，从当前允许使用的能力中选择调用。
- **Evaluator 负责评估。** 根据实际参数、输出、执行状态和业务质量规则判断证据是否充分。需要补查时，把调用写入 [`additional_steps`](docs/CONTRACTS.md#5-default-planner-and-evaluator-json-contracts)。只在理由里写“需要补查”不会触发执行。
- **Answer 负责回答。** 根据已取得的证据回答问题，并说明还有哪些信息缺失。

默认的 `Agent` 用同一个模型承担三种职责，简单问题也走完整流程。上面的示例共调用模型 **5 次**，包括 1 次规划、3 次评估和 1 次回答。Python 负责准入、去重、分配步骤编号和控制预算。默认最多允许 3 轮补查，阶段失败或预算耗尽可能中断流程。

## 接入自己的业务

安装后可在仓库根目录运行以下代码。它展示了[单文件模板](examples/basic_demo.py)中需要按业务替换的部分。

```python
from examples.basic_demo import DemoModel, find_records, read_record, total
from tricall_harness import Agent

agent = Agent(
    model=DemoModel(),
    domain_prompt="Use only the supplied records.",
    planner_prompt="Find the record key before reading an unknown record.",
    evaluator_prompt="For a sum, require the matching record and the total skill result.",
    answer_prompt="Include the record key and the result.",
    retrievers=[find_records],
    tools=[read_record],
    skills=[total],
    trace_level="minimal",
)
result = agent.run("What is the sum for the record labeled sample?")
print(result.answer, result.stop_reason)
print(result.report())
```

1. **接入模型。** 把 `DemoModel()` 换成本地或云端[模型适配器](docs/CONTRACTS.md#2-phase-ports-prompts-and-model-adapter)。示例模型只能回放这段对话。
2. **注册能力。** 用 Retriever 检索资料，用 Tool 执行操作，用 Skill 封装专业计算或业务流程。三个列表按需填写，框架通过函数名、参数和文档字符串生成能力目录。列表中的函数必须公开且只读。私有能力或写操作请用 [`registry=`](docs/CONTRACTS.md#3-run-inputs-scope-and-side-effect-gates) 显式注册。
3. **定义完成标准。** 用 `domain_prompt` 写共用规则，用三个阶段的提示词分别说明如何选能力、需要哪些证据、怎样回答。数据、业务算法、质量标准和权限由你的应用管理。

只有 `model` 必填。独立开发时，[安装 wheel](docs/INSTALLATION.md) 并将模板复制到自己的项目中。wheel 已包含框架提示词，上面代码中的 `examples` 需要从源码目录导入。要自定义阶段实现，可以直接使用 [`TriCallHarness`](docs/ARCHITECTURE.md)。

## 如何判断一次运行的结果

| 查看什么 | 能看出什么 |
| --- | --- |
| `result.steps` | 实际执行的步骤、参数、状态和输出。即使调用完成，业务结果仍可能是失败。 |
| `result.sufficient`、`result.stop_reason` | 流程为什么停止。Evaluator 可能误判，仍需对照执行结果检查答案。 |
| `result.report()`、`result.metrics.to_dict()` | 各阶段耗时、模型调用次数、Token 统计覆盖情况和重试次数。示例里的 `?` 表示模型没有报告用量。 |

- **预算与上下文。** [调用次数、Token 和时间上限](docs/CONTRACTS.md#7-runtime-outcomes-retries-and-effects)按需开启。预算耗尽时，`answer` 可能为空。[上下文限制](docs/CONTRACTS.md#9-history-and-bounded-model-context)影响模型看到的内容，应用仍保留原始执行结果。
- **写操作。** 函数在宿主进程中顺序执行。写操作须声明 `read_only=False`，具备可见的权限范围，并由应用开启 `allow_side_effects=True`。用户身份和资源授权由应用检查。框架不会自动重试或回滚写操作。
- **数据留存。** [执行追踪](docs/OBSERVABILITY.md)默认为 `full`，可能保留提示词和业务数据。模板使用 `minimal`。关闭追踪后，返回结果仍包含业务数据。

## 示例与验证

| 从这里开始 | 可以验证什么 |
| --- | --- |
| [零售库存](examples/retail_inventory/README.md) | 用固定的合成数据检查缺货风险计算，以及库存过期、销量缺失时的处理。 |
| [Excel Agent](examples/excel_agent/README.md) | 检查指定工作簿，按授权保存带版本的副本。需单独安装 Excel 依赖。 |
| [独立接入测试](docs/EXTERNAL_TESTING.zh-CN.md) | 在干净环境里安装包，在仓库外搭建自己的小应用。 |

运行 `python -m examples.retail_inventory.evaluate` 可离线检查评测流程。[真实模型评测](examples/retail_inventory/EVALUATION.md)分别记录证据覆盖、评估判断和回答质量。一次 [Excel 测试](examples/excel_agent/EVALUATION.md)中，Evaluator 接受了引用错误列的公式。随后保持提示词不变，在新会话中复测成功。这些结果不足以证明框架在准确率、成本或延迟上具有普遍优势。

使用在线模型时，在当前终端中设置 `TRICALL_API_KEY`、`TRICALL_BASE_URL` 和 `TRICALL_MODEL`，然后运行 `python examples/live_openai_compatible.py`。仓库中的 `.env.example` 仅作配置参考，示例不会自动加载 `.env` 文件。可选适配器使用 HTTPS Chat Completions 接口，为 Planner 和 Evaluator 请求 JSON 对象。在线调用会向服务商发送提示词和选定的执行证据，可能产生费用。

[安装与验证记录](docs/INSTALLATION.md#7-verified-environments-and-limits) · [贡献说明](CONTRIBUTING.md) · [开发规范](AGENTS.md) · [安全说明](SECURITY.md) · [MIT 许可证](LICENSE)
