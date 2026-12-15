# -*- coding: utf-8 -*-
"""
基因功能注释 · 序列获取 · 结构域验证工具 —— 后端
==================================================
技术栈：Python 3.10+ / Flask / requests / openpyxl
外部数据源：Ensembl REST API、InterProScan REST API

运行：python app.py  （或 flask --app app run）
访问：http://127.0.0.1:5000
"""

import io
import os
import re
import threading
import time
import uuid
from datetime import datetime

import requests
from flask import (
    Flask,
    jsonify,
    render_template,
    request,
    send_file,
    send_from_directory,
)
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

app = Flask(__name__)

# ---------------------------------------------------------------------------
# 常量与配置
# ---------------------------------------------------------------------------
ENSEMBLE_BASE = "https://rest.ensembl.org"
INTERPRO_RUN = "https://www.ebi.ac.uk/Tools/services/rest/iprscan5/run"
INTERPRO_STATUS = "https://www.ebi.ac.uk/Tools/services/rest/iprscan5/status/{job_id}"
INTERPRO_RESULT_TSV = "https://www.ebi.ac.uk/Tools/services/rest/iprscan5/result/{job_id}/tsv"

REQUEST_TIMEOUT = 25          # 单次请求超时（秒）
MAX_RETRIES = 1               # 超时/5xx 时额外重试次数
RATE_LIMIT_DELAY = 0.0        # 大量基因时可在两次请求间插入的秒数（默认 0）

# Ensembl 基因 ID 形如 ENSG00000139618（ENS + 物种代码 + G + 数字）
ENSEMBL_GENE_ID_RE = re.compile(r"^ENS[A-Z0-9]*G\d+$", re.IGNORECASE)

# 邮箱校验：EBI 会拒绝 @example.com / @example.org 等保留测试域名
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
BLOCKED_EMAIL_DOMAINS = {
    "example.com", "example.org", "example.net",
    "test.com", "test.org", "test.net", "invalid", "localhost",
}
BLOCKED_EMAIL_ADDRS = {"your@email.com"}

# 基因组分类（Ensembl 的 6 个 division），用于前端树状下拉
DIVISIONS = [
    ("EnsemblVertebrates", "脊椎动物", "🐟"),
    ("EnsemblPlants", "植物", "🌱"),
    ("EnsemblFungi", "真菌", "🍄"),
    ("EnsemblMetazoa", "后生动物", "🐛"),
    ("EnsemblProtists", "原生生物", "🦠"),
    ("EnsemblBacteria", "细菌", "🧫"),
]
DIVISION_NAMES = {d[0] for d in DIVISIONS}

# 物种列表缓存（division -> {ts, data}），避免反复请求 Ensembl
SPECIES_CACHE = {}
SPECIES_LOCK = threading.Lock()
SPECIES_TTL = 24 * 3600

# InterProScan 分析来源 -> 结构域「类型」映射（用于验证结果表格的 type 列）
SOURCE_TYPE_MAP = {
    # InterProScan 的 analysis 名
    "Pfam": "domain",
    "Pfam-A": "domain",
    "SMART": "domain",
    "Smart": "domain",
    "ProSiteProfiles": "domain",
    "Prosite_profiles": "domain",
    "ProSitePatterns": "domain",
    "Prosite_patterns": "domain",
    "PRINTS": "domain",
    "CDD": "domain",
    "NCBIfam": "domain",
    "Gene3d": "family",
    "Gene3D": "family",
    "PANTHER": "family",
    "SUPERFAMILY": "family",
    "SuperFamily": "family",
    "PIRSF": "family",
    "HAMAP": "family",
    "SFLD": "family",
    "TIGRFAM": "family",
    "Coils": "repeat",
    "ncoils": "repeat",
    "MobiDBLite": "region",
    "TMHMM": "family",
    "Phobius": "region",
    "SignalP": "region",
    "SignalP_EUK": "region",
    "SignalP_GRAM_POSITIVE": "region",
    "SignalP_GRAM_NEGATIVE": "region",
    "Seg": "region",
}

# 内存存储：job_id -> 处理任务（用于进度轮询、导出、InterPro 提交）
JOB_STORE = {}
STORE_LOCK = threading.Lock()

