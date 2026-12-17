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
APP_VERSION = "1.3.0"
MAX_WORKERS = int(os.environ.get("GFE_WORKERS", "12"))  # 并发线程数
MAX_RPS = float(os.environ.get("GFE_RPS", "14"))        # 全局请求速率上限（次/秒）
MAX_GENE_ATTEMPTS = 5                                   # 单个基因最多查找/重试次数
MAX_AUTO_RETRY = MAX_GENE_ATTEMPTS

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
SPECIES_TAXIDS = {}   # species name -> taxon id（用于 UniProt organism 过滤）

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


_THREAD_SESSION = threading.local()


def get_thread_session():
    """每线程复用一个 requests.Session（连接池复用，避免每个基因重新 TLS 握手）。"""
    s = getattr(_THREAD_SESSION, "session", None)
    if s is None:
        s = requests.Session()
        adapter = requests.adapters.HTTPAdapter(pool_connections=64, pool_maxsize=64)
        s.mount("https://", adapter)
        s.mount("http://", adapter)
        _THREAD_SESSION.session = s
    return s


def job_timing(job):
    """计算已用时间 / 平均每基因耗时 / 剩余时间预估。"""
    started = job.get("started_ts")
    if not started:
        return {"elapsed_seconds": 0, "avg_seconds": 0, "eta_seconds": 0,
                "genes_per_minute": 0, "remaining": job.get("total", 0) - job.get("done", 0)}
    finished = job.get("finished_ts")
    now = finished if finished else time.time()
    paused_total = job.get("paused_total", 0.0)
    paused_ts = job.get("paused_ts")
    if paused_ts:
        now = paused_ts
    elapsed = max(0.0, now - started - paused_total)
    done = sum(1 for r in (job.get("results") or []) if r)
    total = job.get("total", 0)
    remaining = max(0, total - done)
    avg = (elapsed / done) if done > 0 else 0
    eta = avg * remaining
    gpm = (done / elapsed * 60) if elapsed > 0 else 0
    return {
        "elapsed_seconds": round(elapsed, 1),
        "avg_seconds": round(avg, 2),
        "eta_seconds": round(eta, 1),
        "genes_per_minute": round(gpm, 1),
        "remaining": remaining,
    }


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
        job["finished_ts"] = time.time()
        if job.get("paused_ts"):
            job["paused_total"] = job.get("paused_total", 0.0) + (time.time() - job["paused_ts"])
            job["paused_ts"] = None
        save_job(job)
    append_log(
        job,
        ("任务已中断" if cancelled else "任务完成") + "：完成 %d/%d" % (job["done"], job["total"]),
    )
    try:
        write_report(job_id)
    except Exception:  # noqa: BLE001
        pass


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
        nm = s.get("name") or ""
        if nm and s.get("taxon_id"):
            SPECIES_TAXIDS[nm] = s.get("taxon_id")
        species.append(
            {
                "name": nm,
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
        job.setdefault("attempts", [0] * len(genes))
        if not job.get("started_ts"):
            job["started_ts"] = time.time()
        job.setdefault("paused_total", 0.0)
        job.pop("paused_ts", None)
        job.setdefault("retries", 0)
        save_job(job)

    append_log(job, "任务启动：%d 个基因，并发线程 %d，限速 %.1f req/s" % (len(genes), MAX_WORKERS, MAX_RPS))

    while True:
        pending = [i for i, r in enumerate(job["results"]) if r is None]
        if not pending:
            break

        def process_one(index):
            c = get_control(job_id)
            while c["pause"].is_set() and not c["cancel"].is_set():
                time.sleep(0.5)
            if c["cancel"].is_set():
                return None
            return process_gene(get_thread_session(), species, genes[index], fetch)

        executor = ThreadPoolExecutor(max_workers=MAX_WORKERS)
        try:
            futures = {executor.submit(process_one, index): index for index in pending}
            for fut in as_completed(futures):
                index = futures[fut]
                if ctrl["cancel"].is_set():
                    continue
                try:
                    res = fut.result()
                except Exception as exc:  # noqa: BLE001
                    res = {
                        "gene_id": genes[index], "transcript_id": "", "translation_id": "",
                        "pfam": "-", "panther": "-", "cdna_length": None, "protein_length": None,
                        "error": "处理异常: %s" % exc, "protein_seq": None, "cds_seq": None,
                    }
                if res is not None:
                    with STORE_LOCK:
                        job["results"][index] = res
                        attempts = job.setdefault("attempts", [0] * len(genes))
                        if index < len(attempts):
                            attempts[index] += 1
                        job["done"] = sum(1 for r in job["results"] if r)
                        job["updated_at"] = datetime.now().isoformat(timespec="seconds")
                        save_job(job)
        finally:
            executor.shutdown(wait=True)

        if ctrl["cancel"].is_set():
            break

        # 只重试失败的基因（成功结果保留），每个基因最多 MAX_GENE_ATTEMPTS 次
        attempts = job.setdefault("attempts", [0] * len(genes))
        failed_idx = [i for i, r in enumerate(job["results"])
                      if r and r.get("error") and attempts[i] < MAX_GENE_ATTEMPTS]
        if failed_idx:
            retry_no = max(attempts[i] for i in failed_idx) + 1
            with STORE_LOCK:
                for i in failed_idx:
                    job["results"][i] = None
                job["done"] = sum(1 for r in job["results"] if r)
                job["retries"] = job.get("retries", 0) + 1
                job["retry_note"] = "正在重试失败的基因（第 %d 次，%d 个），运行成功的结果已保留" % (
                    retry_no, len(failed_idx))
                job["updated_at"] = datetime.now().isoformat(timespec="seconds")
                save_job(job)
            append_log(job, job["retry_note"])
            continue
        break

    # 重试耗尽：标记需要人工查找的基因
    job_state = get_job(job_id)
    if job_state and not ctrl["cancel"].is_set():
        attempts = job_state.setdefault("attempts", [0] * len(genes))
        manual = []
        for i, r in enumerate(job_state["results"]):
            if r and r.get("error") and attempts[i] >= MAX_GENE_ATTEMPTS:
                r["manual_check"] = True
                manual.append(r["gene_id"])
        with STORE_LOCK:
            job_state["manual_genes"] = manual
            job_state["retry_note"] = (
                "以下基因重试 %d 次仍失败，请人工查找：%s" % (MAX_GENE_ATTEMPTS, ", ".join(manual))
            ) if manual else ""
            save_job(job_state)
        if manual:
            append_log(job_state, job_state["retry_note"])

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
    payload["timing"] = job_timing(job)
    payload["retries"] = job.get("retries", 0)
    payload["retry_note"] = job.get("retry_note", "")
    payload["manual_genes"] = job.get("manual_genes", [])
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
    with STORE_LOCK:
        if not job.get("paused_ts"):
            job["paused_ts"] = time.time()
        job["status"] = "paused"
        job["updated_at"] = datetime.now().isoformat(timespec="seconds")
        save_job(job)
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
    with STORE_LOCK:
        if job.get("paused_ts"):
            job["paused_total"] = job.get("paused_total", 0.0) + (time.time() - job["paused_ts"])
            job["paused_ts"] = None
        job["status"] = "running"
        job["updated_at"] = datetime.now().isoformat(timespec="seconds")
        save_job(job)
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


# ===========================================================================
# v1.3 扩展：归类总结 / 技术报告 / 知识注释
# ===========================================================================
import platform  # noqa: E402

KNOWLEDGE_DIR = os.path.join(DATA_DIR, "knowledge")
os.makedirs(KNOWLEDGE_DIR, exist_ok=True)
EXAMPLE_CACHE_PATH = os.path.join(DATA_DIR, "example_genes.json")
_KNOW_CACHE = {}
_KNOW_LOCK = threading.Lock()
_IPR_CACHE = {}
_IPR_LOCK = threading.Lock()
_EXAMPLE_LOCK = threading.Lock()


# -------------------------- 示例基因动态回退 -------------------------------
def _load_example_cache():
    try:
        with open(EXAMPLE_CACHE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def resolve_example_gene(species):
    """优先用内置示例表；未收录的物种尝试从 Ensembl 动态取一个基因 ID。"""
    if species in SPECIES_EXAMPLE_GENES:
        return SPECIES_EXAMPLE_GENES[species]
    with _EXAMPLE_LOCK:
        cache = _load_example_cache()
    if species in cache:
        return cache[species]
    example = None
    try:
        headers = {"Content-Type": "application/json"}
        r = requests.get(ENSEMBLE_BASE + "/info/assembly/" + species, headers=headers, timeout=20)
        if r.status_code == 200:
            asm = r.json()
            chroms = []
            for reg in asm.get("top_level_region") or []:
                name = reg.get("name") or ""
                length = reg.get("length") or 0
                if reg.get("coord_system") == "chromosome" and length > 100000:
                    chroms.append((name, length))
            if not chroms:
                for reg in asm.get("top_level_region") or []:
                    name = reg.get("name") or ""
                    length = reg.get("length") or 0
                    if name and length > 100000:
                        chroms.append((name, length))
            if chroms:
                chrom = sorted(chroms, key=lambda x: -x[1])[0][0]
                rr = requests.get(
                    ENSEMBLE_BASE + "/overlap/region/%s/%s:1-1000000" % (species, chrom),
                    headers=headers, params={"feature": "gene"}, timeout=20)
                if rr.status_code == 200:
                    arr = rr.json()
                    if isinstance(arr, list) and arr:
                        gid = arr[0].get("id") or arr[0].get("gene_id")
                        if gid:
                            example = gid
    except Exception:  # noqa: BLE001
        example = None
    if example:
        with _EXAMPLE_LOCK:
            cache = _load_example_cache()
            cache[species] = example
            try:
                with open(EXAMPLE_CACHE_PATH, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False)
            except OSError:
                pass
    return example


@app.route("/api/species/example", methods=["GET"])
def api_species_example():
    species = (request.args.get("species") or "").strip()
    example = resolve_example_gene(species) if species else None
    return jsonify({"species": species, "example": example})


# ------------------------------- 归类总结 -----------------------------------
def _parse_domain_parts(cell):
    parts = []
    for p in str(cell or "").split("; "):
        p = p.strip()
        if not p or p == "-":
            continue
        acc = p.split(" ", 1)[0]
        name = p[len(acc):].strip()
        parts.append((acc, name))
    return parts


def build_summary(job):
    results = [r for r in (job.get("results") or []) if r]
    total = len(results)
    failed = sum(1 for r in results if r.get("error"))
    success = total - failed
    pfam = {}
    panther = {}
    for r in results:
        if r.get("error"):
            continue
        for acc, name in _parse_domain_parts(r.get("pfam")):
            g = pfam.setdefault(acc, {"accession": acc, "name": name, "genes": []})
            if r["gene_id"] not in g["genes"]:
                g["genes"].append(r["gene_id"])
            if name and not g["name"]:
                g["name"] = name
        for acc, name in _parse_domain_parts(r.get("panther")):
            g = panther.setdefault(acc, {"accession": acc, "name": name, "genes": []})
            if r["gene_id"] not in g["genes"]:
                g["genes"].append(r["gene_id"])
            if name and not g["name"]:
                g["name"] = name

    def _lst(d):
        out = [{"accession": g["accession"], "name": g["name"], "count": len(g["genes"]), "genes": g["genes"]}
               for g in d.values()]
        out.sort(key=lambda x: (-x["count"], x["accession"]))
        return out

    unannotated = [r["gene_id"] for r in results if not r.get("error")
                   and r.get("pfam") == "-" and r.get("panther") == "-"]
    failed_genes = [{"gene_id": r["gene_id"], "error": r.get("error", "")}
                    for r in results if r.get("error")]
    return {"total": total, "success": success, "failed": failed,
            "pfam": _lst(pfam), "panther": _lst(panther),
            "unannotated": unannotated, "failed_genes": failed_genes}


@app.route("/api/summary/<job_id>", methods=["GET"])
def api_summary(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    return jsonify(build_summary(job))


@app.route("/api/export/summary/excel", methods=["POST"])
def api_export_summary_excel():
    payload = request.get_json(force=True, silent=True) or {}
    job = get_job(payload.get("job_id"))
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    s = build_summary(job)
    wb = Workbook()
    ws = wb.active
    ws.title = "归类总结"
    ws.append(["GeneFunctionExplorer 归类总结"])
    ws.append(["任务时间", job_timestamp(job)])
    ws.append(["物种", job.get("species", "")])
    ws.append(["基因总数", s["total"]])
    ws.append(["成功", s["success"]])
    ws.append(["失败", s["failed"]])
    ws.append([])
    ws.append(["Pfam 结构域", "描述", "基因数", "基因列表"])
    for g in s["pfam"]:
        ws.append([g["accession"], g["name"], g["count"], "; ".join(g["genes"])])
    ws.append([])
    ws.append(["PANTHER 家族", "描述", "基因数", "基因列表"])
    for g in s["panther"]:
        ws.append([g["accession"], g["name"], g["count"], "; ".join(g["genes"])])
    ws.append([])
    ws.append(["未注释基因", "; ".join(s["unannotated"])])
    for i, w in enumerate([20, 40, 10, 80], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws2 = wb.create_sheet("失败基因")
    ws2.append(["Gene ID", "Error"])
    for f in s["failed_genes"]:
        ws2.append([f["gene_id"], f["error"]])
    ws2.column_dimensions["A"].width = 22
    ws2.column_dimensions["B"].width = 80
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="%s_summary.xlsx" % job_timestamp(job),
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ------------------------------- 技术报告 -----------------------------------
def _report_path(job_id):
    return os.path.join(JOBS_DIR, job_id + ".report.txt")


def build_report(job):
    s = build_summary(job)
    t = job_timing(job)
    lines = []
    lines.append("GeneFunctionExplorer 技术报告 v%s" % APP_VERSION)
    lines.append("=" * 60)
    lines.append("任务 ID: %s" % job.get("id"))
    lines.append("提交时间: %s" % job.get("created_at", ""))
    lines.append("最后更新: %s" % job.get("updated_at", ""))
    lines.append("物种: %s" % job.get("species", ""))
    lines.append("状态: %s" % job.get("status"))
    lines.append("基因数: %d | 已完成: %d | 成功: %d | 失败: %d" % (s["total"], job.get("done", 0), s["success"], s["failed"]))
    lines.append("重试轮次: %d（单基因最多 %d 次）" % (job.get("retries", 0), MAX_GENE_ATTEMPTS))
    lines.append("耗时: %.1fs | 平均每基因: %.2fs | 速率: %.1f 基因/分钟 | 剩余预估: %.1fs" % (
        t["elapsed_seconds"], t["avg_seconds"], t["genes_per_minute"], t["eta_seconds"]))
    lines.append("并发线程: %d | 限速: %.1f req/s | 请求超时: %ds | 重试: %d 次" % (
        MAX_WORKERS, MAX_RPS, REQUEST_TIMEOUT, MAX_RETRIES))
    lines.append("Python: %s | 平台: %s" % (platform.python_version(), platform.platform()))
    lines.append("数据源: https://rest.ensembl.org ; https://www.ebi.ac.uk/interpro/")
    lines.append("")
    lines.append("失败基因明细:")
    if s["failed_genes"]:
        for f in s["failed_genes"]:
            lines.append("  - %s: %s" % (f["gene_id"], f["error"]))
    else:
        lines.append("  (无)")
    if job.get("manual_genes"):
        lines.append("需人工查找的基因: " + ", ".join(job.get("manual_genes") or []))
    lines.append("")
    lines.append("未注释基因: %s" % ("; ".join(s["unannotated"]) if s["unannotated"] else "(无)"))
    lines.append("")
    lines.append("工作日志:")
    for line in (job.get("log") or [])[-200:]:
        lines.append("  " + line)
    return "\n".join(lines) + "\n"


def write_report(job_id):
    job = get_job(job_id)
    if not job:
        return
    try:
        with open(_report_path(job_id), "w", encoding="utf-8") as f:
            f.write(build_report(job))
    except OSError:  # noqa: BLE001
        pass


@app.route("/api/report/<job_id>", methods=["GET"])
def api_report(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    text = build_report(job)
    buf = io.BytesIO(text.encode("utf-8"))
    return send_file(buf, as_attachment=True, download_name="%s_report.txt" % job_timestamp(job),
                     mimetype="text/plain")


# ---------------------------- 知识注释（UniProt/InterPro/NCBI） -------------
def _uniprot_for_gene(gene, species=None):
    try:
        q = "gene_exact:%s" % gene
        tid = SPECIES_TAXIDS.get(species or "")
        if tid:
            q += " AND organism_id:%s" % tid
        r = requests.get(
            "https://rest.uniprot.org/uniprotkb/search",
            params={"query": q, "format": "json", "size": 1,
                    "fields": "accession,protein_name,length,cc_function,xref_interpro,organism_name"},
            timeout=20)
        if r.status_code != 200:
            return {}
        hits = (r.json() or {}).get("results") or []
        if not hits:
            return {}
        h = hits[0]
        name = ((((h.get("proteinDescription") or {}).get("recommendedName") or {}).get("fullName") or {})
                .get("value") or "")
        func = ""
        for c in h.get("comments") or []:
            if c.get("commentType") == "FUNCTION":
                texts = c.get("texts") or []
                func = " ".join(t.get("value", "") for t in texts if isinstance(t, dict))
                break
        iprs = []
        for x in h.get("uniProtKBCrossReferences") or []:
            if x.get("database") == "InterPro":
                for p in x.get("properties") or []:
                    if p.get("key") == "id" and p.get("value"):
                        iprs.append(p["value"])
        return {"accession": h.get("primaryAccession") or "", "protein_name": name,
                "function": func[:1200], "length": (h.get("sequence") or {}).get("length"),
                "interpro": list(dict.fromkeys(iprs))[:8],
                "organism": ((h.get("organism") or {}).get("scientificName") or "")}
    except Exception:  # noqa: BLE001
        return {}


def _parse_interpro_metadata(meta):
    """解析 InterPro metadata 的通用结构（name / description / literature / wikipedia）。"""
    name = meta.get("name")
    if isinstance(name, dict):
        name = name.get("name") or name.get("short") or ""
    desc = meta.get("description") or ""
    if isinstance(desc, list):
        parts = []
        for d in desc:
            if isinstance(d, dict):
                parts.append(str(d.get("text") or ""))
            else:
                parts.append(str(d))
        desc = " ".join(parts)
    desc = re.sub(r"<[^>]+>", " ", str(desc))
    desc = re.sub(r"\s+", " ", desc).strip()
    refs = []
    lit = meta.get("literature")
    items = list(lit.values()) if isinstance(lit, dict) else (lit if isinstance(lit, list) else [])
    for it in items[:5]:
        if isinstance(it, dict):
            authors = it.get("authors")
            if isinstance(authors, list):
                authors = ", ".join(str(a) for a in authors)
            refs.append({
                "title": it.get("title") or "",
                "authors": authors or "",
                "year": it.get("year") or "",
                "pmid": it.get("PMID") or it.get("pmid") or "",
                "doi": it.get("DOI_URL") or "",
            })
    wp = ""
    wd = meta.get("wikipedia")
    if isinstance(wd, list) and wd and isinstance(wd[0], dict):
        wp = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(wd[0].get("extract") or ""))).strip()[:500]
    return {"name": name if isinstance(name, str) else "",
            "type": meta.get("type") or "", "description": desc[:900],
            "references": refs, "wikipedia": wp}


def _interpro_entry(entry_id, db="interpro"):
    key = db + ":" + entry_id
    with _IPR_LOCK:
        cached = _IPR_CACHE.get(key)
    if cached and (cached.get("name") or cached.get("description")):
        return cached
    res = {"id": entry_id, "name": "", "type": "", "description": "", "references": [], "wikipedia": ""}
    for attempt in range(3):
        try:
            r = requests.get("https://www.ebi.ac.uk/interpro/api/entry/%s/%s/" % (db, entry_id),
                             headers={"Accept": "application/json"}, timeout=25)
            if r.status_code == 200:
                meta = (r.json() or {}).get("metadata") or {}
                parsed = _parse_interpro_metadata(meta)
                res.update(parsed)
                res["id"] = meta.get("accession") or entry_id
                if res.get("name") or res.get("description"):
                    break
        except Exception:  # noqa: BLE001
            pass
        if attempt < 2:
            time.sleep(2)
    # 只缓存成功结果，避免把临时失败缓存成永久空值
    if res.get("name") or res.get("description"):
        with _IPR_LOCK:
            _IPR_CACHE[key] = res
    return res


def _ncbi_gene(gene):
    try:
        r = requests.get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
                         params={"db": "gene", "term": "%s[Sym]" % gene, "retmode": "json", "retmax": 1},
                         timeout=15)
        ids = ((r.json().get("esearchresult") or {}).get("idlist") or [])
        if not ids:
            return {}
        s = requests.get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
                         params={"db": "gene", "id": ids[0], "retmode": "json"}, timeout=15)
        d = ((s.json().get("result") or {}).get(ids[0]) or {})
        return {"gene_id": ids[0], "description": d.get("description") or "",
                "summary": (d.get("summary") or "")[:800]}
    except Exception:  # noqa: BLE001
        return {}


def _europepmc_refs(gene):
    try:
        r = requests.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                         params={"query": gene, "format": "json", "pageSize": 3}, timeout=15)
        hits = (r.json().get("resultList") or {}).get("result") or []
        refs = []
        for h in hits[:3]:
            refs.append({"title": h.get("title") or "", "authors": h.get("authorString") or "",
                         "year": h.get("pubYear") or "", "pmid": h.get("pmid") or "",
                         "doi": h.get("doi") or ""})
        return refs
    except Exception:  # noqa: BLE001
        return []


def build_knowledge_row(species, gene, result=None):
    """构建一个基因的知识注释行。

    优先使用结果里已有的 Pfam / PANTHER 注释 → InterPro 查询结构域介绍、功能与文献，
    这样即使 UniProt / NCBI 没有该基因（如小麦 TRIDC 基因），也能得到结构域知识。
    """
    result = result or {}
    uni = _uniprot_for_gene(gene, species)
    domains = []
    refs = []

    # 1) 结果中的 Pfam 注释 -> InterPro (pfam) 条目
    for acc, name in _parse_domain_parts(result.get("pfam")):
        e = _interpro_entry(acc, "pfam")
        if e.get("name") or e.get("description"):
            domains.append({
                "id": acc, "interpro_id": e.get("id") or "", "name": e.get("name") or name,
                "type": e.get("type") or "domain", "description": e.get("description") or "",
                "references": e.get("references") or [],
            })
            refs.extend(e.get("references") or [])
        else:
            # InterPro 暂时不可用时的回退：至少用结果里的 Pfam 名称
            domains.append({
                "id": acc, "interpro_id": "", "name": name or acc, "type": "domain",
                "description": "", "references": [],
            })

    # 2) 结果中的 PANTHER 家族
    for acc, name in _parse_domain_parts(result.get("panther")):
        domains.append({
            "id": acc, "interpro_id": "", "name": name or acc, "type": "family",
            "description": "", "references": [],
        })

    # 3) UniProt 的 InterPro 交叉引用（补充）
    for ipr in uni.get("interpro", []):
        if any(d.get("id") == ipr for d in domains):
            continue
        e = _interpro_entry(ipr, "interpro")
        if e.get("name") or e.get("description"):
            domains.append({
                "id": ipr, "interpro_id": e.get("id") or ipr, "name": e.get("name") or "",
                "type": e.get("type") or "domain", "description": e.get("description") or "",
                "references": e.get("references") or [],
            })
            refs.extend(e.get("references") or [])

    ncbi = _ncbi_gene(gene)
    refs.extend(_europepmc_refs(gene))
    # 去重
    seen, allrefs = set(), []
    for ref in refs:
        k = (str(ref.get("pmid") or "") + "|" + str(ref.get("title") or ""))[:120]
        if k.strip("|") and k not in seen:
            seen.add(k)
            allrefs.append(ref)

    return {"gene_id": gene, "uniprot": uni.get("accession", ""),
            "protein_name": uni.get("protein_name", ""), "function": uni.get("function", ""),
            "domains": domains, "ncbi": ncbi, "refs": allrefs[:8],
            "organism": uni.get("organism", "")}


def build_knowledge_summary(rows):
    annotated = sum(1 for r in rows if r.get("uniprot") or r.get("domains") or r.get("ncbi"))
    counts = {}
    for r in rows:
        for d in r.get("domains") or []:
            nm = d.get("name") or d.get("id")
            if nm:
                counts[nm] = counts.get(nm, 0) + 1
    top = sorted(counts.items(), key=lambda x: -x[1])[:5]
    lines = ["知识注释总结", "-" * 40,
             "共处理 %d 个基因，其中 %d 个获得 UniProt/InterPro/NCBI 注释。" % (len(rows), annotated)]
    if top:
        lines.append("主要结构域：" + "；".join("%s（%d 个基因）" % (k, v) for k, v in top))
    funcs = [r.get("function") for r in rows if r.get("function")]
    if funcs:
        lines.append("功能要点：" + funcs[0][:400])
    lines.append("注：以上信息汇总自 UniProt、InterPro、NCBI Gene 与 Europe PMC，仅供科研参考。")
    return "\n".join(lines)


def compute_knowledge(job, limit=20):
    results = [r for r in (job.get("results") or []) if r and not r.get("error")]
    gene_ids = [r["gene_id"] for r in results][:limit]
    by_gene = {r["gene_id"]: r for r in results}
    species = job.get("species", "")

    def _key(g):
        return species + "|" + g

    rows = []
    with _KNOW_LOCK:
        cached = dict(_KNOW_CACHE)
    missing = [g for g in gene_ids if _key(g) not in cached]
    if missing:
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(build_knowledge_row, species, g, by_gene.get(g)): g for g in missing}
            for f in as_completed(futs):
                g = futs[f]
                try:
                    cached[_key(g)] = f.result()
                except Exception:  # noqa: BLE001
                    cached[_key(g)] = {"gene_id": g, "uniprot": "", "protein_name": "", "function": "",
                                       "domains": [], "ncbi": {}, "refs": [], "organism": ""}
        with _KNOW_LOCK:
            _KNOW_CACHE.update({_key(g): cached[_key(g)] for g in missing})
    for g in gene_ids:
        rows.append(cached.get(_key(g), {"gene_id": g, "uniprot": "", "protein_name": "", "function": "",
                                         "domains": [], "ncbi": {}, "refs": [], "organism": ""}))
    return {"rows": rows, "summary": build_knowledge_summary(rows),
            "total": len(results), "processed": len(rows),
            "truncated": len(results) > len(rows)}


