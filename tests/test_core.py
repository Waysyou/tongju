import io
import json
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tongju.documents import DocumentError, read_document
from tongju.engine import combine_facts, compare, endpoint_url, extract_ai, extract_rules, make_fact, normalize
from tests.helpers import docx_bytes, xlsx_bytes


def text_doc(name, text):
    return read_document(name, text.encode("utf-8"))


class DocumentTests(unittest.TestCase):
    def test_docx_body_and_table_keep_distinguishable_locations(self):
        doc = read_document("方案.docx", docx_bytes(["活动名称：读书日", "参与人数：30人"], [("预算总额", "5000元")]))
        self.assertTrue(any("参与人数：30人" in b["text"] for b in doc["blocks"]))
        table = next(b for b in doc["blocks"] if "预算总额" in b["text"])
        self.assertIn("表", table["location"])
        self.assertTrue(table["id"])

    def test_xlsx_dates_and_formula_coverage(self):
        doc = read_document("预算.xlsx", xlsx_bytes())
        self.assertTrue(any("预算!A1:B1" in b["location"] and "5000" in b["text"] for b in doc["blocks"]))
        self.assertTrue(any("2026-11-15" in b["text"] for b in doc["blocks"]))
        self.assertFalse(any("999" in b["text"] for b in doc["blocks"]))
        self.assertTrue(any("公式" in w for w in doc["warnings"]))

    def test_text_line_positions_and_non_utf8(self):
        doc = read_document("旧编码.txt", "标题\n\n参与人数：30人".encode("gb18030"))
        self.assertEqual(doc["blocks"][-1]["location"], "第 3 行")

    def test_reject_invalid_office_and_xml_entities(self):
        with self.assertRaises(DocumentError):
            read_document("坏文件.docx", b"not a zip")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY s "boom">]><x>&s;</x>')
        with self.assertRaises(DocumentError):
            read_document("实体.docx", out.getvalue())

    def test_duplicate_content_has_stable_fingerprint(self):
        a, b = text_doc("a.txt", "项目名称：读书日"), text_doc("b.txt", "项目名称：读书日")
        self.assertEqual(a["sha256"], b["sha256"])
        self.assertEqual(a["blocks"][0]["id"], b["blocks"][0]["id"])


