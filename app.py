# -*- coding: utf-8 -*-
"""
GeneFunctionExplorer —— 基因功能注释 · 序列获取 · 结构域验证工具
================================================================
后端：Flask + requests + openpyxl
数据源：Ensembl REST API、InterProScan REST API

v1.2 新增：
  - 并发查询（ThreadPoolExecutor + 全局限速），大幅提升大批量基因处理速度
  - 磁盘持久化（断点续传 / 离线缓存）：任务与结果保存到 data/jobs/
  - 任务暂停 / 恢复 / 中断，工作日志记录
  - 物种基因 ID 示例

运行：python app.py  （或 gunicorn -c gunicorn.conf.py wsgi:app）
"""

import io
import json
import os
import re
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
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
# 配置
# ---------------------------------------------------------------------------
ENSEMBLE_BASE = "https://rest.ensembl.org"
INTERPRO_RUN = "https://www.ebi.ac.uk/Tools/services/rest/iprscan5/run"
INTERPRO_STATUS = "https://www.ebi.ac.uk/Tools/services/rest/iprscan5/status/{job_id}"
INTERPRO_RESULT_TSV = "https://www.ebi.ac.uk/Tools/services/rest/iprscan5/result/{job_id}/tsv"

REQUEST_TIMEOUT = 25          # 单次请求超时（秒）
MAX_RETRIES = 1               # 超时/5xx 时额外重试次数
MAX_WORKERS = int(os.environ.get("GFE_WORKERS", "8"))   # 并发线程数
MAX_RPS = float(os.environ.get("GFE_RPS", "12"))        # 全局请求速率上限（次/秒）

DATA_DIR = os.path.join(app.root_path, "data")
JOBS_DIR = os.path.join(DATA_DIR, "jobs")
os.makedirs(JOBS_DIR, exist_ok=True)

ENSEMBL_GENE_ID_RE = re.compile(r"^ENS[A-Z0-9]*G\d+$", re.IGNORECASE)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
BLOCKED_EMAIL_DOMAINS = {
    "example.com", "example.org", "example.net",
    "test.com", "test.org", "test.net", "invalid", "localhost",
}
BLOCKED_EMAIL_ADDRS = {"your@email.com"}

DIVISIONS = [
    ("EnsemblVertebrates", "脊椎动物", "🐟"),
    ("EnsemblPlants", "植物", "🌱"),
    ("EnsemblFungi", "真菌", "🍄"),
    ("EnsemblMetazoa", "后生动物", "🐛"),
    ("EnsemblProtists", "原生生物", "🦠"),
    ("EnsemblBacteria", "细菌", "🧫"),
]
DIVISION_NAMES = {d[0] for d in DIVISIONS}

# 常见物种的基因 ID 示例（用于「选择基因组后展示示例基因 ID」）
SPECIES_EXAMPLE_GENES = {
    "homo_sapiens": "ENSG00000139618",
    "mus_musculus": "ENSMUSG00000041147",
    "rattus_norvegicus": "ENSRNOG00000010418",
    "danio_rerio": "ENSDARG00000035311",
    "drosophila_melanogaster": "FBgn0033983",
    "caenorhabditis_elegans": "WBGene00003001",
    "arabidopsis_thaliana": "AT1G01010",
    "oryza_sativa": "Os01g0100100",
    "zea_mays": "Zm00001eb001720",
    "triticum_aestivum": "TraesCS3A02G021200",
    "triticum_dicoccoides": "TRIDC3AG060410",
    "solanum_lycopersicum": "Solyc01g005440",
    "glycine_max": "Glyma.01G000200",
    "saccharomyces_cerevisiae": "YAL001C",
    "escherichia_coli_str_k_12_substr_mg1655": "b0001",
    "chlamydomonas_reinhardtii": "Cre01.g000050",
    "plasmodium_falciparum_3d7": "PF3D7_0100100",
}

SPECIES_CACHE = {}
SPECIES_LOCK = threading.Lock()
SPECIES_TTL = 24 * 3600

