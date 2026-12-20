from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import html
import io
import json
import mimetypes
import secrets
import socket
import sqlite3
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from .documents import DocumentError, MAX_BYTES, read_document
from .engine import combine_facts, compare, endpoint_url, extract_ai, extract_rules, model_status

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "web"


class LocalHTTPServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR can allow two workbenches on the same port,
    # producing stale versions or inconsistent CSRF tokens across requests.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")
    allow_reuse_port = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.root / "workspace.sqlite3", check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, payload TEXT NOT NULL);"
                              "CREATE TABLE IF NOT EXISTS settings(id TEXT PRIMARY KEY, payload TEXT NOT NULL);")
        self.db.commit()

    def get(self, project_id):
        with self.lock:
            row = self.db.execute("SELECT payload FROM projects WHERE id=?", (project_id,)).fetchone()
            if row is None:
                raise ValueError("找不到这组材料，请重新选择。")
            return json.loads(row[0])

    def save(self, p):
        p["updated"] = timestamp()
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO projects VALUES(?,?)", (p["id"], json.dumps(p, ensure_ascii=False)))
            self.db.commit()

    def list(self):
        with self.lock:
            projects = [json.loads(r[0]) for r in self.db.execute("SELECT payload FROM projects")]
        return [{"id": p["id"], "name": p["name"], "updated": p["updated"], "count": len(p["documents"]),
                 "pending": sum(f["status"] == "pending" for f in p["findings"])}
                for p in sorted(projects, key=lambda p: p["updated"], reverse=True)]

    def delete(self, project_id):
        with self.lock:
            self.get(project_id)
            self.db.execute("DELETE FROM projects WHERE id=?", (project_id,))
            self.db.commit()

    def config(self):
        with self.lock:
            r = self.db.execute("SELECT payload FROM settings WHERE id='model'").fetchone()
        return json.loads(r[0]) if r else {"endpoint": "http://127.0.0.1:8088/v1", "model": "Spark-X2.5-4B"}

    def set_config(self, value):
        endpoint_url(value["endpoint"], "/models")
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES('model',?)", (json.dumps(value),))
            self.db.commit()


def new_project(name):
    return {"id": secrets.token_hex(8), "name": name, "created": timestamp(), "updated": timestamp(),
            "documents": [], "facts": [], "findings": [], "analysis": None}


