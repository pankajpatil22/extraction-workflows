"""Two renderers consume the same validated composition; no external HTML/resources."""

import io
from html import escape
import pymupdf as fitz
from docx import Document
from docx.shared import Pt, Mm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from ..storage import storage

VERSION = "composition-docx-pymupdf-1.0.0"


def rows(value):
    cols = value["columns"]
    out = []
    for row in value["rows"]:
        if isinstance(row, dict) and "counts" in row:
            out.append([row["database"]] + [row["counts"].get(c) for c in cols])
        else:
            out.append([row.get(c) for c in cols] if isinstance(row, dict) else row)
    return (
        ["Database"] + cols
        if value["rows"]
        and isinstance(value["rows"][0], dict)
        and "counts" in value["rows"][0]
        else cols
    ), out


def texts(b):
    if b["kind"] != "slot":
        return [b.get("text", "")]
    value = b.get("value")
    if value is None:
        return ["[Missing " + b["label"] + "]"]
    if b["value_type"] == "rich_text":
        return [x["text"] for x in value]
    if b["value_type"] in {"object", "collection"}:
        import json

        return [json.dumps(value, ensure_ascii=False, indent=2)]
    if b["value_type"] == "boolean":
        return ["Yes" if value else "No"]
    return [str(value)]


def apply_style(p, style):
    fmt = p.paragraph_format
    fmt.space_before = Pt(style["space_before_pt"])
    fmt.space_after = Pt(style["space_after_pt"])
    fmt.line_spacing = style["line_spacing"]
    fmt.left_indent = Pt(style["indent_pt"])
    fmt.keep_with_next = style["keep_with_next"]
    p.alignment = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
    }[style["alignment"]]
    for r in p.runs:
        r.font.name = style["font_family"]
        r.font.size = Pt(style["font_size_pt"])
        r.bold = style["font_weight"] == "bold"
        r.font.color.rgb = RGBColor.from_string(style["font_color"][1:])


def docx_bytes(c):
    doc = Document()
    sec = doc.sections[0]
    page = c["page"]
    w, h = (210, 297) if page["size"] == "A4" else (215.9, 279.4)
    sec.page_width = Mm(w)
    sec.page_height = Mm(h)
    for edge in ["top", "bottom", "left", "right"]:
        setattr(sec, edge + "_margin", Mm(page["margin_" + edge + "_mm"]))
    sec.header_distance = Mm(8)
    sec.footer_distance = Mm(8)
    for key, style in c["styles"].items():
        from docx.enum.style import WD_STYLE_TYPE

        st = doc.styles.add_style("FT " + key, WD_STYLE_TYPE.PARAGRAPH)
        st.font.name = style["font_family"]
        st.font.size = Pt(style["font_size_pt"])
        st.font.bold = style["font_weight"] == "bold"
    brand = c["branding"]
    sec.header.paragraphs[0].text = brand["header"]
    footer = sec.footer.paragraphs[0]
    footer.text = " · ".join(
        x for x in [brand["footer"], brand["confidentiality"]] if x
    )
    if brand["page_numbers"]:
        footer.add_run("  |  Page ")
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), "PAGE")
        footer._p.append(field)
    for p in [sec.header.paragraphs[0], footer]:
        apply_style(p, c["styles"].get("footer", c["styles"]["body"]))
    for b in c["blocks"]:
        if b.get("page_break_before"):
            doc.add_page_break()
        kind = b["kind"]
        if kind == "page_break":
            doc.add_page_break()
            continue
        if kind == "toc":
            doc.add_heading("Contents", 1)
            for heading in c["blocks"]:
                if heading["kind"] == "heading" and heading.get("toc"):
                    doc.add_paragraph(heading["text"])
            continue
        image = (
            b.get("asset_id")
            if kind in {"image", "logo"}
            else b.get("value", {}).get("asset_id")
            if kind == "slot" and b["value_type"] == "image" and b.get("value")
            else None
        )
        if image:
            p = doc.add_paragraph()
            apply_style(p, b["style"])
            raw = storage.read(c["assets"][image]["storage_key"])
            pix = fitz.Pixmap(raw)
            ratio = pix.height / pix.width
            width = min(b.get("width_mm", 45), b.get("height_mm", 25) / ratio)
            shape = p.add_run().add_picture(io.BytesIO(raw), width=Mm(width))
            shape._inline.docPr.set("descr", b.get("alt_text", ""))
            continue
        if kind == "logo":
            doc.add_paragraph("[Organization logo]")
            continue
        if kind == "slot" and b["value_type"] == "table" and b.get("value"):
            headers, data = rows(b["value"])
            table = doc.add_table(rows=1, cols=len(headers))
            table.style = "Light Shading Accent 1"
            for cell, text in zip(table.rows[0].cells, headers):
                cell.text = str(text)
            repeat = OxmlElement("w:tblHeader")
            table.rows[0]._tr.get_or_add_trPr().append(repeat)
            for row in data:
                for cell, value in zip(table.add_row().cells, row):
                    cell.text = "Missing / unreadable" if value is None else str(value)
            for row in table.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        apply_style(p, b["style"])
            continue
        for text in texts(b):
            p = (
                doc.add_heading(text, b.get("level", b.get("heading_level", 1)))
                if kind == "heading"
                else doc.add_paragraph(text)
            )
            apply_style(p, b["style"])
    doc.core_properties.title = c["title"]
    doc.core_properties.author = brand["display_name"]
    doc.core_properties.comments = (
        "Template "
        + c["template_id"]
        + "; content revision "
        + str(c["report_revision"])
    )
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def css(style):
    font = {
        "Arial": "sans-serif",
        "Times New Roman": "serif",
        "Courier New": "monospace",
    }[style["font_family"]]
    return f"font-family:{font};font-size:{style['font_size_pt']}pt;font-weight:{style['font_weight']};color:{style['font_color']};text-align:{style['alignment']};margin-top:{style['space_before_pt']}pt;margin-bottom:{style['space_after_pt']}pt;line-height:{style['line_spacing']};margin-left:{style['indent_pt']}pt;"