SOURCE_TYPE_MAP = {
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

RESULT_HEADERS = [
    "Gene ID",
    "Transcript ID",
    "Pfam",
    "PANTHER",
    "cDNA length (bp)",
    "Protein length (aa)",
]

# 任务内存索引 + 磁盘持久化
JOB_STORE = {}            # job_id -> job dict
STORE_LOCK = threading.Lock()

# 运行时控制（不落盘）：job_id -> {"pause": Event, "cancel": Event}
CONTROLS = {}
CONTROLS_LOCK = threading.Lock()
RUNNERS = set()
RUNNERS_LOCK = threading.Lock()

# 全局请求限速（Ensembl 公平使用约 15 req/s）
_RATE_LOCK = threading.Lock()
_RATE_NEXT = [0.0]


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def _throttle():
    if MAX_RPS <= 0:
        return
    with _RATE_LOCK:
        now = time.time()
        wait = _RATE_NEXT[0] - now
        if wait > 0:
            time.sleep(wait)
        _RATE_NEXT[0] = time.time() + 1.0 / MAX_RPS


def http_get(session, url, *, headers=None, params=None, retries=MAX_RETRIES):
    last_err = None
    for attempt in range(retries + 1):
        try:
            _throttle()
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
    last_err = None
    for attempt in range(retries + 1):
        try:
            _throttle()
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
    if not fasta_text:
        return ""
    lines = fasta_text.strip().splitlines()
    return "".join(line.strip() for line in lines if not line.startswith(">"))


def wrap_seq(seq, width=60):
    return "\n".join(seq[i : i + width] for i in range(0, len(seq), width))


def extract_xml_error(text):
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
    return (job or {}).get("timestamp") or datetime.now().strftime("%Y%m%d%H%M")


# ---------------------------------------------------------------------------
# 任务持久化（断点续传 / 离线缓存）
# ---------------------------------------------------------------------------
def _job_path(job_id):
    return os.path.join(JOBS_DIR, job_id + ".json")


def _log_path(job_id):
    return os.path.join(JOBS_DIR, job_id + ".log")


def save_job(job):
    path = _job_path(job["id"])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False)
    os.replace(tmp, path)


def load_jobs_from_disk():
    with STORE_LOCK:
        for fn in os.listdir(JOBS_DIR):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(JOBS_DIR, fn), encoding="utf-8") as f:
                    job = json.load(f)
                if job.get("id"):
                    # 崩溃前仍在运行/排队 -> 标记为暂停，等待用户恢复
                    if job.get("status") in ("running", "queued"):
                        job["status"] = "paused"
                    JOB_STORE[job["id"]] = job
            except Exception:  # noqa: BLE001
                continue


def get_job(job_id):
    with STORE_LOCK:
        job = JOB_STORE.get(job_id)
    if job is not None:
        return job
    path = _job_path(job_id)
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                job = json.load(f)
            with STORE_LOCK:
                JOB_STORE[job_id] = job
            return job
        except Exception:  # noqa: BLE001
            return None
    return None


def get_control(job_id):
    with CONTROLS_LOCK:
        c = CONTROLS.get(job_id)
        if c is None:
            c = {"pause": threading.Event(), "cancel": threading.Event()}
            CONTROLS[job_id] = c
        return c


