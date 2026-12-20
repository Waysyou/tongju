"""Build fictional DOCX/XLSX/TXT demo material. Not required to run the app.

Run from any directory: python tools/generate_examples.py
Requires python-docx and openpyxl only when regenerating these binary fixtures.
"""
from datetime import datetime
from pathlib import Path


def main():
    from docx import Document
    from docx.shared import Pt
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    root = Path(__file__).resolve().parents[1] / "examples"
    root.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.styles["Normal"].font.name = "Microsoft YaHei"
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading("社区读书日 · 活动方案", 0)
    doc.add_paragraph("虚构演示材料：本文件仅用于软件测试，不代表真实活动、机构或人员。")
    doc.add_paragraph("活动名称：社区读书日")
    doc.add_paragraph("活动日期：2026年11月15日")
    doc.add_paragraph("参与人数：30人")
    doc.add_paragraph("志愿者人数：6人")
    doc.add_paragraph("活动地点：社区阅览室")
    doc.add_paragraph("本次方案和通知、预算属于同一活动的筹备材料。差异由使用者核对，不预先认定哪份正确。")
    table = doc.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    for label, value in [("预算总额", "5000元"), ("版本号", "v1.0")]:
        cells = table.add_row().cells
        cells[0].text, cells[1].text = label, value
    doc.save(root / "01_活动方案.docx")

    book = Workbook()
    sheet = book.active
    sheet.title = "活动预算"
    rows = [
        ("材料说明", "虚构演示材料，仅用于软件测试"),
        ("活动名称", "社区读书日"),
        ("活动日期", datetime(2026, 11, 16)),
        ("预算总额", "6000元"),
        ("志愿者人数", "6人"),
        ("活动地点", "社区多功能厅"),
        ("版本号", "v1.0"),
        ("公式演示（不参与核对）", "=3000+3000"),
    ]
    for row in rows:
        sheet.append(row)
    sheet["B3"].number_format = "yyyy-mm-dd"
    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 52
    for row in sheet:
        for cell in row:
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        row[0].font = Font(bold=True, color="284876")
        row[0].fill = PatternFill("solid", fgColor="EEF3FA")
    book.save(root / "02_活动预算.xlsx")

    text = """社区读书日 · 通知草稿
虚构演示材料：本文件仅用于软件测试，不代表真实活动、机构或人员。
活动名称：社区读书日
活动日期：2026年11月15日
活动地点：社区阅览室
预算总额：0.5万元
志愿者人数：6人
版本号：v1.0
本次活动安排三十五人参加。
请在发布前核对活动时间、地点、预算及人数。此句是提示，不是新的活动事实。
"""
    (root / "03_活动通知.txt").write_text(text, encoding="utf-8")
    (root / "README.md").write_text("""# 虚构演示材料

这些文件由 `tools/generate_examples.py` 自建，仅用于演示与测试，不代表真实活动或人员。

同一活动的明确差异：
- 活动日期：方案/通知为 2026-11-15，预算为 2026-11-16。
- 预算总额：方案/通知为 5000元/0.5万元（等价），预算为6000元。
- 活动地点：方案/通知为社区阅览室，预算为社区多功能厅。

AI 增量候选：方案明确字段 `参与人数：30人`，通知自然语言 `本次活动安排三十五人参加。`。
规则核对不应把自然语言句子伪装为已经由模型理解；实际 AI 效果须使用本地模型验证。

干净对照：活动名称、志愿者人数、版本号一致。预算表公式单元格应提示跳过，不把缓存结果当作重新计算。

任何差异只供复核，不自动决定哪份材料正确。
""", encoding="utf-8")
    for path in sorted(root.iterdir()):
        print(f"{path.name}: {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
