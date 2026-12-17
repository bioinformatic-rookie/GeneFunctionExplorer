# -*- coding: utf-8 -*-
"""离线冒烟测试（不依赖外网，CI 使用）。

运行：python -m unittest discover -s tests -v
"""

import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import app as gfe  # noqa: E402


class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gfe.app.config.update(TESTING=True)
        cls.client = gfe.app.test_client()

    def test_healthz(self):
        r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"status": "ok"})

    def test_index_renders(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        for text in ("GeneFunctionExplorer", "基因组版本", "结果", "结构域验证"):
            self.assertIn(text, html)

    def test_species_divisions(self):
        r = self.client.get("/api/species")
        self.assertEqual(r.status_code, 200)
        divisions = r.get_json()["divisions"]
        self.assertEqual(len(divisions), 6)
        self.assertIn("EnsemblPlants", {d["name"] for d in divisions})

    def test_manual_download(self):
        r = self.client.get("/manual")
        self.assertEqual(r.status_code, 200)
        self.assertIn("wordprocessingml", r.headers.get("Content-Type", ""))
        self.assertEqual(r.data[:2], b"PK")
        r.close()

    def test_unknown_job_is_404_json(self):
        r = self.client.get("/api/progress/does-not-exist")
        self.assertEqual(r.status_code, 404)
        self.assertIn("error", r.get_json())

    def test_preview_unknown_job(self):
        r = self.client.post(
            "/api/interpro/preview", json={"job_id": "no-such-job", "gene_ids": []}
        )
        self.assertEqual(r.status_code, 404)

    def test_export_unknown_job(self):
        r = self.client.post(
            "/api/export/excel", json={"job_id": "no-such-job", "gene_ids": []}
        )
        self.assertEqual(r.status_code, 404)

    def test_species_example(self):
        r = self.client.get("/api/species/example?species=homo_sapiens")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["example"], "ENSG00000139618")

    def test_jobs_list(self):
        r = self.client.get("/api/jobs")
        self.assertEqual(r.status_code, 200)
        self.assertIn("jobs", r.get_json())

    def test_pause_unknown_job(self):
        r = self.client.post("/api/job/does-not-exist/pause")
        self.assertEqual(r.status_code, 404)

    def test_v13_unknown_jobs(self):
        for url in ("/api/summary/nope", "/api/report/nope", "/api/knowledge/nope"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 404)


class HelperTests(unittest.TestCase):
    def test_parse_genes_dedupes_and_trims(self):
        genes = gfe.parse_genes(["BRCA2", " BRCA2 ", "", "TP53,EGFR"])
        self.assertEqual(genes, ["BRCA2", "TP53", "EGFR"])

    def test_valid_email_blocks_example_domains(self):
        self.assertTrue(gfe.valid_email("researcher@lab.org"))
        self.assertFalse(gfe.valid_email("test@example.com"))
        self.assertFalse(gfe.valid_email("your@email.com"))
        self.assertFalse(gfe.valid_email(""))

    def test_extract_xml_error(self):
        xml = "<error><description>Blocked here</description></error>"
        self.assertEqual(gfe.extract_xml_error(xml), "Blocked here")

    def test_interpro_tsv_parser(self):
        tsv = (
            "TRIDC5AG031180|TRIDC5AG031180.2\tmd5\t797\tPfam\tPF00931\tNB-ARC\t"
            "180\t349\t5.6E-45\tT\t30-11-2026\tIPR002182\tNB-ARC\t-\t-"
        )
        rows = gfe.parse_interpro_tsv(tsv)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["gene_id"], "TRIDC5AG031180")
        self.assertEqual(row["accession"], "PF00931")
        self.assertEqual(row["interpro"], "IPR002182")
        self.assertEqual(row["type"], "domain")
        self.assertEqual(row["source"], "Pfam")

    def test_job_timestamp_format(self):
        ts = gfe.job_timestamp({"timestamp": "202612010123"})
        self.assertEqual(ts, "202612010123")

    def test_job_timing(self):
        job = {"started_ts": time.time() - 10, "results": [{"gene_id": "a"}, None], "total": 3, "done": 1}
        tm = gfe.job_timing(job)
        self.assertGreater(tm["avg_seconds"], 0)
        self.assertEqual(tm["remaining"], 2)
        self.assertGreater(tm["eta_seconds"], 0)

    def test_build_summary(self):
        job = {"results": [
            {"gene_id": "A", "pfam": "PF1 desc; PF2 d2", "panther": "PTHR1 fam", "error": ""},
            {"gene_id": "B", "pfam": "-", "panther": "-", "error": ""},
            {"gene_id": "C", "pfam": "-", "panther": "-", "error": "boom"},
        ]}
        s = gfe.build_summary(job)
        self.assertEqual(s["total"], 3)
        self.assertEqual(s["success"], 2)
        self.assertEqual(s["failed"], 1)
        self.assertEqual(s["pfam"][0]["accession"], "PF1")
        self.assertEqual(s["unannotated"], ["B"])


if __name__ == "__main__":
    unittest.main()