class App:
    def __init__(self, data):
        self.store = Store(data)
        self.jobs = {}
        self.lock = threading.RLock()
        self.token = secrets.token_urlsafe(32)

    def active(self, pid):
        return next((j for j in self.jobs.values() if j["project_id"] == pid and j["status"] == "running"), None)

    def idle(self, pid):
        if self.active(pid):
            raise ValueError("这组材料正在核对，请先停止或等待完成。")

    def analyze(self, pid, use_ai):
        with self.lock:
            if any(j["status"] == "running" for j in self.jobs.values()):
                raise ValueError("已有核对任务正在运行，请等待完成，避免占用过多资源。")
            p = self.store.get(pid)
            if len(p["documents"]) < 2:
                raise ValueError("至少导入两份材料后再开始核对。")
            config = self.store.config()
            if use_ai:
                status = model_status(config["endpoint"])
                if not status["available"]:
                    raise ValueError("本地模型尚未连接。请先启动 Spark 并检测连接，或选择“规则核对”。")
                if config["model"] not in status["models"]:
                    raise ValueError("选择的模型未加载，请在本地模型设置中选择实际返回的模型。")
            jid = secrets.token_hex(8)
            job = {"id": jid, "project_id": pid, "status": "running", "message": "正在提取明确字段", "progress": 0, "cancel": threading.Event()}
            self.jobs[jid] = job
        threading.Thread(target=self._guarded_run, args=(job, p, use_ai, config), daemon=True).start()
        return self.job_view(job)

    @staticmethod
    def job_view(job):
        return {k: v for k, v in job.items() if k != "cancel"}

    def _guarded_run(self, job, p, use_ai, config):
        try:
            self._run(job, p, use_ai, config)
        except Exception as exc:
            # Keep the previous complete stored result if an internal step fails.
            with self.lock:
                job.update(status="failed", progress=100, error_type=type(exc).__name__,
                           message="本次核对未完成，之前的结果仍保留。请重试或重新导入材料。")

    def _run(self, job, p, use_ai, config):
        started = time.perf_counter()
        previous = {f["id"]: f for f in p["findings"]}
        facts = extract_rules(p["documents"])
        rule_count = len(facts)
        warnings, ai_metrics = [], None
        state = "rules"
        try:
            if use_ai:
                def progress(message, i, total):
                    with self.lock:
                        job.update(message=message, progress=round(10 + 80 * i / max(total, 1)))
                ai_facts, ai_metrics = extract_ai(p["documents"], config["endpoint"], config["model"], job["cancel"], progress)
                facts = combine_facts(facts, ai_facts)
                state = "ai"
                if ai_metrics["skipped_blocks"]:
                    warnings.append(f"AI 未覆盖 {ai_metrics['skipped_blocks']} 段（超长段落或超出单次 12 组限制），规则仍检查全部已解析段落。")
                if ai_metrics["rejected"]:
                    warnings.append(f"已丢弃 {ai_metrics['rejected']} 条格式或原文证据未通过校验的 AI 输出。")
                if ai_metrics.get("failed_batches"):
                    warnings.append(f"有 {ai_metrics['failed_batches']} 组 AI 输出未能解析，未计为已检查；可重新核对。")
                if ai_metrics.get("failed_batches") or ai_metrics["skipped_blocks"]:
                    state = "ai_partial"
            if job["cancel"].is_set():
                raise InterruptedError()
        except InterruptedError:
            state = "cancelled"
            warnings.append("本次 AI 核对已停止；只保留完整规则结果，未将部分 AI 输出计入结论。")
            facts = extract_rules(p["documents"])
        except Exception as exc:
            state = "ai_error"
            warnings.append("AI 补充未完成（连接超时、返回格式或服务错误）；当前为完整规则结果。可检查模型后重试。")
            job["error_type"] = type(exc).__name__
            facts = extract_rules(p["documents"])
        p["facts"] = facts
        p["findings"] = compare(facts)
        for finding in p["findings"]:
            if finding["id"] in previous:
                finding["status"] = previous[finding["id"]]["status"]
                finding["note"] = previous[finding["id"]].get("note", "")
        p["analysis"] = {"at": timestamp(), "mode": state, "seconds": round(time.perf_counter() - started, 2),
                         "rule_facts": rule_count, "ai_facts": sum(f["origin"] == "spark" for f in facts),
                         "model": config["model"] if use_ai else None, "metrics": ai_metrics, "warnings": warnings,
                         "coverage": "仅比较已提取的同名字段；不检查材料完整性、不验证事实真伪。所选材料应属于同一对象与同一阶段。"}
        self.store.save(p)
        with self.lock:
            job.update(status="cancelled" if state == "cancelled" else "partial" if state in {"ai_error", "ai_partial"} else "done",
                       progress=100, message="核对已停止" if state == "cancelled" else "AI 未完成，规则结果已保存" if state == "ai_error" else "AI 部分完成，请查看覆盖说明" if state == "ai_partial" else "核对完成")


def export_report(p, fmt):
    statuses = {"pending": "待确认", "confirmed": "确认需修改", "ignored": "已忽略"}
    if fmt == "json":
        return json.dumps({"application": "同据", "version": __version__, "exported_at": timestamp(),
                           "project": p}, ensure_ascii=False, indent=2).encode(), "application/json; charset=utf-8"
    if fmt == "csv":
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(["核对项", "来源", "状态", "备注", "文件", "位置", "提取值", "原文证据"])
        def safe(value):
            text = str(value)
            return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text
        for f in p["findings"]:
            for e in f["evidence"]:
                writer.writerow([safe(v) for v in [f["key"], f["origin"], statuses[f["status"]], f["note"], e["document_name"], e["location"], e["value"], e["quote"]]])
        return ("\ufeff" + out.getvalue()).encode(), "text/csv; charset=utf-8"
    esc = lambda s: html.escape(str(s))
    items = []
    for f in p["findings"]:
        evidence = "".join(f"<tr><td>{esc(e['document_name'])}<br><small>{esc(e['location'])}</small></td><td>{esc(e['value'])}</td><td>{esc(e['quote'])}</td></tr>" for e in f["evidence"])
        items.append(f"<section><h2>{esc(f['title'])} <small>{statuses[f['status']]}</small></h2><p>{esc(f['explanation'])}</p><p>来源：{'AI 提取＋程序比较' if f['origin']=='spark' else '规则提取＋程序比较'}</p><table><tr><th>文件与位置</th><th>取值</th><th>原文证据</th></tr>{evidence}</table><p>复核备注：{esc(f['note'] or '未填写')}</p></section>")
    analysis = p.get("analysis") or {}
    notices = "".join(f"<li>{esc(w)}</li>" for w in analysis.get("warnings", []))
    docs = "".join(f"<li>{esc(d['name'])} · SHA-256 {d['sha256']}</li>" for d in p["documents"])
    page = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{esc(p['name'])} · 同据核对报告</title>
