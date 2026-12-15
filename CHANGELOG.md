# 更新日志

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
