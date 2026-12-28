import io
import base64
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from reportlab.lib import colors as rl_colors
from reportlab.lib.utils import ImageReader


CARRIER_STYLES: Dict[str, Dict[str, str]] = {
    "brt": {"badge": "BRT / DPD", "bg": "#C8102E", "fg": "#FFFFFF"},
    "gls": {"badge": "GLS", "bg": "#003366", "fg": "#FFFFFF"},
    "poste": {"badge": "POSTE ITALIANE", "bg": "#003399", "fg": "#FFFFFF"},
    "dhl": {"badge": "DHL EXPRESS", "bg": "#FFCC00", "fg": "#0F172A"},
    "ups": {"badge": "UPS", "bg": "#351C15", "fg": "#FFFFFF"},
    "tnt": {"badge": "FEDEX", "bg": "#4D148C", "fg": "#FFFFFF"},
}


def _safe_txt(val: Any) -> str:
    s = str(val or "").replace("\r", " ").replace("\n", " ").strip()
    return s.encode("cp1252", errors="ignore").decode("cp1252")


def _wrap_text(c: canvas.Canvas, text: str, font: str, size: float, max_width: float) -> List[str]:
    clean = _safe_txt(text)
    if not clean:
        return [""]
    words = clean.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if c.stringWidth(cand, font, size) <= max_width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def _fmt_dt(raw: Optional[str]) -> str:
    s = _safe_txt(raw)
    if not s:
        return "—"
    return s.replace("T", " ")[:19]


def _draw_header(
    c: canvas.Canvas,
    W: float,
    H: float,
    *,
    title: str,
    subtitle: str,
    brand_name: str,
    carrier_id: str,
    carrier_name: str,
    tracking_number: str,
    is_official: bool,
) -> float:
    header_h = 30 * mm
    c.setFillColor(rl_colors.HexColor("#0F172A"))
    c.rect(0, H - header_h, W, header_h, fill=1, stroke=0)

    accent_hex = "#16A34A" if is_official else "#EA580C"
    c.setFillColor(rl_colors.HexColor(accent_hex))
    c.rect(0, H - header_h, 4.5 * mm, header_h, fill=1, stroke=0)

    # Titolo e brand a sinistra
    c.setFillColor(rl_colors.HexColor("#94A3B8"))
    c.setFont("Helvetica-Bold", 8)
    c.drawString(14 * mm, H - 9 * mm, _safe_txt(brand_name or "SpedPortal").upper()[:55])

    c.setFillColor(rl_colors.white)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(14 * mm, H - 17 * mm, _safe_txt(title)[:48])

    c.setFillColor(rl_colors.HexColor("#CBD5E1"))
    c.setFont("Helvetica", 8.5)
    c.drawString(14 * mm, H - 23.5 * mm, _safe_txt(subtitle)[:75])

    # Badge corriere + tracking a destra
    style = CARRIER_STYLES.get((carrier_id or "").lower(), {
        "badge": (carrier_name or carrier_id or "CORRIERE").upper(),
        "bg": "#334155",
        "fg": "#FFFFFF",
    })
    badge_txt = _safe_txt(style["badge"])[:18]
    bw = max(26 * mm, c.stringWidth(badge_txt, "Helvetica-Bold", 8.5) + 8 * mm)
    bh = 6.5 * mm
    bx = W - 14 * mm - bw
    by = H - 13 * mm
    c.setFillColor(rl_colors.HexColor(style["bg"]))
    c.roundRect(bx, by, bw, bh, 1.5 * mm, fill=1, stroke=0)
    c.setFillColor(rl_colors.HexColor(style["fg"]))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawCentredString(bx + bw / 2, by + 2.0 * mm, badge_txt)

    c.setFillColor(rl_colors.white)
    c.setFont("Courier-Bold", 10)
    c.drawRightString(W - 14 * mm, H - 22.5 * mm, _safe_txt(tracking_number)[:28])

    return H - header_h - 8 * mm


