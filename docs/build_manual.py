# -*- coding: utf-8 -*-
"""生成 GeneFunctionExplorer 使用手册（DOCX，含截图）。"""

import os

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(HERE, "screenshots")
OUT = os.path.join(HERE, "使用手册.docx")

NAVY = RGBColor(0x0B, 0x3D, 0x63)
ACCENT = RGBColor(0x00, 0x62, 0xA3)
MUTED = RGBColor(0x5C, 0x6B, 0x7A)
INK = RGBColor(0x1F, 0x29, 0x33)
EA_FONT = "Microsoft YaHei"


def set_run_font(run, size=None, bold=None, color=None, eastasia=EA_FONT):
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    run.font.name = "Calibri"
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), eastasia)


def style_document(doc):
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), EA_FONT)
    normal.paragraph_format.line_spacing = 1.35
    normal.paragraph_format.space_after = Pt(4)

    h1 = doc.styles["Heading 1"]
    h1.font.name = "Calibri"
    h1.font.size = Pt(16)
    h1.font.bold = True
    h1.font.color.rgb = NAVY
    h1.paragraph_format.space_before = Pt(14)
    h1.paragraph_format.space_after = Pt(6)

    h2 = doc.styles["Heading 2"]
    h2.font.name = "Calibri"
    h2.font.size = Pt(12.5)
    h2.font.bold = True
    h2.font.color.rgb = ACCENT
    h2.paragraph_format.space_before = Pt(10)
    h2.paragraph_format.space_after = Pt(4)


def para(doc, text="", size=10.5, bold=False, color=None, align=None, space_after=4):
    p = doc.add_paragraph()
    run = p.add_run(text)
    set_run_font(run, size=size, bold=bold, color=color)
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    return p


def rich_para(doc, parts, size=10.5):
    """parts: list of (text, bold)"""
    p = doc.add_paragraph()
    for text, bold in parts:
        run = p.add_run(text)
        set_run_font(run, size=size, bold=bold)
    p.paragraph_format.space_after = Pt(4)
    return p


def bullets(doc, items):
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        run = p.add_run(item)
        set_run_font(run, size=10.5)
        p.paragraph_format.space_after = Pt(2)


def numbered(doc, items):
    for item in items:
        p = doc.add_paragraph(style="List Number")
        run = p.add_run(item)
        set_run_font(run, size=10.5)
        p.paragraph_format.space_after = Pt(2)


def picture(doc, name, width=6.0, caption=""):
    path = os.path.join(SHOTS, name)
    if not os.path.exists(path):
        para(doc, f"[缺少截图：{name}]", color=RGBColor(0xC6, 0x28, 0x28))
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(path, width=Inches(width))
    if caption:
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = cap.add_run(caption)
        set_run_font(run, size=9, color=MUTED)
        cap.paragraph_format.space_after = Pt(8)


def shade(cell, color):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    tcpr.append(shd)