# 结果表格固定列序（第 6 节）
RESULT_HEADERS = [
    "Gene ID",
    "Transcript ID",
    "Pfam",
    "PANTHER",
    "cDNA length (bp)",
    "Protein length (aa)",
]


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def http_get(session, url, *, headers=None, params=None, retries=MAX_RETRIES):
    """带重试的 GET；超时或 5xx 重试一次，仍失败则抛出异常。"""
    last_err = None
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, headers=headers, params=params, timeout=REQUEST_TIMEOUT)
            if resp.status_code >= 500:
                raise requests.HTTPError("HTTP %s" % resp.status_code)
            return resp
        except requests.RequestException as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries:
                time.sleep(1)
    raise last_err


def http_post(url, *, data=None, timeout=60, retries=MAX_RETRIES):
    """带重试的 POST；超时或 5xx 重试一次，仍失败则抛出异常。"""
    last_err = None
    for attempt in range(retries + 1):
        try:
            resp = requests.post(url, data=data, timeout=timeout)
            if resp.status_code >= 500:
                raise requests.HTTPError("HTTP %s" % resp.status_code)
            return resp
        except requests.RequestException as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries:
                time.sleep(2)
    raise last_err


def fasta_to_seq(fasta_text):
    """把 FASTA 文本（可能含头部）转为纯序列字符串。"""
    if not fasta_text:
        return ""
    lines = fasta_text.strip().splitlines()
    seq = "".join(line.strip() for line in lines if not line.startswith(">"))
    return seq


def wrap_seq(seq, width=60):
    """按每 width 个字符换行。"""
    return "\n".join(seq[i : i + width] for i in range(0, len(seq), width))


def extract_xml_error(text):
    """从 EBI 的 XML 错误体中抽出 description，取不到则返回纯文本。"""
    if not text:
        return ""
    m = re.search(r"<description>(.*?)</description>", text, re.S | re.I)
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip()
    return re.sub(r"\s+", " ", text).strip()[:300]


def valid_email(email):
    email = (email or "").strip()
    if not email or not EMAIL_RE.match(email) or email in BLOCKED_EMAIL_ADDRS:
        return False
    domain = email.rsplit("@", 1)[-1].lower()
    if domain in BLOCKED_EMAIL_DOMAINS:
        return False
    if domain.startswith("example."):
        return False
    return True


def job_timestamp(job):
    """任务提交时间（YYYYMMDDHHMM），用于导出文件命名。"""
    return (job or {}).get("timestamp") or datetime.now().strftime("%Y%m%d%H%M")


def get_job(job_id):
    with STORE_LOCK:
        return JOB_STORE.get(job_id)


# ---------------------------------------------------------------------------
# 物种列表（树状分类下拉）
# ---------------------------------------------------------------------------
def get_species_for_division(division):
    """按 Ensembl division 拉取物种列表（带 24h 内存缓存）。"""
    now = time.time()
    with SPECIES_LOCK:
        cached = SPECIES_CACHE.get(division)
        if cached and (now - cached["ts"]) < SPECIES_TTL:
            return cached["data"]

    resp = requests.get(
        ENSEMBLE_BASE + "/info/species",
        headers={"Content-Type": "application/json"},
        params={"division": division},
        timeout=90,
    )
    resp.raise_for_status()
    species = []
    for s in resp.json().get("species") or []:
        species.append(
            {
                "name": s.get("name") or "",
                "display_name": s.get("display_name") or s.get("name") or "",
                "common_name": s.get("common_name") or "",
                "assembly": s.get("assembly") or "",
            }
        )
    species.sort(key=lambda x: x["display_name"].lower())
    with SPECIES_LOCK:
        SPECIES_CACHE[division] = {"ts": now, "data": species}
    return species


