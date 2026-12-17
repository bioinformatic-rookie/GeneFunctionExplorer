# 更新日志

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
