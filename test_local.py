# -*- coding: utf-8 -*-
"""
GeneFunctionExplorer 本地端到端测试脚本
========================================
前置条件：app.py 已在 http://127.0.0.1:5000 启动（python app.py）。

用法：
    python test_local.py            # 默认 3 个基因 + 获取序列，不跑 InterPro（耗时）
    python test_local.py --interpro # 额外提交 InterProScan（可能需数分钟）

依赖：requests、openpyxl（与 requirements.txt 一致）。
"""

import argparse
import io
import sys
import time

import requests
from openpyxl import load_workbook

BASE = "http://127.0.0.1:5000"
SPECIES = "homo_sapiens"
GENES = ["BRCA2", "TP53", "EGFR"]


def poll_until_done(job_id, timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = requests.get(f"{BASE}/api/progress/{job_id}", timeout=10)
        r.raise_for_status()
        data = r.json()
        if data.get("status") == "done":
            return data
        sys.stdout.write(f"\r  处理中 {data.get('done')}/{data.get('total')} ... ")
        sys.stdout.flush()
        time.sleep(1)
    raise TimeoutError("任务超时")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--interpro", action="store_true", help="额外提交 InterProScan 验证（耗时）")
    parser.add_argument("--email", default="", help="提交 InterProScan 用的真实邮箱（example.com 会被 EBI 拒绝）")
    parser.add_argument("--base", default=BASE)
    args = parser.parse_args()

    print("=" * 64)
    print("GeneFunctionExplorer 本地测试")
    print(f"基因组版本: {SPECIES} | 基因: {', '.join(GENES)} | 获取序列: True")
    print("=" * 64)

    # 1) 提交
    print("[1/5] 提交基因列表 ...")
    r = requests.post(
        f"{BASE}/api/lookup",
        json={"species": SPECIES, "genes": GENES, "fetch_sequences": True},
        timeout=30,
    )
    r.raise_for_status()
    job_id = r.json()["job_id"]
    print(f"  job_id = {job_id}")

    # 2) 轮询进度
    print("[2/5] 轮询进度 ...")
    data = poll_until_done(job_id)
    results = data["results"]
    stats = data["stats"]
    print(f"\n  完成: 共 {stats['total']}，成功 {stats['success']}，失败 {stats['failed']}")
    for res in results:
        flag = "OK " if not res["error"] else "ERR"
        print(
            f"  [{flag}] {res['gene_id']:8s} -> {res['transcript_id'] or '-':18s} "
            f"cDNA={res['cdna_length']} aa={res['protein_length']} "
            f"pfam={'有' if res['pfam'] != '-' else '无'} panther={'有' if res['panther'] != '-' else '无'}"
            + (f" | {res['error']}" if res["error"] else "")
        )

    assert stats["total"] == 3, "基因总数应为 3"
    assert stats["success"] >= 1, "至少应有 1 个基因成功"

    # 3) 导出 Excel
    print("[3/5] 导出 Excel ...")
    r = requests.post(
        f"{BASE}/api/export/excel",
        json={"job_id": job_id, "gene_ids": [x["gene_id"] for x in results]},
        timeout=30,
    )
    r.raise_for_status()
    assert r.content[:2] == b"PK", "Excel 应为 xlsx(zip) 格式"
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb.active
    headers = [c.value for c in ws[1]]
    assert headers == [
        "Gene ID",
        "Transcript ID",
        "Pfam",
        "PANTHER",
        "cDNA length (bp)",
        "Protein length (aa)",
    ], f"表头顺序错误: {headers}"
    print(f"  Excel 列序正确: {headers}，共 {ws.max_row - 1} 行数据")

    # 4) 导出 fasta
    print("[4/5] 导出 Protein / CDS fasta ...")
    for seq_type in ("protein", "cds"):
        r = requests.post(
            f"{BASE}/api/export/fasta",
            json={"job_id": job_id, "type": seq_type, "gene_ids": [x["gene_id"] for x in results]},
            timeout=30,
        )
        r.raise_for_status()
        text = r.content.decode("utf-8")
        lines = text.splitlines()
        headers_seen = [l for l in lines if l.startswith(">")]
        seq_lines = [l for l in lines if not l.startswith(">") and l.strip()]
        assert headers_seen, f"{seq_type} fasta 缺少序列头"
        assert all(len(l) <= 60 for l in seq_lines), "序列未按 60 字符换行"
        print(f"  {seq_type}: {len(headers_seen)} 条序列，序列头示例 {headers_seen[0]}，最长行 {max(map(len, seq_lines or [0]))} 字符")

    # 5) InterPro（可选）
    if args.interpro:
        print("[5/5] 提交 InterProScan（可选，耗时）...")
        email = (args.email or "").strip()
        target = next((x for x in results if x.get("has_protein")), None)
        if target is None:
            print("  没有可用的蛋白序列，跳过")
        elif not email:
            print("  需要真实邮箱：--email you@yourlab.org（EBI 会拒绝 example.com 等测试域名），已跳过")
        else:
            r = requests.post(
                f"{BASE}/api/interpro/submit",
                json={
                    "job_id": job_id,
                    "gene_ids": [target["gene_id"]],
                    "email": email,
                },
                timeout=180,
            )
            r.raise_for_status()
            data = r.json()
            if data.get("mode") == "ensembl":
                print(f"  InterProScan 不可用，已回退: {data.get('message')}")
                print(f"  回退结果 {len(data.get('rows') or [])} 条")
            else:
                jobs = data.get("jobs") or []
                print(f"  提交 {len(jobs)} 个任务")
                for j in jobs:
                    if j.get("interpro_job_id"):
                        print(f"    {j['gene_id']} -> InterProScan job {j['interpro_job_id']}")
                    else:
                        print(f"    {j['gene_id']} 提交失败: {j.get('error')}")
                if jobs and jobs[0].get("interpro_job_id"):
                    iid = jobs[0]["interpro_job_id"]
                    st = {}
                    for _ in range(120):
                        st = requests.get(f"{BASE}/api/interpro/status/{iid}", timeout=15).json()
                        print(f"    status={st.get('status')}")
                        if str(st.get("status", "")).upper() in ("FINISHED", "FAILURE", "ERROR", "NOT_FOUND"):
                            break
                        time.sleep(5)
                    if str(st.get("status", "")).upper() == "FINISHED":
                        rr = requests.get(f"{BASE}/api/interpro/result/{iid}", timeout=60).json()
                        print(f"    验证结果 {len(rr.get('rows', []))} 条")
    else:
        print("[5/5] 跳过 InterProScan（加 --interpro 可开启）")

    print("=" * 64)
    print("测试通过 [OK]")
    print("=" * 64)


if __name__ == "__main__":
    main()
