# GeneFunctionExplorer

> 基因功能注释 · 序列获取 · 结构域验证 —— 一个在本地运行的生物信息学 Web 工具

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](#贡献)
[![CI](https://github.com/bioinformatic-rookie/GeneFunctionExplorer/actions/workflows/ci.yml/badge.svg)](https://github.com/bioinformatic-rookie/GeneFunctionExplorer/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-v1.4-0062a3)](CHANGELOG.md)

![GeneFunctionExplorer 首页](docs/screenshots/01-home.png)

## 简介

GeneFunctionExplorer 面向基因功能研究：只需给出「基因组版本 + 基因 ID 列表」，即可批量获取
Ensembl canonical 转录本的 Pfam / PANTHER 注释、cDNA 与蛋白长度，汇总为可筛选、排序、分页的表格，
并导出 Excel 与 Protein / CDS FASTA。勾选基因后，还可提交 InterProScan 做结构域验证
（EBI 不可用时自动回退到 Ensembl 预计算注释）。

## 目录

- [主要功能](#主要功能)
- [界面预览](#界面预览)
- [快速开始](#快速开始)
- [使用流程](#使用流程)
- [结果字段与导出](#结果字段与导出)
- [结构域验证](#结构域验证)
- [项目结构](#项目结构)
- [部署到服务器](#部署到服务器)
- [测试](#测试)
- [常见问题](#常见问题)
- [文档与手册](#文档与手册)
- [贡献](#贡献)
- [更新日志](CHANGELOG.md)
- [许可](#许可)

## 主要功能

- **中英文切换**：右上角一键切换界面语言（中文 / English），面向全球用户。
- **基因 ID 示例**：选择基因组后，查询框自动展示该基因组对应的基因 ID 示例（如 `TRIDC3AG060410`），
  无需再猜 ID 样式。
- **物种树选择**：基因组版本按「分类（脊椎动物 / 植物 / 真菌 / 后生动物 / 原生生物 / 细菌）→ 物种」
  树状下拉选择，内置搜索，也可手动输入物种名。
- **基因注释**：按 symbol 或 Ensembl 基因 ID 查找，取 `is_canonical == 1` 的转录本，抓取
  Pfam / PANTHER 注释与 cDNA / 蛋白长度。
- **批量并发 + 断点续传**：并发处理并自动限速，大幅提升大批量查询速度；任务与结果持久化到本地，
  支持暂停 / 继续 / 中断、工作日志，关电脑后重新打开可继续。
- **实时测速 + ETA**：运行时显示平均每基因耗时、基因/分钟速率与剩余时间预估。
- **归类总结**：完成后自动按 Pfam / PANTHER 归类整理，可导出归类总结 Excel。
- **知识注释**：对接 UniProt / InterPro / NCBI / Europe PMC，汇总结构域功能、介绍与参考文献，可导出文本。
- **自动重试 + 技术报告**：完成后自动识别失败基因，**只重试失败基因**（每个最多 5 次，成功结果保留）；
  超限后提示人工查找，并生成可导出的技术报告。
- **桌面快捷方式**：一键创建带自定义图标的桌面快捷方式，双击即可启动。
- **可筛选表格**：全局搜索、Pfam / PANTHER 下拉筛选、cDNA / Protein 长度数值排序、
  分页（每页 20 行）、多选勾选、失败原因鼠标悬停查看。
- **导出**：Excel（.xlsx，单 sheet，表头加粗带背景色、列宽自适应）、Protein / CDS FASTA
  （序列每 60 字符换行）。
- **导出文件按提交时间命名**：文件名 = 任务提交时间 `YYYYMMDDHHMM`，如
  `202611302337.xlsx`、`202611302337_protein.fasta`、`202611302337_cds.fasta`。
- **结构域验证**：勾选基因后提交蛋白质序列到 InterProScan，进度轮询（排队中 → 运行中 → 完成），
  结果回填为可搜索表格，可导出验证结果 Excel；EBI 不可用时自动回退为 Ensembl 预计算的 InterPro 注释。
- **学术数据站风格界面**：顶部导航与面包屑、工具介绍、工作流程、使用说明与常见问题、页脚。
- **容错**：单个基因失败只记录错误、不阻塞整体；超时 / 5xx 自动重试 1 次；输入为空前端拦截。

## 界面预览

| 物种树下拉 | 结果表格 | 结构域验证 |
|:---:|:---:|:---:|
| ![物种选择](docs/screenshots/02-species.png) | ![结果](docs/screenshots/03-results.png) | ![结构域验证](docs/screenshots/04-interpro.png) |

> 更多截图见 [docs/screenshots](docs/screenshots/)；完整图文手册：[docs/使用手册.docx](docs/使用手册.docx)。

## 快速开始

### 环境要求

- Python 3.10+（建议 3.12）
- 可访问互联网（Ensembl REST API、EBI InterProScan）
- 现代浏览器（Chrome / Edge / Firefox）

### 方式一：Windows 一键启动

1. 下载或克隆本仓库（或解压发布包）
2. 进入 `GeneFunctionExplorer` 文件夹
3. 双击 **`start.bat`** —— 首次运行会自动创建 `.venv`、安装依赖并启动服务
4. 启动后会自动在浏览器打开 **http://127.0.0.1:5000**（如需关闭自动打开，设置环境变量 `GFE_OPEN_BROWSER=0`）

**创建桌面快捷方式（可选）**：在项目目录运行

```powershell
powershell -ExecutionPolicy Bypass -File .\create_desktop_shortcut.ps1
```

桌面上会出现带自定义图标的 `GeneFunctionExplorer` 快捷方式，双击即可启动。

### 方式二：命令行（Windows / macOS / Linux）

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

然后打开 **http://127.0.0.1:5000**。

### 方式三：Docker

```bash
docker build -t gene-function-explorer .
docker run -d --name gfe -p 8000:8000 --restart unless-stopped gene-function-explorer
```

打开 **http://localhost:8000**。

## 使用流程

1. **选择基因组版本**：点开下拉，按分类选择物种并搜索（如「植物 → triticum」）；
   也可以点面板底部「手动输入」直接填 Ensembl 物种名。
2. **输入基因 ID**：每行一个 gene symbol 或 Ensembl 基因 ID（如 `BRCA2`、`ENSG00000139618`、
   `TRIDC5AG031180`）；也可拖拽 / 选择 `.txt` / `.csv` 文件回填。
3. **获取序列（可选）**：默认关闭；仅需功能注释时保持关闭。勾选后额外抓取 Protein 与 CDS 序列，
   才可导出 FASTA 或提交结构域验证。
4. **提交**：等待进度完成后结果表格出现（右上角显示任务提交时间）。
5. **筛选与导出**：勾选基因后可导出 Excel / Protein FASTA / CDS FASTA（文件名自动使用任务提交时间）。
6. **结构域验证**：填写真实邮箱后点击「提交结构域验证」；底部区域展示进度与结果，可搜索、可导出 Excel。
7. **归类总结**：运行完成后自动按 Pfam / PANTHER 归类整理，可导出归类总结 Excel。
8. **知识注释**：点击「生成知识注释」，查询 UniProt / InterPro / NCBI 的结构域功能、描述与文献，可导出文本。

## 结果字段与导出

| 列序 | 列名 | 内容 |
|------|------|------|
| 1 | Gene ID | 用户输入的基因 ID / symbol |
| 2 | Transcript ID | canonical 转录本 ID |
| 3 | Pfam | 所有 Pfam 注释（多条以 `; ` 分隔，无注释填 `-`） |
| 4 | PANTHER | 所有 PANTHER 注释（多条以 `; ` 分隔，无注释填 `-`） |
| 5 | cDNA length (bp) | 转录本 / cDNA 长度 |
| 6 | Protein length (aa) | 蛋白长度 |

> 内部额外保留 `error` 列，仅当基因失败时记录原因，成功时为空；页面中以红点 + hover 提示呈现，不写入 Excel。

导出文件命名（任务提交时间 `YYYYMMDDHHMM`）：

| 导出 | 文件名示例 |
|------|-----------|
| 注释 Excel | `202612010123.xlsx` |
| Protein FASTA | `202612010123_protein.fasta` |
| CDS FASTA | `202612010123_cds.fasta` |
| 结构域验证 Excel | `202612010123_interpro.xlsx` |

FASTA 序列头统一为 `>gene_id|transcript_id`，序列每 60 字符换行。

## 结构域验证

- 在结果表中勾选基因 → 填写**真实邮箱** → 点击「提交结构域验证」。
- 提交后会**秒级**展示 Ensembl 预计算的结构域注释（避免干等），同时把蛋白序列提交到 InterProScan；
  InterProScan 完成后自动替换为验证结果。
- 真实邮箱是必须的：`example.com`、`example.org` 等保留测试域名会被 EBI 直接拒绝。
- InterProScan 是 EBI 的公共共享服务，任务可能排队数分钟到数十分钟；页面会持续轮询状态。
- EBI 暂不可用时自动回退为 Ensembl 预计算注释，仍可查看与导出结果。

> 数据来源：[Ensembl REST API](https://rest.ensembl.org/) 与 [InterProScan（EBI）](https://www.ebi.ac.uk/interpro/)。
> 大量基因（>1000）建议分批提交；超时 / 5xx 自动重试 1 次。

## 知识注释与归类总结

- **归类总结**（运行完成后自动生成）：按 Pfam / PANTHER 分组，列出 accession、名称、基因数、基因列表；
  另含未注释基因与失败基因；可导出 `{时间}_summary.xlsx`。
- **知识注释**（点击「生成知识注释」）：把结果里的 Pfam / PANTHER 注释（如 `PF05834 Lycopene_cycl`）
  送到 InterPro 条目 API，查询结构域名称、类型、描述与文献；UniProt / NCBI Gene / Europe PMC
  有记录时一并补充；汇总为表格 + 知识性总结，可导出 `{时间}_knowledge.txt`。
- 即使 UniProt / NCBI 没有小麦 `TRIDC…` 基因的记录，也能通过 Pfam → InterPro 获得结构域知识
  （例如 `PF05834` → Lycopene cyclase protein）。
- InterPro 请求临时失败时**不会缓存失败结果**，会自动重试 3 次；仍失败则回退显示结果里的 Pfam 名称。
- 实时测速：运行中显示平均每基因耗时、基因/分钟速率与预计剩余时间（ETA）。

## 项目结构

```text
GeneFunctionExplorer/
├── app.py                    # 后端全部逻辑 + 路由
├── wsgi.py                   # WSGI 入口（gunicorn 使用）
├── gunicorn.conf.py          # gunicorn 生产配置
├── Dockerfile / .dockerignore / docker-compose.yml
├── deploy/
│   ├── nginx.conf                    # 反向代理示例
│   └── gene-function-explorer.service # systemd 服务示例
├── requirements.txt          # 依赖清单
├── start.bat                 # Windows 一键启动
├── create_desktop_shortcut.ps1 # 创建桌面快捷方式（含图标）
├── test_local.py             # 联网端到端测试脚本
├── tests/
│   └── test_smoke.py         # 离线冒烟测试（CI 使用）
├── .github/
│   └── workflows/ci.yml      # GitHub Actions CI
├── templates/index.html      # 单页前端
├── static/
│   ├── style.css             # 主题样式
│   ├── app.js                # 前端交互逻辑
│   ├── icon.png / icon.ico   # 应用图标
├── examples/sample_genes.txt # 测试示例：BRCA2 / TP53 / EGFR
├── data/                     # 运行时任务数据（断点续传/离线缓存，gitignored）
├── CHANGELOG.md              # 更新日志
├── CONTRIBUTING.md           # 贡献指南
├── LICENSE                   # MIT 许可
└── docs/
    ├── 使用手册.docx          # 用户手册（含截图）
    ├── README.md             # 手册/截图生成说明
    ├── screenshots/          # 界面截图
    ├── build_manual.py       # 手册生成脚本
    ├── make_icon.py          # 应用图标生成脚本
    ├── make_screenshots.mjs  # 截图自动化脚本
    └── requirements-docs.txt # 生成手册所需依赖
```

## 部署到服务器

| 方案 | 说明 |
|------|------|
| Docker（推荐） | `docker compose up -d --build`，访问 `http://<服务器IP>:8000` |
| 云服务器 + gunicorn + systemd | 安装依赖后使用 `deploy/gene-function-explorer.service` |
| PaaS（Render / Railway / Fly.io） | 启动命令：`gunicorn -c gunicorn.conf.py wsgi:app` |

生产注意事项：

- **单进程约束**：`JOB_STORE` 在进程内存里，`gunicorn.conf.py` 固定 `workers=1` + 多线程。
  不要改成多 worker / 多实例，否则「提交任务」与「轮询进度」可能命中不同进程而 404。
- **访问控制**：本工具无登录，公开部署前建议在 nginx 加 `auth_basic`（见 `deploy/nginx.conf`）
  或放在内网 / VPN。
- **EBI 公平使用**：InterProScan 有公共限流，共享 IP 可能被临时封锁。
- **数据与持久化**：任务与结果会写入本地 `data/jobs/`（用于断点续传 / 离线缓存），进程重启后可恢复；
  多实例部署需要共享存储，或把 `JOB_STORE` 换成 Redis。
- **水平扩展**：若需多实例，要把 `JOB_STORE` 换成 Redis，并把 InterPro 轮询改为独立 worker。

## 测试

### 离线冒烟测试（GitHub Actions 自动运行）

```bash
python -m unittest discover -s tests -v
```

覆盖：健康检查、首页渲染、物种分类列表、物种示例、任务列表/控制 404、手册下载、邮箱校验、
基因列表解析、InterPro TSV 解析、测速/归类总结等（共 18 项，不依赖外网）。

### 联网端到端测试

先启动 `python app.py`，再运行：

```bash
python test_local.py            # 默认不跑 InterProScan（耗时）
python test_local.py --interpro --email you@yourlab.org   # 额外提交 InterProScan
```

期望：BRCA2 / TP53 / EGFR 三个基因全部成功，返回 canonical 转录本、Pfam/PANTHER 与长度，
Excel 列序正确，两个 FASTA 各 3 条序列。

## 常见问题

- **没有 Python / 双击 start.bat 提示 Setup failed？** 先安装 Python 3.10+，安装时勾选
  “Add Python to PATH”，然后重新双击。
- **浏览器打不开 http://127.0.0.1:5000？** 确认命令行窗口仍在运行；`127.0.0.1` 只在本机有效，
  别的电脑访问要用运行机器的局域网 IP（并让服务监听 `0.0.0.0`）。
- **结构域验证提示需要真实邮箱？** EBI 会拒绝 `example.com` 等测试域名，请填写真实邮箱。
- **为什么一直显示「排队中」？** InterProScan 是 EBI 公共共享服务，高峰排队可达数十分钟；
  期间已先显示 Ensembl 预计算注释，完成后自动替换。
- **任务数据会保存吗？** 会。任务与结果保存在本地 `data/jobs/`，关闭后重新打开可在「已保存的任务」中继续；
  删除该目录即清空所有任务。
- **如何切换界面语言？** 右上角「EN / 中文」按钮一键切换。
- **选完基因组后不知道基因 ID 样式？** 查询框会自动展示该基因组的示例 ID，照着格式填即可。
- **如何暂停 / 继续 / 中断任务？** 运行中结果区上方有「暂停 / 中断」按钮；暂停后可「继续」，
  中断会保留已完成结果并可导出。
- **大批量查询太慢？** v1.2 起并发处理并自动限速，1450 个基因通常在数分钟内完成，且支持断点续传。
- **知识注释对小麦 TRIDC 基因为什么也有结果？** 知识注释先用结果里的 Pfam / PANTHER 注释 →
  InterPro 条目 API 查询结构域名称、描述与文献；UniProt / NCBI 没有该基因时仍能显示结构域知识。
- **失败的基因会重试几次？** 只重试失败基因（成功结果保留），每个基因最多 5 次；运行时提示
  「正在重试失败的基因」；5 次仍失败会提示人工查找并写入技术报告。
- **双击桌面图标会打开浏览器吗？** 会。启动后自动打开 http://127.0.0.1:5000；
  可用环境变量 `GFE_OPEN_BROWSER=0` 关闭。

## 文档与手册

- 图文使用手册：[docs/使用手册.docx](docs/使用手册.docx)（含 5 张界面截图；运行后也可通过
  `http://127.0.0.1:5000/manual` 下载）
- 截图目录：[docs/screenshots](docs/screenshots/)
- 重新生成手册：`pip install -r docs/requirements-docs.txt` 后执行 `python docs/build_manual.py`
- 重新截取界面：服务启动后执行 `node docs/make_screenshots.mjs`（默认使用 Windows 版 Edge，
  可用 `EDGE_PATH`、`APP_URL` 环境变量覆盖）

## 贡献

欢迎提交 Issue 与 Pull Request：

1. Fork 本仓库并创建分支（如 `feature/your-feature`）
2. 修改代码并确保 `python -m unittest discover -s tests -v` 通过
3. 提交 PR，描述改动内容与验证方式

如新增功能涉及 Ensembl / InterPro 调用，请保持「单基因失败不阻塞整体」的容错约定，
并在 `tests/` 中补充不依赖外网的测试。

## 许可

本项目采用 MIT License，详见 [LICENSE](LICENSE)。

> 数据来自 Ensembl 与 InterPro/EBI 公共接口，使用时应遵守其使用条款与公平使用政策；本工具仅供科研参考。
