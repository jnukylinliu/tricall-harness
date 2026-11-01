# 将 TriCall Harness 项目发布到 GitHub

本文件适用于**已经创建好空的 GitHub 仓库**、希望先上传独立新项目的情况。

## 1. 解压项目

将 `tricall-harness.zip` 解压到你想存放源码的位置，例如：

```text
D:\Projects\tricall-harness\
```

项目目录中应直接看到 `README.md`、`pyproject.toml`、`src/`、`tests/` 等。不要把 `tricall-harness` 再套进另一层同名目录后误把外层当成 Git 根目录。

## 2. 本地验证（Windows PowerShell）

```powershell
cd D:\Projects\tricall-harness
py -3 -m pip install -e .
py -3 examples\basic_demo.py
py -3 -m unittest discover -s tests -v
```

若环境中有多个 Python 版本，可用 `py -0p` 查看；需要 Python 3.10 及以上。离线演示不需要配置模型 API Key。

## 3. 推送空仓库（PowerShell / Git）

确认你在 `tricall-harness` 项目根目录。仓库创建时如果没有勾选 README/License，通常可以直接执行：

```powershell
git init
git branch -M main
git add .
git commit -m "Initial TriCall Harness scaffold"
git remote add origin https://github.com/YOUR_USERNAME/tricall-harness.git
git push -u origin main
```

把 `YOUR_USERNAME` 替换为你的 GitHub 用户名，并以**GitHub 仓库页面提供的实际 HTTPS 地址**为准。如果仓库最终名字是 `TriCall-Harness`，远程 URL 就要使用它的实际仓库路径。

如果你已经在本地 `git clone` 了对应空仓库，也可以先把这里的文件复制到克隆目录，然后从 `git add .` 开始提交；不要在现有克隆里再次执行 `git init`。

## 4. 发布注意事项

- 只提交这个独立项目的代码，不要把 SentimentX 的目录或 Git 历史合并进来。
- `.env`、密钥和真实数据不能提交。`.gitignore` 已提供默认忽略规则，但仍应检查 `git status` 和 `git diff --cached`。
- `LICENSE` 目前使用 MIT 许可证，**请在正式公开前确认它符合你的授权意图**；必要时修改或替换。
- GitHub 项目名称固定为 **TriCall Harness**。`git push` 不需要每次更改版本，也不需要立刻创建 Release。
- GitHub Actions 会在推送和 Pull Request 时运行 Python 安装、单元测试和离线示例。