@app.route("/api/knowledge/<job_id>", methods=["GET"])
def api_knowledge(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    try:
        limit = max(1, min(int(request.args.get("limit", 20)), 100))
    except ValueError:
        limit = 20
    return jsonify(compute_knowledge(job, limit))


@app.route("/api/export/knowledge/text", methods=["POST"])
def api_export_knowledge_text():
    payload = request.get_json(force=True, silent=True) or {}
    job = get_job(payload.get("job_id"))
    if not job:
        return jsonify({"error": "任务不存在"}), 404
    try:
        limit = max(1, min(int(payload.get("limit", 20)), 100))
    except (TypeError, ValueError):
        limit = 20
    data = compute_knowledge(job, limit)
    lines = [data["summary"], "", "知识注释表", "=" * 60]
    for r in data["rows"]:
        lines.append("Gene: %s" % r.get("gene_id", ""))
        lines.append("  UniProt: %s | Protein: %s" % (r.get("uniprot", ""), r.get("protein_name", "")))
        lines.append("  Function: %s" % (r.get("function", "")[:600]))
        for d in r.get("domains") or []:
            lines.append("  Domain: %s %s (%s) - %s" % (d.get("id", ""), d.get("name", ""),
                                                        d.get("type", ""), d.get("description", "")[:300]))
        ncbi = r.get("ncbi") or {}
        if ncbi:
            lines.append("  NCBI Gene ID: %s | %s" % (ncbi.get("gene_id", ""), ncbi.get("description", "")))
        for ref in r.get("refs") or []:
            lines.append("  Ref: %s (%s) %s PMID:%s" % (ref.get("authors", ""), ref.get("year", ""),
                                                         ref.get("title", ""), ref.get("pmid", "")))
        lines.append("")
    buf = io.BytesIO(("\n".join(lines)).encode("utf-8"))
    return send_file(buf, as_attachment=True, download_name="%s_knowledge.txt" % job_timestamp(job),
                     mimetype="text/plain")


# 启动时恢复磁盘上的任务
load_jobs_from_disk()


if __name__ == "__main__":
    import webbrowser

    # 双击图标 / 运行 start.bat 后自动在浏览器打开（可用 GFE_OPEN_BROWSER=0 关闭）
    if os.environ.get("GFE_OPEN_BROWSER", "1") != "0":
        threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
