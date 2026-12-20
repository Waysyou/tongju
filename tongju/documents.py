"""Bounded Office readers. Originals are never rewritten.

Design references: docx2python's structure/provenance model and Docling's
format-specific readers (MIT). No upstream code is embedded. The standard-
library implementation keeps the first release dependency-light. Evidence
offsets refer to displayed parsed text, not raw Office ZIP bytes.
"""
from __future__ import annotations

import hashlib
import io
import posixpath
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

MAX_BYTES = 12 * 1024 * 1024
MAX_EXPANDED = 40 * 1024 * 1024
MAX_BLOCKS = 3500
MAX_CHARS = 400_000
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
STRICT = {"{http://purl.oclc.org/ooxml/wordprocessingml/main}": W,
          "{http://purl.oclc.org/ooxml/spreadsheetml/main}": S,
          "{http://purl.oclc.org/ooxml/officeDocument/relationships}": R}


class DocumentError(ValueError):
    pass


def xml(data):
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise DocumentError("文件包含不支持的 XML 声明。")
    root = ET.fromstring(data)
    for node in root.iter():
        for old, new in STRICT.items():
            if node.tag.startswith(old):
                node.tag = new + node.tag[len(old):]
            for key in tuple(node.attrib):
                if key.startswith(old):
                    node.attrib[new + key[len(old):]] = node.attrib.pop(key)
    return root


