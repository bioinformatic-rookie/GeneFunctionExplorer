# docs

本目录包含使用手册、界面截图，以及生成它们的脚本。

| 文件 | 说明 |
|------|------|
| `使用手册.docx` | 图文用户手册（可在运行后的 `/manual` 下载） |
| `screenshots/` | 界面截图（01 首页、02 物种选择、03 结果、04 结构域验证、05 常见问题） |
| `build_manual.py` | 用 python-docx 生成 `使用手册.docx` |
| `make_screenshots.mjs` | 用 Edge headless + CDP 自动截取界面截图 |
| `requirements-docs.txt` | 生成手册所需的额外依赖（python-docx） |

## 重新生成手册

```bash
pip install -r docs/requirements-docs.txt
python docs/build_manual.py
```

脚本会读取 `docs/screenshots/*.png` 并生成 `docs/使用手册.docx`。

## 重新截取界面

需要先启动服务（`python app.py`，监听 `127.0.0.1:5000`），并安装 Node.js（需要全局 WebSocket，
Node 22+ 推荐）。脚本默认使用 Windows 版 Microsoft Edge：

```bash
node docs/make_screenshots.mjs
```

可用环境变量覆盖默认值：

- `EDGE_PATH`：浏览器可执行文件路径
- `APP_URL`：应用地址（默认 `http://127.0.0.1:5000/`）
- `CDP_PORT`：远程调试端口（默认 `9333`）

> 脚本会真实查询 BRCA2 / TP53 / EGFR 三个基因，需联网且约需 30–60 秒。
