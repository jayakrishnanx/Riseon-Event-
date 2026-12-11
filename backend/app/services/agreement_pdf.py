from html import escape
from io import BytesIO
import json
from pathlib import Path
import pymupdf

from app.services.number_to_words import (
    amount_to_indian_rupees_words,
    format_indian_currency,
)


A4_WIDTH = 595.0
A4_HEIGHT = 842.0
CONTENT_LEFT = 68.0
CONTENT_TOP = 202.0
CONTENT_RIGHT = 527.0
CONTENT_BOTTOM = 796.0

FILL_COLORS = {
    "details-box": (0.9804, 0.9647, 0.9255),     # #FAF6EC
    "pay-header": (0.9529, 0.9216, 0.8471),      # #F3EBD8
    "pay-total": (0.9804, 0.9686, 0.9373),       # #FAF7EF
    "important-box": (1.0, 0.9608, 0.8510),      # #FFF5D9
}


def load_fixed_terms(fixed_terms_path: Path) -> dict:
    with fixed_terms_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _letter_prefix(index: int) -> str:
    result = ""
    n = index
    while True:
        n, rem = divmod(n, 26)
        result = chr(ord("A") + rem) + result
        if n == 0:
            break
        n -= 1
    return result


def _strip_existing_letter_prefix(title: str) -> str:
    cleaned = title.strip()
    if len(cleaned) >= 3 and cleaned[0].isalpha() and cleaned[1] == "." and cleaned[2] == " ":
        return cleaned[3:].strip()
    return cleaned


def _build_agreement_html(
    *,
    terms: dict,
    booking_no: str,
    customer_name: str,
    phone: str,
    event_date_display: str,
    venue: str,
    services_groups: list[dict],
    duration: str,
    payment_rows: list[dict],
    client_provided_items: list[str],
    travel_note: str,
    total_str: str,
    total_words: str,
    advance_paid: float = 0.0,
    advance_str: str = "0",
    advance_words: str = "",
    remaining_str: str = "0",
    remaining_words: str = "",
) -> str:
    groups_html_parts: list[str] = []
    for idx, group in enumerate(services_groups):
        prefix = _letter_prefix(idx)
        title = escape(_strip_existing_letter_prefix(str(group["title"])))
        items_html = "".join(
            f'<div class="bullet">• {escape(str(item).strip())}</div>'
            for item in group.get("items", [])
            if str(item).strip()
        )
        groups_html_parts.append(
            f'<div class="service-group">'
            f'<div class="subhead">{prefix}. {title}</div>'
            f"{items_html}"
            f"</div>"
        )

    sec3_paras = "".join(
        f"<p>{escape(p)}</p>" for p in terms.get("section3_paragraphs", [])
    )

    pay_rows_html = "".join(
        f"<tr>"
        f"<td>{escape(str(row['description']).strip())}</td>"
        f'<td class="amt">₹{format_indian_currency(float(row["amount"]))}</td>'
        f"</tr>"
        for row in payment_rows
    )

    advance_table_rows_html = ""
    advance_box_line_html = ""
    if advance_paid > 0:
        advance_table_rows_html = (
            f'<tr class="advance-row">'
            f"<td>Advance / Amount Paid</td>"
            f'<td class="amt">- ₹{advance_str}</td>'
            f"</tr>"
            f'<tr class="balance-row">'
            f"<td>Remaining Balance to be Paid</td>"
            f'<td class="amt">₹{remaining_str}</td>'
            f"</tr>"
        )
        advance_box_line_html = (
            f'<div style="margin-top: 4pt;">'
            f"<strong>Advance Given:</strong> ₹{advance_str}/- ({escape(advance_words)}). "
            f"<strong>Remaining Balance to be Paid:</strong> ₹{remaining_str}/- ({escape(remaining_words)})."
            f"</div>"
        )

    travel_note_html = (
        f'<p class="travel-note">{escape(travel_note.strip())}</p>'
        if travel_note and travel_note.strip()
        else ""
    )

    if client_provided_items:
        client_items_html = "".join(
            f'<div class="bullet">• {escape(str(item).strip())}</div>'
            for item in client_provided_items
            if str(item).strip()
        )
    else:
        client_items_html = '<div class="bullet">• None specified.</div>'

    fixed_html = "".join(
        f'<div class="fixed-section">'
        f'<h2>{escape(sec["heading"])}</h2>'
        f'<p>{escape(sec["body"])}</p>'
        f"</div>"
        for sec in terms.get("fixed_sections", [])
    )

    sig = terms["signature"]

    return f"""
    <html>
    <body>
      <div class="doc-title">{escape(terms["title"])}</div>

      <table id="details-box" class="details-box">
        <tr>
          <td><strong>Booking No:</strong> {escape(booking_no)}</td>
          <td><strong>Client:</strong> {escape(customer_name)}</td>
          <td><strong>Phone:</strong> {escape(phone)}</td>
        </tr>
        <tr>
          <td><strong>Event Date:</strong> {escape(event_date_display)}</td>
          <td colspan="2"><strong>Venue:</strong> {escape(venue)}</td>
        </tr>
      </table>

      <div>
        <h2>{escape(terms["section1_heading"])}</h2>
        <p>{escape(terms["section1_intro"])}</p>
        {''.join(groups_html_parts)}
      </div>

      <div class="fixed-section">
        <h2>{escape(terms["section2_heading"])}</h2>
        <p>The services and equipment will be provided for the agreed event duration of {escape(duration.strip())}, subject to applicable local rules and permissions.</p>
      </div>

      <div>
        <h2>{escape(terms["section3_heading"])}</h2>
        {sec3_paras}
      </div>

      <div>
        <h2>{escape(terms["section4_heading"])}</h2>
        <p>The total agreed event cost is ₹{total_str}/- ({escape(total_words)}), excluding diesel charges.</p>

        <div class="payment-wrap">
          <table class="pay-table">
            <thead>
              <tr id="pay-header">
                <th>Description</th>
                <th class="amt">Amount</th>
              </tr>
            </thead>
            <tbody>
              {pay_rows_html}
              <tr id="pay-total" class="total-row">
                <td>Total Event Cost</td>
                <td class="amt">₹{total_str}</td>
              </tr>
              {advance_table_rows_html}
            </tbody>
          </table>

          <table class="important-box">
            <tr>
              <td id="important-box">
                <div class="important-title">{escape(terms["section4_important_heading"])}</div>
                <div>The full agreed amount of ₹{total_str}/- must be paid BEFORE the work/setup begins.</div>
                {advance_box_line_html}
                <div style="margin-top: 4pt;">{escape(terms["section4_diesel_line"])}</div>
              </td>
            </tr>
          </table>
        </div>
        {travel_note_html}
      </div>

      <div>
        <h2>{escape(terms["section5_heading"])}</h2>
        <p>{escape(terms["section5_intro"])}</p>
        {client_items_html}
      </div>

      {fixed_html}

      <table class="sig-table">
        <tr>
          <td class="sig-col">
            <div class="sig-head">{escape(sig["company_heading"])}</div>
            <div class="sig-line">{escape(sig["company_sig_label"])} ___________________</div>
            <div class="sig-line" style="margin-top: 8pt;">{escape(sig["company_date_label"])} ___________________</div>
          </td>
          <td class="sig-col">
            <div class="sig-head">{escape(sig["client_heading"])}</div>
            <div class="sig-line">{escape(sig["client_name_label"])} <strong>{escape(customer_name)}</strong></div>
            <div class="sig-line">{escape(sig["client_sig_label"])} _______________________</div>
            <div class="sig-line">{escape(sig["client_date_label"])} _______________________</div>
          </td>
        </tr>
      </table>
    </body>
    </html>
    """


