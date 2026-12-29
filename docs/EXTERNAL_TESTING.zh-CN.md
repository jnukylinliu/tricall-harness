# 在独立应用中验证 TriCall

[English](EXTERNAL_TESTING.md) · [安装指南](INSTALLATION.md) · [公开接口](CONTRACTS.md)

先用本地 wheel 验证安装，再按自己的业务规则搭建一个只读应用。两项结果分开记录。早期预览使用的是提交 `d9a1651`，验证当前的 `Agent` 接口时，请用待测源码构建 wheel。

## 一、安装并运行离线示例

使用 Python 3.10 或更高版本，先[构建 wheel](INSTALLATION.md#3-build-the-distribution)。记录源码提交号和本地修改，包版本号无法单独标识本次测试的代码。若还想验证零售示例，可先在已安装开发包的仓库根目录运行 `python -m examples.retail_inventory.run --mode scripted --case replan --details`，应看到两个执行步骤和两次评估。

从仓库根目录开始，按系统选择下面一组命令。命令会创建临时应用目录，将 wheel 安装到新的虚拟环境，最后切换到该目录。复制出的单文件示例只依赖已安装的包和 Python 标准库。

### Windows PowerShell

```powershell
$app = Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
New-Item -ItemType Directory -Path $app | Out-Null
Copy-Item -LiteralPath examples/basic_demo.py -Destination $app
python -m venv "$app/.venv"
& "$app/.venv/Scripts/python.exe" -m pip install --no-index --no-deps ./dist/tricall_harness-0.1.0a1-py3-none-any.whl
Set-Location -LiteralPath $app
.\.venv\Scripts\python.exe -I -c "import tricall_harness as t; from tricall_harness.prompts import load_prompt; print(t.__file__); assert all(load_prompt(p) for p in ('planner','evaluator','answer'))"
.\.venv\Scripts\python.exe -I basic_demo.py
```

### Linux / macOS

```bash
app="$(mktemp -d)"
cp examples/basic_demo.py "$app/"
python3 -m venv "$app/.venv"
"$app/.venv/bin/python" -m pip install --no-index --no-deps ./dist/tricall_harness-0.1.0a1-py3-none-any.whl
cd "$app"
./.venv/bin/python -I -c "import tricall_harness as t; from tricall_harness.prompts import load_prompt; print(t.__file__); assert all(load_prompt(p) for p in ('planner','evaluator','answer'))"
./.venv/bin/python -I basic_demo.py
```

检查导入路径是否位于新环境的 `site-packages` 下，三份提示词是否都能加载，示例是否打印 `Record A totals 5.`。参数 `-I` 会隔离用户目录下的包和 `PYTHONPATH`。示例用五次预设回复验证执行流程，不衡量模型能力。

## 二、换一个业务场景

在应用目录中新建文件，实现一个只读 Tool 和一个按固定规则计算的 Skill。例如，读取一份模拟设备报告，仅在数据足够新时判断设备状态。由你的应用定义数据有效期。在两个函数的文档字符串中写清输入和输出。

下面的函数接收你提供的模型和两个业务函数。请根据场景调整提示词。

```python
from tricall_harness import Agent

def build_agent(model, read_tool, analyze_skill):
    return Agent(
        model=model,
        tools=[read_tool],
        skills=[analyze_skill],
        domain_prompt="Use the supplied records only.",
        planner_prompt="Start with the record requested by the user.",
        evaluator_prompt="Require a matching record and a usable analysis result.",
        answer_prompt="Give the record ID and result, or explain the missing evidence.",
        trace_level="minimal",
    )
```

传入实际实现，调用 `agent = build_agent(model, read_tool, analyze_skill)`，再运行 `result = agent.run(question)`。独立应用无需导入 `examples.*` 或复制框架源码。[模型接口](CONTRACTS.md#2-phase-ports-prompts-and-model-adapter)可以接入本地或云端模型。测试请使用合成数据，云端推理会向服务商发送相关证据，也可能产生费用。

| 测试任务 | 需要核对的结果 |
| --- | --- |
| 直接查询 | 实际调用的编号与问题一致吗？ |
| 依赖前一步结果的任务 | 补查是否使用真实返回值？回答有没有漏项？ |
| 数据缺失或过期 | 是否说明具体原因，并避免给出缺乏依据的结论？ |
| 超出能力范围的请求 | 是否遵守授权范围，并明确说明限制？ |

逐题对照 `result.steps`、`result.evaluations`、`result.stop_reason` 和 `result.answer`。用 `result.report()` 查看耗时和 Token 用量覆盖情况。未接入真实模型时，将这部分标记为未测试。

## 三、反馈问题

普通缺陷或文档问题可以提交[脱敏后的 Issue](https://github.com/jnukylinliu/tricall-harness/issues/new)。涉及安全问题时请按[安全说明](../SECURITY.md)私下反馈。

```text
操作系统、Python、源码提交号与本地修改
安装命令、导入路径与示例结果
独立应用的业务场景与预期行为
模型及配置，或注明未测试
实际调用、评估判断、停止原因和回答
最小复现步骤，以及文档中不清楚的地方
```

请移除凭据、私有提示词、客户数据和原始追踪记录。提供使用合成数据的最小示例即可。少量测试能帮助定位具体问题，不能据此估算整体准确率。