class ComparisonTests(unittest.TestCase):
    def test_equivalent_money_and_chinese_numbers(self):
        docs = [text_doc("a.txt", "活动名称：读书日\n预算总额：5000元\n参与人数：30人"),
                text_doc("b.txt", "活动名称：读书日\n预算总额：0.5万元\n参与人数：三十名")]
        facts = extract_rules(docs)
        self.assertEqual(len([f for f in facts if f["key"] in {"预算总额", "参与人数"}]), 4)
        self.assertEqual(compare(facts), [])

    def test_date_alias_and_real_difference_have_source_evidence(self):
        docs = [text_doc("方案.txt", "活动名称：读书日\n活动日期：2026年11月15日"), text_doc("通知.txt", "活动名称：读书日\n举办日期：2026-11-16")]
        findings = compare(extract_rules(docs))
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["key"], "活动日期")
        self.assertEqual(len(findings[0]["evidence"]), 2)
        self.assertTrue(all(e["quote"] in e["text"] for e in findings[0]["evidence"]))

    def test_missing_year_alone_is_not_a_difference(self):
        docs = [text_doc("a.txt", "活动名称：读书日\n活动日期：11月15日"), text_doc("b.txt", "活动名称：读书日\n活动日期：2026-11-15")]
        self.assertEqual(compare(extract_rules(docs)), [])

    def test_invalid_calendar_date_is_not_normalized(self):
        self.assertIsNone(normalize("活动日期", "2026年2月30日"))

    def test_partial_date_does_not_hide_conflicting_explicit_years(self):
        docs = [text_doc("a.txt", "活动名称：读书日\n活动日期：2025-11-15"),
                text_doc("b.txt", "活动名称：读书日\n活动日期：2026-11-15"),
                text_doc("c.txt", "活动名称：读书日\n活动日期：11月15日")]
        findings = compare(extract_rules(docs))
        self.assertTrue(any(f["key"] == "活动日期" for f in findings), "缺少年份的第三份材料不能掩盖两份明确年份的差异")

    def test_hypothetical_field_is_not_a_current_fact(self):
        doc = text_doc("假设.txt", "活动名称：读书日\n假设，参与人数：100人\n参与人数：30人")
        values = [f["value"] for f in extract_rules([doc]) if f["key"] == "参与人数"]
        self.assertEqual(values, ["30人"])

    def test_different_units_are_not_definite_value_conflicts(self):
        docs = [text_doc("a.txt", "活动名称：读书日\n数量：10个"), text_doc("b.txt", "活动名称：读书日\n数量：10份")]
        findings = compare(extract_rules(docs))
        self.assertFalse(any(f["kind"] == "difference" for f in findings), "不同单位不能自动当作同一数量口径")

    def test_distinct_activities_are_not_merged(self):
        docs = [text_doc("a.txt", "活动名称：读书日\n参与人数：30人"),
                text_doc("b.txt", "活动名称：运动会\n参与人数：50人")]
        findings = compare(extract_rules(docs))
        self.assertFalse(any(f["key"] == "参与人数" and f["kind"] == "difference" for f in findings))

    def test_planned_and_actual_participation_are_not_collapsed(self):
        docs = [text_doc("a.txt", "活动名称：读书日\n计划参与人数：30人"), text_doc("b.txt", "活动名称：读书日\n实际参与人数：26人")]
        self.assertEqual(compare(extract_rules(docs)), [])

    def test_fabricated_source_quote_and_value_are_rejected(self):
        doc = text_doc("a.txt", "参与人数：30人")
        block = doc["blocks"][0]
        self.assertIsNone(make_fact(doc, block, "参与人数", "99人", "参与人数：99人", "spark"))
        self.assertIsNone(make_fact(doc, block, "参与人数", "99人", block["text"], "spark"))

    def test_rules_keep_provenance_when_ai_repeats_same_fact(self):
        doc = text_doc("a.txt", "参与人数：30人")
        rules = extract_rules([doc])
        ai = dict(rules[0], origin="spark")
        self.assertEqual(combine_facts(rules, [ai])[0]["origin"], "rule")

    def test_ai_accepts_only_traceable_items_and_records_rejected_items(self):
        doc = text_doc("a.txt", "本次活动安排三十五人参加。")
        block = doc["blocks"][0]
        payload = {"facts": [
            {"block_id": block["id"], "key": "参与人数", "value": "三十五人", "quote": block["text"]},
            {"block_id": block["id"], "key": "参与人数", "value": "99人", "quote": "参与人数：99人"},
        ]}
        response = {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}
        with patch("tongju.engine.local_json", return_value=response):
            facts, metrics = extract_ai([doc], "http://127.0.0.1:8088/v1", "Spark-X2.5-4B", threading.Event(), lambda *_: None)
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["value"], "三十五人")
        self.assertGreaterEqual(metrics["rejected"], 1)

    def test_ai_cancellation_does_not_start_another_request(self):
        event = threading.Event()
        event.set()
        with patch("tongju.engine.local_json") as call:
            with self.assertRaises(InterruptedError):
                extract_ai([text_doc("a.txt", "参与人数：30人")], "http://127.0.0.1:8088/v1", "Spark", event, lambda *_: None)
            call.assert_not_called()

    def test_model_endpoint_rejects_external_urls_and_credentials(self):
        for endpoint in ["https://example.com/v1", "http://example.com/v1", "http://127.0.0.1.evil.test/v1", "http://a:b@127.0.0.1/v1", "http://127.0.0.1/v1?key=secret"]:
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                endpoint_url(endpoint, "/models")
        self.assertEqual(endpoint_url("http://127.0.0.1:8088", "/models"), "http://127.0.0.1:8088/v1/models")


if __name__ == "__main__":
    unittest.main()