def table(doc, headers, rows, widths=None):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        run = p.add_run(h)
        set_run_font(run, size=9.5, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
        shade(hdr[i], "0B3D63")
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            run = p.add_run(str(val))
            set_run_font(run, size=9.5)
    if widths:
        for i, w in enumerate(widths):
            for row in t.rows:
                row.cells[i].width = Cm(w)
    # 禁止单行跨页拆分，避免断行难看
    for row in t.rows:
        trpr = row._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:cantSplit"))
    return t


def footer(doc, text):
    section = doc.sections[0]
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(text)
    set_run_font(run, size=8.5, color=MUTED)


def build():
    doc = Document()
    style_document(doc)
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    footer(doc, "GeneFunctionExplorer 使用手册 · v1.1")

    # ---------------- 封面 ----------------
    para(doc, "", space_after=40)
    para(doc, "GeneFunctionExplorer", size=28, bold=True, color=NAVY, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    para(doc, "使用手册", size=20, bold=True, color=ACCENT, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=18)
    para(doc, "基因功能注释 · 序列获取 · 结构域验证", size=12, color=MUTED, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=30)
    para(doc, "版本 v1.1    2026-12-01", size=10.5, color=MUTED, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
    para(doc, "本地单机 Web 工具 · 数据来源 Ensembl / InterPro", size=10.5, color=MUTED, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=40)
    doc.add_page_break()

    # ---------------- 目录 ----------------
    doc.add_heading("目录", level=1)
    toc = [
        "1  工具简介",
        "2  运行环境与安装",
        "3  界面概览",
        "4  快速开始",
        "5  输入项说明",
        "6  结果表格字段",
        "7  导出文件",
        "8  结构域验证",
        "9  常见问题",
        "10  数据来源与引用",
        "11  版本记录",
    ]
    for item in toc:
        p = doc.add_paragraph()
        run = p.add_run(item)
        set_run_font(run, size=10.5, color=INK)
        p.paragraph_format.space_after = Pt(2)
    doc.add_page_break()

    # ---------------- 1 工具简介 ----------------
    doc.add_heading("1  工具简介", level=1)
    para(
        doc,
        "GeneFunctionExplorer 是一个面向基因功能研究的本地 Web 工具。输入基因组版本与基因列表后，"
        "工具会自动检索每个基因 canonical（主）转录本的 Pfam / PANTHER 结构域注释、cDNA 与蛋白长度，"
        "汇总为可筛选、可排序的表格，并支持导出 Excel 与 FASTA；勾选基因后还可提交 InterProScan 做结构域验证。",
    )
    para(doc, "主要功能：", bold=True, space_after=2)
    bullets(
        doc,
        [
            "物种树选择：按 6 大分类（脊椎动物、植物、真菌、后生动物、原生生物、细菌）选择基因组，支持搜索。",
            "功能注释：按 symbol 或 Ensembl 基因 ID 查找，生成 Pfam / PANTHER 注释与长度信息。",
            "序列获取：可选抓取 Protein 与 CDS 序列，导出两个 FASTA 文件。",
            "结构域验证：提交 InterProScan，展示结构域条目、类型、来源数据库与起止位置；EBI 不可用时自动回退。",
            "导出文件按任务提交时间命名，便于区分批次。",
        ],
    )
    para(doc, "技术栈：", bold=True, space_after=2)
    para(doc, "后端 Python 3.10+ / Flask；HTTP 客户端 requests；Excel 生成 openpyxl；前端纯 HTML + CSS + 原生 JavaScript。")

    # ---------------- 2 运行环境与安装 ----------------
    doc.add_heading("2  运行环境与安装", level=1)
    para(doc, "前置条件：", bold=True, space_after=2)
    bullets(
        doc,
        [
            "Python 3.10 及以上版本（建议 3.12）。",
            "可访问互联网：工具需要调用 Ensembl REST API 与 EBI InterProScan。",
            "现代浏览器（Chrome / Edge / Firefox）。",
        ],
    )
    doc.add_heading("2.1  Windows 一键启动", level=2)
    para(doc, "解压压缩包后，双击 start.bat。脚本会自动创建虚拟环境 .venv、安装依赖并启动服务，"
              "随后在浏览器打开 http://127.0.0.1:5000 即可。")
    doc.add_heading("2.2  命令行启动", level=2)
    para(doc, "在项目目录执行：")
    for line in [
        "python -m venv .venv",
        r".venv\Scripts\activate        （Windows）",
        "source .venv/bin/activate     （macOS / Linux）",
        "pip install -r requirements.txt",
        "python app.py",
    ]:
        p = doc.add_paragraph()
        run = p.add_run(line)
        set_run_font(run, size=9.5)
        run.font.name = "Consolas"
        p.paragraph_format.left_indent = Cm(0.5)
        p.paragraph_format.space_after = Pt(1)
    doc.add_heading("2.3  Docker 部署（可选）", level=2)
    para(doc, "项目内置 Dockerfile 与 docker-compose.yml，可在服务器上构建运行：")
    p = doc.add_paragraph()
    run = p.add_run("docker build -t gene-function-explorer . && docker run -p 8000:8000 gene-function-explorer")
    set_run_font(run, size=9.5)
    run.font.name = "Consolas"

    # ---------------- 3 界面概览 ----------------
    doc.add_heading("3  界面概览", level=1)
    para(doc, "页面自上而下分为：顶部导航与面包屑、工具介绍与工作流程、分析工具（输入 + 结果）、结构域验证、"
              "使用说明与常见问题、页脚。")
    picture(doc, "01-home.png", 6.0, "图 1  首页：介绍、工作流程与分析工具")

    # ---------------- 4 快速开始 ----------------
    doc.add_heading("4  快速开始", level=1)
    doc.add_heading("4.1  选择基因组版本", level=2)
    para(doc, "点击「基因组版本」下拉框，选择分类（如「植物」），在搜索框输入物种名（如 triticum），"
              "点击目标物种即可选中；也可点面板底部「手动输入」直接填写 Ensembl 物种名。")
    picture(doc, "02-species.png", 6.0, "图 2  按分类树选择物种并搜索")

    doc.add_heading("4.2  输入基因 ID", level=2)
    para(doc, "在文本框中每行输入一个基因 ID 或 symbol（如 BRCA2、TP53、EGFR、TRIDC5AG031180），"
              "也可拖拽或选择 .txt / .csv 文件自动回填。若需要导出序列或做结构域验证，请勾选「获取 Protein/CDS 序列」。")

    doc.add_heading("4.3  提交并查看结果", level=2)
    para(doc, "点击「提交」，页面显示处理进度。完成后结果表格出现，顶部显示任务提交时间与「共 N 个基因，成功 X，失败 Y」。"
              "可全局搜索、按 Pfam / PANTHER 过滤、按长度排序、分页浏览与多选。")
    picture(doc, "03-results.png", 6.0, "图 3  结果表格：注释、长度与筛选栏")

    # ---------------- 5 输入项说明 ----------------
    doc.add_heading("5  输入项说明", level=1)
    table(
        doc,
        ["输入项", "必填", "说明"],
        [
            ["基因组版本", "是", "按分类树选择物种，或手动输入 Ensembl 物种名，如 homo_sapiens"],
            ["基因 ID 列表", "是", "每行一个 gene symbol 或 Ensembl 基因 ID；支持 .txt / .csv 上传"],
            ["获取 Protein/CDS 序列", "否", "默认关闭；开启后抓取序列，才能导出 FASTA 或提交结构域验证"],
        ],
        widths=[4.0, 1.4, 10.5],
    )

    # ---------------- 6 结果表格字段 ----------------
    doc.add_heading("6  结果表格字段", level=1)
    table(
        doc,
        ["列序", "列名", "内容"],
        [
            ["1", "Gene ID", "用户输入的基因 ID 或 symbol"],
            ["2", "Transcript ID", "canonical 转录本 ID，如 ENST00000380152"],
            ["3", "Pfam", "所有 Pfam 注释，多条以「; 」分隔，无注释填 -"],
            ["4", "PANTHER", "所有 PANTHER 注释，多条以「; 」分隔，无注释填 -"],
            ["5", "cDNA length (bp)", "转录本 / cDNA 长度（整数）"],
            ["6", "Protein length (aa)", "蛋白长度（整数）"],
        ],
        widths=[1.2, 4.2, 10.5],
    )
    para(doc, "说明：内部另保留 error 字段，仅当基因失败时记录原因；页面以红点 + 悬停提示呈现，不写入 Excel。")

    # ---------------- 7 导出文件 ----------------
    doc.add_heading("7  导出文件", level=1)
    para(doc, "导出文件名使用任务提交时间（YYYYMMDDHHMM），例如 202612010123 代表 2026-12-01 01:23 提交的任务。")
    table(
        doc,
        ["导出", "文件名示例"],
        [
            ["注释 Excel", "202612010123.xlsx"],
            ["Protein fasta", "202612010123_protein.fasta"],
            ["CDS fasta", "202612010123_cds.fasta"],
            ["结构域验证 Excel", "202612010123_interpro.xlsx"],
        ],
        widths=[4.5, 11.4],
    )
    para(doc, "FASTA 序列头统一为 >gene_id|transcript_id，序列每 60 字符换行。")

    # ---------------- 8 结构域验证 ----------------
    doc.add_heading("8  结构域验证", level=1)
    para(doc, "在结果表中勾选基因后，填写真实邮箱并点击「提交结构域验证」。工具会先秒级展示 Ensembl 预计算的结构域注释，"
              "同时把蛋白序列提交到 InterProScan；InterProScan 完成后自动替换为验证结果。")
    picture(doc, "04-interpro.png", 6.0, "图 4  结构域验证区")
    para(doc, "注意事项：", bold=True, space_after=2)
    bullets(
        doc,
        [
            "邮箱必须真实有效；example.com 等测试域名会被 EBI 直接拒绝。",
            "InterProScan 是 EBI 的公共共享服务，任务可能排队数分钟到数十分钟，页面会持续轮询状态。",
            "若 EBI 临时不可用，工具自动回退为 Ensembl 预计算注释，保证仍可查看与导出结果。",
        ],
    )

    # ---------------- 9 常见问题 ----------------
    doc.add_heading("9  常见问题", level=1)
    faq = [
        ("如何选择基因组版本？", "点击下拉框，按分类选择物种并搜索；也可「手动输入」Ensembl 物种名。"),
        ("结果表格有哪些字段？", "固定 6 列：Gene ID、Transcript ID、Pfam、PANTHER、cDNA length (bp)、Protein length (aa)。"),
        ("为什么导出文件名是一串数字？", "文件名是任务提交时间 YYYYMMDDHHMM，便于区分不同批次。"),
        ("结构域验证为什么需要真实邮箱？", "InterProScan 由 EBI 提供，提交时需邮箱做任务通知；测试域名会被拒绝。"),
        ("数据来源与引用？", "基因与注释来自 Ensembl REST API；结构域验证来自 InterProScan（EBI）。"),
    ]
    picture(doc, "05-help.png", 6.0, "图 5  页面内置的使用说明与常见问题")
    table(doc, ["问题", "解答"], [[q, a] for q, a in faq], widths=[5.0, 10.9])

    # ---------------- 10 数据来源与引用 ----------------
    doc.add_heading("10  数据来源与引用", level=1)
    bullets(
        doc,
        [
            "Ensembl REST API：https://rest.ensembl.org/",
            "InterProScan（EBI）：https://www.ebi.ac.uk/interpro/",
            "Pfam / PANTHER：结构域注释数据由 Ensembl 与 InterPro 提供。",
        ],
    )
    para(doc, "本工具仅供科研参考；数据来自公共接口，使用时应遵守 Ensembl 与 EBI 的使用条款与公平使用政策。")

    # ---------------- 11 版本记录 ----------------
    doc.add_heading("11  版本记录", level=1)
    table(
        doc,
        ["版本", "日期", "说明"],
        [
            ["v1.0", "2026-11-30", "初始版本：基因注释、序列获取、Excel/FASTA 导出、InterProScan 验证"],
            ["v1.1", "2026-12-01", "新增物种树下拉、时间戳文件名、InterProScan 修复与回退、界面重构与使用手册"],
        ],
        widths=[2.0, 3.0, 10.9],
    )

    doc.save(OUT)
    print("saved:", OUT)
    return OUT


if __name__ == "__main__":
    build()