def composition_html(c):
    parts = []
    for b in c["blocks"]:
        style = css(b["style"]) + (
            "page-break-before:always;" if b.get("page_break_before") else ""
        )
        kind = b["kind"]
        if kind == "page_break":
            parts.append('<div style="page-break-before:always"></div>')
            continue
        if kind == "toc":
            parts.append(
                "<h2>Contents</h2>"
                + "".join(
                    "<p>" + escape(x["text"]) + "</p>"
                    for x in c["blocks"]
                    if x["kind"] == "heading" and x.get("toc")
                )
            )
            continue
        image = (
            b.get("asset_id")
            if kind in {"image", "logo"}
            else b.get("value", {}).get("asset_id")
            if kind == "slot" and b["value_type"] == "image" and b.get("value")
            else None
        )
        if image:
            asset = c["assets"][image]
            pix = fitz.Pixmap(storage.read(asset["storage_key"]))
            ratio = pix.height / pix.width
            width = min(b.get("width_mm", 45), b.get("height_mm", 25) / ratio)
            parts.append(
                f'<p style="{style}"><img src="{image}.{asset["format"]}" width="{width * 72 / 25.4}" height="{width * ratio * 72 / 25.4}" /></p>'
            )
            continue
        if kind == "slot" and b["value_type"] == "table" and b.get("value"):
            headers, data = rows(b["value"])
            parts.append(
                '<table style="width:100%;'
                + style
                + '"><tr>'
                + "".join("<th>" + escape(str(h)) + "</th>" for h in headers)
                + "</tr>"
                + "".join(
                    "<tr>"
                    + "".join(
                        "<td>"
                        + escape("Missing / unreadable" if v is None else str(v))
                        + "</td>"
                        for v in row
                    )
                    + "</tr>"
                    for row in data
                )
                + "</table>"
            )
            continue
        tag = (
            "h" + str(b.get("level", b.get("heading_level", 1)))
            if kind == "heading"
            else "p"
        )
        parts.extend(
            f'<{tag} style="{style}">' + escape(t).replace("\n", "<br/>") + f"</{tag}>"
            for t in (["[Organization logo]"] if kind == "logo" else texts(b))
        )
    return "<html><body>" + "".join(parts) + "</body></html>"


def pdf_bytes(c):
    archive = fitz.Archive()
    for id, a in c["assets"].items():
        archive.add((storage.read(a["storage_key"]), id + "." + a["format"]))
    html = composition_html(c)
    story = fitz.Story(
        html=html,
        user_css="table{border-collapse:collapse}td,th{border:0.5pt solid #999;padding:5pt} th{background-color:#e5e7eb}",
        archive=archive,
    )
    page = c["page"]
    w, h = (210, 297) if page["size"] == "A4" else (215.9, 279.4)
    mm = 72 / 25.4
    rect = fitz.Rect(0, 0, w * mm, h * mm)
    body = fitz.Rect(
        page["margin_left_mm"] * mm,
        page["margin_top_mm"] * mm,
        (w - page["margin_right_mm"]) * mm,
        (h - page["margin_bottom_mm"]) * mm,
    )
    out = io.BytesIO()
    writer = fitz.DocumentWriter(out)
    count = 0

    def rectfn(number, filled):
        nonlocal count
        count += 1
        if count > 250:
            raise ValueError("Report exceeds 250 pages; split oversized reports")
        return rect, body, None

    story.write(writer, rectfn)
    writer.close()
    doc = fitz.open(stream=out.getvalue(), filetype="pdf")
    for n, p in enumerate(doc):
        brand = c["branding"]
        p.insert_htmlbox(
            fitz.Rect(body.x0, 5 * mm, body.x1, (page["margin_top_mm"] - 2) * mm),
            '<div style="font-size:9pt">' + escape(brand["header"]) + "</div>",
            scale_low=0.6,
        )
        foot = " · ".join(x for x in [brand["footer"], brand["confidentiality"]] if x)
        if brand["page_numbers"]:
            foot += "  |  Page " + str(n + 1) + " of " + str(len(doc))
        p.insert_htmlbox(
            fitz.Rect(
                body.x0,
                h * mm - (page["margin_bottom_mm"] - 2) * mm,
                body.x1,
                h * mm - 3 * mm,
            ),
            '<div style="font-size:9pt;text-align:center">' + escape(foot) + "</div>",
            scale_low=0.6,
        )
    doc.set_metadata(
        {
            "title": c["title"],
            "author": c["branding"]["display_name"],
            "producer": VERSION,
        }
    )
    raw = doc.tobytes()
    doc.close()
    return raw