# ---------------------------------------------------------------------------
# Ensembl 基因 / 注释 / 序列
# ---------------------------------------------------------------------------
def resolve_gene(session, species, gene_id):
    """查找基因：Ensembl gene ID 走 /lookup/id，否则先 /lookup/symbol，失败回退 /lookup/id。"""
    headers = {"Content-Type": "application/json"}
    params = {"expand": "1"}
    if ENSEMBL_GENE_ID_RE.match(gene_id):
        candidates = [
            f"/lookup/id/{gene_id}",
            f"/lookup/symbol/{species}/{gene_id}",
        ]
    else:
        candidates = [
            f"/lookup/symbol/{species}/{gene_id}",
            f"/lookup/id/{gene_id}",
        ]
    for path in candidates:
        try:
            resp = http_get(session, ENSEMBLE_BASE + path, headers=headers, params=params)
        except requests.RequestException:
            continue
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list):
                data = data[0] if data else {}
            if isinstance(data, dict) and data.get("Transcript") is not None:
                return data
    raise LookupError("未找到基因 %s" % gene_id)


def get_canonical_transcript(gene_data):
    """只取 is_canonical == 1 的那一个 transcript。"""
    for tr in gene_data.get("Transcript") or []:
        if tr.get("is_canonical") == 1:
            return tr
    return None


def fetch_protein_features(session, translation_id):
    """获取某蛋白（translation）的全部结构域/功能位点（含 Pfam、PANTHER 等）。"""
    url = f"{ENSEMBLE_BASE}/overlap/translation/{translation_id}"
    headers = {"Content-Type": "application/json"}
    resp = http_get(session, url, headers=headers)
    if resp.status_code == 200:
        return resp.json()
    return []


def extract_domain_annotations(features, feature_type):
    """从 protein feature 中提取指定 type 的 primary_id + description。"""
    parts = []
    for f in features:
        if f.get("type") != feature_type:
            continue
        pid = f.get("id") or f.get("hseqname") or ""
        desc = (f.get("description") or "").strip()
        text = (pid + " " + desc).strip() if desc else pid
        if text and text not in parts:
            parts.append(text)
    return parts


def fetch_sequence(session, transcript_id, seq_type):
    """获取 CDS / protein 序列（FASTA 文本）。

    注意：序列端点必须用 `Accept: text/x-fasta`；若同时带上
    `Content-Type: application/json`，Ensembl 会返回 JSON 而非 FASTA。
    """
    url = f"{ENSEMBLE_BASE}/sequence/id/{transcript_id}"
    headers = {"Accept": "text/x-fasta"}
    params = {"type": seq_type}
    resp = http_get(session, url, headers=headers, params=params)
    if resp.status_code == 200:
        return resp.text
    return None


def process_gene(session, species, gene_id, fetch_sequences):
    """处理单个基因，任何失败只记录到 error 字段，不抛出、不中断整体。"""
    result = {
        "gene_id": gene_id,
        "transcript_id": "",
        "translation_id": "",
        "pfam": "-",
        "panther": "-",
        "cdna_length": None,
        "protein_length": None,
        "error": "",
        "protein_seq": None,
        "cds_seq": None,
    }
    # 1) 查找基因
    try:
        gene_data = resolve_gene(session, species, gene_id)
    except Exception as exc:  # noqa: BLE001
        result["error"] = "查找失败: %s" % exc
        return result

    # 2) 取 canonical 转录本
    tr = get_canonical_transcript(gene_data)
    if tr is None:
        result["error"] = "未找到 canonical 转录本"
        return result

    tid = tr.get("id", "")
    translation_id = (tr.get("Translation") or {}).get("id")
    result["transcript_id"] = tid
    result["translation_id"] = translation_id or ""
    result["protein_length"] = (tr.get("Translation") or {}).get("length")
    result["cdna_length"] = tr.get("length")

    # 3) 功能注释（Pfam / PANTHER：一次请求 + type 过滤）
    errors = []
    if translation_id:
        try:
            features = fetch_protein_features(session, translation_id)
            result["pfam"] = "; ".join(extract_domain_annotations(features, "Pfam")) or "-"
            result["panther"] = "; ".join(extract_domain_annotations(features, "PANTHER")) or "-"
        except Exception as exc:  # noqa: BLE001
            result["pfam"] = "-"
            result["panther"] = "-"
            errors.append("结构域注释获取失败: %s" % exc)

    # 4) 可选：抓取序列
    if fetch_sequences:
        try:
            result["protein_seq"] = fasta_to_seq(fetch_sequence(session, tid, "protein"))
        except Exception as exc:  # noqa: BLE001
            errors.append("Protein 序列获取失败: %s" % exc)
        try:
            result["cds_seq"] = fasta_to_seq(fetch_sequence(session, tid, "cds"))
        except Exception as exc:  # noqa: BLE001
            errors.append("CDS 序列获取失败: %s" % exc)
        if not result["cdna_length"] and result["cds_seq"]:
            result["cdna_length"] = len(result["cds_seq"])
        if not result["protein_length"] and result["protein_seq"]:
            result["protein_length"] = len(result["protein_seq"])

    if errors:
        result["error"] = "; ".join(errors)
    return result