def _draw_footer(c: canvas.Canvas, W: float, page_num: int, is_official: bool, carrier_name: str):
    c.setStrokeColor(rl_colors.HexColor("#E2E8F0"))
    c.setLineWidth(0.6)
    c.line(14 * mm, 16 * mm, W - 14 * mm, 16 * mm)

    c.setFillColor(rl_colors.HexColor("#64748B"))
    c.setFont("Helvetica", 7.2)
    if is_official:
        note = (
            f"Documento generato dai dati ufficiali Proof of Delivery trasmessi via API da {_safe_txt(carrier_name)}."
        )
    else:
        note = (
            f"Attestazione digitale di avvenuta consegna generata dai dati ufficiali di tracciamento API {_safe_txt(carrier_name)} "
            "(non sostituisce l'eventuale copia della bolla firmata cartacea)."
        )
    c.drawString(14 * mm, 11.5 * mm, note[:125])
    gen_ts = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
    c.drawString(14 * mm, 7.5 * mm, f"Emesso il {gen_ts}")
    c.drawRightString(W - 14 * mm, 7.5 * mm, f"Pagina {page_num}")


def generate_pod_pdf_base64(
    shipment: Dict[str, Any],
    *,
    brand_name: str = "SpedPortal",
    is_official: bool = False,
    official_pod_data: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Genera un PDF A4 pulito e strutturato per:
    - Attestazione POD (BRT, GLS, Poste) basata sui dati ufficiali di tracking API.
    - POD Ufficiale (es. UPS) con eventuale immagine firma e testo POD restituito dal corriere.
    Restituisce il PDF codificato in base64.
    """
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    margin = 14 * mm
    usable_w = W - 2 * margin
    page_num = 1

    cid = (shipment.get("carrier_id") or "").lower()
    cname = shipment.get("carrier_name") or cid.upper()
    tn = shipment.get("tracking_number") or ""
    pod_extra = official_pod_data or {}

    if is_official:
        doc_title = f"POD Ufficiale {cname}"
        doc_subtitle = "Prova di consegna ufficiale ricevuta dai sistemi del corriere"
    else:
        doc_title = f"Attestazione POD {cname}"
        doc_subtitle = "Attestazione di avvenuta consegna basata su tracciamento ufficiale API"

    y = _draw_header(
        c, W, H,
        title=doc_title,
        subtitle=doc_subtitle,
        brand_name=brand_name,
        carrier_id=cid,
        carrier_name=cname,
        tracking_number=tn,
        is_official=is_official,
    )

    # --- Riquadro Esito Consegna ---
    events = shipment.get("tracking_events") or []
    actual_del = pod_extra.get("delivery_date") or shipment.get("actual_delivery") or (events[0].get("ts") if events else "")
    signed_by = pod_extra.get("signed_by") or shipment.get("signed_by") or "Non indicato dal corriere"
    del_loc = pod_extra.get("delivery_location") or (events[0].get("location") if events else "") or (shipment.get("recipient") or {}).get("city", "")
    ext_ref = shipment.get("external_reference") or shipment.get("carrier_shipment_id") or ""

    box_h = 25 * mm
    c.setFillColor(rl_colors.HexColor("#F0FDF4"))
    c.setStrokeColor(rl_colors.HexColor("#86EFAC"))
    c.setLineWidth(0.8)
    c.roundRect(margin, y - box_h, usable_w, box_h, 2 * mm, fill=1, stroke=1)

    c.setFillColor(rl_colors.HexColor("#15803D"))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(margin + 4 * mm, y - 6 * mm, "ESITO CONSEGNA: CONSEGNATA")

    col_w = usable_w / 3.0
    row_y = y - 13 * mm
    val_y = y - 18.5 * mm
    summary_cols = [
        ("DATA / ORA CONSEGNA", _fmt_dt(actual_del)),
        ("FIRMATO DA / RICEVENTE", _safe_txt(signed_by)[:34]),
        ("LOCALITÀ CONSEGNA", _safe_txt(del_loc or "—")[:34]),
    ]
    for idx, (k, v) in enumerate(summary_cols):
        cx = margin + 4 * mm + idx * col_w
        c.setFillColor(rl_colors.HexColor("#64748B"))
        c.setFont("Helvetica-Bold", 7)
        c.drawString(cx, row_y, k)
        c.setFillColor(rl_colors.HexColor("#0F172A"))
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(cx, val_y, v)

    y -= box_h + 6 * mm

    # --- Mittente & Destinatario affiancati ---
    card_w = (usable_w - 4 * mm) / 2.0
    card_h = 30 * mm
    snd = shipment.get("sender") or {}
    rec = shipment.get("recipient") or {}

    for idx, (lbl, data) in enumerate([("MITTENTE", snd), ("DESTINATARIO", rec)]):
        cx = margin + idx * (card_w + 4 * mm)
        c.setFillColor(rl_colors.HexColor("#F8FAFC"))
        c.setStrokeColor(rl_colors.HexColor("#E2E8F0"))
        c.setLineWidth(0.6)
        c.roundRect(cx, y - card_h, card_w, card_h, 1.5 * mm, fill=1, stroke=1)

        c.setFillColor(rl_colors.HexColor("#EA580C"))
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(cx + 3.5 * mm, y - 5.5 * mm, lbl)

        c.setFillColor(rl_colors.HexColor("#0F172A"))
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(cx + 3.5 * mm, y - 11.5 * mm, _safe_txt(data.get("company_name") or "—")[:38])

        c.setFillColor(rl_colors.HexColor("#334155"))
        c.setFont("Helvetica", 8.5)
        addr1 = _safe_txt(data.get("address") or "")[:44]
        city_line = _safe_txt(
            f"{data.get('postal_code', '')} {data.get('city', '')}"
            + (f" ({data.get('province')})" if data.get("province") else "")
            + (f" · {data.get('country', '')}" if data.get("country") else "")
        ).strip()[:44]
        c.drawString(cx + 3.5 * mm, y - 17 * mm, addr1 or "—")
        c.drawString(cx + 3.5 * mm, y - 22 * mm, city_line or "—")
        if data.get("phone"):
            c.setFillColor(rl_colors.HexColor("#64748B"))
            c.setFont("Helvetica", 7.5)
            c.drawString(cx + 3.5 * mm, y - 26.8 * mm, f"Tel: {_safe_txt(data.get('phone'))[:30]}")

    y -= card_h + 5 * mm

    # --- Barra Dettagli Spedizione ---
    parcels = shipment.get("parcels") or []
    detail_h = 14 * mm
    c.setFillColor(rl_colors.white)
    c.setStrokeColor(rl_colors.HexColor("#E2E8F0"))
    c.roundRect(margin, y - detail_h, usable_w, detail_h, 1.5 * mm, fill=1, stroke=1)

    det_items = [
        ("CORRIERE", _safe_txt(cname)[:22]),
        ("SERVIZIO", _safe_txt(shipment.get("service_type") or "Standard")[:20]),
        ("COLLI / PESO", f"{len(parcels) or 1} · {float(shipment.get('billed_weight') or 0):.2f} kg"),
        ("RIFERIMENTO", _safe_txt(ext_ref or shipment.get("id", "")[:8])[:22]),
    ]
    dcol_w = usable_w / len(det_items)
    for idx, (k, v) in enumerate(det_items):
        cx = margin + 3.5 * mm + idx * dcol_w
        c.setFillColor(rl_colors.HexColor("#64748B"))
        c.setFont("Helvetica-Bold", 6.8)
        c.drawString(cx, y - 5 * mm, k)
        c.setFillColor(rl_colors.HexColor("#0F172A"))
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(cx, y - 10.5 * mm, v)

    y -= detail_h + 6 * mm

    # --- Riquadro Firma / Dichiarazione Ufficiale POD (es. UPS) ---
    sig_b64 = pod_extra.get("signature_image_base64")
    pod_statement = pod_extra.get("pod_statement") or ""
    if sig_b64 or pod_statement:
        sig_box_h = 34 * mm if sig_b64 else 18 * mm
        c.setFillColor(rl_colors.HexColor("#FFFFFF"))
        c.setStrokeColor(rl_colors.HexColor("#CBD5E1"))
        c.roundRect(margin, y - sig_box_h, usable_w, sig_box_h, 1.5 * mm, fill=1, stroke=1)

        c.setFillColor(rl_colors.HexColor("#0F172A"))
        c.setFont("Helvetica-Bold", 8)
        c.drawString(margin + 3.5 * mm, y - 5.5 * mm, f"PROVA DI CONSEGNA UFFICIALE {_safe_txt(cname).upper()}")

        if sig_b64:
            try:
                raw_img = base64.b64decode(sig_b64)
                img_reader = ImageReader(io.BytesIO(raw_img))
                c.drawImage(
                    img_reader,
                    margin + 4 * mm,
                    y - sig_box_h + 3 * mm,
                    width=62 * mm,
                    height=22 * mm,
                    preserveAspectRatio=True,
                    mask="auto",
                )
            except Exception:
                c.setFillColor(rl_colors.HexColor("#64748B"))
                c.setFont("Helvetica-Oblique", 8)
                c.drawString(margin + 4 * mm, y - 16 * mm, f"Firma registrata elettronicamente da: {_safe_txt(signed_by)}")

        if pod_statement:
            txt_x = margin + (72 * mm if sig_b64 else 3.5 * mm)
            txt_w = usable_w - (76 * mm if sig_b64 else 7 * mm)
            lines = _wrap_text(c, pod_statement, "Helvetica", 8, txt_w)[:5]
            ty = y - 11.5 * mm
            c.setFillColor(rl_colors.HexColor("#334155"))
            c.setFont("Helvetica", 8)
            for ln in lines:
                c.drawString(txt_x, ty, ln)
                ty -= 3.8 * mm

        y -= sig_box_h + 6 * mm

    # --- Tabella Cronologia Ufficiale Tracking ---
    c.setFillColor(rl_colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 10)
    c.drawString(margin, y, "Cronologia Ufficiale di Tracciamento")
    y -= 4.5 * mm

    def _draw_table_header(cur_y: float) -> float:
        c.setFillColor(rl_colors.HexColor("#F1F5F9"))
        c.rect(margin, cur_y - 6 * mm, usable_w, 6 * mm, fill=1, stroke=0)
        c.setFillColor(rl_colors.HexColor("#475569"))
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(margin + 2.5 * mm, cur_y - 4.2 * mm, "DATA / ORA")
        c.drawString(margin + 36 * mm, cur_y - 4.2 * mm, "EVENTO / STATO")
        c.drawString(margin + 132 * mm, cur_y - 4.2 * mm, "LOCALITÀ")
        return cur_y - 7.5 * mm

    y = _draw_table_header(y)

    visible_events = [ev for ev in events if ev.get("code") != "imported"] or events
    if not visible_events:
        c.setFillColor(rl_colors.HexColor("#64748B"))
        c.setFont("Helvetica", 8.5)
        c.drawString(margin + 2.5 * mm, y - 3 * mm, "Nessun evento di dettaglio disponibile.")
    else:
        for idx, ev in enumerate(visible_events):
            ev_lines = _wrap_text(c, ev.get("label") or ev.get("code") or "—", "Helvetica", 8.2, 92 * mm)
            loc_lines = _wrap_text(c, ev.get("location") or "—", "Helvetica", 8.0, 48 * mm)
            row_lines = max(len(ev_lines), len(loc_lines))
            row_h = max(6.5 * mm, row_lines * 3.8 * mm + 2.5 * mm)

            if y - row_h < 22 * mm:
                _draw_footer(c, W, page_num, is_official, cname)
                c.showPage()
                page_num += 1
                y = _draw_header(
                    c, W, H,
                    title=doc_title,
                    subtitle=f"{doc_subtitle} (continua)",
                    brand_name=brand_name,
                    carrier_id=cid,
                    carrier_name=cname,
                    tracking_number=tn,
                    is_official=is_official,
                )
                y = _draw_table_header(y)

            if idx % 2 == 1:
                c.setFillColor(rl_colors.HexColor("#F8FAFC"))
                c.rect(margin, y - row_h + 1.5 * mm, usable_w, row_h, fill=1, stroke=0)

            ts_txt = _fmt_dt(ev.get("ts"))[:16]
            c.setFillColor(rl_colors.HexColor("#475569"))
            c.setFont("Courier", 7.8)
            c.drawString(margin + 2.5 * mm, y - 3.2 * mm, ts_txt)

            c.setFillColor(rl_colors.HexColor("#0F172A") if idx == 0 else rl_colors.HexColor("#334155"))
            c.setFont("Helvetica-Bold" if idx == 0 else "Helvetica", 8.2)
            ey = y - 3.2 * mm
            for ln in ev_lines:
                c.drawString(margin + 36 * mm, ey, ln)
                ey -= 3.8 * mm

            c.setFillColor(rl_colors.HexColor("#475569"))
            c.setFont("Helvetica", 8.0)
            ly = y - 3.2 * mm
            for ln in loc_lines:
                c.drawString(margin + 132 * mm, ly, ln)
                ly -= 3.8 * mm

            c.setStrokeColor(rl_colors.HexColor("#F1F5F9"))
            c.setLineWidth(0.4)
            c.line(margin, y - row_h + 1.5 * mm, W - margin, y - row_h + 1.5 * mm)
            y -= row_h

    _draw_footer(c, W, page_num, is_official, cname)
    c.showPage()
    c.save()
    return base64.b64encode(buf.getvalue()).decode("ascii")
