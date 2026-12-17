# 更新日志

## v1.4 — 2026-12-18

- **修复知识注释**：改用结果里的 Pfam / PANTHER 注释 → InterPro 条目 API 查询结构域名称、类型、描述与文献；
  小麦 TRIDC 基因（UniProt/NCBI 无记录）也能获得结构域知识注释与参考文献。
- **只重试失败基因**：每个失败基因最多尝试 5 次，成功结果保留；运行中提示「正在重试失败的基因（第 N 次，X 个）」；
  5 次仍失败时标记 `manual_genes` 并提示用户人工查找。
- **双击图标自动打开浏览器**：启动后自动打开 http://127.0.0.1:5000（可用 GFE_OPEN_BROWSER=0 关闭）。
- InterPro metadata 解析增强：支持 name 为对象、description 为对象数组、literature 字典、wikipedia 摘要。
- 修复 InterPro 临时失败被永久缓存的问题：失败不缓存、重试 3 次；InterPro 不可用时用结果里的 Pfam 名称回退显示。
- 文档同步：README、页面内「使用说明与常见问题」/简介、使用手册 DOCX 更新到 v1.4
  （新增「知识注释与归类总结」「断点续传、任务控制与失败重试」章节与 FAQ）。

## v1.3 — 2026-12-18

- **实时测速 + ETA**：显示平均每基因耗时、基因/分钟速率与预计剩余时间。
- **基因 ID 示例更完善**：常见物种内置示例，未收录物种自动从 Ensembl 动态取一个示例基因 ID。
- **批量提速**：线程级 Session 连接复用 + 并发提升到 12 + 全局限速 14 req/s。
- **自动归类总结**：运行完成后自动按 Pfam / PANTHER 归类整理，可导出归类总结 Excel。
- **知识注释**：对接 UniProt、InterPro、NCBI Gene、Europe PMC，汇总结构域功能、介绍与参考文献，可导出文本。
- **自动重试 + 技术报告**：完成后自动识别失败基因并重试 1 次；生成可导出技术报告（含失败明细、耗时、日志）。
- **桌面快捷方式 + 应用图标**：`static/icon.png/.ico` + `create_desktop_shortcut.ps1`。
- 新接口：`/api/summary/<id>`、`/api/export/summary/excel`、`/api/report/<id>`、`/api/knowledge/<id>`、`/api/export/knowledge/text`。

## v1.2 — 2026-12-17

- **国际化**：右上角新增中 / 英文切换，界面与主要提示双语。
- **基因 ID 示例**：选择基因组后，查询框自动展示该基因组对应的基因 ID 示例（如 `TRIDC3AG060410`）。
- **批量提速**：并发查询（ThreadPoolExecutor + 全局限速），1450 个基因不再需要数小时。
- **断点续传 / 离线缓存**：任务与结果持久化到本地 `data/jobs/`，重启后可继续。
- **任务控制**：支持暂停 / 继续 / 中断，中断后保留并导出已完成结果。
- **工作日志**：每个任务记录 `.log` 日志。
- 新增接口：`/api/species/example`、`/api/jobs`、`/api/job/<id>/pause|resume|cancel|log`。

## v1.1 — 2026-12-01

- 新增**物种树下拉**：按 6 大分类（脊椎动物 / 植物 / 真菌 / 后生动物 / 原生生物 / 细菌）选择基因组，
  支持搜索与手动输入；修复点击分类标签后下拉面板被误关的问题。
- 导出文件按**任务提交时间** `YYYYMMDDHHMM` 命名（注释 Excel、Protein/CDS FASTA、结构域验证 Excel）。
- 修复 **InterProScan 结构域验证**：
  - 校验真实邮箱（`example.com` 等测试域名会被 EBI 拒绝）；
  - 修复 `/status` 纯文本返回被按 JSON 解析导致的 406；
  - 处理 `/result` 在任务未完成时的 400 `not_ready`；
  - 新增 Ensembl 预计算结构域秒级预览与不可用时的自动回退。
- **界面重构**为学术数据站风格（参考 InterPro）：深蓝导航、面包屑、工作流程、使用说明与常见问题、页脚。
- 新增带 5 张截图的 DOCX 使用手册（`/manual` 下载）。
- 新增离线冒烟测试与 GitHub Actions CI、`LICENSE`、`.gitignore`、`.gitattributes`。

## v1.0 — 2026-11-30

- 初始版本：基因注释（Pfam / PANTHER、cDNA 与蛋白长度）、序列获取（Protein / CDS）、
  Excel / FASTA 导出、InterProScan 结构域验证、可筛选 / 排序 / 分页的结果表格。
