# 贡献指南

欢迎提交 Issue 与 Pull Request！

## 开发环境

```bash
git clone https://github.com/<your-name>/GeneFunctionExplorer.git
cd GeneFunctionExplorer
python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py            # http://127.0.0.1:5000
```

## 分支与提交

1. Fork 本仓库并创建分支，如 `feature/your-feature`、`fix/issue-123`
2. 修改代码
3. 运行离线测试并确保通过：

```bash
python -m unittest discover -s tests -v
```

4. 提交 PR，说明改动内容、动机与验证方式（附截图更好）

## 约定

- 保持「单个基因失败不阻塞整体」的容错行为；新增外部请求时沿用现有重试 / 超时约定。
- 新增不依赖外网的单元测试放在 `tests/`；需要联网的端到端验证可扩展 `test_local.py`。
- 前端不引入构建链（纯 HTML + CSS + 原生 JS）。
- 不要提交 `.venv/`、`GeneFunctionExplorer.zip`、`__pycache__/` 等本机产物（已写入 `.gitignore`）。

## 报告问题

提交 Issue 时请说明：操作系统、Python 版本、复现步骤、期望结果与实际结果（可附截图或终端报错）。
