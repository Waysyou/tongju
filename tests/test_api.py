"""Real HTTP/SQLite verification; no cloud and no running model required."""
import base64
import csv
import io
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import error, request
from unittest.mock import patch

from tongju.server import App, LocalHTTPServer, Store, export_report, handler_for, new_project
from tongju.engine import make_fact


class APITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="tongju-api-")
        self.app = App(Path(self.temp.name))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self.app))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.token = self.call("/api/state")[1]["token"]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.app.store.db.close()
        self.temp.cleanup()

    def call(self, path, data=None, headers=None):
        hdr = {"Content-Type": "application/json", "X-App-Token": self.app.token}
        hdr.update(headers or {})
        req = request.Request(self.base + path,
                              data=json.dumps(data, ensure_ascii=False).encode() if data is not None else None,
                              headers=hdr)
        try:
            with request.urlopen(req, timeout=5) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if "application/json" in resp.headers.get("Content-Type", "") else raw
        except error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def upload(self, project_id, name, text):
        return self.call("/api/upload", {"id": project_id, "name": name, "data": base64.b64encode(text.encode()).decode()})

    def finish(self, job):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status, current = self.call("/api/job?id=" + job["id"])
            self.assertEqual(status, 200)
            if current["status"] != "running":
                return current
            time.sleep(0.02)
        self.fail("规则核对任务未在5秒内结束")

    def test_upload_analyze_review_persist_and_export(self):
        status, project = self.call("/api/create", {"name": "真实HTTP闭环"})
        self.assertEqual(status, 200)
        pid = project["id"]
        self.assertEqual(self.upload(pid, "方案.txt", "活动名称：读书日\n活动日期：2026-11-15\n预算总额：5000元")[0], 200)
        self.assertEqual(self.upload(pid, "通知.txt", "活动名称：读书日\n活动日期：2026-11-16\n预算总额：0.5万元")[0], 200)
        status, job = self.call("/api/analyze", {"id": pid, "use_ai": False})
        self.assertEqual(status, 200)
        self.assertEqual(self.finish(job)["status"], "done")
        status, project = self.call("/api/project?id=" + pid)
        self.assertEqual(project["analysis"]["mode"], "rules")
        self.assertEqual([f["key"] for f in project["findings"]], ["活动日期"])
        fid = project["findings"][0]["id"]
        note = "已核对：以通知日期为准；=SUM(1,2)仅为备注"
        status, reviewed = self.call("/api/review", {"id": pid, "finding_id": fid, "status": "confirmed", "note": note})
        self.assertEqual(status, 200)
        self.assertEqual(reviewed["findings"][0]["status"], "confirmed")
        reopened = Store(Path(self.temp.name))
        try:
            saved = reopened.get(pid)
            self.assertEqual(saved["findings"][0]["note"], note)
        finally:
            reopened.db.close()
        for fmt in ("html", "csv", "json"):
            status, exported = self.call(f"/api/export?id={pid}&format={fmt}")
            self.assertEqual(status, 200)
            if fmt == "json":
                self.assertEqual(exported["project"]["findings"][0]["note"], note)
            else:
                self.assertIn("活动日期", exported.decode("utf-8-sig"))
        # Rechecking unchanged input preserves the review attached to identical evidence.
        status, job = self.call("/api/analyze", {"id": pid, "use_ai": False})
        self.finish(job)
        project = self.call("/api/project?id=" + pid)[1]
        self.assertEqual(project["findings"][0]["status"], "confirmed")

    def test_duplicate_and_invalid_upload_do_not_replace_prior_material(self):
        pid = self.call("/api/create", {"name": "上传错误"})[1]["id"]
        self.assertEqual(self.upload(pid, "a.txt", "活动名称：读书日")[0], 200)
        self.assertEqual(self.upload(pid, "b.txt", "活动名称：读书日")[0], 400)
        self.assertEqual(self.call("/api/upload", {"id": pid, "name": "a.txt", "data": "!not-base64"})[0], 400)
        self.assertEqual(len(self.call("/api/project?id=" + pid)[1]["documents"]), 1)

    def test_csrf_origin_host_and_endpoint_validation(self):
        self.assertEqual(self.call("/api/create", {"name": "bad"}, {"X-App-Token": "wrong"})[0], 403)
        self.assertEqual(self.call("/api/create", {"name": "bad"}, {"Origin": "http://evil.test"})[0], 403)
        self.assertEqual(self.call("/api/state", headers={"Host": "evil.test"})[0], 403)
        self.assertEqual(self.call("/api/config", {"endpoint": "https://example.com/v1", "model": "x"})[0], 400)

    def test_unavailable_model_is_reported_without_faking_ai_results(self):
        pid = self.call("/api/create", {"name": "未连接AI"})[1]["id"]
        self.upload(pid, "a.txt", "活动名称：读书日\n参与人数：30人")
        self.upload(pid, "b.txt", "活动名称：读书日\n参与人数：35人")
        # Port 1 is not a model endpoint, and no persistent external model is touched.
        self.call("/api/config", {"endpoint": "http://127.0.0.1:1/v1", "model": "Spark-X2.5-4B"})
        status, result = self.call("/api/analyze", {"id": pid, "use_ai": True})
        self.assertEqual(status, 400)
        self.assertIn("error", result)
        self.assertIsNone(self.call("/api/project?id=" + pid)[1]["analysis"])

    def test_demo_contains_real_supported_material(self):
        status, project = self.call("/api/demo", {})
        self.assertEqual(status, 200)
        self.assertEqual({d["format"] for d in project["documents"]}, {"DOCX", "XLSX", "TXT"})
        self.assertTrue(all(d["blocks"] for d in project["documents"]))
        status, job = self.call("/api/analyze", {"id": project["id"], "use_ai": False})
        self.assertEqual(status, 200)
        self.finish(job)
        checked = self.call("/api/project?id=" + project["id"])[1]
        self.assertTrue({"活动日期", "预算总额", "活动地点"}.issubset({f["key"] for f in checked["findings"]}))

    def test_active_job_survives_refresh_and_cancel_allows_retry(self):
        pid = self.call("/api/create", {"name": "任务状态"})[1]["id"]
        self.upload(pid, "a.txt", "活动名称：读书日\n参与人数：30人")
        self.upload(pid, "b.txt", "活动名称：读书日\n参与人数：35人")
        entered = threading.Event()

        def controlled_extraction(documents, endpoint, model, cancelled, progress):
            entered.set()
            if not cancelled.wait(3):
                raise RuntimeError("测试未收到取消请求")
            raise InterruptedError("测试中的本地提取已取消")

        with patch("tongju.server.model_status", return_value={"available": True, "models": ["Spark-X2.5-4B"]}), \
                patch("tongju.server.extract_ai", side_effect=controlled_extraction):
            status, job = self.call("/api/analyze", {"id": pid, "use_ai": True})
            self.assertEqual(status, 200)
            self.assertTrue(entered.wait(2))
            # A fresh HTTP request, as used after refresh/switching projects, restores the running job.
            refreshed = self.call("/api/project?id=" + pid)[1]
            self.assertEqual(refreshed["active_job"]["id"], job["id"])
            self.assertEqual(refreshed["active_job"]["status"], "running")
            self.assertNotIn("cancel", refreshed["active_job"])
            self.assertEqual(self.call("/api/delete", {"id": pid})[0], 400)
            self.assertEqual(self.call("/api/rename", {"id": pid, "name": "不能覆盖运行任务"})[0], 400)
            self.assertEqual(self.call("/api/cancel", {"job_id": job["id"]})[0], 200)
            self.assertEqual(self.finish(job)["status"], "cancelled")

        refreshed = self.call("/api/project?id=" + pid)[1]
        self.assertIsNone(refreshed["active_job"])
        self.assertEqual(refreshed["analysis"]["mode"], "cancelled")
        self.assertEqual(refreshed["analysis"]["ai_facts"], 0)
        self.assertTrue(refreshed["findings"], "取消AI后仍保留完整规则结果")
        status, retry = self.call("/api/analyze", {"id": pid, "use_ai": False})
        self.assertEqual(status, 200)
        self.assertEqual(self.finish(retry)["status"], "done")

    def test_material_change_invalidates_prior_analysis_and_review(self):
        pid = self.call("/api/create", {"name": "材料变化"})[1]["id"]
        self.upload(pid, "a.txt", "活动名称：读书日\n参与人数：30人")
        self.upload(pid, "b.txt", "活动名称：读书日\n参与人数：35人")
        self.finish(self.call("/api/analyze", {"id": pid, "use_ai": False})[1])
        project = self.call("/api/project?id=" + pid)[1]
        self.assertTrue(project["findings"])
        fid = project["findings"][0]["id"]
        self.call("/api/review", {"id": pid, "finding_id": fid, "status": "ignored", "note": "旧材料复核"})
        changed = self.upload(pid, "c.txt", "活动名称：读书日\n活动地点：图书馆")[1]
        self.assertIsNone(changed["analysis"])
        self.assertEqual(changed["findings"], [])
        self.assertEqual(changed["facts"], [])
        removed = self.call("/api/remove", {"id": pid, "document_id": changed["documents"][-1]["id"]})[1]
        self.assertEqual(len(removed["documents"]), 2)
        self.assertIsNone(removed["analysis"])

    def test_rename_delete_and_export_format_validation(self):
        pid = self.call("/api/create", {"name": "待改名"})[1]["id"]
        status, renamed = self.call("/api/rename", {"id": pid, "name": "已改名"})
        self.assertEqual(status, 200)
        self.assertEqual(renamed["name"], "已改名")
        self.assertEqual(self.call("/api/export?id=" + pid + "&format=exe")[0], 400)
        self.assertEqual(self.call("/api/delete", {"id": pid})[0], 200)
        self.assertNotIn(pid, {p["id"] for p in self.call("/api/state")[1]["projects"]})
        self.assertEqual(self.call("/api/project?id=" + pid)[0], 400)
        reopened = Store(Path(self.temp.name))
        try:
            with self.assertRaises(ValueError):
                reopened.get(pid)
        finally:
            reopened.db.close()

    def test_internal_failure_preserves_prior_result_and_releases_job(self):
        pid = self.call("/api/create", {"name": "内部失败恢复"})[1]["id"]
        self.upload(pid, "a.txt", "活动名称：读书日\n参与人数：30人")
        self.upload(pid, "b.txt", "活动名称：读书日\n参与人数：35人")
        self.finish(self.call("/api/analyze", {"id": pid, "use_ai": False})[1])
        p = self.call("/api/project?id=" + pid)[1]
        self.call("/api/review", {"id": pid, "finding_id": p["findings"][0]["id"],
                                  "status": "confirmed", "note": "保留上次人工复核"})
        for failed_step in ("extract_rules", "compare"):
            with self.subTest(failed_step=failed_step):
                before = self.call("/api/project?id=" + pid)[1]
                with patch("tongju.server." + failed_step, side_effect=RuntimeError("模拟内部失败")):
                    status, job = self.call("/api/analyze", {"id": pid, "use_ai": False})
                    self.assertEqual(status, 200)
                    ended = self.finish(job)
                    self.assertEqual(ended["status"], "failed")
                    self.assertEqual(ended["error_type"], "RuntimeError")
                after = self.call("/api/project?id=" + pid)[1]
                self.assertIsNone(after["active_job"])
                self.assertEqual(after["analysis"], before["analysis"])
                self.assertEqual(after["findings"], before["findings"])
                retry = self.call("/api/analyze", {"id": pid, "use_ai": False})
                self.assertEqual(retry[0], 200)
                self.assertEqual(self.finish(retry[1])["status"], "done")

    def test_incomplete_ai_coverage_is_partial_and_keeps_traceable_ai_facts(self):
        pid = self.call("/api/create", {"name": "部分AI覆盖"})[1]["id"]
        self.upload(pid, "a.txt", "活动名称：读书日\n参与人数：30人")
        self.upload(pid, "b.txt", "活动名称：读书日\n本次活动安排三十五人参加。")
        p = self.call("/api/project?id=" + pid)[1]
        source = p["documents"][1]
        block = source["blocks"][-1]
        fact = make_fact(source, block, "参与人数", "三十五人", block["text"], "spark")
        self.assertIsNotNone(fact)
        for coverage in ({"failed_batches": 1, "skipped_blocks": 0}, {"failed_batches": 0, "skipped_blocks": 1}):
            with self.subTest(coverage=coverage):
                metrics = dict(coverage, calls=1, seconds=0.1, rejected=0, processed_blocks=1,
                               batches=2, model="Spark-X2.5-4B")
                with patch("tongju.server.model_status", return_value={"available": True, "models": ["Spark-X2.5-4B"]}), \
                        patch("tongju.server.extract_ai", return_value=([fact], metrics)):
                    status, job = self.call("/api/analyze", {"id": pid, "use_ai": True})
                    self.assertEqual(status, 200)
                    self.assertEqual(self.finish(job)["status"], "partial")
                checked = self.call("/api/project?id=" + pid)[1]
                self.assertEqual(checked["analysis"]["mode"], "ai_partial")
                self.assertTrue(checked["analysis"]["warnings"])
                self.assertEqual(checked["analysis"]["ai_facts"], 1)
                self.assertTrue(any(f["origin"] == "spark" for f in checked["facts"]))
                self.assertIsNone(checked["active_job"])
                report = self.call(f"/api/export?id={pid}&format=json")[1]
                self.assertEqual(report["project"]["analysis"]["mode"], "ai_partial")