def append_log(job, message):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = "[%s] %s" % (ts, message)
    with STORE_LOCK:
        logs = job.setdefault("log", [])
        logs.append(line)
        if len(logs) > 2000:
            job["log"] = logs[-2000:]
    try:
        with open(_log_path(job["id"]), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:  # noqa: BLE001
        pass


def set_job_status(job_id, status):
    job = get_job(job_id)
    if not job:
        return
    with STORE_LOCK:
        job["status"] = status
        job["updated_at"] = datetime.now().isoformat(timespec="seconds")
        save_job(job)


def finalize_job(job_id, cancelled=False):
    job = get_job(job_id)
    if not job:
        return
    with STORE_LOCK:
        job["status"] = "cancelled" if cancelled else "done"
        job["done"] = sum(1 for r in (job.get("results") or []) if r)
        job["updated_at"] = datetime.now().isoformat(timespec="seconds")
        save_job(job)
    append_log(
        job,
        ("任务已中断" if cancelled else "任务完成") + "：完成 %d/%d" % (job["done"], job["total"]),
    )


# ---------------------------------------------------------------------------
# 物种列表与示例
# ---------------------------------------------------------------------------
def get_species_for_division(division):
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
    headers = {"Content-Type": "application/json"}
    params = {"expand": "1"}
    if ENSEMBL_GENE_ID_RE.match(gene_id):
        candidates = [f"/lookup/id/{gene_id}", f"/lookup/symbol/{species}/{gene_id}"]
    else:
        candidates = [f"/lookup/symbol/{species}/{gene_id}", f"/lookup/id/{gene_id}"]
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
    for tr in gene_data.get("Transcript") or []:
        if tr.get("is_canonical") == 1:
            return tr
    return None


def fetch_protein_features(session, translation_id):
    url = f"{ENSEMBLE_BASE}/overlap/translation/{translation_id}"
    headers = {"Content-Type": "application/json"}
    resp = http_get(session, url, headers=headers)
    if resp.status_code == 200:
        return resp.json()
    return []


def extract_domain_annotations(features, feature_type):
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
    url = f"{ENSEMBLE_BASE}/sequence/id/{transcript_id}"
    headers = {"Accept": "text/x-fasta"}
    params = {"type": seq_type}
    resp = http_get(session, url, headers=headers, params=params)
    if resp.status_code == 200:
        return resp.text
    return None


def process_gene(session, species, gene_id, fetch_sequences):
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
    try:
        gene_data = resolve_gene(session, species, gene_id)
    except Exception as exc:  # noqa: BLE001
        result["error"] = "查找失败: %s" % exc
        return result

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
    out = {
        k: v
        for k, v in result.items()
        if k not in ("protein_seq", "cds_seq", "translation_id")
    }
    out["has_protein"] = bool(result.get("protein_seq"))
    out["has_cds"] = bool(result.get("cds_seq"))
    return out


def parse_genes(raw):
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


# ---------------------------------------------------------------------------
# 任务执行（并发 + 可暂停/中断/续传）
# ---------------------------------------------------------------------------
def run_lookup_job(job_id):
    job = get_job(job_id)
    if not job:
        return
    ctrl = get_control(job_id)
    species = job["species"]
    genes = job["genes"]
    fetch = job["fetch_sequences"]

    with STORE_LOCK:
        results = job.setdefault("results", [None] * len(genes))
        if len(results) < len(genes):
            results += [None] * (len(genes) - len(results))
            job["results"] = results
        job["done"] = sum(1 for r in results if r)

    append_log(job, "任务启动：%d 个基因，并发线程 %d，限速 %.1f req/s" % (len(genes), MAX_WORKERS, MAX_RPS))

    pending = [i for i, r in enumerate(job["results"]) if r is None]
    if not pending:
        finalize_job(job_id, cancelled=ctrl["cancel"].is_set())
        return

    def process_one(index):
        c = get_control(job_id)
        while c["pause"].is_set() and not c["cancel"].is_set():
            time.sleep(0.5)
        if c["cancel"].is_set():
            return None
        sess = requests.Session()
        try:
            return process_gene(sess, species, genes[index], fetch)
        finally:
            sess.close()

    executor = ThreadPoolExecutor(max_workers=MAX_WORKERS)
    try:
        futures = {}
        for index in pending:
            futures[executor.submit(process_one, index)] = index

        for fut in as_completed(futures):
            index = futures[fut]
            if ctrl["cancel"].is_set():
                continue
            try:
                res = fut.result()
            except Exception as exc:  # noqa: BLE001
                res = {
                    "gene_id": genes[index],
                    "transcript_id": "",
                    "translation_id": "",
                    "pfam": "-",
                    "panther": "-",
                    "cdna_length": None,
                    "protein_length": None,
                    "error": "处理异常: %s" % exc,
                    "protein_seq": None,
                    "cds_seq": None,
                }
            if res is not None:
                with STORE_LOCK:
                    job["results"][index] = res
                    job["done"] = sum(1 for r in job["results"] if r)
                    save_job(job)
    finally:
        executor.shutdown(wait=True)

    finalize_job(job_id, cancelled=ctrl["cancel"].is_set())


def start_runner(job_id):
    with RUNNERS_LOCK:
        if job_id in RUNNERS:
            return
        RUNNERS.add(job_id)

    def _run():
        try:
            run_lookup_job(job_id)
        finally:
            with RUNNERS_LOCK:
                RUNNERS.discard(job_id)

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()


# ---------------------------------------------------------------------------
# 页面
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.route("/manual")
def manual():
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


@app.route("/api/species/example", methods=["GET"])
def api_species_example():
    species = (request.args.get("species") or "").strip()
    example = SPECIES_EXAMPLE_GENES.get(species)
    return jsonify({"species": species, "example": example or None})


# ---------------------------------------------------------------------------
# 任务：创建 / 进度 / 控制 / 列表 / 日志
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
    job = {
        "id": job_id,
        "status": "queued",
        "species": species,
        "genes": genes,
        "fetch_sequences": fetch_sequences,
        "total": len(genes),
        "done": 0,
        "results": [None] * len(genes),
        "timestamp": timestamp,
        "created_at": now.isoformat(timespec="seconds"),
        "updated_at": now.isoformat(timespec="seconds"),
        "error": "",
        "log": [],
    }
    with STORE_LOCK:
        JOB_STORE[job_id] = job
        save_job(job)
    append_log(job, "任务已创建：%d 个基因，物种 %s" % (len(genes), species))
    start_runner(job_id)
    return jsonify({"job_id": job_id, "total": len(genes), "timestamp": timestamp})


@app.route("/api/progress/<job_id>", methods=["GET"])
def api_progress(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    results = [r for r in (job.get("results") or []) if r]
    payload = {
        "status": job.get("status"),
        "done": sum(1 for r in (job.get("results") or []) if r),
        "total": job.get("total"),
        "fetch_sequences": job.get("fetch_sequences", False),
        "timestamp": job.get("timestamp"),
        "cancelled": job.get("status") == "cancelled",
        "results": [public_result(r) for r in results],
    }
    failed = sum(1 for r in results if r.get("error"))
    payload["stats"] = {
        "total": job.get("total", 0),
        "success": len(results) - failed,
        "failed": failed,
    }
    return jsonify(payload)


@app.route("/api/jobs", methods=["GET"])
def api_jobs():
    with STORE_LOCK:
        items = []
        for jid, j in JOB_STORE.items():
            items.append(
                {
                    "job_id": jid,
                    "species": j.get("species"),
                    "status": j.get("status"),
                    "total": j.get("total"),
                    "done": sum(1 for r in (j.get("results") or []) if r),
                    "timestamp": j.get("timestamp"),
                    "created_at": j.get("created_at"),
                    "updated_at": j.get("updated_at"),
                }
            )
    items.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    return jsonify({"jobs": items})


@app.route("/api/job/<job_id>/log", methods=["GET"])
def api_job_log(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    log_path = _log_path(job_id)
    lines = []
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8") as f:
            lines = [line.rstrip("\n") for line in f.readlines()[-500:]]
    return jsonify({"log": lines})


@app.route("/api/job/<job_id>/pause", methods=["POST"])
def api_pause(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    ctrl = get_control(job_id)
    ctrl["pause"].set()
    set_job_status(job_id, "paused")
    append_log(job, "任务已暂停（可恢复）")
    return jsonify({"ok": True, "status": "paused"})


@app.route("/api/job/<job_id>/resume", methods=["POST"])
def api_resume(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    ctrl = get_control(job_id)
    ctrl["pause"].clear()
    ctrl["cancel"].clear()
    set_job_status(job_id, "running")
    append_log(job, "任务已恢复")
    start_runner(job_id)
    return jsonify({"ok": True, "status": "running"})


@app.route("/api/job/<job_id>/cancel", methods=["POST"])
def api_cancel(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    ctrl = get_control(job_id)
    ctrl["cancel"].set()
    ctrl["pause"].clear()
    set_job_status(job_id, "cancelled")
    append_log(job, "任务已中断（保留已完成结果）")
    return jsonify({"ok": True, "status": "cancelled"})


@app.route("/api/job/<job_id>", methods=["DELETE"])
def api_delete_job(job_id):
    with STORE_LOCK:
        JOB_STORE.pop(job_id, None)
    with CONTROLS_LOCK:
        CONTROLS.pop(job_id, None)
    for p in (_job_path(job_id), _log_path(job_id)):
        try:
            if os.path.exists(p):
                os.remove(p)
        except OSError:  # noqa: BLE001
            pass
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# 导出：Excel / FASTA（文件名 = 任务提交时间 YYYYMMDDHHMM）
# ---------------------------------------------------------------------------
def get_job_results(job_id, gene_ids=None):
    job = get_job(job_id)
    if not job:
        return None
    results = [r for r in (job.get("results") or []) if r]
    if not results:
        return None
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
        return jsonify({"error": "任务不存在或暂无结果"}), 404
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
    seq_type = payload.get("type")
    if seq_type not in ("protein", "cds"):
        return jsonify({"error": "序列类型不合法"}), 400
    job = get_job(payload.get("job_id"))
    results = get_job_results(payload.get("job_id"), payload.get("gene_ids"))
    if results is None:
        return jsonify({"error": "任务不存在或暂无结果"}), 404
    seq_key = "protein_seq" if seq_type == "protein" else "cds_seq"
    lines = []
    for r in results:
        seq = r.get(seq_key)
        if not seq:
            continue
        lines.append(f">{r['gene_id']}|{r['transcript_id'] or 'no_transcript'}")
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
        data = {"email": email, "title": "GeneFunctionExplorer %s" % r["gene_id"], "sequence": fasta}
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

    if jobs and not any_success and any(r.get("protein_seq") for r in results):
        rows = ensembl_feature_rows(results)
        message = "InterProScan 暂不可用"
        if last_error:
            message += "（%s）" % last_error
        message += "，已回退为 Ensembl 预计算的 InterPro 结构域注释"
        return jsonify({"mode": "ensembl", "rows": rows, "message": message})

    return jsonify({"mode": "iprscan", "jobs": jobs})


def ensembl_feature_rows(results):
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
    payload = request.get_json(force=True, silent=True) or {}
    results = get_job_results(payload.get("job_id"), payload.get("gene_ids"))
    if results is None:
        return jsonify({"error": "任务不存在或尚未完成"}), 404
    return jsonify({"rows": ensembl_feature_rows(results)})


@app.route("/api/interpro/status/<job_id>", methods=["GET"])
def api_interpro_status(job_id):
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


# 启动时恢复磁盘上的任务
load_jobs_from_disk()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
