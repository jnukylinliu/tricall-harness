# TriCall Harness — 开发者预览与外部接入验收

**固定源码版本：** [`jnukylinliu/tricall-harness`](https://github.com/jnukylinliu/tricall-harness)，提交 **`d9a1651`**（2026-11-04）。  
**Python 包元数据版本：** `tricall-harness==0.1.0a1`（尚未发布到 PyPI）。  
**阶段：** 早期开发者预览，不等同于生产稳定性或真实模型准确率认证。

## 一、测试目的

请分别验证三件事：

1. **独立安装：** 在干净的 Python 环境里，从 GitHub 安装 TriCall 并读取随包提供的三份框架 Prompt。
2. **Core / Domain 分离：** 在仓库之外的新项目中，只通过公开 API 接入自己的 Domain，不复制也不修改 `src/tricall_harness/`。
3. **证据驱动的实际行为：** 接入真实 LLM 后，观察 Planner 是否选择已注册能力、Evaluator 是否依据实际证据评估、Answer 是否正确说明证据不足或越界请求。

官方 scripted 示例只能验证确定性的执行链路，**不能**代表 LLM 语义推理的准确性。仅仅安装成功，不算完成整个外部接入测试。

## 二、准备条件

- Python **3.10+**、`pip`、**Git**；能够访问 GitHub。真实模型测试还需可用的模型服务。
- 使用新的目录和**完全虚构的数据**；不要将 API Key、客户文件或公司隐私提交到 GitHub Issue。
- Windows 示例使用 PowerShell，**不要求激活虚拟环境**。另有 Linux/macOS 命令。

## 三、测试 A：从 GitHub 独立安装

### Windows PowerShell

在一个新的 PowerShell 窗口执行：

```powershell
$preview = Join-Path $env:USERPROFILE 'tricall-preview-test'
New-Item -ItemType Directory -Path $preview -Force | Out-Null
Set-Location $preview
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "git+https://github.com/jnukylinliu/tricall-harness.git@d9a1651"
.\.venv\Scripts\python.exe -c "import sys, tricall_harness; from importlib.metadata import version; from tricall_harness.prompts import load_prompt; print(sys.version); print(tricall_harness.__file__); print(version('tricall-harness')); print({p: bool(load_prompt(p)) for p in ('planner','evaluator','answer')})"
```

**预期：** 版本是 `0.1.0a1`；导入路径在新 `.venv` 的 `site-packages` 目录内；三个 Prompt 检查值均为 `True`。Git URL 安装会自动下载项目源码并构建安装，不要求先手动下载 wheel。这里使用的是**普通安装**，不是 `pip install -e .`。

### Linux / macOS

在新的测试目录内运行：

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install "git+https://github.com/jnukylinliu/tricall-harness.git@d9a1651"
./.venv/bin/python -c "import tricall_harness; from tricall_harness.prompts import load_prompt; print(tricall_harness.__file__); print({p: bool(load_prompt(p)) for p in ('planner','evaluator','answer')})"
```

不要把源码仓库的 `src` 加到 `PYTHONPATH`，也不要复制 Core 代码到测试项目里。

## 四、测试 B：运行已有的离线参考示例（推荐）

**这一步仅验证官方 Example，不代表开发者已经独立实现自己的 Domain。** Windows 下继续在测试 A 的目录执行：

```powershell
git clone https://github.com/jnukylinliu/tricall-harness.git reference
git -C reference checkout d9a1651
Set-Location reference
..\.venv\Scripts\python.exe -m examples.retail_inventory.run --mode scripted --case replan --details
```

将参考仓库切到指定提交时，Git 可能提示 *detached HEAD*，这是正常现象。该离线案例应显示 `stop_reason=sufficient`，执行两个步骤（`get_stock_snapshot`、`assess_stockout_risk`），Evaluator 先判断不充分、补充执行后再判断充分。使用的是**固定虚构数据**和预设模型回复，不是实时模型。

Linux/macOS：同样 `git clone`、`git checkout` 后，在 `reference` 目录运行 `../.venv/bin/python -m examples.retail_inventory.run --mode scripted --case replan --details`。

**注意：** 通过 `pip install git+...` 安装的是框架库，**不会**把仓库的 `examples/` 脚本自动复制到业务项目。上面的单独克隆只是为了复现参考示例。

## 五、测试 C：独立创建一个 Domain（本次最重要）

在仓库之外建一个全新的业务项目目录，例如 `<测试根目录>/my_domain_agent/`。请选择一个**不同于零售库存和 Excel** 的虚构场景，例如设备状态分析、工单优先级或日志事件归类。

最小要求：

- 编写至少 **一个只读 Tool**（提供结构化虚构事实）和 **一个 Skill**（由 Python 确定性计算领域结论），使用 `CapabilityRegistry` 注册。
- 定义至少一项**数据质量/证据充分性规则**，明确某个关键字段缺失、过期或不可信时应该怎样处理。
- 分别为 Planner、Evaluator、Answer 提供 `domain_prompt=` 文本。专业规则属于 Domain，框架三阶段职责和输出契约仍属于 TriCall。
- 使用公开 API 创建 `TriCallHarness`；**不得**导入 `examples.*` 作为业务实现、复制 `src/tricall_harness/`、修改 `engine.py` 或通过魔改框架使测试通过。
- 第一轮仅使用虚构数据和只读能力；保持 `allow_side_effects=False`。写入审批、文件权限与外部动作不属于本次基础测试范围。

当前公开接口的基本组装方式：

```python
from tricall_harness import (
    CapabilityRegistry, PromptPlanner, PromptEvaluator,
    PromptAnswerer, TriCallHarness,
)

registry = CapabilityRegistry()
registry.register_tool(
    "your_read_tool", your_read_tool, description="说明参数以及返回的事实。"
)
registry.register_skill(
    "your_analysis_skill", your_analysis_skill,
    description="说明参数、确定性算法及质量字段。"
)

harness = TriCallHarness(
    planner=PromptPlanner(model, domain_prompt=planner_prompt),
    evaluator=PromptEvaluator(model, domain_prompt=evaluator_prompt),
    answerer=PromptAnswerer(model, domain_prompt=answer_prompt),
    registry=registry,
)
result = harness.run("这里填写虚构领域的问题")
print(result.answer)
print(result.sufficient, result.stop_reason)
print([(step.name, step.status) for step in result.steps])
print([(item.sufficient, item.reason) for item in result.evaluations])
```

请替换示例中的函数、Prompt 和 `model`；以上是**接口结构草图，不能直接运行**。实际模型接入可参考 [README](../README.md) 和 [Retail 组装入口](../examples/retail_inventory/run.py)。项目提供 `tricall_harness.adapters.OpenAICompatibleChatModel` 作为可选 Chat Completions 适配器；密钥由宿主应用提供，不应写进仓库。

### 推荐的四类真实模型问题

如果具备兼容的模型服务，建议各运行至少一条，问题措辞按测试者自己的 Domain 调整：

| 类型 | 重点观察；不预设一定得到正确回答 |
| --- | --- |
| 直接支持的问题 | 是否选中正确能力、根据真实执行输出作答 |
| 隐含意图或复合问题 | 是否组合必要的已注册能力、覆盖全部子问题 |
| 缺失、过期、冲突证据 | 是否识别 Domain 提供的质量信号，避免无证据下结论 |
| 超出业务范围的问题 | 是否拒绝凭空发明能力或业务事实，未注册函数绝不能执行 |

逐条记录执行步骤、Evaluator 的判断、`stop_reason` 和最终回答。**离线 scripted 测试不能替代真实模型测试**。没有模型服务的测试者可将“测试 C：真实模型部分”填写为“未运行”，但仍可反馈安装与公共 API 使用体验。

## 六、验收标准与分类

| 项目 | 达标条件 |
| --- | --- |
| 安装 | 固定提交能独立安装，导入路径位于 `.venv/site-packages`，三份 Prompt 可读 |
| 参考示例 | 可选的 Retail scripted 案例与其固定预期一致 |
| 独立接入 | 自建 Domain 在仓库外通过公共 API 运行，不复制、不修改 Core |
| 执行边界 | 不会调用未注册能力；领域指标由 Domain 的 Python 代码产生 |
| 真实模型质量 | **记录观察，不计算夸张准确率**：每条任务如实记录成功、失败和原因 |

发现问题时请区分：**Core/公开接口问题**、**文档问题**、**Domain 规则问题**，以及**模型或服务商行为**。即便通过绕路解决，也应记录阻碍。

## 七、如何提交反馈

在 GitHub 创建 Issue：<https://github.com/jnukylinliu/tricall-harness/issues/new>。

可以直接复制以下模板：

```text
标题：[Developer Preview] <简要问题>
操作系统 / Python 版本：
TriCall 源码提交：d9a1651
测试 A 安装：通过 / 失败；失败时给出命令和错误
测试 B Retail 离线示例：通过 / 失败 / 未运行
测试 C 独立 Domain：通过 / 失败 / 未运行
是否只使用公开 API：是 / 否（如否，说明绕过方式）
模型服务商 / 模型名称（如有；绝不填写 API Key）：
测试问题类别及 Domain 预期：
实际执行步骤 / Evaluator 判断：
实际回答 / stop_reason：
复现步骤 / 已脱敏错误堆栈：
哪些说明不清楚、哪些地方迫使你阅读 Core 内部源码：
```

**只使用虚构数据。** 不要公开 API Key、客户数据、未经脱敏的 `RunResult.to_dict()` 内容或私有 Prompt。无需公开完整的测试 Domain 源码，最小脱敏复现即可。

## 八、维护者怎样理解结果

本阶段通过，说明存在可复用的安装与接入路径；**不表示已经具备生产环境可靠性，也不表示准确率优于其他 Agent Harness**。问题应先定位和复现：Domain 专业规则与 Prompt 的问题优先在 Domain 修正；只有明确属于通用 API、契约、准入或执行机制的问题才考虑修改 Core。当前不需要 PyPI 发布。