class SocketBindingTests(unittest.TestCase):
    def test_workbench_excludes_another_listener_on_its_port(self):
        first = LocalHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        try:
            with self.assertRaises(OSError):
                duplicate = ThreadingHTTPServer(first.server_address, BaseHTTPRequestHandler)
                duplicate.server_close()
        finally:
            first.server_close()


class ExportTests(unittest.TestCase):
    def test_html_escapes_user_content_and_csv_neutralizes_formula_cells(self):
        project = new_project('<script>alert("x")</script>')
        project["findings"] = [{"title": "<img src=x onerror=alert(1)>", "key": "预算", "origin": "rule", "status": "pending",
                                "note": "=HYPERLINK(\"https://evil.test\")", "explanation": "<b>原文</b>",
                                "evidence": [{"document_name": "+external.txt", "location": "@A1", "value": "-1+1", "quote": "<script>evil()</script>"}]}]
        report = export_report(project, "html")[0].decode()
        self.assertNotIn("<script>", report)
        self.assertNotIn("<img src=x", report)
        self.assertIn("&lt;script&gt;", report)
        rows = list(csv.reader(io.StringIO(export_report(project, "csv")[0].decode("utf-8-sig"))))
        self.assertTrue(rows[1][3].startswith("'="))
        self.assertTrue(rows[1][4].startswith("'+"))
        self.assertTrue(rows[1][5].startswith("'@"))
        self.assertTrue(rows[1][6].startswith("'-"))


if __name__ == "__main__":
    unittest.main()
