# TriCall Harness：Git 检查、提交与可选发布

本指南适用于维护独立的 TriCall Harness 仓库。已有仓库应沿用现有 Git 历史与远程配置。以下提交和推送命令供维护者决定提交时执行；安装或测试通过本身不触发发布。

## 1. 先确认实际项目与 Git 状态

在项目根目录执行：

```powershell
git status --short
git log -1 --oneline
git diff --stat
```

如果当前 PowerShell 不在项目目录，可使用 Git 的目录参数，例如：

```powershell
git -C "D:\Projects\tricall-harness" status --short
```

把示例路径替换为你的实际项目路径。工作区中的修改和新增文件可能尚未提交，不能仅根据当前 HEAD 推断它们已经在远端。

## 2. 本地验证

先切换到项目根目录，把下面的示例路径替换为实际项目路径。上一节的 `git -C` 只为那一次 Git 命令指定目录，不会改变 PowerShell 的当前目录。随后使用同一个 Python 3.10 或更新版本的解释器安装和运行：

```powershell
Set-Location -LiteralPath "D:\Projects\tricall-harness"
python -m pip install -e .
python -m pip install -r examples\excel_agent\requirements.txt
python -m unittest discover -s tests -v
python examples\basic_demo.py
```

Excel requirements 是完整 125 项测试所需的 Example 依赖。Core 和 Retail 的离线路径不要求模型 API Key。文档修改主要核对链接、命令和接口；行为、Prompt 或打包修改应执行与风险对应的验证，具体见 [开发说明](../AGENTS.md) 和 [安装验收](INSTALLATION.md)。

## 3. 检查提交范围

运行工作区应被忽略：

```gitignore
excel_workspace/
```

该规则添加到现有 .gitignore，保留原有规则。运行目录与 examples/excel_agent/sample_data 中随示例分发的虚构工作簿用途不同：后者是测试和 Example 所需的版本化资源。

查看实际差异后，再按本次工作选择明确路径暂存。例如当前 Domain、接口和文档更新可以按需要选择：

```powershell
git add .gitignore MANIFEST.in src examples tests docs README.md README.zh-CN.md AGENTS.md CONTRIBUTING.md SECURITY.md CHANGELOG.md
git diff --cached --stat
git diff --cached
```

检查中应排除虚拟环境、缓存、生成的 dist/build、密钥、真实工作簿、私人业务文件和未脱敏 Trace。不要把私有 SentimentX 目录或 Git 历史并入独立仓库。

## 4. 在决定提交时执行

确认暂存内容符合本次修改范围后，维护者可使用与实际变更相符的提交说明，例如：

```powershell
git commit -m "feat: add domain integration, write opt-in and package acceptance docs"
```

若只是后续独立的文档修订，应使用对应的 docs 提交说明。版本号不随普通提交自动增加。

推送使用仓库已经配置的远程和目标分支，例如：

```powershell
git push origin main
```

实际分支和远程以你的项目配置为准。推送之后查看实际 CI 结果；本地通过不等于 CI 已通过。完整 CI 若执行当前 125 项测试，需要安装 Excel Example 依赖。本轮文档更新未重新读取或修改实际工作流配置。

## 5. GitHub 提交与包发行分开处理

项目采用根目录 [LICENSE](../LICENSE) 中的 MIT 许可。项目定位是 **A foundational design philosophy for general-purpose Agent Harnesses.**

当前包元数据版本为 0.1.0a1。向 GitHub 提交代码不要求同时创建 Release 或上传 PyPI。准备发行时，再核对版本、README、许可证元数据、构建结果和实际测试记录。

源码发行包应保留 [MANIFEST.in](../MANIFEST.in)，以包含测试所需的 Example 与虚构样例。普通安装和仓库外接入的操作步骤见 [Installation](INSTALLATION.md)。
