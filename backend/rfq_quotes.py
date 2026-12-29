from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Any, Dict, List, Optional
from datetime import datetime, timezone, timedelta
from html import escape
import os
import random
import logging

import stripe
from motor.motor_asyncio import AsyncIOMotorClient

from server import require_approved, require_admin, now_iso, new_id
from mail import send_email, get_reseller_notification_email, FRONTEND_URL

logger = logging.getLogger("spedportal.rfq")

mongo_url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
_client = AsyncIOMotorClient(mongo_url)
db = _client[os.environ.get("DB_NAME", "spedportal")]

rfq_router = APIRouter(prefix="/api/rfq", tags=["rfq"])

VALID_PORTAL_CARRIERS = {"brt", "gls", "dhl", "ups", "tnt", "poste"}


# ---------------------------------------------------------------------------
# Modelli Pydantic
# ---------------------------------------------------------------------------

class CreateRfqInput(BaseModel):
    quote: Dict[str, Any]
    block_reason: Optional[str] = ""
    client_notes: Optional[str] = ""
    billed_weight: Optional[float] = None
    zone: Optional[str] = ""


class SendRfqOfferInput(BaseModel):
    offer_mode: str = "portal_carrier"  # portal_carrier | manual_custom
    carrier_id: str = ""
    carrier_name: str = ""
    service_type: Optional[str] = ""
    quoted_price: float
    estimated_agency_cost: Optional[float] = None
    transit_days: int = 2
    valid_days: int = 7
    agency_notes: Optional[str] = ""


class RejectRfqInput(BaseModel):
    reason: Optional[str] = ""


class CompleteManualRfqInput(BaseModel):
    carrier_name: Optional[str] = ""
    tracking_number: Optional[str] = ""
    agency_notes: Optional[str] = ""


# ---------------------------------------------------------------------------
# Helper & Email Templates
# ---------------------------------------------------------------------------

def _gen_rfq_code() -> str:
    return f"RFQ-{datetime.now(timezone.utc).strftime('%Y%m')}-{random.randint(1000, 9999)}"