def public_result(result):
    """去掉内存中的序列 / 内部字段，仅把展示所需字段返回给前端。"""
    out = {
        k: v
        for k, v in result.items()
        if k not in ("protein_seq", "cds_seq", "translation_id")
    }
    out["has_protein"] = bool(result.get("protein_seq"))
    out["has_cds"] = bool(result.get("cds_seq"))
    return out


def parse_genes(raw):
    """解析基因 ID 列表：去重、去空白、忽略空行、支持逗号分隔。"""
    if isinstance(raw, str):
        raw = raw.splitlines()
    seen, genes = set(), []
    for item in raw:
        for token in str(item).replace(",", " ").split():
            token = token.strip()
            if token and token not in seen:
                seen.add(token)
                genes.append(token)
    return genes


def run_lookup_job(job_id, species, genes, fetch_sequences):
    """在后台线程中逐个处理基因，更新进度。"""
    session = requests.Session()
    results = []
    with STORE_LOCK:
        job = JOB_STORE.get(job_id)
    if job is None:
        return
    for idx, gene in enumerate(genes, start=1):
        results.append(process_gene(session, species, gene, fetch_sequences))
        with STORE_LOCK:
            job["done"] = idx
            job["results"] = list(results)
        if RATE_LIMIT_DELAY > 0:
            time.sleep(RATE_LIMIT_DELAY)
    with STORE_LOCK:
        job["done"] = len(genes)
        job["results"] = results
        job["status"] = "done"


# ---------------------------------------------------------------------------
# 页面路由
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/healthz")
def healthz():
    """健康检查端点，供容器编排 / 负载均衡器探活。"""
    return jsonify({"status": "ok"})


@app.route("/manual")
def manual():
    """下载使用手册（DOCX）。"""
    return send_from_directory(
        os.path.join(app.root_path, "docs"),
        "使用手册.docx",
        as_attachment=True,
        download_name="GeneFunctionExplorer_使用手册.docx",
    )


# ---------------------------------------------------------------------------
# 物种树接口
# ---------------------------------------------------------------------------
@app.route("/api/species", methods=["GET"])
def api_species():
    """无参返回分类列表；带 division 返回该分类下的物种（支持 q 搜索 + limit）。"""
    division = (request.args.get("division") or "").strip()
    q = (request.args.get("q") or "").strip().lower()
    try:
        limit = int(request.args.get("limit", 300))
    except ValueError:
        limit = 300
    limit = max(1, min(limit, 1000))

    if not division:
        return jsonify(
            {"divisions": [{"name": n, "label": l, "icon": i} for n, l, i in DIVISIONS]}
        )
    if division not in DIVISION_NAMES:
        return jsonify({"error": "未知分类"}), 400

    try:
        species = get_species_for_division(division)
    except requests.RequestException as exc:  # noqa: BLE001
        return jsonify({"error": "获取物种列表失败：%s" % exc}), 502

    if q:
        matches = [
            s
            for s in species
            if q in s["name"].lower()
            or q in s["display_name"].lower()
            or q in s["common_name"].lower()
        ]
    else:
        matches = species
    return jsonify(
        {"division": division, "total": len(matches), "items": matches[:limit]}
    )


