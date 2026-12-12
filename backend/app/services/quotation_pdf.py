from html import escape
from io import BytesIO
from pathlib import Path
import re
import pymupdf

from app.services.number_to_words import format_indian_currency


A4_WIDTH = 595.0
A4_HEIGHT = 842.0
CONTENT_LEFT = 68.0
CONTENT_TOP = 198.0
CONTENT_RIGHT = 527.0
CONTENT_BOTTOM = 798.0

LEADING_NUM_RE = re.compile(r"^\d+\.\s*")


def _strip_leading_number(text: str) -> str:
    return LEADING_NUM_RE.sub("", text.strip())


def _build_quotation_html(
    *,
    to_name: str,
    phone: str | None = None,
    venue: str | None = None,
    from_name: str,
    sections: list[dict],
    total_label: str,
    total_amount: float,
    note: str | None,
) -> str:
    sections_html_parts: list[str] = []
    for s_idx, sec in enumerate(sections, start=1):
        sec_title = escape(_strip_leading_number(str(sec["title"])))
        items_parts: list[str] = []
        for i_idx, item in enumerate(sec.get("items", []), start=1):
            cleaned_item = _strip_leading_number(str(item))
            if cleaned_item:
                items_parts.append(
                    f'<div class="q-item">{i_idx}.&nbsp;&nbsp;{escape(cleaned_item)}</div>'
                )
        sections_html_parts.append(
            f'<div class="q-section">'
            f'<div class="q-sec-title">{s_idx}. {sec_title}</div>'
            f"{''.join(items_parts)}"
            f"</div>"
        )

    total_str = format_indian_currency(total_amount)
    note_clean = (note or "").strip()
    if note_clean:
        if not note_clean.lower().startswith("note:"):
            note_html = f'<p class="q-note">Note: {escape(note_clean)}</p>'
        else:
            note_html = f'<p class="q-note">{escape(note_clean)}</p>'
    else:
        note_html = ""

    to_sub_parts: list[str] = []
    if venue and venue.strip():
        to_sub_parts.append(f'<div class="tf-sub">{escape(venue.strip())}</div>')
    if phone and phone.strip():
        to_sub_parts.append(f'<div class="tf-sub">Ph: {escape(phone.strip())}</div>')

    return f"""
    <html>
    <body>
      <div class="q-title">EVENT QUOTATION</div>

      <table class="to-from-table">
        <tr>
          <td class="tf-left">
            <div class="tf-label">TO:</div>
            <div class="tf-val">{escape(to_name.strip())}</div>
            {''.join(to_sub_parts)}
          </td>
          <td class="tf-right">
            <div class="tf-label">FROM:</div>
            <div class="tf-val">{escape(from_name.strip())}</div>
          </td>
        </tr>
      </table>

      <div class="divider"></div>

      {''.join(sections_html_parts)}

      <div class="q-total-block">
        <span class="q-total-label">{escape(total_label.strip())}</span>
        <span class="q-total-amt"> ₹ {total_str}/-</span>
      </div>

      {note_html}

      <div class="footer-divider"></div>
      <table class="q-footer">
        <tr>
          <td class="qf-left">
            <div class="qf-bold">RISEON EVENT PLANNERS</div>
            <div>Arayankavu, Ernakulam – 682317</div>
            <div>Contact: 9446514943 | 9995045359</div>
          </td>
          <td class="qf-right">
            <div class="qf-bold">For Riseon Event Planners</div>
            <div>Authorized Signatory</div>
          </td>
        </tr>
      </table>
    </body>
    </html>
    """