def _rfq_tenant_filter(user: dict, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    q = dict(extra or {})
    role = user.get("role")
    if role == "super_admin":
        return q
    if role in ("reseller_admin", "admin"):
        q["reseller_id"] = user.get("reseller_id")
        return q
    q["user_id"] = user["id"]
    return q


def _sanitize_rfq_for_role(doc: Dict[str, Any], role: str) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    out.pop("customs_docs_files", None)
    if role == "user":
        out.pop("block_reason", None)
        offer = out.get("offer")
        if isinstance(offer, dict):
            offer_clean = dict(offer)
            offer_clean.pop("estimated_agency_cost", None)
            out["offer"] = offer_clean
    return out


async def _compute_agency_block_reason(
    user: dict,
    zone_macro: str,
    billed_w: float,
) -> str:
    from routing_engine import (
        resolve_effective_routing,
        zone_macro_to_area,
        _match_workflow_rule,
        AREA_LABELS,
        CARRIER_LABELS,
    )

    rid = user.get("reseller_id")
    res_doc = await db.resellers.find_one({"id": rid}, {"_id": 0, "carrier_routing": 1}) if rid else None
    cfg = resolve_effective_routing(user, res_doc)
    area = zone_macro_to_area(zone_macro)
    area_lbl = AREA_LABELS.get(area, area)

    if cfg.get("mode") == "workflow":
        matched = _match_workflow_rule(cfg.get("rules") or [], area, float(billed_w or 0.0))
        if matched:
            cid = matched.get("carrier_id", "")
            cname = CARRIER_LABELS.get(cid, cid.upper())
            fb_mode = cfg.get("fallback_mode", "show_all")
            if fb_mode == "fallback_carrier":
                fb_cid = matched.get("fallback_carrier_id") or cfg.get("fallback_carrier_id") or ""
                fb_name = CARRIER_LABELS.get(fb_cid, fb_cid.upper()) if fb_cid else ""
                return (
                    f"Corriere da regola ({cname}) non disponibile per {area_lbl} ({billed_w:g} kg)"
                    + (f" e neppure il corriere di riserva ({fb_name})." if fb_name else " e nessun corriere di riserva disponibile.")
                )
            return f"Corriere da regola ({cname}) non disponibile per {area_lbl} ({billed_w:g} kg) — blocco RFQ attivo."
        return f"Nessuna regola automatica configurata per {area_lbl} ({billed_w:g} kg) — blocco RFQ attivo."

    return f"Nessuna tariffa automatica disponibile per {area_lbl} ({billed_w:g} kg)."


def _is_offer_expired(rfq: Dict[str, Any]) -> bool:
    offer = rfq.get("offer") or {}
    vu = (offer.get("valid_until") or "").strip()
    if not vu:
        return False
    try:
        dt = datetime.fromisoformat(vu.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) > dt
    except Exception:
        return False


def _tpl_rfq_new_for_agency(rfq: Dict[str, Any], url: str) -> str:
    snd = (rfq.get("quote_payload") or {}).get("sender") or {}
    rec = (rfq.get("quote_payload") or {}).get("recipient") or {}
    parcels = (rfq.get("quote_payload") or {}).get("parcels") or []
    notes = (rfq.get("client_notes") or "").strip()
    notes_html = f"<p><b>Note del cliente:</b> {escape(notes)}</p>" if notes else ""
    return f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;border:1px solid #e2e8f0;border-radius:4px;overflow:hidden">
      <div style="background:#0F172A;color:#fff;padding:18px 22px;border-left:4px solid #EA580C">
        <div style="font-size:11px;text-transform:uppercase;letter-spacing:1px;color:#cbd5e1">Nuova Richiesta Quotazione</div>
        <div style="font-size:18px;font-weight:800;margin-top:4px">{escape(rfq.get('code', ''))} · {escape(rfq.get('client_company_name', ''))}</div>
      </div>
      <div style="padding:20px;color:#1e293b;font-size:14px;line-height:1.55">
        <p style="margin-top:0">Il cliente <b>{escape(rfq.get('client_company_name', ''))}</b> ha richiesto una quotazione dedicata:</p>
        <div style="background:#f8fafc;border:1px solid #e2e8f0;padding:12px 14px;border-radius:4px;margin:14px 0;font-size:13px">
          <div><b>Tratta:</b> {escape(snd.get('city', ''))} ({escape(snd.get('country', 'IT'))}) → {escape(rec.get('city', ''))} ({escape(rec.get('country', 'IT'))})</div>
          <div><b>Colli / Peso tassato:</b> {len(parcels)} collo/i · {rfq.get('billed_weight', 0)} kg (Zona: {escape(rfq.get('zone', ''))})</div>
          <div><b>Dettaglio routing (uso interno):</b> {escape(rfq.get('block_reason') or 'Richiesta quotazione dedicata')}</div>
        </div>
        {notes_html}
        <div style="margin:20px 0">
          <a href="{escape(url)}" style="display:inline-block;background:#EA580C;color:#fff;text-decoration:none;font-weight:700;padding:11px 18px;border-radius:4px">
            Apri e Invia Offerta →
          </a>
        </div>
      </div>
    </div>
    """


def _tpl_rfq_offer_for_client(rfq: Dict[str, Any], offer: Dict[str, Any], url: str) -> str:
    notes = (offer.get("agency_notes") or "").strip()
    notes_html = f"<p><b>Note agenzia:</b> {escape(notes)}</p>" if notes else ""
    return f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;border:1px solid #e2e8f0;border-radius:4px;overflow:hidden">
      <div style="background:#0F172A;color:#fff;padding:18px 22px;border-left:4px solid #16A34A">
        <div style="font-size:11px;text-transform:uppercase;letter-spacing:1px;color:#cbd5e1">Offerta Quotazione Pronta</div>
        <div style="font-size:18px;font-weight:800;margin-top:4px">{escape(rfq.get('code', ''))}</div>
      </div>
      <div style="padding:20px;color:#1e293b;font-size:14px;line-height:1.55">
        <p style="margin-top:0">La tua agenzia ha preparato un&apos;offerta per la tua richiesta di quotazione:</p>
        <div style="background:#f0fdf4;border:1px solid #bbf7d0;padding:14px;border-radius:4px;margin:14px 0;font-size:13px">
          <div><b>Corriere / Servizio:</b> {escape(offer.get('carrier_name', ''))}</div>
          <div><b>Prezzo offerto:</b> <span style="font-size:16px;font-weight:800;color:#15803d">€ {float(offer.get('quoted_price', 0)):.2f}</span> + IVA</div>
          <div><b>Transito stimato:</b> {int(offer.get('transit_days', 2))} giorni lav.</div>
          <div><b>Valida fino al:</b> {escape((offer.get('valid_until') or '')[:10])}</div>
        </div>
        {notes_html}
        <div style="margin:20px 0">
          <a href="{escape(url)}" style="display:inline-block;background:#EA580C;color:#fff;text-decoration:none;font-weight:700;padding:11px 18px;border-radius:4px">
            Visualizza e Accetta Offerta →
          </a>
        </div>
      </div>
    </div>
    """


def _tpl_rfq_status_update(title: str, code: str, body_html: str, url: str, cta: str = "Apri Quotazioni →") -> str:
    return f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;border:1px solid #e2e8f0;border-radius:4px;overflow:hidden">
      <div style="background:#0F172A;color:#fff;padding:16px 22px;border-left:4px solid #EA580C">
        <div style="font-size:16px;font-weight:800">{escape(title)} · {escape(code)}</div>
      </div>
      <div style="padding:20px;color:#1e293b;font-size:14px;line-height:1.55">
        {body_html}
        <div style="margin:18px 0">
          <a href="{escape(url)}" style="display:inline-block;background:#0F172A;color:#fff;text-decoration:none;font-weight:700;padding:10px 16px;border-radius:4px">
            {escape(cta)}
          </a>
        </div>
      </div>
    </div>
    """


# ---------------------------------------------------------------------------
# 1. Creazione Richiesta RFQ (Sub-Cliente dal Wizard)
# ---------------------------------------------------------------------------

@rfq_router.post("")
async def create_rfq_request(inp: CreateRfqInput, user=Depends(require_approved)):
    from server import QuoteRequest, _zone_of, _ensure_ship_core_enabled

    await _ensure_ship_core_enabled(user)

    try:
        qr = QuoteRequest(**(inp.quote or {}))
    except Exception as e:
        raise HTTPException(400, f"Dati spedizione non validi: {e}")

    zone_info = _zone_of(qr.sender, qr.recipient)
    total_w = sum(float(p.weight or 0) for p in qr.parcels)
    vol_w = sum((float(p.length or 0) * float(p.width or 0) * float(p.height or 0)) / 5000.0 for p in qr.parcels)
    billed_w = round(float(inp.billed_weight or max(total_w, vol_w)), 2)
    zone_macro = (inp.zone or zone_info["macro"]).upper()

    agency_block_reason = await _compute_agency_block_reason(user, zone_macro, billed_w)

    customs_docs_files: Dict[str, Any] = {}
    if qr.customs.proforma_base64:
        customs_docs_files["proforma"] = {
            "filename": qr.customs.proforma_name or "proforma.pdf",
            "base64": qr.customs.proforma_base64,
        }
    if qr.customs.dae_base64:
        customs_docs_files["dae"] = {
            "filename": qr.customs.dae_name or "dae.pdf",
            "base64": qr.customs.dae_base64,
        }
    if qr.customs.dual_use_base64:
        customs_docs_files["dual_use"] = {
            "filename": qr.customs.dual_use_name or "dual_use.pdf",
            "base64": qr.customs.dual_use_base64,
        }

    clean_quote_dict = qr.model_dump()
    if isinstance(clean_quote_dict.get("customs"), dict):
        clean_quote_dict["customs"].pop("proforma_base64", None)
        clean_quote_dict["customs"].pop("dae_base64", None)
        clean_quote_dict["customs"].pop("dual_use_base64", None)
        clean_quote_dict["customs"]["has_proforma"] = "proforma" in customs_docs_files
        clean_quote_dict["customs"]["has_dae"] = "dae" in customs_docs_files
        clean_quote_dict["customs"]["has_dual_use"] = "dual_use" in customs_docs_files

    now_ts = now_iso()
    code = _gen_rfq_code()
    doc = {
        "id": new_id(),
        "code": code,
        "user_id": user["id"],
        "client_company_name": user.get("company_name", "") or user.get("email", ""),
        "client_email": user.get("email", ""),
        "reseller_id": user.get("reseller_id"),
        "status": "pending",
        "quote_payload": clean_quote_dict,
        "customs_docs_files": customs_docs_files,
        "billed_weight": billed_w,
        "zone": zone_macro,
        "is_extra_eu": bool(zone_info["is_extra_eu"] and qr.shipment_category != "documents"),
        "block_reason": agency_block_reason,
        "client_notes": (inp.client_notes or "").strip(),
        "offer": None,
        "shipment_id": None,
        "tracking_number": None,
        "created_at": now_ts,
        "updated_at": now_ts,
    }
    await db.quote_requests.insert_one(doc)

    rid = user.get("reseller_id")
    if rid:
        try:
            agency_to = await get_reseller_notification_email(rid)
            if agency_to:
                url = f"{FRONTEND_URL.rstrip('/')}/quotes-requests"
                await send_email(
                    to=agency_to,
                    subject=f"SpedPortal · Richiesta Quotazione {code} ({doc['client_company_name']})",
                    html=_tpl_rfq_new_for_agency(doc, url),
                )
        except Exception as e:
            logger.warning("Email notifica nuova RFQ %s non inviata: %s", code, e)

    return _sanitize_rfq_for_role(doc, user.get("role", "user"))


# ---------------------------------------------------------------------------
# 2. Elenco Richieste & Badge Contatore Sidebar
# ---------------------------------------------------------------------------

@rfq_router.get("/badge")
async def rfq_badge_count(user=Depends(require_approved)):
    role = user.get("role", "user")
    if role == "user":
        cnt = await db.quote_requests.count_documents(_rfq_tenant_filter(user, {"status": "quoted"}))
    else:
        cnt = await db.quote_requests.count_documents(
            _rfq_tenant_filter(user, {"status": {"$in": ["pending", "accepted_manual"]}})
        )
    return {"count": int(cnt)}


@rfq_router.get("")
async def list_rfq_requests(status: str = "all", user=Depends(require_approved)):
    role = user.get("role", "user")
    all_docs = await db.quote_requests.find(
        _rfq_tenant_filter(user),
        {"_id": 0, "customs_docs_files": 0},
    ).sort("updated_at", -1).to_list(300)

    counters = {
        "total": len(all_docs),
        "pending": 0,
        "quoted": 0,
        "accepted_manual": 0,
        "converted": 0,
        "closed": 0,
    }
    for d in all_docs:
        st = d.get("status", "pending")
        if st == "pending":
            counters["pending"] += 1
        elif st == "quoted":
            counters["quoted"] += 1
        elif st == "accepted_manual":
            counters["accepted_manual"] += 1
        elif st in ("converted", "completed_manual"):
            counters["converted"] += 1
        else:
            counters["closed"] += 1

    filtered = []
    for d in all_docs:
        st = d.get("status", "pending")
        if status == "closed":
            if st not in ("rejected", "declined"):
                continue
        elif status == "converted":
            if st not in ("converted", "completed_manual"):
                continue
        elif status != "all" and st != status:
            continue
        item = _sanitize_rfq_for_role(d, role)
        if st == "quoted":
            item["is_expired"] = _is_offer_expired(d)
        filtered.append(item)

    return {"items": filtered, "counters": counters}


# ---------------------------------------------------------------------------
# 3. Azioni Agenzia / Reseller: Calcola Tariffe Reali, Invia Offerta, Rifiuta
# ---------------------------------------------------------------------------

@rfq_router.post("/{rfq_id}/calculate-agency-rates")
async def calculate_agency_rates_for_rfq(rfq_id: str, admin=Depends(require_admin)):
    from server import QuoteRequest, _compute_quotes_internal

    rfq = await db.quote_requests.find_one(_rfq_tenant_filter(admin, {"id": rfq_id}), {"_id": 0})
    if not rfq:
        raise HTTPException(404, "Richiesta di quotazione non trovata")

    qr = QuoteRequest(**(rfq.get("quote_payload") or {}))
    agency_ctx = {
        "id": admin["id"],
        "role": "reseller_admin" if rfq.get("reseller_id") else "super_admin",
        "reseller_id": rfq.get("reseller_id"),
        "company_name": admin.get("company_name", ""),
        "email": admin.get("email", ""),
    }
    res = await _compute_quotes_internal(qr, agency_ctx, bypass_routing=True)
    return {
        "quotes": res.get("quotes") or [],
        "alternative_quotes": res.get("alternative_quotes") or [],
        "warnings": res.get("warnings") or [],
        "billed_weight": res.get("billed_weight"),
        "zone": res.get("zone"),
    }


@rfq_router.post("/{rfq_id}/offer")
async def send_rfq_offer(rfq_id: str, inp: SendRfqOfferInput, admin=Depends(require_admin)):
    rfq = await db.quote_requests.find_one(_rfq_tenant_filter(admin, {"id": rfq_id}), {"_id": 0})
    if not rfq:
        raise HTTPException(404, "Richiesta di quotazione non trovata")
    if rfq.get("status") not in ("pending", "quoted"):
        raise HTTPException(400, "Non è possibile inviare un'offerta per una richiesta già chiusa o convertita.")

    price_val = round(float(inp.quoted_price or 0.0), 2)
    if price_val <= 0:
        raise HTTPException(400, "Inserisci un prezzo offerto maggiore di 0 €.")

    mode = (inp.offer_mode or "portal_carrier").strip().lower()
    if mode not in ("portal_carrier", "manual_custom"):
        mode = "portal_carrier"

    cid = (inp.carrier_id or "").strip().lower()
    if mode == "portal_carrier":
        if cid not in VALID_PORTAL_CARRIERS:
            raise HTTPException(400, "Seleziona un corriere valido oppure scegli 'Offerta Manuale / Corriere Dedicato'.")
    else:
        cid = "custom"

    cname = (inp.carrier_name or "").strip() or (cid.upper() if cid != "custom" else "Trasporto Dedicato Agenzia")
    valid_days = max(1, min(60, int(inp.valid_days or 7)))
    valid_until = (datetime.now(timezone.utc) + timedelta(days=valid_days)).isoformat()

    offer_doc = {
        "offer_mode": mode,
        "carrier_id": cid,
        "carrier_name": cname,
        "service_type": (inp.service_type or "").strip(),
        "quoted_price": price_val,
        "estimated_agency_cost": round(float(inp.estimated_agency_cost), 2) if inp.estimated_agency_cost is not None else None,
        "transit_days": max(1, int(inp.transit_days or 2)),
        "valid_days": valid_days,
        "valid_until": valid_until,
        "agency_notes": (inp.agency_notes or "").strip(),
        "offered_by": admin.get("company_name") or admin.get("email", ""),
        "offered_at": now_iso(),
    }

    await db.quote_requests.update_one(
        {"id": rfq_id},
        {"$set": {"status": "quoted", "offer": offer_doc, "updated_at": now_iso()}},
    )

    if rfq.get("client_email"):
        try:
            url = f"{FRONTEND_URL.rstrip('/')}/quotes-requests"
            await send_email(
                to=rfq["client_email"],
                subject=f"SpedPortal · Offerta Quotazione {rfq.get('code', '')} (€ {price_val:.2f})",
                html=_tpl_rfq_offer_for_client(rfq, offer_doc, url),
            )
        except Exception as e:
            logger.warning("Email offerta RFQ %s non inviata: %s", rfq.get("code"), e)

    updated = await db.quote_requests.find_one({"id": rfq_id}, {"_id": 0, "customs_docs_files": 0})
    return _sanitize_rfq_for_role(updated, admin.get("role", "reseller_admin"))


@rfq_router.post("/{rfq_id}/reject")
async def reject_rfq_request(rfq_id: str, inp: RejectRfqInput, admin=Depends(require_admin)):
    rfq = await db.quote_requests.find_one(_rfq_tenant_filter(admin, {"id": rfq_id}), {"_id": 0})
    if not rfq:
        raise HTTPException(404, "Richiesta non trovata")
    if rfq.get("status") in ("converted", "completed_manual"):
        raise HTTPException(400, "Richiesta già convertita in spedizione.")

    reason = (inp.reason or "").strip()
    await db.quote_requests.update_one(
        {"id": rfq_id},
        {"$set": {"status": "rejected", "rejection_reason": reason, "updated_at": now_iso()}},
    )

    if rfq.get("client_email"):
        try:
            url = f"{FRONTEND_URL.rstrip('/')}/quotes-requests"
            reason_html = f"<p><b>Motivazione:</b> {escape(reason)}</p>" if reason else ""
            await send_email(
                to=rfq["client_email"],
                subject=f"SpedPortal · Richiesta Quotazione {rfq.get('code', '')} non evadibile",
                html=_tpl_rfq_status_update(
                    "Richiesta Quotazione Rifiutata",
                    rfq.get("code", ""),
                    f"<p>L&apos;agenzia non ha potuto formulare un&apos;offerta per questa spedizione.</p>{reason_html}",
                    url,
                ),
            )
        except Exception:
            pass

    return {"ok": True}


@rfq_router.post("/{rfq_id}/complete-manual")
async def complete_manual_rfq(rfq_id: str, inp: CompleteManualRfqInput, admin=Depends(require_admin)):
    rfq = await db.quote_requests.find_one(_rfq_tenant_filter(admin, {"id": rfq_id}), {"_id": 0})
    if not rfq:
        raise HTTPException(404, "Richiesta non trovata")
    if rfq.get("status") != "accepted_manual":
        raise HTTPException(400, "Solo le offerte manuali accettate dal cliente possono essere chiuse in questa modalità.")

    tn = (inp.tracking_number or "").strip()
    cname = (inp.carrier_name or "").strip() or ((rfq.get("offer") or {}).get("carrier_name") or "Trasporto Dedicato")
    notes = (inp.agency_notes or "").strip()

    await db.quote_requests.update_one(
        {"id": rfq_id},
        {
            "$set": {
                "status": "completed_manual",
                "tracking_number": tn or None,
                "manual_carrier_name": cname,
                "manual_completion_notes": notes,
                "converted_at": now_iso(),
                "updated_at": now_iso(),
            }
        },
    )

    if rfq.get("client_email"):
        try:
            url = f"{FRONTEND_URL.rstrip('/')}/quotes-requests"
            trk_html = f"<p><b>Tracking / Riferimento:</b> <span style='font-family:monospace'>{escape(tn)}</span></p>" if tn else ""
            notes_html = f"<p><b>Note agenzia:</b> {escape(notes)}</p>" if notes else ""
            await send_email(
                to=rfq["client_email"],
                subject=f"SpedPortal · Spedizione Confermata per {rfq.get('code', '')}",
                html=_tpl_rfq_status_update(
                    "Spedizione Dedicata Confermata",
                    rfq.get("code", ""),
                    f"<p>L&apos;agenzia ha confermato l&apos;affidamento della spedizione con <b>{escape(cname)}</b>.</p>{trk_html}{notes_html}",
                    url,
                ),
            )
        except Exception:
            pass

    return {"ok": True}


# ---------------------------------------------------------------------------
# 4. Azioni Sub-Cliente: Accetta Offerta (Conversione 1-Click) / Rifiuta
# ---------------------------------------------------------------------------

@rfq_router.post("/{rfq_id}/decline")
async def decline_rfq_offer(rfq_id: str, inp: RejectRfqInput, user=Depends(require_approved)):
    rfq = await db.quote_requests.find_one(_rfq_tenant_filter(user, {"id": rfq_id}), {"_id": 0})
    if not rfq:
        raise HTTPException(404, "Quotazione non trovata")
    if rfq.get("status") != "quoted":
        raise HTTPException(400, "Nessuna offerta attiva da rifiutare.")

    reason = (inp.reason or "").strip()
    await db.quote_requests.update_one(
        {"id": rfq_id},
        {"$set": {"status": "declined", "decline_reason": reason, "updated_at": now_iso()}},
    )

    rid = rfq.get("reseller_id")
    if rid:
        try:
            agency_to = await get_reseller_notification_email(rid)
            if agency_to:
                url = f"{FRONTEND_URL.rstrip('/')}/quotes-requests"
                r_html = f"<p><b>Motivo indicato:</b> {escape(reason)}</p>" if reason else ""
                await send_email(
                    to=agency_to,
                    subject=f"SpedPortal · Offerta {rfq.get('code', '')} rifiutata dal cliente",
                    html=_tpl_rfq_status_update(
                        "Offerta Rifiutata dal Cliente",
                        rfq.get("code", ""),
                        f"<p>Il cliente <b>{escape(rfq.get('client_company_name', ''))}</b> ha rifiutato l&apos;offerta inviata.</p>{r_html}",
                        url,
                    ),
                )
        except Exception:
            pass

    return {"ok": True}


@rfq_router.post("/{rfq_id}/accept")
async def accept_rfq_offer(rfq_id: str, user=Depends(require_approved)):
    from server import (
        QuoteRequest,
        _compute_quotes_internal,
        _zone_of,
        _classify_route_key,
        _resolve_tenant_carrier_options,
        _effective_user_billing_mode,
        _reserve_prepaid_funds_atomically,
        _rollback_reserved_prepaid_funds,
        _dispatch_shipment_to_carrier,
        _sanitize_shipment_for_role,
    )

    rfq = await db.quote_requests.find_one(_rfq_tenant_filter(user, {"id": rfq_id}), {"_id": 0})
    if not rfq:
        raise HTTPException(404, "Quotazione non trovata")
    if rfq.get("status") != "quoted":
        raise HTTPException(400, "Questa quotazione non è in stato di offerta attiva.")
    if _is_offer_expired(rfq):
        raise HTTPException(400, "L'offerta è scaduta. Contatta l'agenzia per un aggiornamento.")

    offer = rfq.get("offer") or {}
    offered_price = round(float(offer.get("quoted_price") or 0.0), 2)
    if offered_price <= 0:
        raise HTTPException(400, "Importo offerta non valido.")

    rid = rfq.get("reseller_id")

    # Caso A: Offerta Manuale / Corriere Dedicato fuori portale
    if offer.get("offer_mode") == "manual_custom" or offer.get("carrier_id") == "custom":
        await db.quote_requests.update_one(
            {"id": rfq_id},
            {"$set": {"status": "accepted_manual", "accepted_at": now_iso(), "updated_at": now_iso()}},
        )
        if rid:
            try:
                agency_to = await get_reseller_notification_email(rid)
                if agency_to:
                    url = f"{FRONTEND_URL.rstrip('/')}/quotes-requests"
                    await send_email(
                        to=agency_to,
                        subject=f"SpedPortal · Offerta Dedicata Accettata ({rfq.get('code', '')})",
                        html=_tpl_rfq_status_update(
                            "Offerta Dedicata Accettata dal Cliente",
                            rfq.get("code", ""),
                            (
                                f"<p>Il cliente <b>{escape(rfq.get('client_company_name', ''))}</b> ha accettato la tua offerta "
                                f"<b>{escape(offer.get('carrier_name', ''))}</b> di <b>€ {offered_price:.2f} + IVA</b>.</p>"
                                f"<p>Procedi con l&apos;affidamento dedicato e registra il tracking nella sezione Quotazioni.</p>"
                            ),
                            url,
                        ),
                    )
            except Exception:
                pass
        return {"ok": True, "manual_accepted": True, "rfq_code": rfq.get("code")}

    # Caso B: Offerta su corriere integrato -> Conversione automatica in spedizione al prezzo concordato
    qr = QuoteRequest(**(rfq.get("quote_payload") or {}))
    agency_ctx = {
        "id": user["id"],
        "role": "reseller_admin" if rid else "super_admin",
        "reseller_id": rid,
        "company_name": user.get("company_name", ""),
        "email": user.get("email", ""),
    }

    full_quotes = await _compute_quotes_internal(qr, agency_ctx, bypass_routing=True)
    all_candidates = (full_quotes.get("quotes") or []) + (full_quotes.get("alternative_quotes") or [])
    target_cid = (offer.get("carrier_id") or "").lower()
    target_svc = (offer.get("service_type") or "").strip()

    matching = [q for q in all_candidates if q.get("carrier_id") == target_cid]
    chosen = None
    if target_svc:
        chosen = next((q for q in matching if q.get("service_type") == target_svc), None)
    if not chosen and matching:
        chosen = matching[0]
    if not chosen:
        raise HTTPException(
            400,
            f"Il servizio {offer.get('carrier_name') or target_cid.upper()} non è attualmente quotabile dal corriere. Chiedi all'agenzia di aggiornare l'offerta.",
        )

    zone_info = _zone_of(qr.sender, qr.recipient)
    route_key = _classify_route_key(qr.sender.country, qr.recipient.country)
    options = await _resolve_tenant_carrier_options(agency_ctx, zone_info["macro"], route_key)
    opt = options.get(target_cid)
    if not opt:
        raise HTTPException(400, "Configurazione corriere non trovata sull'agenzia.")

    source = opt["owner"]
    code_used = opt["code"]
    applied_fee = round(float(chosen.get("platform_fee") or 0.0), 2)

    reseller_doc = await db.resellers.find_one({"id": rid}) if rid else None
    billing_mode = _effective_user_billing_mode(user, reseller_doc)

    # Ricostruisce allegati ETD doganali salvati sulla RFQ
    saved_files = rfq.get("customs_docs_files") or {}
    etd_docs = []
    if full_quotes.get("is_extra_eu"):
        if saved_files.get("proforma", {}).get("base64"):
            etd_docs.append({
                "doc_type": "PRO_FORMA_INVOICE",
                "content_type": "application/pdf",
                "base64": saved_files["proforma"]["base64"],
            })
        if saved_files.get("dae", {}).get("base64"):
            etd_docs.append({
                "doc_type": "OTHER",
                "content_type": "application/pdf",
                "base64": saved_files["dae"]["base64"],
            })
        if saved_files.get("dual_use", {}).get("base64"):
            etd_docs.append({
                "doc_type": "OTHER",
                "content_type": "application/pdf",
                "base64": saved_files["dual_use"]["base64"],
            })

    customs_saved = qr.customs.model_dump(exclude={"proforma_base64", "dae_base64", "dual_use_base64"})
    customs_saved["required"] = bool(full_quotes.get("is_extra_eu"))
    customs_saved["has_proforma"] = "proforma" in saved_files
    customs_saved["has_dae"] = "dae" in saved_files
    customs_saved["has_dual_use"] = "dual_use" in saved_files

    creator_role = user.get("role", "user")
    shipment = {
        "id": new_id(),
        "source_channel": "portal",
        "rfq_id": rfq["id"],
        "rfq_code": rfq.get("code", ""),
        "idempotency_key": f"rfq-{rfq['id']}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
        "user_id": user["id"],
        "user_company_name": user.get("company_name", ""),
        "created_by_role": creator_role,
        "reseller_id": rid,
        "on_master_codes": (source == "admin"),
        "contract_owner": source,
        "carrier_code_used": code_used,
        "applied_fee": applied_fee,
        "is_live": False,
        "tracking_number": "",
        "carrier_id": target_cid,
        "carrier_name": offer.get("carrier_name") or chosen["carrier_name"],
        "service_type": chosen.get("service_type", ""),
        "label_pdf_base64": "",
        "sender": qr.sender.model_dump(),
        "recipient": qr.recipient.model_dump(),
        "pickup_point": qr.pickup_point.model_dump() if qr.pickup_point else None,
        "shipment_category": qr.shipment_category,
        "parcel_type": qr.parcel_type,
        "parcels": [p.model_dump() for p in qr.parcels],
        "goods_description": qr.goods_description,
        "customs": customs_saved,
        "customs_docs_files": saved_files,
        "services": qr.services.model_dump(),
        "billed_weight": chosen["billed_weight"],
        "volumetric_divisor": chosen.get("volumetric_divisor", 5000),
        "pricing_mode": "rfq_custom",
        "pricing_source": "rfq_offer",
        "zone": chosen["zone"],
        "carrier_cost": chosen["carrier_cost"],
        "admin_markup_percent": chosen["admin_markup_percent"],
        "admin_surcharge_markup_percent": chosen.get("admin_surcharge_markup_percent", 0.0),
        "reseller_base_freight": chosen["reseller_base_freight"],
        "reseller_surcharges_total": chosen["reseller_surcharges_total"],
        "reseller_surcharge_items": chosen["reseller_surcharge_items"],
        "reseller_transport_cost": chosen["reseller_transport_cost"],
        "platform_fee": applied_fee,
        "reseller_cost": chosen["reseller_cost"],
        "reseller_markup_percent": 0.0,
        "reseller_surcharge_markup_percent": 0.0,
        "cost": chosen["reseller_cost"],
        "price": offered_price,
        "payment_mode": billing_mode,
        "status": "awaiting_payment",
        "tracking_events": [],
        "_pending_etd_docs": etd_docs,
        "created_at": now_iso(),
    }
    await db.shipments.insert_one(shipment)

    # Pagamento Istantaneo (Stripe Checkout al prezzo concordato)
    if billing_mode == "instant":
        if not stripe.api_key:
            raise HTTPException(400, "Gateway di pagamento istantaneo (Stripe) non configurato su Render")
        origin = FRONTEND_URL.rstrip("/")
        try:
            session = stripe.checkout.Session.create(
                mode="payment",
                line_items=[{
                    "price_data": {
                        "currency": "eur",
                        "product_data": {
                            "name": f"Offerta {rfq.get('code', '')} · {shipment['carrier_name']} ({qr.sender.city} → {qr.recipient.city})",
                        },
                        "unit_amount": int(round(offered_price * 100)),
                    },
                    "quantity": 1,
                }],
                success_url=f"{origin}/payment/success?session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{origin}/quotes-requests",
                metadata={
                    "kind": "shipment_instant",
                    "shipment_id": shipment["id"],
                    "rfq_id": rfq["id"],
                    "user_id": user["id"],
                    "amount": str(offered_price),
                },
            )
        except Exception as e:
            logger.exception("Errore creazione sessione Stripe per RFQ %s: %s", rfq["id"], e)
            raise HTTPException(500, "Errore durante l'inizializzazione del pagamento")

        await db.shipments.update_one(
            {"id": shipment["id"]},
            {"$set": {"stripe_session_id": session.id, "checkout_url": session.url}},
        )
        await db.payment_transactions.insert_one({
            "session_id": session.id,
            "kind": "shipment_instant",
            "shipment_id": shipment["id"],
            "rfq_id": rfq["id"],
            "user_id": user["id"],
            "reseller_id": rid,
            "amount": offered_price,
            "currency": "eur",
            "status": "initiated",
            "payment_status": "pending",
            "created_at": now_iso(),
            "updated_at": now_iso(),
        })
        shipment.pop("_id", None)
        shipment.pop("label_pdf_base64", None)
        shipment.pop("_pending_etd_docs", None)
        shipment.pop("customs_docs_files", None)
        return {
            "requires_payment": True,
            "checkout_url": session.url,
            "session_id": session.id,
            "shipment": _sanitize_shipment_for_role(shipment, creator_role),
        }

    # Prepagato / Fine Mese -> Emissione immediata
    reservation = await _reserve_prepaid_funds_atomically(shipment, user, reseller_doc)
    try:
        shipment = await _dispatch_shipment_to_carrier(shipment, already_paid_instant=False)
    except HTTPException as exc:
        await _rollback_reserved_prepaid_funds(shipment, reservation, exc.detail)
        await db.shipments.update_one({"id": shipment["id"]}, {"$set": {"status": "failed"}})
        raise

    await db.quote_requests.update_one(
        {"id": rfq_id},
        {
            "$set": {
                "status": "converted",
                "shipment_id": shipment["id"],
                "tracking_number": shipment.get("tracking_number", ""),
                "converted_at": now_iso(),
                "updated_at": now_iso(),
            }
        },
    )

    if rid:
        try:
            agency_to = await get_reseller_notification_email(rid)
            if agency_to:
                url = f"{FRONTEND_URL.rstrip('/')}/shipments/{shipment['id']}"
                await send_email(
                    to=agency_to,
                    subject=f"SpedPortal · Offerta {rfq.get('code', '')} convertita in spedizione ({shipment.get('tracking_number', '')})",
                    html=_tpl_rfq_status_update(
                        "Offerta Accettata & Etichetta Emessa",
                        rfq.get("code", ""),
                        (
                            f"<p>Il cliente <b>{escape(rfq.get('client_company_name', ''))}</b> ha accettato l&apos;offerta "
                            f"e generato automaticamente la spedizione <b>{escape(shipment.get('tracking_number', ''))}</b> "
                            f"({escape(shipment.get('carrier_name', ''))}) a <b>€ {offered_price:.2f}</b>.</p>"
                        ),
                        url,
                        cta="Apri Dettaglio Spedizione →",
                    ),
                )
        except Exception:
            pass

    shipment.pop("_id", None)
    shipment.pop("label_pdf_base64", None)
    shipment.pop("customs_docs_files", None)
    return {
        "ok": True,
        "converted": True,
        "shipment": _sanitize_shipment_for_role(shipment, creator_role),
    }
