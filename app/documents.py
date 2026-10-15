import io
import json
import pymupdf as fitz
from docx import Document
from openpyxl import load_workbook
from .config import settings

MIMES = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}

def extract(content, kind, heartbeat=lambda: None):
    pages = []
    metadata = {}
    if kind == "pdf":
        with fitz.open(stream=content, filetype="pdf") as doc:
            if doc.needs_pass or len(doc) > settings.max_pages:
                raise ValueError("Encrypted or excessive-page PDF")
            metadata = doc.metadata
            for n, p in enumerate(doc):
                text = p.get_text()
                try:
                    tables=[{'rows':table.extract(),'bbox':list(table.bbox)} for table in p.find_tables(strategy='lines').tables]
                    table_status='completed'
                except (ValueError,RuntimeError):
                    tables=[];table_status='unavailable'
                pages.append({"page": n+1, "width":p.rect.width,"height":p.rect.height,"tables":tables,"table_detection_status":table_status,"text": text, "blocks": [{"bbox": list(b[:4]), "text": b[4]} for b in p.get_text("blocks") if b[6] == 0], "status": "completed" if text.strip() else "requires_ocr"})
                heartbeat()
    elif kind == "docx":
        doc = Document(io.BytesIO(content))
        # Word has no stable page numbers without a layout engine: preserve structural indices.
        for n, p in enumerate(doc.paragraphs):
            if p.text:
                pages.append({"page": None, "paragraph": n, "style": p.style.name, "text": p.text, "status": "completed"})
        for n, t in enumerate(doc.tables):
            pages.append({"page": None, "table": n, "rows": [[c.text for c in r.cells] for r in t.rows], "text": "\n".join(" | ".join(c.text for c in r.cells) for r in t.rows), "status": "completed"})
    elif kind == "xlsx":
        formulas = load_workbook(io.BytesIO(content), data_only=False, read_only=False)
        values = load_workbook(io.BytesIO(content), data_only=True, read_only=False)
        for sheet in formulas:
            if sheet.max_row * sheet.max_column > 200000:
                raise ValueError("Worksheet cell limit exceeded")
            for row in sheet:
                cells = [{"cell": c.coordinate, "value": str(values[sheet.title][c.coordinate].value) if values[sheet.title][c.coordinate].value is not None else None, "formula": c.value if c.data_type == "f" else None} for c in row if c.value is not None]
                if cells:
                    pages.append({"page": None, "sheet": sheet.title, "row": row[0].row, "cells": cells, "tables": [str(t.ref) for t in sheet.tables.values()], "text": " | ".join(f"{c['cell']}: {c['value']}" for c in cells), "status": "completed"})
                heartbeat()
        formulas.close()
        values.close()
    else:
        raise ValueError("Unsupported document type")
    if sum(len(p["text"]) for p in pages) > settings.max_extraction_chars:
        raise ValueError("Extraction exceeds configured size limit")
    incomplete = not pages or any(p["status"] != "completed" for p in pages)
    return {"pages": pages, "metadata": metadata, "status": "requires_ocr" if incomplete else "completed", "page_count": len(pages) if kind == "pdf" else 0}