def _build_quotation_css() -> str:
    return """
    @font-face {
      font-family: "DejaVuSans";
      src: url("DejaVuSans.ttf");
      font-weight: normal;
      font-style: normal;
    }
    @font-face {
      font-family: "DejaVuSans";
      src: url("DejaVuSans-Bold.ttf");
      font-weight: bold;
      font-style: normal;
    }
    body {
      font-family: "DejaVuSans", sans-serif;
      font-size: 8.8pt;
      line-height: 1.32;
      color: #111111;
      margin: 0;
      padding: 0;
    }
    .q-title {
      font-size: 13pt;
      font-weight: bold;
      color: #000000;
      text-align: center;
      margin: 0 0 10pt 0;
      letter-spacing: 0.3pt;
    }
    .to-from-table {
      width: 100%;
      border-collapse: collapse;
      margin: 0 0 4pt 0;
    }
    .tf-left {
      width: 56%;
      vertical-align: top;
      padding-right: 12pt;
    }
    .tf-right {
      width: 44%;
      vertical-align: top;
    }
    .tf-label {
      font-size: 8.8pt;
      font-weight: bold;
      color: #000000;
      margin-bottom: 1.5pt;
    }
    .tf-val {
      font-size: 8.9pt;
      color: #111111;
    }
    .tf-sub {
      font-size: 8.4pt;
      color: #374151;
      margin-top: 1pt;
    }
    .divider {
      border-top: 0.75pt solid #D1D5DB;
      margin: 5pt 0 9pt 0;
    }
    .q-section {
      margin: 0 0 8pt 0;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .q-sec-title {
      font-size: 9.4pt;
      font-weight: bold;
      color: #000000;
      margin: 0 0 3pt 0;
      break-after: avoid;
      page-break-after: avoid;
    }
    .q-item {
      font-size: 8.7pt;
      color: #1F2937;
      padding-left: 14pt;
      margin: 0 0 1.8pt 0;
    }
    .q-total-block {
      margin: 10pt 0 7pt 0;
      font-size: 10.2pt;
      font-weight: bold;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .q-total-label {
      color: #000000;
    }
    .q-total-amt {
      color: #C62828;
    }
    .q-note {
      font-size: 8.7pt;
      color: #1F2937;
      margin: 0 0 14pt 0;
      line-height: 1.42;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .footer-divider {
      border-top: 0.75pt solid #D1D5DB;
      margin: 10pt 0 8pt 0;
    }
    .q-footer {
      width: 100%;
      border-collapse: collapse;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .qf-left {
      width: 58%;
      vertical-align: top;
      font-size: 8.3pt;
      color: #374151;
      line-height: 1.4;
    }
    .qf-right {
      width: 42%;
      vertical-align: top;
      text-align: right;
      font-size: 8.6pt;
      color: #374151;
      line-height: 1.45;
    }
    .qf-bold {
      font-weight: bold;
      color: #000000;
      font-size: 8.8pt;
    }
    """


def render_quotation_pdf_bytes(
    *,
    letterhead_path: Path,
    fonts_dir: Path,
    to_name: str,
    phone: str | None = None,
    venue: str | None = None,
    from_name: str = "Riseon Event Planners",
    sections: list[dict],
    total_label: str,
    total_amount: float,
    note: str | None = None,
) -> bytes:
    """Render an Event Quotation PDF over the original Riseon letterhead using PyMuPDF Story."""
    html = _build_quotation_html(
        to_name=to_name,
        phone=phone,
        venue=venue,
        from_name=from_name,
        sections=sections,
        total_label=total_label,
        total_amount=total_amount,
        note=note,
    )
    css = _build_quotation_css()

    archive = pymupdf.Archive(str(fonts_dir)) if fonts_dir.exists() else None
    story = pymupdf.Story(html=html, user_css=css, archive=archive)

    mediabox = pymupdf.Rect(0, 0, A4_WIDTH, A4_HEIGHT)
    where = pymupdf.Rect(CONTENT_LEFT, CONTENT_TOP, CONTENT_RIGHT, CONTENT_BOTTOM)

    fg_buffer = BytesIO()
    writer = pymupdf.DocumentWriter(fg_buffer)
    story.write(writer, lambda _rn, _fn: (mediabox, where, pymupdf.Identity))
    writer.close()

    fg_bytes = fg_buffer.getvalue()
    if not letterhead_path.exists():
        return fg_bytes

    fg_doc = pymupdf.open(stream=fg_bytes, filetype="pdf")
    out_doc = pymupdf.open()
    try:
        letterhead_bytes = letterhead_path.read_bytes()
        for idx in range(len(fg_doc)):
            page = out_doc.new_page(width=A4_WIDTH, height=A4_HEIGHT)
            page.insert_image(page.rect, stream=letterhead_bytes, keep_proportion=False)
            page.show_pdf_page(page.rect, fg_doc, idx)
        return out_doc.tobytes(garbage=3, deflate=True)
    finally:
        out_doc.close()
        fg_doc.close()