<style>body{{font:15px/1.8 system-ui,'Microsoft YaHei',sans-serif;color:#243347;max-width:1050px;margin:40px auto;padding:0 24px}}h1{{color:#243f84}}section{{border-top:1px solid #d7deea;padding:18px 0}}small{{font-size:12px;color:#607086}}table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;border:1px solid #dae0e9;padding:10px;vertical-align:top;overflow-wrap:anywhere}}th{{background:#f2f5fa}}.notice{{padding:15px;background:#f2f5fa}}@media print{{section{{break-inside:avoid}}body{{margin:0}}}}</style>
<h1>{esc(p['name'])}</h1><p>同据材料核对报告 · {esc(timestamp())} · v{__version__}</p>
<div class="notice">差异是待复核线索，不代表材料错误。原文件未修改。<br>{esc(analysis.get('coverage','尚未执行核对'))}<br>模式：{esc(analysis.get('mode','未核对'))}；模型：{esc(analysis.get('model') or '未使用')}；耗时：{analysis.get('seconds',0)} 秒<ul>{notices}</ul></div>
<p>共 {len(p['documents'])} 份材料，{len(p['findings'])} 项差异。</p>{''.join(items) or '<p>未发现已提取字段之间的差异，不代表所有内容均一致。</p>'}
<h2>材料指纹</h2><ul>{docs}</ul><p>报告可能含原文敏感内容，请确认后分享。</p></html>"""
    return page.encode(), "text/html; charset=utf-8"


def handler_for(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Tongju/" + __version__

        def log_message(self, fmt, *args):
            pass

        def headers_out(self, status, ctype, size, attachment=None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            if attachment:
                self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
            self.end_headers()

        def send_json(self, value, status=200):
            raw = json.dumps(value, ensure_ascii=False).encode()
            self.headers_out(status, "application/json; charset=utf-8", len(raw))
            self.wfile.write(raw)

        def valid_host(self):
            return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

        def do_GET(self):
            if not self.valid_host():
                self.send_json({"error": "仅允许本机访问。"}, 403)
                return
            url = urlparse(self.path)
            qs = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if url.path == "/api/state":
                    self.send_json({"version": __version__, "token": app.token, "projects": app.store.list(), "config": app.store.config()})
                elif url.path == "/api/project":
                    p = app.store.get(qs.get("id", ""))
                    with app.lock:
                        active = app.active(p["id"])
                        p["active_job"] = app.job_view(active) if active else None
                    self.send_json(p)
                elif url.path == "/api/job":
                    with app.lock:
                        job = app.jobs.get(qs.get("id"))
                        if not job:
                            raise ValueError("任务不存在，请刷新材料组。")
                        self.send_json(app.job_view(job))
                elif url.path == "/api/export":
                    fmt = qs.get("format", "html")
                    if fmt not in {"html", "json", "csv"}:
                        raise ValueError("不支持的导出格式。")
                    p = app.store.get(qs.get("id", ""))
                    raw, ctype = export_report(p, fmt)
                    self.headers_out(200, ctype, len(raw), f"Tongju-report.{fmt}")
                    self.wfile.write(raw)
                else:
                    rel = "index.html" if url.path == "/" else url.path.lstrip("/")
                    file = (STATIC / rel).resolve()
                    if not file.is_relative_to(STATIC.resolve()) or not file.is_file():
                        self.send_json({"error": "页面不存在。"}, 404)
                        return
                    raw = file.read_bytes()
                    self.headers_out(200, mimetypes.guess_type(file.name)[0] or "application/octet-stream", len(raw))
                    self.wfile.write(raw)
            except ValueError as e:
                self.send_json({"error": str(e)}, 400)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            origin = self.headers.get("Origin")
            allowed = {f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"}
            if not self.valid_host() or origin and origin not in allowed or self.headers.get("X-App-Token") != app.token:
                self.send_json({"error": "请求校验失败，请刷新页面后重试。"}, 403)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 18 * 1024 * 1024:
                    raise ValueError("请求过大或内容为空。")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("请求格式错误。")
                route = urlparse(self.path).path
                with app.lock:
                    if route == "/api/create":
                        name = str(body.get("name", "未命名材料组")).strip()[:80]
                        p = new_project(name or "未命名材料组")
                        app.store.save(p)
                        self.send_json(p)
                    elif route == "/api/demo":
                        p = new_project("社区读书日 · 材料核对示例")
                        for file in sorted((ROOT / "examples").glob("*")):
                            if file.suffix in {".docx", ".xlsx", ".txt"}:
                                p["documents"].append(read_document(file.name, file.read_bytes()))
                        app.store.save(p)
                        self.send_json(p)
                    elif route == "/api/upload":
                        p = app.store.get(body.get("id", ""))
                        app.idle(p["id"])
                        if len(p["documents"]) >= 12:
                            raise ValueError("每组最多 12 份文件，请新建另一组材料。")
                        try:
                            raw = base64.b64decode(body.get("data", ""), validate=True)
                        except (ValueError, TypeError) as e:
                            raise ValueError("上传内容无效，请重新选择文件。") from e
                        doc = read_document(str(body.get("name", "")), raw)
                        if any(d["sha256"] == doc["sha256"] for d in p["documents"]):
                            raise ValueError("相同内容的文件已在这组材料中。")
                        p["documents"].append(doc)
                        p.update(facts=[], findings=[], analysis=None)
                        app.store.save(p)
                        self.send_json(p)
                    elif route == "/api/remove":
                        p = app.store.get(body.get("id", ""))
                        app.idle(p["id"])
                        p["documents"] = [d for d in p["documents"] if d["id"] != body.get("document_id")]
                        p.update(facts=[], findings=[], analysis=None)
                        app.store.save(p)
                        self.send_json(p)
                    elif route == "/api/rename":
                        p = app.store.get(body.get("id", ""))
                        app.idle(p["id"])
                        p["name"] = str(body.get("name", "")).strip()[:80] or p["name"]
                        app.store.save(p)
                        self.send_json(p)
                    elif route == "/api/delete":
                        pid = str(body.get("id", ""))
                        app.idle(pid)
                        app.store.delete(pid)
                        self.send_json({"ok": True})
                    elif route == "/api/review":
                        p = app.store.get(body.get("id", ""))
                        app.idle(p["id"])
                        status = body.get("status")
                        if status not in {"pending", "confirmed", "ignored"}:
                            raise ValueError("复核状态无效。")
                        finding = next((f for f in p["findings"] if f["id"] == body.get("finding_id")), None)
                        if not finding:
                            raise ValueError("这条差异已变化，请重新选择。")
                        finding.update(status=status, note=str(body.get("note", ""))[:2000], reviewed_at=timestamp())
                        app.store.save(p)
                        self.send_json(p)
                    elif route == "/api/analyze":
                        self.send_json(app.analyze(body.get("id", ""), body.get("use_ai") is True))
                    elif route == "/api/cancel":
                        job = app.jobs.get(body.get("job_id"))
                        if not job:
                            raise ValueError("找不到正在执行的任务。")
                        job["cancel"].set()
                        self.send_json({"ok": True, "message": "已请求停止，正在关闭本次模型连接并保存规则结果。"})
                    elif route == "/api/config":
                        config = {"endpoint": str(body.get("endpoint", "")), "model": str(body.get("model", ""))[:200]}
                        app.store.set_config(config)
                        self.send_json(config)
                    elif route == "/api/model-status":
                        self.send_json(model_status(str(body.get("endpoint") or app.store.config()["endpoint"])))
                    else:
                        self.send_json({"error": "接口不存在。"}, 404)
            except (ValueError, DocumentError) as e:
                self.send_json({"error": str(e)}, 400)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:
                self.send_json({"error": "处理失败，原文件未修改。请检查文件并重试。"}, 500)

    return Handler


def main():
    parser = argparse.ArgumentParser(description="同据 · 本地材料核对")
    parser.add_argument("--port", type=int, default=8792)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    app = App(args.data)
    try:
        server = LocalHTTPServer(("127.0.0.1", args.port), handler_for(app))
    except OSError:
        print(f"端口 {args.port} 已占用。若同据已运行，请打开 http://127.0.0.1:{args.port}/；否则用 --port 指定其他端口。")
        return 1
    print(f"同据 v{__version__} 已启动：http://127.0.0.1:{server.server_port}/", flush=True)
    print(f"数据保存在 {args.data.resolve()}，Ctrl+C 停止。", flush=True)
    if args.open:
        webbrowser.open(f"http://127.0.0.1:{server.server_port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