# ---------------------------------------------------------------------------
# 基因注释处理
# ---------------------------------------------------------------------------
@app.route("/api/lookup", methods=["POST"])
def api_lookup():
    payload = request.get_json(force=True, silent=True) or {}
    species = str(payload.get("species") or "").strip()
    raw_genes = payload.get("genes")
    fetch_sequences = bool(payload.get("fetch_sequences", False))

    if not species:
        return jsonify({"error": "请选择基因组版本"}), 400
    genes = parse_genes(raw_genes)
    if not genes:
        return jsonify({"error": "请输入基因 ID"}), 400

    now = datetime.now()
    job_id = str(uuid.uuid4())
    timestamp = now.strftime("%Y%m%d%H%M")
    with STORE_LOCK:
        JOB_STORE[job_id] = {
            "status": "running",
            "species": species,
            "fetch_sequences": fetch_sequences,
            "total": len(genes),
            "done": 0,
            "results": [],
            "created_at": now.isoformat(timespec="seconds"),
            "timestamp": timestamp,
        }
    thread = threading.Thread(
        target=run_lookup_job,
        args=(job_id, species, genes, fetch_sequences),
        daemon=True,
    )
    thread.start()
    return jsonify({"job_id": job_id, "total": len(genes), "timestamp": timestamp})


@app.route("/api/progress/<job_id>", methods=["GET"])
def api_progress(job_id):
    with STORE_LOCK:
        job = JOB_STORE.get(job_id)
        if job is None:
            return jsonify({"error": "任务不存在"}), 404
        status = job["status"]
        done = job["done"]
        total = job["total"]
        results = list(job["results"])
        fetch_sequences = job["fetch_sequences"]
        timestamp = job.get("timestamp")
    payload = {
        "status": status,
        "done": done,
        "total": total,
        "fetch_sequences": fetch_sequences,
        "timestamp": timestamp,
    }
    if status == "done":
        payload["results"] = [public_result(r) for r in results]
        failed = sum(1 for r in results if r["error"])
        payload["stats"] = {
            "total": total,
            "success": total - failed,
            "failed": failed,
        }
    return jsonify(payload)


# ---------------------------------------------------------------------------
# 导出：Excel / FASTA（文件名 = 任务提交时间 YYYYMMDDHHMM）
# ---------------------------------------------------------------------------
def get_job_results(job_id, gene_ids=None):
    """取出某任务的结果；可按 gene_id 列表过滤（None 表示全部）。"""
    with STORE_LOCK:
        job = JOB_STORE.get(job_id)
    if job is None or job["status"] != "done":
        return None
    results = job["results"]
    if gene_ids is not None:
        wanted = set(gene_ids)
        results = [r for r in results if r["gene_id"] in wanted]
    return results


def build_excel(headers, rows, sheet_title):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title
    ws.append(headers)
    header_fill = PatternFill("solid", fgColor="2563EB")
    header_font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row in rows:
        ws.append(row)
    # 列宽：依据表头与内容长度自适应（带上下限）
    for col_idx, header in enumerate(headers, start=1):
        max_len = len(str(header))
        for row in rows:
            cell_val = row[col_idx - 1] if col_idx - 1 < len(row) else ""
            max_len = max(max_len, len(str(cell_val)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 2, 10), 60)
    wrap_align = Alignment(wrap_text=True, vertical="top")
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(headers)):
        for cell in row:
            cell.alignment = wrap_align
    return wb


@app.route("/api/export/excel", methods=["POST"])
def api_export_excel():
    payload = request.get_json(force=True, silent=True) or {}
    job = get_job(payload.get("job_id"))
    results = get_job_results(payload.get("job_id"), payload.get("gene_ids"))
    if results is None:
        return jsonify({"error": "任务不存在或尚未完成"}), 404
    rows = [
        [
            r["gene_id"],
            r["transcript_id"] or "-",
            r["pfam"],
            r["panther"],
            r["cdna_length"] if r["cdna_length"] is not None else "-",
            r["protein_length"] if r["protein_length"] is not None else "-",
        ]
        for r in results
    ]
    wb = build_excel(RESULT_HEADERS, rows, "基因功能注释")
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name="%s.xlsx" % job_timestamp(job),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/api/export/fasta", methods=["POST"])
def api_export_fasta():
    payload = request.get_json(force=True, silent=True) or {}
    seq_type = payload.get("type")  # 'protein' | 'cds'
    if seq_type not in ("protein", "cds"):
        return jsonify({"error": "序列类型不合法"}), 400
    job = get_job(payload.get("job_id"))
    results = get_job_results(payload.get("job_id"), payload.get("gene_ids"))
    if results is None:
        return jsonify({"error": "任务不存在或尚未完成"}), 404
    seq_key = "protein_seq" if seq_type == "protein" else "cds_seq"
    lines = []
    for r in results:
        seq = r.get(seq_key)
        if not seq:
            continue
        header = f">{r['gene_id']}|{r['transcript_id'] or 'no_transcript'}"
        lines.append(header)
        lines.append(wrap_seq(seq))
    if not lines:
        return jsonify({"error": "没有可导出的序列，请先勾选「获取序列」重新提交"}), 400
    content = "\n".join(lines) + "\n"
    buf = io.BytesIO(content.encode("utf-8"))
    return send_file(
        buf,
        as_attachment=True,
        download_name="%s_%s.fasta" % (job_timestamp(job), seq_type),
        mimetype="text/plain",
    )