def archive(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if len(z.infolist()) > 12000 or sum(f.file_size for f in z.infolist()) > MAX_EXPANDED:
            z.close()
            raise DocumentError("文件解压后的内容过大，请拆分后导入。")
        if any(f.flag_bits & 1 for f in z.infolist()):
            z.close()
            raise DocumentError("暂不支持加密文件，请先在 Office 中另存为未加密副本。")
        return z
    except zipfile.BadZipFile as e:
        raise DocumentError("文件不是有效的 Office 文档，或文件已经损坏。") from e


def _word_text(node):
    pieces = []
    def visit(part):
        if part.tag in {f"{W}del", f"{W}moveFrom", f"{W}txbxContent"}:
            return
        if part.tag == f"{W}t":
            pieces.append(part.text or "")
        elif part.tag in {f"{W}tab", f"{W}br", f"{W}cr"}:
            pieces.append(" ")
        for child in part:
            visit(child)
    visit(node)
    return "".join(pieces)


def _has_revision(node):
    return any(n.tag in {f"{W}ins", f"{W}del", f"{W}moveFrom", f"{W}moveTo"} for n in node.iter())


def read_document(name, data):
    name = Path(name.replace("\\", "/")).name
    suffix = Path(name).suffix.lower()
    if suffix not in {".txt", ".md", ".docx", ".xlsx"}:
        raise DocumentError("支持 DOCX、XLSX、TXT、MD；旧版 DOC/XLS 请先另存为新格式。")
    if not data or len(data) > MAX_BYTES:
        raise DocumentError("文件为空或超过 12 MB，请拆分后导入。")
    digest = hashlib.sha256(data).hexdigest()
    blocks, warnings = [], []
    coverage = {"parsed_blocks": 0, "parsed_chars": 0, "skipped_revision_blocks": 0,
                "skipped_formula_cells": 0, "skipped_error_cells": 0, "skipped_textboxes": 0}

    def add(location, text, source=None):
        text = re.sub(r"[ \t\xa0]+", " ", text).strip()
        if text:
            if len(blocks) >= MAX_BLOCKS or coverage["parsed_chars"] + len(text) > MAX_CHARS:
                raise DocumentError("正文过长（最多 3500 段 / 40 万字），请按章节拆分，避免漏检。")
            coverage["parsed_chars"] += len(text)
            blocks.append({"id": f"{digest[:12]}:{len(blocks)+1}", "location": location,
                           "text": text, "source": source or {"kind": "parsed-text", "locator": location}})

    def read_word_part(root, part, prefix):
        counts = {"p": 0, "table": 0}
        def visit(container):
            for child in container:
                if child.tag == f"{W}p":
                    counts["p"] += 1
                    coverage["skipped_textboxes"] += len(list(child.iter(f"{W}txbxContent")))
                    if _has_revision(child):
                        coverage["skipped_revision_blocks"] += 1
                        continue
                    add(f"{prefix}第 {counts['p']} 段", _word_text(child),
                        {"part": part, "paragraph": counts["p"], "kind": "paragraph"})
                elif child.tag == f"{W}tbl":
                    counts["table"] += 1
                    table = counts["table"]
                    for rownum, row in enumerate(child.findall(f"{W}tr"), 1):
                        values = []
                        for cell in row.findall(f"{W}tc"):
                            if _has_revision(cell):
                                coverage["skipped_revision_blocks"] += 1
                                values.append("")
                                continue
                            coverage["skipped_textboxes"] += len(list(cell.iter(f"{W}txbxContent")))
                            values.append(" / ".join(filter(None, (_word_text(p).strip() for p in cell.findall(f"{W}p")))))
                        if len(values) == 2 and all(values):
                            add(f"{prefix}表 {table} · 第 {rownum} 行", f"{values[0]}：{values[1]}",
                                {"part": part, "table": table, "row": rownum, "kind": "key-value-row",
                                 "cells": [{"column": i+1, "text": v} for i, v in enumerate(values)]})
                        else:
                            for col, value in enumerate(values, 1):
                                add(f"{prefix}表 {table} · 第 {rownum} 行第 {col} 列", value,
                                    {"part": part, "table": table, "row": rownum, "column": col, "kind": "table-cell"})
                elif child.tag in {f"{W}sdt", f"{W}sdtContent", f"{W}customXml"}:
                    visit(child)
        visit(root)

    try:
        if suffix in {".txt", ".md"}:
            text = None
            for encoding in ("utf-8-sig", "gb18030"):
                try:
                    text = data.decode(encoding)
                    break
                except UnicodeDecodeError:
                    pass
            if text is None or "\x00" in text:
                raise DocumentError("无法识别文本编码，请保存为 UTF-8。")
            for i, line in enumerate(text.splitlines(), 1):
                add(f"第 {i} 行", line, {"kind": "line", "line": i})
        elif suffix == ".docx":
            with archive(data) as z:
                root = xml(z.read("word/document.xml"))
                body = root.find(f"{W}body")
                if body is None:
                    raise DocumentError("未找到 Word 正文。")
                read_word_part(body, "word/document.xml", "正文")
                for part in sorted(z.namelist()):
                    if re.fullmatch(r"word/(?:header|footer)\d+\.xml", part):
                        prefix = ("页眉" if "/header" in part else "页脚") + f"({Path(part).stem}) · "
                        read_word_part(xml(z.read(part)), part, prefix)
                    elif part in {"word/footnotes.xml", "word/endnotes.xml"}:
                        kind = "footnote" if "footnotes" in part else "endnote"
                        label = "脚注" if kind == "footnote" else "尾注"
                        for note in xml(z.read(part)).findall(f"{W}{kind}"):
                            ident = note.attrib.get(f"{W}id", "?")
                            if note.attrib.get(f"{W}type") or ident.startswith("-"):
                                continue
                            read_word_part(note, part, f"{label} {ident} · ")
                warnings.append("Word 读取正文、表格、页眉页脚与脚注尾注；不读取图片文字、批注或页面排版。两列表格按“字段：值”展示，位置指向原表格行。")
                if coverage["skipped_revision_blocks"]:
                    warnings.append(f"已跳过 {coverage['skipped_revision_blocks']} 个含未处理修订的段落/单元格；请处理修订后另存副本再核对。")
                if coverage["skipped_textboxes"]:
                    warnings.append(f"未读取 {coverage['skipped_textboxes']} 个文本框，请将内容复制到正文后核对。")
        else:
            with archive(data) as z:
                strings = []
                if "xl/sharedStrings.xml" in z.namelist():
                    strings = ["".join(t.text or "" for t in si.iter(f"{S}t"))
                               for si in xml(z.read("xl/sharedStrings.xml")).findall(f"{S}si")]
                styles = []
                if "xl/styles.xml" in z.namelist():
                    sty = xml(z.read("xl/styles.xml"))
                    formats = {int(n.attrib["numFmtId"]): n.attrib.get("formatCode", "") for n in sty.iter(f"{S}numFmt")}
                    xfs = sty.find(f"{S}cellXfs")
                    if xfs is not None:
                        for xf in xfs:
                            fmt = int(xf.attrib.get("numFmtId", 0))
                            code = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", formats.get(fmt, ""))
                            styles.append(14 <= fmt <= 22 or 45 <= fmt <= 47 or (fmt >= 164 and bool(re.search(r"[yd]", code, re.I))))
                wb = xml(z.read("xl/workbook.xml"))
                props = wb.find(f"{S}workbookPr")
                epoch = datetime(1904, 1, 1) if props is not None and props.attrib.get("date1904") in {"1", "true"} else datetime(1899, 12, 30)
                relationships = {x.attrib["Id"]: x.attrib.get("Target", "") for x in xml(z.read("xl/_rels/workbook.xml.rels")) if x.attrib.get("TargetMode") != "External"}
                for sheet in wb.iter(f"{S}sheet"):
                    target = relationships.get(sheet.attrib.get(f"{R}id"), "")
                    path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else f"xl/{target}")
                    if not path.startswith("xl/") or path not in z.namelist():
                        raise DocumentError("工作表引用无效。")
                    root = xml(z.read(path))
                    for row in root.iter(f"{S}row"):
                        values = []
                        for cell in row.findall(f"{S}c"):
                            loc = cell.attrib.get("r", "?")
                            if cell.find(f"{S}f") is not None:
                                coverage["skipped_formula_cells"] += 1
                                continue
                            kind = cell.attrib.get("t")
                            v = cell.find(f"{S}v")
                            val = v.text if v is not None and v.text else ""
                            if kind == "s":
                                val = strings[int(val)] if val else ""
                            elif kind == "inlineStr":
                                val = "".join(t.text or "" for t in cell.iter(f"{S}t"))
                            elif kind == "b":
                                val = "是" if val == "1" else "否"
                            elif kind == "e":
                                coverage["skipped_error_cells"] += 1
                                continue
                            elif kind not in {"str", "d"}:
                                idx = int(cell.attrib.get("s", 0))
                                if val and idx < len(styles) and styles[idx]:
                                    days = float(val)
                                    # Match Excel's 1900 leap-year compatibility convention.
                                    if epoch == datetime(1899, 12, 30) and 0 < days < 60:
                                        days += 1
                                    serial = epoch + timedelta(days=days)
                                    val = serial.strftime("%Y-%m-%d %H:%M:%S" if serial.time() != datetime.min.time() else "%Y-%m-%d")
                            if val:
                                values.append((loc, val))
                        if len(values) == 2:
                            add(f"{sheet.attrib['name']}!{values[0][0]}:{values[1][0]}", f"{values[0][1]}：{values[1][1]}",
                                {"part": path, "sheet": sheet.attrib["name"], "cells": [v[0] for v in values], "kind": "key-value-row"})
                        else:
                            for loc, val in values:
                                add(f"{sheet.attrib['name']}!{loc}", val,
                                    {"part": path, "sheet": sheet.attrib["name"], "cell": loc, "kind": "cell"})
                if coverage["skipped_formula_cells"]:
                    warnings.append(f"已跳过 {coverage['skipped_formula_cells']} 个公式单元格，未计算公式；请将需要核对的结果另存为值。")
                if coverage["skipped_error_cells"]:
                    warnings.append(f"已跳过 {coverage['skipped_error_cells']} 个错误单元格。")
                warnings.append("XLSX 读取所有工作表的文本与数值；多列表格按单元格展示，不自动推断复杂表头，公式结果不参与核对。")
    except DocumentError:
        raise
    except (KeyError, ValueError, ET.ParseError, OverflowError, IndexError, OSError, zipfile.BadZipFile) as e:
        raise DocumentError("文件无法完整解析，请确认文件未损坏，并另存为标准格式。") from e
    if not blocks:
        raise DocumentError("没有读取到可核对文字；图片或扫描件请先转为文字，含修订文档请先处理修订。")
    coverage["parsed_blocks"] = len(blocks)
    return {"id": digest[:16], "name": name, "sha256": digest, "size": len(data),
            "format": suffix[1:].upper(), "blocks": blocks, "warnings": warnings, "coverage": coverage}