def _build_agreement_css() -> str:
    # Note: Background fills are drawn cleanly via element positions during PDF compositing
    # to avoid MuPDF's CSS table-background bleed across page breaks.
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
      font-size: 8.6pt;
      line-height: 1.38;
      color: #000000;
      margin: 0;
      padding: 0;
    }
    .doc-title {
      font-size: 11.5pt;
      font-weight: bold;
      color: #8A6818;
      text-align: center;
      margin: 0 0 6pt 0;
    }
    .details-box {
      width: 100%;
      border-collapse: collapse;
      margin: 0 0 8pt 0;
      border: 0.75pt solid #BDA66D;
    }
    .details-box td {
      padding: 3.5pt 7pt;
      font-size: 8.1pt;
      border: 0.4pt solid #DFD2B0;
    }
    h2 {
      font-size: 9.4pt;
      font-weight: bold;
      color: #8A6818;
      margin: 5.5pt 0 2.5pt 0;
      break-after: avoid;
      page-break-after: avoid;
    }
    p {
      margin: 0 0 4pt 0;
    }
    .fixed-section {
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .service-group {
      margin: 2pt 0 4pt 0;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .subhead {
      font-size: 8.9pt;
      font-weight: bold;
      color: #000000;
      margin: 3pt 0 2pt 0;
      break-after: avoid;
      page-break-after: avoid;
    }
    .bullet {
      margin: 0 0 2pt 0;
      padding-left: 4pt;
    }
    .payment-wrap {
      width: 90%;
      margin: 5pt auto 5pt auto;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .pay-table {
      width: 100%;
      border-collapse: collapse;
      margin-bottom: 5pt;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .pay-table th, .pay-table td {
      border: 0.75pt solid #BDA66D;
      padding: 4pt 8pt;
      font-size: 8.6pt;
    }
    .pay-table thead tr {
      font-weight: bold;
      text-align: left;
    }
    .pay-table .total-row {
      font-weight: bold;
    }
    .pay-table .advance-row {
      color: #15803D;
    }
    .pay-table .balance-row {
      font-weight: bold;
      color: #991B1B;
    }
    .pay-table .amt {
      text-align: right;
      width: 95pt;
      white-space: nowrap;
    }
    .important-box {
      width: 100%;
      border-collapse: collapse;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .important-box td {
      width: 100%;
      border: 0.9pt solid #B58A22;
      padding: 6pt 9pt;
      font-size: 8.6pt;
      line-height: 1.34;
    }
    .important-title {
      font-weight: bold;
      margin-bottom: 2pt;
    }
    .travel-note {
      margin-top: 4pt;
    }
    .sig-table {
      width: 100%;
      border-collapse: collapse;
      margin-top: 8pt;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .sig-col {
      width: 50%;
      vertical-align: top;
      padding-right: 10pt;
      font-size: 8.7pt;
      line-height: 1.55;
    }
    .sig-head {
      font-weight: bold;
      margin-bottom: 3pt;
    }
    .sig-line {
      margin-bottom: 3pt;
    }
    """


def render_agreement_pdf_bytes(
    *,
    letterhead_path: Path,
    fixed_terms_path: Path,
    fonts_dir: Path,
    booking_no: str,
    customer_name: str,
    phone: str,
    event_date_display: str,
    venue: str,
    services_groups: list[dict],
    duration: str,
    payment_rows: list[dict],
    client_provided_items: list[str],
    travel_note: str = "",
    advance_paid: float = 0.0,
) -> tuple[bytes, float, str]:
    """Render the flowing agreement PDF over the extracted letterhead using PyMuPDF Story.

    Returns (pdf_bytes, computed_total, amount_in_words).
    """
    terms = load_fixed_terms(fixed_terms_path)

    computed_total = round(sum(float(r["amount"]) for r in payment_rows), 2)
    total_str = format_indian_currency(computed_total)
    total_words = amount_to_indian_rupees_words(computed_total)

    paid_val = round(max(float(advance_paid or 0.0), 0.0), 2)
    remaining_val = round(max(computed_total - paid_val, 0.0), 2)
    advance_str = format_indian_currency(paid_val)
    advance_words = amount_to_indian_rupees_words(paid_val) if paid_val > 0 else ""
    remaining_str = format_indian_currency(remaining_val)
    remaining_words = amount_to_indian_rupees_words(remaining_val)

    html = _build_agreement_html(
        terms=terms,
        booking_no=booking_no,
        customer_name=customer_name,
        phone=phone,
        event_date_display=event_date_display,
        venue=venue,
        services_groups=services_groups,
        duration=duration,
        payment_rows=payment_rows,
        client_provided_items=client_provided_items,
        travel_note=travel_note,
        total_str=total_str,
        total_words=total_words,
        advance_paid=paid_val,
        advance_str=advance_str,
        advance_words=advance_words,
        remaining_str=remaining_str,
        remaining_words=remaining_words,
    )
    css = _build_agreement_css()

    archive = pymupdf.Archive(str(fonts_dir)) if fonts_dir.exists() else None
    story = pymupdf.Story(html=html, user_css=css, archive=archive)

    mediabox = pymupdf.Rect(0, 0, A4_WIDTH, A4_HEIGHT)
    where = pymupdf.Rect(CONTENT_LEFT, CONTENT_TOP, CONTENT_RIGHT, CONTENT_BOTTOM)

    element_rects: dict[tuple[int, str], pymupdf.Rect] = {}

    def _record_pos(pos) -> None:
        if pos.id in FILL_COLORS:
            rect = pymupdf.Rect(pos.rect)
            if rect.height < 2 or rect.width < 2:
                return
            key = (pos.page_num - 1, pos.id)
            if key in element_rects:
                element_rects[key] |= rect
            else:
                element_rects[key] = rect

    fg_buffer = BytesIO()
    writer = pymupdf.DocumentWriter(fg_buffer)
    story.write(
        writer,
        lambda _rn, _fn: (mediabox, where, pymupdf.Identity),
        positionfn=_record_pos,
    )
    writer.close()

    fg_bytes = fg_buffer.getvalue()
    fg_doc = pymupdf.open(stream=fg_bytes, filetype="pdf")
    out_doc = pymupdf.open()
    try:
        letterhead_bytes = (
            letterhead_path.read_bytes() if letterhead_path.exists() else None
        )
        for idx in range(len(fg_doc)):
            page = out_doc.new_page(width=A4_WIDTH, height=A4_HEIGHT)
            if letterhead_bytes:
                page.insert_image(
                    page.rect, stream=letterhead_bytes, keep_proportion=False
                )
            for (p_idx, elem_id), rect in element_rects.items():
                if p_idx == idx:
                    page.draw_rect(
                        rect,
                        color=None,
                        fill=FILL_COLORS[elem_id],
                        width=0,
                    )
            page.show_pdf_page(page.rect, fg_doc, idx)
        return out_doc.tobytes(garbage=3, deflate=True), computed_total, total_words
    finally:
        out_doc.close()
        fg_doc.close()