# ---------------------------------------------------------------------------
# InterPro 结构域验证
# ---------------------------------------------------------------------------
@app.route("/api/interpro/submit", methods=["POST"])
def api_interpro_submit():
    payload = request.get_json(force=True, silent=True) or {}
    email = str(payload.get("email") or "").strip()
    if not valid_email(email):
        return (
            jsonify(
                {
                    "error": "请填写有效的真实邮箱（不能使用 example.com 等测试域名，EBI 会直接拒绝）"
                }
            ),
            400,
        )
    results = get_job_results(payload.get("job_id"), payload.get("gene_ids"))
    if results is None:
        return jsonify({"error": "任务不存在或尚未完成"}), 404

    jobs = []
    any_success = False
    last_error = ""
    for r in results:
        seq = r.get("protein_seq")
        if not seq:
            jobs.append(
                {
                    "gene_id": r["gene_id"],
                    "transcript_id": r["transcript_id"] or "",
                    "interpro_job_id": "",
                    "status": "error",
                    "error": "缺少蛋白序列",
                }
            )
            continue
        fasta = f">{r['gene_id']}|{r['transcript_id'] or 'no_transcript'}\n{wrap_seq(seq)}\n"
        data = {
            "email": email,
            "title": "GeneFunctionExplorer %s" % r["gene_id"],
            "sequence": fasta,
        }
        try:
            resp = http_post(INTERPRO_RUN, data=data)
            if resp.status_code == 200 and (resp.text or "").strip():
                any_success = True
                jobs.append(
                    {
                        "gene_id": r["gene_id"],
                        "transcript_id": r["transcript_id"] or "",
                        "interpro_job_id": resp.text.strip(),
                        "status": "submitted",
                        "error": "",
                    }
                )
            else:
                err = extract_xml_error(resp.text) or ("HTTP %s" % resp.status_code)
                last_error = err
                jobs.append(
                    {
                        "gene_id": r["gene_id"],
                        "transcript_id": r["transcript_id"] or "",
                        "interpro_job_id": "",
                        "status": "error",
                        "error": err,
                    }
                )
        except requests.RequestException as exc:  # noqa: BLE001
            last_error = str(exc)
            jobs.append(
                {
                    "gene_id": r["gene_id"],
                    "transcript_id": r["transcript_id"] or "",
                    "interpro_job_id": "",
                    "status": "error",
                    "error": str(exc),
                }
            )

    # 全部提交失败 → 回退到 Ensembl 预计算的 InterPro 结构域注释，保证功能可用
    if jobs and not any_success and any(r.get("protein_seq") for r in results):
        rows = ensembl_feature_rows(results)
        message = "InterProScan 暂不可用"
        if last_error:
            message += "（%s）" % last_error
        message += "，已回退为 Ensembl 预计算的 InterPro 结构域注释"
        return jsonify({"mode": "ensembl", "rows": rows, "message": message})

    return jsonify({"mode": "iprscan", "jobs": jobs})


def ensembl_feature_rows(results):
    """用 Ensembl 预计算蛋白特征构造验证结果行（InterProScan 不可用时回退）。"""
    session = requests.Session()
    rows = []
    for r in results:
        trid = r.get("translation_id")
        if not trid:
            continue
        try:
            feats = fetch_protein_features(session, trid)
        except requests.RequestException:
            continue
        for f in feats:
            if f.get("feature_type") != "protein_feature":
                continue
            ftype = f.get("type") or ""
            interpro = f.get("interpro") or ""
            rows.append(
                {
                    "gene_id": r["gene_id"],
                    "transcript_id": r["transcript_id"] or "",
                    "accession": f.get("id") or f.get("hseqname") or "",
                    "name": (f.get("description") or "").strip(),
                    "type": SOURCE_TYPE_MAP.get(ftype, "domain"),
                    "source": ftype,
                    "start": f.get("start"),
                    "stop": f.get("end"),
                    "interpro": interpro,
                }
            )
    return rows


@app.route("/api/interpro/preview", methods=["POST"])
def api_interpro_preview():
    """秒级返回 Ensembl 预计算结构域，供前端在 InterProScan 排队时先展示结果。"""
    payload = request.get_json(force=True, silent=True) or {}
    results = get_job_results(payload.get("job_id"), payload.get("gene_ids"))
    if results is None:
        return jsonify({"error": "任务不存在或尚未完成"}), 404
    return jsonify({"rows": ensembl_feature_rows(results)})


@app.route("/api/interpro/status/<job_id>", methods=["GET"])
def api_interpro_status(job_id):
    """EBI 的 status 端点返回纯文本（QUEUED/RUNNING/FINISHED...），不能要求 JSON。"""
    url = INTERPRO_STATUS.format(job_id=job_id)
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        text = (resp.text or "").strip()
        if resp.status_code == 200:
            return jsonify({"status": text.upper() or "UNKNOWN"})
        return jsonify(
            {
                "status": "ERROR",
                "http_status": resp.status_code,
                "error": extract_xml_error(text) or ("HTTP %s" % resp.status_code),
            }
        )
    except requests.RequestException as exc:  # noqa: BLE001
        return jsonify({"status": "ERROR", "error": str(exc)})


def parse_seq_name(name):
    """把 'gene_id|transcript_id' 解析回两个字段。"""
    if "|" in name:
        gene, transcript = name.split("|", 1)
        return gene, transcript
    return name, ""


def parse_interpro_tsv(text):
    rows = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cols = line.split("\t")
        if len(cols) < 9:
            continue
        gene_id, transcript_id = parse_seq_name(cols[0].strip())
        analysis = cols[3].strip()
        interpro = cols[11].strip() if len(cols) > 11 else ""
        if interpro == "-":
            interpro = ""
        name = cols[5].strip()
        if name == "-":
            name = ""
        rows.append(
            {
                "gene_id": gene_id,
                "transcript_id": transcript_id,
                "accession": cols[4].strip(),
                "name": name,
                "type": SOURCE_TYPE_MAP.get(analysis, "domain"),
                "source": analysis,
                "start": cols[6].strip(),
                "stop": cols[7].strip(),
                "interpro": interpro,
            }
        )
    return rows


@app.route("/api/interpro/result/<job_id>", methods=["GET"])
def api_interpro_result(job_id):
    url = INTERPRO_RESULT_TSV.format(job_id=job_id)
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        if resp.status_code == 200:
            return jsonify({"rows": parse_interpro_tsv(resp.text)})
        return jsonify(
            {
                "rows": [],
                "error": extract_xml_error(resp.text) or ("HTTP %s" % resp.status_code),
                "not_ready": resp.status_code == 400,
            }
        )
    except requests.RequestException as exc:  # noqa: BLE001
        return jsonify({"rows": [], "error": str(exc)})


@app.route("/api/export/interpro/excel", methods=["POST"])
def api_export_interpro_excel():
    payload = request.get_json(force=True, silent=True) or {}
    rows = payload.get("rows") or []
    job = get_job(payload.get("job_id"))
    headers = [
        "Gene ID",
        "Transcript ID",
        "Entry Accession",
        "Name",
        "Type",
        "Source Database",
        "Start",
        "Stop",
        "InterPro ID",
    ]
    data = [
        [
            r.get("gene_id", ""),
            r.get("transcript_id", ""),
            r.get("accession", ""),
            r.get("name", ""),
            r.get("type", ""),
            r.get("source", ""),
            r.get("start", ""),
            r.get("stop", ""),
            r.get("interpro", ""),
        ]
        for r in rows
    ]
    wb = build_excel(headers, data, "结构域验证结果")
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name="%s_interpro.xlsx" % job_timestamp(job),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


if __name__ == "__main__":
    # 单机本地运行；debug=False 避免重载导致后台线程重复
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
