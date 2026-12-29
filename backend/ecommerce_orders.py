from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Any, Dict, List, Optional
import os
import io
import csv
import re
import base64
import zipfile
import logging
from datetime import datetime, timezone

import httpx
import openpyxl
from openpyxl.styles import Font, PatternFill
from motor.motor_asyncio import AsyncIOMotorClient

from server import require_approved, now_iso, new_id, DEMO_MODE, EU_COUNTRIES

logger = logging.getLogger("spedportal.ecommerce")

mongo_url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get("DB_NAME", "spedportal")]

ecommerce_router = APIRouter(prefix="/api/ecommerce", tags=["ecommerce"])

# Codici corriere ufficiali Amazon Seller Central per metrica VTR (Valid Tracking Rate)
AMAZON_CARRIER_CODE_MAP = {
    "brt": ("BRT", "BRT"),
    "gls": ("GLS", "GLS"),
    "dhl": ("DHL", "DHL Express"),
    "ups": ("UPS", "UPS"),
    "tnt": ("FedEx", "FedEx"),
    "poste": ("Poste Italiane", "Poste Italiane"),
}


# ---------------------------------------------------------------------------
# Guardie permessi & helper anagrafiche
# ---------------------------------------------------------------------------

async def _ensure_ecommerce_enabled(user: dict):
    if user.get("role") == "super_admin":
        return
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(403, "Modulo E-commerce & Marketplace non attivo su questo account.")
    res = await db.resellers.find_one({"id": rid}, {"_id": 0, "packages": 1, "features": 1})
    if not res:
        raise HTTPException(403, "Agenzia non trovata.")
    pkgs = res.get("packages") or {}
    feats = res.get("features") or {}
    has_ship = bool(pkgs.get("ship_core", False)) and feats.get("shipment_creation") is not False
    has_ecom = bool(pkgs.get("ecommerce_sync", False) or feats.get("ecommerce_sync", False))
    if not (has_ship and has_ecom):
        raise HTTPException(
            403,
            "Il pacchetto 'E-commerce & Marketplace (Ordini Store)' non è attivo su questo account (richiede anche Ship Core).",
        )
    if user.get("role") == "user":
        cmods = user.get("client_modules") or {}
        if not bool(cmods.get("ecommerce_sync", False)):
            raise HTTPException(
                403,
                "Il modulo 'Ordini Store (E-commerce)' non è abilitato per questo sub-cliente. Richiedi l'attivazione alla tua agenzia.",
            )


def _owner_filter(user: dict, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    q = dict(extra or {})
    q["user_id"] = user["id"]
    return q


async def _get_default_sender_for_user(user: dict) -> Dict[str, str]:
    rid = user.get("reseller_id")
    res = await db.resellers.find_one({"id": rid}, {"_id": 0}) if rid else None

    if user.get("role") == "user":
        cand = {
            "company_name": (user.get("company_name") or "").strip(),
            "address": (user.get("address") or "").strip(),
            "postal_code": (user.get("postal_code") or "").strip(),
            "city": (user.get("city") or "").strip(),
            "province": (user.get("province") or "").strip().upper()[:2],
            "country": (user.get("country") or "IT").strip().upper()[:2],
            "reference": "",
            "email": (user.get("email") or "").strip(),
            "phone": (user.get("phone") or "").strip(),
        }
        if cand["address"] and cand["postal_code"] and cand["city"]:
            return cand

    if res:
        cand = {
            "company_name": (res.get("company_name") or user.get("company_name") or "").strip(),
            "address": (res.get("address") or "").strip(),
            "postal_code": (res.get("postal_code") or "").strip(),
            "city": (res.get("city") or "").strip(),
            "province": (res.get("province") or "").strip().upper()[:2],
            "country": (res.get("country") or "IT").strip().upper()[:2],
            "reference": "",
            "email": (res.get("admin_email") or user.get("email") or "").strip(),
            "phone": (res.get("phone") or user.get("phone") or "").strip(),
        }
        if cand["address"] and cand["postal_code"] and cand["city"]:
            return cand

    return {
        "company_name": (user.get("company_name") or "Mittente").strip(),
        "address": (user.get("address") or "").strip(),
        "postal_code": (user.get("postal_code") or "").strip(),
        "city": (user.get("city") or "").strip(),
        "province": (user.get("province") or "").strip().upper()[:2],
        "country": (user.get("country") or "IT").strip().upper()[:2],
        "reference": "",
        "email": (user.get("email") or "").strip(),
        "phone": (user.get("phone") or "").strip(),
    }


async def _resolve_parcel_template(user: dict, parcel_id: Optional[str] = None) -> Dict[str, Any]:
    doc = None
    if parcel_id:
        doc = await db.parcels.find_one({"id": parcel_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        doc = await db.parcels.find_one({"user_id": user["id"], "is_default": True}, {"_id": 0})
    if not doc:
        doc = await db.parcels.find_one({"user_id": user["id"]}, {"_id": 0})
    if doc:
        return {
            "parcel_id": doc.get("id", ""),
            "parcel_name": doc.get("name", ""),
            "length": float(doc.get("length") or 30),
            "width": float(doc.get("width") or 20),
            "height": float(doc.get("height") or 15),
            "weight": float(doc.get("weight") or 1.0),
        }
    return {
        "parcel_id": "",
        "parcel_name": "Standard 30×20×15",
        "length": 30.0,
        "width": 20.0,
        "height": 15.0,
        "weight": 1.0,
    }


def _clean_phone(raw: Any) -> str:
    txt = str(raw or "").strip()
    if not txt:
        return ""
    # Rimuove estensioni tipiche Amazon es. "ext. 12345" o "x12345"
    txt = re.sub(r"(?i)\s*(ext\.?|extension|interno|int\.?|x)\s*\d+.*$", "", txt).strip()
    cleaned = re.sub(r"[^\d+]", "", txt)
    return cleaned[:20]


def _parse_float(raw: Any, default: float = 0.0) -> float:
    if raw is None or raw == "":
        return default
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip().replace("€", "").replace("$", "").replace("£", "").replace(" ", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except Exception:
        return default


def _evaluate_order_quality(recipient: Dict[str, Any], parcels: List[Dict[str, Any]]) -> Dict[str, Any]:
    issues: List[str] = []
    if not (recipient.get("company_name") or "").strip():
        issues.append("Destinatario mancante")
    street = (recipient.get("address") or "").strip()
    if not street:
        issues.append("Indirizzo mancante")
    elif len(street) > 40:
        issues.append("Indirizzo > 40 caratteri (verifica troncamento corriere)")
    if not (recipient.get("postal_code") or "").strip():
        issues.append("CAP mancante")
    if not (recipient.get("city") or "").strip():
        issues.append("Città mancante")
    cc = (recipient.get("country") or "").strip().upper()
    if len(cc) != 2:
        issues.append("Nazione ISO (2 lettere) mancante")
    if not (recipient.get("phone") or "").strip():
        issues.append("Telefono consigliato/mancante")
    if not parcels or any(float(p.get("weight") or 0) <= 0 for p in parcels):
        issues.append("Peso collo non valido")

    has_blocking = any(
        k in issues
        for k in ("Destinatario mancante", "Indirizzo mancante", "CAP mancante", "Città mancante", "Nazione ISO (2 lettere) mancante", "Peso collo non valido")
    )
    quality = "error" if has_blocking else ("warning" if issues else "ok")
    return {"quality": quality, "issues": issues}


def _decode_bytes(content: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return content.decode(enc)
        except Exception:
            continue
    return content.decode("latin-1", errors="ignore")


# ---------------------------------------------------------------------------
# Modelli Pydantic
# ---------------------------------------------------------------------------

class ChannelInput(BaseModel):
    channel_type: str  # woocommerce | amazon_file | excel
    name: str
    store_url: Optional[str] = ""
    consumer_key: Optional[str] = ""
    consumer_secret: Optional[str] = ""
    default_parcel_id: Optional[str] = ""
    default_goods_description: Optional[str] = ""


class ChannelUpdateInput(BaseModel):
    name: Optional[str] = None
    store_url: Optional[str] = None
    consumer_key: Optional[str] = None
    consumer_secret: Optional[str] = None
    default_parcel_id: Optional[str] = None
    default_goods_description: Optional[str] = None
    active: Optional[bool] = None


class OrderUpdateInput(BaseModel):
    recipient: Optional[Dict[str, Any]] = None
    parcels: Optional[List[Dict[str, Any]]] = None
    parcel_preset_id: Optional[str] = None
    goods_description: Optional[str] = None
    cod_amount: Optional[float] = None
    order_total: Optional[float] = None
    currency: Optional[str] = None
    status: Optional[str] = None


class BulkApplyParcelInput(BaseModel):
    order_ids: List[str]
    parcel_id: str
    goods_description: Optional[str] = None


class BulkQuoteOrdersInput(BaseModel):
    order_ids: List[str]
    carrier_mode: str = "auto"  # auto | <carrier_id>


class BulkShipOrdersInput(BaseModel):
    order_ids: List[str]
    carrier_mode: str = "auto"


class BulkLabelsInput(BaseModel):
    shipment_ids: List[str]


class MarkOrderShippedInput(BaseModel):
    shipment_id: str
    tracking_number: str
    carrier_id: str
    carrier_name: str


# ---------------------------------------------------------------------------
# 1. Gestione Canali Collegati (WooCommerce / Amazon Piano B / Excel)
# ---------------------------------------------------------------------------

def _sanitize_channel(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    if out.get("consumer_secret"):
        out["has_secret"] = True
        out["consumer_secret_masked"] = "••••••••" + str(out["consumer_secret"])[-4:]
        out.pop("consumer_secret", None)
    else:
        out["has_secret"] = False
        out["consumer_secret_masked"] = ""
    return out


@ecommerce_router.get("/channels")
async def list_channels(user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    rows = await db.store_channels.find(_owner_filter(user), {"_id": 0}).sort("created_at", -1).to_list(100)
    return [_sanitize_channel(r) for r in rows]


@ecommerce_router.post("/channels")
async def create_channel(inp: ChannelInput, user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    ctype = (inp.channel_type or "").strip().lower()
    if ctype not in ("woocommerce", "amazon_file", "excel"):
        raise HTTPException(400, "Tipologia canale non supportata")

    clean_url = (inp.store_url or "").strip().rstrip("/")
    if ctype == "woocommerce":
        if not clean_url:
            raise HTTPException(400, "Inserisci l'URL del negozio WooCommerce (es. https://tuonegozio.it)")
        if not clean_url.startswith("http://") and not clean_url.startswith("https://"):
            clean_url = "https://" + clean_url
        if not DEMO_MODE and (not (inp.consumer_key or "").strip() or not (inp.consumer_secret or "").strip()):
            raise HTTPException(400, "Inserisci Consumer Key e Consumer Secret di WooCommerce")

    doc = {
        "id": new_id(),
        "user_id": user["id"],
        "reseller_id": user.get("reseller_id"),
        "channel_type": ctype,
        "name": inp.name.strip() or ("WooCommerce" if ctype == "woocommerce" else "Amazon Seller"),
        "store_url": clean_url,
        "consumer_key": (inp.consumer_key or "").strip(),
        "consumer_secret": (inp.consumer_secret or "").strip(),
        "default_parcel_id": (inp.default_parcel_id or "").strip(),
        "default_goods_description": (inp.default_goods_description or "").strip(),
        "active": True,
        "last_sync_at": None,
        "last_sync_count": 0,
        "created_at": now_iso(),
    }
    await db.store_channels.insert_one(doc)
    return _sanitize_channel(doc)


@ecommerce_router.patch("/channels/{channel_id}")
async def update_channel(channel_id: str, inp: ChannelUpdateInput, user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    cur = await db.store_channels.find_one(_owner_filter(user, {"id": channel_id}))
    if not cur:
        raise HTTPException(404, "Canale non trovato")
    upd = inp.model_dump(exclude_unset=True)
    if "store_url" in upd and upd["store_url"]:
        u = upd["store_url"].strip().rstrip("/")
        if not u.startswith("http://") and not u.startswith("https://"):
            u = "https://" + u
        upd["store_url"] = u
    if "consumer_secret" in upd and not upd["consumer_secret"]:
        upd.pop("consumer_secret", None)
    if not upd:
        raise HTTPException(400, "Nessun campo da aggiornare")
    await db.store_channels.update_one({"id": channel_id}, {"$set": upd})
    updated = await db.store_channels.find_one({"id": channel_id}, {"_id": 0})
    return _sanitize_channel(updated)


@ecommerce_router.delete("/channels/{channel_id}")
async def delete_channel(channel_id: str, user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    r = await db.store_channels.delete_one(_owner_filter(user, {"id": channel_id}))
    if r.deleted_count == 0:
        raise HTTPException(404, "Canale non trovato")
    return {"ok": True}


# ---------------------------------------------------------------------------
# 2. Sincronizzazione WooCommerce + Write-Back Tracking
# ---------------------------------------------------------------------------

async def _push_woocommerce_tracking(order_doc: Dict[str, Any], tracking_number: str, carrier_name: str) -> Dict[str, Any]:
    if order_doc.get("source") != "woocommerce" or not order_doc.get("channel_id"):
        return {"attempted": False, "ok": False, "message": ""}

    ch = await db.store_channels.find_one({"id": order_doc["channel_id"]}, {"_id": 0})
    if not ch or not ch.get("store_url"):
        return {"attempted": True, "ok": False, "message": "Canale WooCommerce non più configurato"}

    ext_id = order_doc.get("external_numeric_id") or order_doc.get("external_order_id")
    if DEMO_MODE and (not ch.get("consumer_key") or "demo" in ch.get("store_url", "").lower()):
        return {"attempted": True, "ok": True, "message": "Simulazione Demo: tracking sincronizzato su WooCommerce"}

    base = ch["store_url"].rstrip("/")
    auth = (ch.get("consumer_key", ""), ch.get("consumer_secret", ""))
    try:
        async with httpx.AsyncClient(timeout=20.0, auth=auth) as http_c:
            r_upd = await http_c.put(
                f"{base}/wp-json/wc/v3/orders/{ext_id}",
                json={
                    "status": "completed",
                    "meta_data": [
                        {"key": "_spedportal_tracking_number", "value": tracking_number},
                        {"key": "_spedportal_carrier", "value": carrier_name},
                    ],
                },
            )
            if r_upd.status_code not in (200, 201):
                return {
                    "attempted": True,
                    "ok": False,
                    "message": f"WooCommerce HTTP {r_upd.status_code}: {r_upd.text[:180]}",
                }
            # Invia nota visibile al cliente (fa partire la mail con tracking da WooCommerce)
            await http_c.post(
                f"{base}/wp-json/wc/v3/orders/{ext_id}/notes",
                json={
                    "note": f"Il tuo ordine è stato spedito con {carrier_name}. Codice di tracciamento: {tracking_number}",
                    "customer_note": True,
                },
            )
        return {"attempted": True, "ok": True, "message": "Ordine marcato Completato e tracking inviato a WooCommerce"}
    except Exception as e:
        logger.warning("WooCommerce write-back error (%s): %s", ext_id, e)
        return {"attempted": True, "ok": False, "message": f"Errore connessione WooCommerce: {str(e)[:150]}"}


def _demo_woocommerce_orders(channel: Dict[str, Any]) -> List[Dict[str, Any]]:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d")
    return [
        {
            "id": int(f"{ts[-4:]}1"),
            "number": f"WC-{ts[-4:]}-101",
            "date_created": now_iso(),
            "currency": "EUR",
            "total": "89.90",
            "payment_method": "stripe",
            "shipping": {
                "first_name": "Marco",
                "last_name": "Bianchi",
                "company": "Studio Bianchi Srl",
                "address_1": "Via Torino 45",
                "address_2": "",
                "postcode": "20123",
                "city": "Milano",
                "state": "MI",
                "country": "IT",
                "phone": "+39 333 1122334",
            },
            "billing": {"email": "marco.bianchi@example.it", "phone": "+39 333 1122334"},
            "line_items": [{"name": "Lampada LED Design", "sku": "LMP-01", "quantity": 2, "total": "89.90"}],
        },
        {
            "id": int(f"{ts[-4:]}2"),
            "number": f"WC-{ts[-4:]}-102",
            "date_created": now_iso(),
            "currency": "EUR",
            "total": "145.00",
            "payment_method": "cod",
            "shipping": {
                "first_name": "Elena",
                "last_name": "Rossi",
                "company": "",
                "address_1": "Corso Umberto I 120",
                "address_2": "",
                "postcode": "80138",
                "city": "Napoli",
                "state": "NA",
                "country": "IT",
                "phone": "+39 347 9988776",
            },
            "billing": {"email": "elena.rossi@example.it", "phone": "+39 347 9988776"},
            "line_items": [{"name": "Cesto Degustazione Artigianale", "sku": "CST-09", "quantity": 1, "total": "145.00"}],
        },
        {
            "id": int(f"{ts[-4:]}3"),
            "number": f"WC-{ts[-4:]}-103",
            "date_created": now_iso(),
            "currency": "EUR",
            "total": "210.00",
            "payment_method": "paypal",
            "shipping": {
                "first_name": "Lukas",
                "last_name": "Weber",
                "company": "Weber GmbH",
                "address_1": "Maximilianstrasse 18",
                "address_2": "",
                "postcode": "80539",
                "city": "München",
                "state": "",
                "country": "DE",
                "phone": "+49 170 1234567",
            },
            "billing": {"email": "lukas.weber@example.de", "phone": "+49 170 1234567"},
            "line_items": [{"name": "Set Accessori Pelle", "sku": "ACC-22", "quantity": 3, "total": "210.00"}],
        },
    ]


@ecommerce_router.post("/channels/{channel_id}/sync")
async def sync_woocommerce_channel(channel_id: str, user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    ch = await db.store_channels.find_one(_owner_filter(user, {"id": channel_id}), {"_id": 0})
    if not ch:
        raise HTTPException(404, "Canale non trovato")
    if ch.get("channel_type") != "woocommerce":
        raise HTTPException(400, "La sincronizzazione API automatica è attiva sui canali WooCommerce.")

    parcel_tpl = await _resolve_parcel_template(user, ch.get("default_parcel_id"))

    if DEMO_MODE and (not ch.get("consumer_key") or "demo" in (ch.get("store_url") or "").lower()):
        wc_orders = _demo_woocommerce_orders(ch)
    else:
        base = (ch.get("store_url") or "").rstrip("/")
        auth = (ch.get("consumer_key", ""), ch.get("consumer_secret", ""))
        try:
            async with httpx.AsyncClient(timeout=25.0, auth=auth) as http_c:
                r = await http_c.get(
                    f"{base}/wp-json/wc/v3/orders",
                    params={"status": "processing", "per_page": 100},
                )
            if r.status_code != 200:
                raise HTTPException(
                    502,
                    f"WooCommerce ha risposto HTTP {r.status_code}. Verifica URL e chiavi REST API (Lettura/Scrittura).",
                )
            wc_orders = r.json()
            if not isinstance(wc_orders, list):
                raise HTTPException(502, "Risposta WooCommerce non valida")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(502, f"Impossibile connettersi a WooCommerce: {e}")

    imported = 0
    skipped = 0
    for wo in wc_orders:
        ext_num = str(wo.get("number") or wo.get("id") or "").strip()
        if not ext_num:
            continue
        exists = await db.store_orders.find_one(
            {"user_id": user["id"], "source": "woocommerce", "external_order_id": ext_num},
            {"_id": 1},
        )
        if exists:
            skipped += 1
            continue

        ship = wo.get("shipping") or {}
        bill = wo.get("billing") or {}
        full_name = f"{ship.get('first_name', '')} {ship.get('last_name', '')}".strip()
        company = (ship.get("company") or "").strip() or full_name or (bill.get("company") or "").strip()
        street = " ".join(x for x in [(ship.get("address_1") or "").strip(), (ship.get("address_2") or "").strip()] if x)
        cc = (ship.get("country") or bill.get("country") or "IT").strip().upper()[:2]
        phone = _clean_phone(ship.get("phone") or bill.get("phone") or "")
        email = (bill.get("email") or "").strip()

        recipient = {
            "company_name": company,
            "reference": full_name if company != full_name else "",
            "address": street,
            "postal_code": (ship.get("postcode") or bill.get("postcode") or "").strip(),
            "city": (ship.get("city") or bill.get("city") or "").strip(),
            "province": (ship.get("state") or bill.get("state") or "").strip().upper()[:2],
            "country": cc,
            "phone": phone,
            "email": email,
        }

        items_list = []
        desc_parts = []
        for li in (wo.get("line_items") or []):
            qty = int(li.get("quantity") or 1)
            nm = str(li.get("name") or "").strip()
            items_list.append({
                "order_item_id": str(li.get("id") or ""),
                "sku": str(li.get("sku") or ""),
                "name": nm,
                "quantity": qty,
                "price": _parse_float(li.get("total"), 0.0),
            })
            if nm:
                desc_parts.append(f"{qty}x {nm}" if qty > 1 else nm)

        goods_desc = ch.get("default_goods_description") or ", ".join(desc_parts)[:140] or "Merce e-commerce"
        order_total = round(_parse_float(wo.get("total"), 0.0), 2)
        is_cod = str(wo.get("payment_method") or "").strip().lower() == "cod"
        parcels = [{
            "length": parcel_tpl["length"],
            "width": parcel_tpl["width"],
            "height": parcel_tpl["height"],
            "weight": parcel_tpl["weight"],
        }]
        q_eval = _evaluate_order_quality(recipient, parcels)

        order_doc = {
            "id": new_id(),
            "user_id": user["id"],
            "reseller_id": user.get("reseller_id"),
            "source": "woocommerce",
            "channel_id": ch["id"],
            "channel_name": ch["name"],
            "external_order_id": ext_num,
            "external_numeric_id": str(wo.get("id") or ext_num),
            "order_date": str(wo.get("date_created") or now_iso())[:19],
            "recipient": recipient,
            "items": items_list,
            "items_count": sum(x["quantity"] for x in items_list) or 1,
            "goods_description": goods_desc,
            "order_total": order_total,
            "currency": (wo.get("currency") or "EUR").upper()[:3],
            "cod_amount": order_total if is_cod else 0.0,
            "parcel_preset_id": parcel_tpl["parcel_id"],
            "parcel_preset_name": parcel_tpl["parcel_name"],
            "parcels": parcels,
            "data_quality": q_eval["quality"],
            "data_issues": q_eval["issues"],
            "status": "to_ship",
            "writeback_status": "pending",
            "writeback_message": "",
            "amazon_confirmed": False,
            "created_at": now_iso(),
        }
        await db.store_orders.insert_one(order_doc)
        imported += 1

    await db.store_channels.update_one(
        {"id": channel_id},
        {"$set": {"last_sync_at": now_iso(), "last_sync_count": imported}},
    )
    return {"ok": True, "imported": imported, "skipped": skipped, "total_fetched": len(wc_orders)}


# ---------------------------------------------------------------------------
# 3. Amazon File Sync (Piano B): Import Ordini Non Spediti + Export Conferma VTR
# ---------------------------------------------------------------------------

@ecommerce_router.post("/import/amazon")
async def import_amazon_orders_file(
    file: UploadFile = File(...),
    default_parcel_id: Optional[str] = Form(""),
    default_goods_description: Optional[str] = Form(""),
    user=Depends(require_approved),
):
    await _ensure_ecommerce_enabled(user)
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(400, "Il file Amazon caricato è vuoto.")

    text = _decode_bytes(raw_bytes)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise HTTPException(400, "Il file Amazon non contiene ordini validi.")

    header_line = lines[0]
    delim = "\t" if "\t" in header_line else (";" if ";" in header_line else ",")
    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delim)
    if not reader.fieldnames:
        raise HTTPException(400, "Intestazione colonne Amazon non riconosciuta.")

    norm_fields = {f.strip().lower(): f for f in reader.fieldnames if f}
    if "order-id" not in norm_fields:
        raise HTTPException(
            400,
            "Colonna 'order-id' mancante. Carica il file standard Seller Central → Report sugli ordini → Ordini non spediti (.txt).",
        )

    def _get(row: dict, *keys: str) -> str:
        for k in keys:
            orig = norm_fields.get(k.lower())
            if orig and row.get(orig) is not None and str(row.get(orig)).strip():
                return str(row.get(orig)).strip()
        return ""

    # Raggruppa righe multi-prodotto con lo stesso order-id
    grouped: Dict[str, Dict[str, Any]] = {}
    for row in reader:
        oid = _get(row, "order-id")
        if not oid:
            continue
        item_qty = max(1, int(_parse_float(_get(row, "quantity-purchased", "quantity-to-ship"), 1.0)))
        item_price = _parse_float(_get(row, "item-price"), 0.0)
        item_entry = {
            "order_item_id": _get(row, "order-item-id"),
            "sku": _get(row, "sku"),
            "name": _get(row, "product-name") or _get(row, "sku") or "Articolo Amazon",
            "quantity": item_qty,
            "price": round(item_price, 2),
        }

        if oid not in grouped:
            addr1 = _get(row, "ship-address-1")
            addr2 = _get(row, "ship-address-2", "ship-address-3")
            street = " ".join(x for x in [addr1, addr2] if x)
            cc = (_get(row, "ship-country") or "IT").upper()[:2]
            prov_raw = _get(row, "ship-state").upper()
            prov = prov_raw[:2] if len(prov_raw) <= 2 else ""

            grouped[oid] = {
                "external_order_id": oid,
                "order_date": (_get(row, "purchase-date") or now_iso())[:19],
                "ship_service_level": _get(row, "ship-service-level") or "Standard",
                "currency": (_get(row, "currency") or "EUR").upper()[:3],
                "recipient": {
                    "company_name": _get(row, "recipient-name", "buyer-name") or "Cliente Amazon",
                    "reference": oid,
                    "address": street,
                    "postal_code": _get(row, "ship-postal-code"),
                    "city": _get(row, "ship-city"),
                    "province": prov,
                    "country": cc,
                    "phone": _clean_phone(_get(row, "ship-phone-number", "buyer-phone-number")),
                    "email": _get(row, "buyer-email"),
                },
                "items": [item_entry],
                "order_total": round(item_price, 2),
            }
        else:
            grouped[oid]["items"].append(item_entry)
            grouped[oid]["order_total"] = round(grouped[oid]["order_total"] + item_price, 2)

    parcel_tpl = await _resolve_parcel_template(user, default_parcel_id)
    imported = 0
    skipped = 0

    for oid, g in grouped.items():
        exists = await db.store_orders.find_one(
            {"user_id": user["id"], "source": "amazon", "external_order_id": oid},
            {"_id": 1},
        )
        if exists:
            skipped += 1
            continue

        desc_parts = [f"{it['quantity']}x {it['name']}" if it["quantity"] > 1 else it["name"] for it in g["items"]]
        goods_desc = (default_goods_description or "").strip() or ", ".join(desc_parts)[:140] or "Articoli Amazon"
        parcels = [{
            "length": parcel_tpl["length"],
            "width": parcel_tpl["width"],
            "height": parcel_tpl["height"],
            "weight": parcel_tpl["weight"],
        }]
        q_eval = _evaluate_order_quality(g["recipient"], parcels)

        order_doc = {
            "id": new_id(),
            "user_id": user["id"],
            "reseller_id": user.get("reseller_id"),
            "source": "amazon",
            "channel_id": "",
            "channel_name": "Amazon (File Sync)",
            "external_order_id": oid,
            "order_date": g["order_date"],
            "ship_service_level": g["ship_service_level"],
            "recipient": g["recipient"],
            "items": g["items"],
            "items_count": sum(it["quantity"] for it in g["items"]),
            "goods_description": goods_desc,
            "order_total": g["order_total"],
            "currency": g["currency"],
            "cod_amount": 0.0,
            "parcel_preset_id": parcel_tpl["parcel_id"],
            "parcel_preset_name": parcel_tpl["parcel_name"],
            "parcels": parcels,
            "data_quality": q_eval["quality"],
            "data_issues": q_eval["issues"],
            "status": "to_ship",
            "writeback_status": "pending",
            "writeback_message": "In attesa di esportazione file conferma Amazon",
            "amazon_confirmed": False,
            "created_at": now_iso(),
        }
        await db.store_orders.insert_one(order_doc)
        imported += 1

    return {
        "ok": True,
        "imported": imported,
        "skipped": skipped,
        "total_orders_in_file": len(grouped),
    }


@ecommerce_router.get("/export/amazon-confirm")
async def export_amazon_shipping_confirmation(
    include_confirmed: bool = False,
    user=Depends(require_approved),
):
    await _ensure_ecommerce_enabled(user)
    q = _owner_filter(user, {"source": "amazon", "status": "shipped", "tracking_number": {"$exists": True, "$ne": ""}})
    if not include_confirmed:
        q["amazon_confirmed"] = {"$ne": True}

    orders = await db.store_orders.find(q, {"_id": 0}).sort("shipped_at", -1).to_list(2000)
    if not orders:
        raise HTTPException(404, "Nessun ordine Amazon spedito in attesa di conferma.")

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
    writer.writerow([
        "order-id",
        "order-item-id",
        "quantity",
        "ship-date",
        "carrier-code",
        "carrier-name",
        "tracking-number",
        "ship-method",
    ])

    exported_ids: List[str] = []
    for o in orders:
        cid = (o.get("carrier_id") or "").lower()
        carrier_code, carrier_label = AMAZON_CARRIER_CODE_MAP.get(
            cid,
            ("Other", o.get("carrier_name") or cid.upper() or "Courier"),
        )
        ship_date = (o.get("shipped_at") or now_iso())[:10]
        tn = (o.get("tracking_number") or "").strip()
        method = o.get("ship_service_level") or "Standard"
        items = o.get("items") or []

        if items and any(it.get("order_item_id") for it in items):
            for it in items:
                writer.writerow([
                    o.get("external_order_id", ""),
                    it.get("order_item_id", ""),
                    it.get("quantity", 1),
                    ship_date,
                    carrier_code,
                    carrier_label,
                    tn,
                    method,
                ])
        else:
            writer.writerow([
                o.get("external_order_id", ""),
                "",
                "",
                ship_date,
                carrier_code,
                carrier_label,
                tn,
                method,
            ])
        exported_ids.append(o["id"])

    if exported_ids:
        await db.store_orders.update_many(
            {"id": {"$in": exported_ids}},
            {
                "$set": {
                    "amazon_confirmed": True,
                    "amazon_confirmed_at": now_iso(),
                    "writeback_status": "synced",
                    "writeback_message": "File conferma Amazon esportato",
                }
            },
        )

    filename = f"amazon-shipping-confirm-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M')}.txt"
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# 4. Import Excel / CSV Massivo (es. Strenne Natalizie da bollettare)
# ---------------------------------------------------------------------------

@ecommerce_router.get("/import/excel-template")
async def download_excel_orders_template(user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ordini da Spedire"
    headers = [
        "Destinatario*",
        "Indirizzo*",
        "CAP*",
        "Citta*",
        "Provincia",
        "Nazione*",
        "Telefono",
        "Email",
        "Riferimento",
        "Contenuto",
        "Valore_EUR",
        "Peso_kg",
        "Lunghezza_cm",
        "Larghezza_cm",
        "Altezza_cm",
        "Contrassegno_EUR",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F172A")

    ws.append([
        "Mario Rossi Srl",
        "Via Roma 25",
        "20121",
        "Milano",
        "MI",
        "IT",
        "3331234567",
        "mario.rossi@example.it",
        "STRENNA-001",
        "Cesto Natalizio",
        65.00,
        "",
        "",
        "",
        "",
        0,
    ])
    for i in range(1, len(headers) + 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 18

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="template-ordini-da-spedire.xlsx"'},
    )


def _norm_col_key(s: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").strip().lower())


def _find_col_val(row_norm: Dict[str, Any], aliases: List[str]) -> str:
    for a in aliases:
        if a in row_norm and row_norm[a] is not None and str(row_norm[a]).strip() != "":
            return str(row_norm[a]).strip()
    return ""


@ecommerce_router.post("/import/excel")
async def import_excel_or_csv_orders(
    file: UploadFile = File(...),
    default_parcel_id: Optional[str] = Form(""),
    default_goods_description: Optional[str] = Form(""),
    batch_label: Optional[str] = Form(""),
    user=Depends(require_approved),
):
    await _ensure_ecommerce_enabled(user)
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "File vuoto.")

    fname = (file.filename or "").lower()
    rows_raw: List[Dict[str, Any]] = []

    if fname.endswith(".xlsx") or fname.endswith(".xlsm"):
        try:
            wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
            ws = wb.active
            all_rows = list(ws.iter_rows(values_only=True))
            if len(all_rows) < 2:
                raise HTTPException(400, "Il foglio Excel non contiene righe dati.")
            headers = [_norm_col_key(h) for h in all_rows[0]]
            for r in all_rows[1:]:
                if not any(x is not None and str(x).strip() != "" for x in r):
                    continue
                row_map = {headers[i]: r[i] for i in range(min(len(headers), len(r))) if headers[i]}
                rows_raw.append(row_map)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(400, f"Errore lettura Excel (.xlsx): {e}")
    else:
        text = _decode_bytes(raw)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) < 2:
            raise HTTPException(400, "Il file CSV non contiene righe dati.")
        delim = ";" if lines[0].count(";") >= lines[0].count(",") else ("," if "," in lines[0] else "\t")
        reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delim)
        for r in reader:
            row_map = {_norm_col_key(k): v for k, v in r.items() if k}
            if any(v is not None and str(v).strip() != "" for v in row_map.values()):
                rows_raw.append(row_map)

    if not rows_raw:
        raise HTTPException(400, "Nessuna riga valida trovata nel file.")

    parcel_tpl = await _resolve_parcel_template(user, default_parcel_id)
    batch_name = (batch_label or "").strip() or (file.filename or "Import Excel/CSV")
    ts_prefix = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")

    imported = 0
    skipped = 0

    for idx, rm in enumerate(rows_raw, start=1):
        name = _find_col_val(rm, ["destinatario", "ragionesociale", "nome", "azienda", "recipient", "company", "companyname", "cliente"])
        street = _find_col_val(rm, ["indirizzo", "via", "address", "street", "shipaddress1"])
        cap = _find_col_val(rm, ["cap", "zip", "zipcode", "postalcode", "codicepostale"])
        city = _find_col_val(rm, ["citta", "city", "localita", "comune"])
        prov = _find_col_val(rm, ["provincia", "prov", "state", "pr"]).upper()[:2]
        cc = (_find_col_val(rm, ["nazione", "paese", "country", "iso", "stato"]) or "IT").upper()[:2]
        phone = _clean_phone(_find_col_val(rm, ["telefono", "tel", "cellulare", "phone", "mobile"]))
        email = _find_col_val(rm, ["email", "mail"])
        ref = _find_col_val(rm, ["riferimento", "ordine", "numeroordine", "orderid", "ref", "reference", "codice"])
        goods = _find_col_val(rm, ["contenuto", "merce", "descrizione", "goods", "productname", "note"])
        val_eur = round(_parse_float(_find_col_val(rm, ["valoreeur", "valore", "value", "importo", "totale"]), 0.0), 2)
        cod_eur = round(_parse_float(_find_col_val(rm, ["contrassegnoeur", "contrassegno", "cod", "codamount"]), 0.0), 2)

        w_val = _parse_float(_find_col_val(rm, ["pesokg", "peso", "weight"]), 0.0)
        l_val = _parse_float(_find_col_val(rm, ["lunghezzacm", "lunghezza", "length", "lung"]), 0.0)
        wi_val = _parse_float(_find_col_val(rm, ["larghezzacm", "larghezza", "width", "larg"]), 0.0)
        h_val = _parse_float(_find_col_val(rm, ["altezzacm", "altezza", "height", "prof", "alt"]), 0.0)

        if not name and not street and not city:
            skipped += 1
            continue

        ext_id = ref or f"XLS-{ts_prefix}-{idx:03d}"
        if ref:
            dup = await db.store_orders.find_one(
                {"user_id": user["id"], "source": "excel", "external_order_id": ext_id},
                {"_id": 1},
            )
            if dup:
                skipped += 1
                continue

        # Se mancano peso o misure nel file, usa il formato scelto da "I miei pacchi"
        use_parcel = {
            "length": l_val if l_val > 0 else parcel_tpl["length"],
            "width": wi_val if wi_val > 0 else parcel_tpl["width"],
            "height": h_val if h_val > 0 else parcel_tpl["height"],
            "weight": w_val if w_val > 0 else parcel_tpl["weight"],
        }

        recipient = {
            "company_name": name,
            "reference": ref,
            "address": street,
            "postal_code": cap,
            "city": city,
            "province": prov,
            "country": cc,
            "phone": phone,
            "email": email,
        }
        parcels = [use_parcel]
        q_eval = _evaluate_order_quality(recipient, parcels)
        final_goods = goods or (default_goods_description or "").strip() or "Merce varia"

        order_doc = {
            "id": new_id(),
            "user_id": user["id"],
            "reseller_id": user.get("reseller_id"),
            "source": "excel",
            "channel_id": "",
            "channel_name": batch_name[:60],
            "external_order_id": ext_id,
            "order_date": now_iso()[:19],
            "recipient": recipient,
            "items": [{"order_item_id": "", "sku": "", "name": final_goods, "quantity": 1, "price": val_eur}],
            "items_count": 1,
            "goods_description": final_goods[:140],
            "order_total": val_eur,
            "currency": "EUR",
            "cod_amount": cod_eur,
            "parcel_preset_id": parcel_tpl["parcel_id"] if (w_val <= 0 or l_val <= 0) else "",
            "parcel_preset_name": parcel_tpl["parcel_name"] if (w_val <= 0 or l_val <= 0) else "Da file",
            "parcels": parcels,
            "data_quality": q_eval["quality"],
            "data_issues": q_eval["issues"],
            "status": "to_ship",
            "writeback_status": "not_required",
            "writeback_message": "",
            "amazon_confirmed": False,
            "created_at": now_iso(),
        }
        await db.store_orders.insert_one(order_doc)
        imported += 1

    return {"ok": True, "imported": imported, "skipped": skipped, "total_rows": len(rows_raw)}


# ---------------------------------------------------------------------------
# 5. Coda Unica "Ordini da Spedire" (Lista, Modifica inline, Bulk Parcel)
# ---------------------------------------------------------------------------

@ecommerce_router.get("/orders")
async def list_store_orders(
    source: str = "all",
    status: str = "all",
    area: str = "all",
    search: str = "",
    user=Depends(require_approved),
):
    await _ensure_ecommerce_enabled(user)
    all_user_orders = await db.store_orders.find(_owner_filter(user), {"_id": 0}).sort("created_at", -1).to_list(2000)

    counters = {
        "total": len(all_user_orders),
        "to_ship": 0,
        "needs_review": 0,
        "shipped": 0,
        "ignored": 0,
        "amazon_to_confirm": 0,
        "writeback_failed": 0,
    }
    for o in all_user_orders:
        st = o.get("status", "to_ship")
        if st == "to_ship":
            counters["to_ship"] += 1
            if o.get("data_quality") == "error":
                counters["needs_review"] += 1
        elif st == "shipped":
            counters["shipped"] += 1
            if o.get("source") == "amazon" and not o.get("amazon_confirmed"):
                counters["amazon_to_confirm"] += 1
            if o.get("writeback_status") == "failed":
                counters["writeback_failed"] += 1
        elif st == "ignored":
            counters["ignored"] += 1

    q_txt = (search or "").strip().lower()
    filtered = []
    for o in all_user_orders:
        if source != "all" and o.get("source") != source:
            continue
        if status == "needs_review":
            if o.get("status") != "to_ship" or o.get("data_quality") != "error":
                continue
        elif status == "amazon_to_confirm":
            if not (o.get("source") == "amazon" and o.get("status") == "shipped" and not o.get("amazon_confirmed")):
                continue
        elif status != "all" and o.get("status") != status:
            continue

        cc = ((o.get("recipient") or {}).get("country") or "IT").upper()
        if area == "IT" and cc != "IT":
            continue
        if area == "EU" and (cc == "IT" or cc not in EU_COUNTRIES):
            continue
        if area == "EXTRA_EU" and (cc == "IT" or cc in EU_COUNTRIES):
            continue

        if q_txt:
            rec = o.get("recipient") or {}
            hay = " ".join([
                str(o.get("external_order_id", "")),
                str(o.get("channel_name", "")),
                str(o.get("tracking_number", "")),
                str(rec.get("company_name", "")),
                str(rec.get("city", "")),
                str(rec.get("postal_code", "")),
                str(o.get("goods_description", "")),
            ]).lower()
            if q_txt not in hay:
                continue

        filtered.append(o)

    return {"orders": filtered, "counters": counters}


@ecommerce_router.patch("/orders/{order_id}")
async def update_store_order(order_id: str, inp: OrderUpdateInput, user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    cur = await db.store_orders.find_one(_owner_filter(user, {"id": order_id}), {"_id": 0})
    if not cur:
        raise HTTPException(404, "Ordine non trovato")

    upd: Dict[str, Any] = {}
    recipient = dict(cur.get("recipient") or {})
    parcels = list(cur.get("parcels") or [])

    if inp.recipient is not None:
        recipient.update(inp.recipient)
        recipient["country"] = (recipient.get("country") or "IT").strip().upper()[:2]
        recipient["province"] = (recipient.get("province") or "").strip().upper()[:2]
        recipient["phone"] = _clean_phone(recipient.get("phone"))
        upd["recipient"] = recipient

    if inp.parcel_preset_id:
        tpl = await _resolve_parcel_template(user, inp.parcel_preset_id)
        parcels = [{
            "length": tpl["length"],
            "width": tpl["width"],
            "height": tpl["height"],
            "weight": tpl["weight"],
        }]
        upd["parcels"] = parcels
        upd["parcel_preset_id"] = tpl["parcel_id"]
        upd["parcel_preset_name"] = tpl["parcel_name"]
    elif inp.parcels is not None and len(inp.parcels) > 0:
        parcels = [
            {
                "length": max(1.0, float(p.get("length") or 30)),
                "width": max(1.0, float(p.get("width") or 20)),
                "height": max(1.0, float(p.get("height") or 15)),
                "weight": max(0.1, float(p.get("weight") or 1)),
            }
            for p in inp.parcels
        ]
        upd["parcels"] = parcels
        upd["parcel_preset_id"] = ""
        upd["parcel_preset_name"] = "Personalizzato"

    if inp.goods_description is not None:
        upd["goods_description"] = inp.goods_description.strip()[:140]
    if inp.cod_amount is not None:
        upd["cod_amount"] = round(max(0.0, float(inp.cod_amount)), 2)
    if inp.order_total is not None:
        upd["order_total"] = round(max(0.0, float(inp.order_total)), 2)
    if inp.currency is not None:
        upd["currency"] = inp.currency.strip().upper()[:3] or "EUR"
    if inp.status is not None and inp.status in ("to_ship", "ignored"):
        if cur.get("status") != "shipped":
            upd["status"] = inp.status

    q_eval = _evaluate_order_quality(recipient, parcels)
    upd["data_quality"] = q_eval["quality"]
    upd["data_issues"] = q_eval["issues"]
    upd["updated_at"] = now_iso()

    await db.store_orders.update_one({"id": order_id}, {"$set": upd})
    updated = await db.store_orders.find_one({"id": order_id}, {"_id": 0})
    return updated


@ecommerce_router.delete("/orders/{order_id}")
async def delete_store_order(order_id: str, user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    cur = await db.store_orders.find_one(_owner_filter(user, {"id": order_id}), {"_id": 0})
    if not cur:
        raise HTTPException(404, "Ordine non trovato")
    if cur.get("status") == "shipped":
        raise HTTPException(400, "Gli ordini già spediti non possono essere eliminati dalla cronologia.")
    await db.store_orders.delete_one({"id": order_id})
    return {"ok": True}


@ecommerce_router.post("/orders/bulk-apply-parcel")
async def bulk_apply_parcel(inp: BulkApplyParcelInput, user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    if not inp.order_ids:
        raise HTTPException(400, "Seleziona almeno un ordine")
    tpl = await _resolve_parcel_template(user, inp.parcel_id)
    parcels = [{
        "length": tpl["length"],
        "width": tpl["width"],
        "height": tpl["height"],
        "weight": tpl["weight"],
    }]

    orders = await db.store_orders.find(
        _owner_filter(user, {"id": {"$in": inp.order_ids}, "status": "to_ship"}),
        {"_id": 0},
    ).to_list(1000)

    updated_count = 0
    for o in orders:
        q_eval = _evaluate_order_quality(o.get("recipient") or {}, parcels)
        set_doc: Dict[str, Any] = {
            "parcels": parcels,
            "parcel_preset_id": tpl["parcel_id"],
            "parcel_preset_name": tpl["parcel_name"],
            "data_quality": q_eval["quality"],
            "data_issues": q_eval["issues"],
            "updated_at": now_iso(),
        }
        if inp.goods_description is not None and inp.goods_description.strip():
            set_doc["goods_description"] = inp.goods_description.strip()[:140]
        await db.store_orders.update_one({"id": o["id"]}, {"$set": set_doc})
        updated_count += 1

    return {"ok": True, "updated": updated_count, "parcel_name": tpl["parcel_name"]}


@ecommerce_router.post("/orders/{order_id}/mark-shipped")
async def mark_order_shipped_from_wizard(order_id: str, inp: MarkOrderShippedInput, user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    cur = await db.store_orders.find_one(_owner_filter(user, {"id": order_id}), {"_id": 0})
    if not cur:
        raise HTTPException(404, "Ordine store non trovato")

    wb_status = "pending" if cur.get("source") in ("woocommerce", "amazon") else "not_required"
    wb_msg = "Pronto per esportazione conferma Amazon" if cur.get("source") == "amazon" else ""

    if cur.get("source") == "woocommerce":
        wb = await _push_woocommerce_tracking(cur, inp.tracking_number, inp.carrier_name)
        wb_status = "synced" if wb["ok"] else "failed"
        wb_msg = wb["message"]

    await db.store_orders.update_one(
        {"id": order_id},
        {
            "$set": {
                "status": "shipped",
                "shipment_id": inp.shipment_id,
                "tracking_number": inp.tracking_number,
                "carrier_id": inp.carrier_id,
                "carrier_name": inp.carrier_name,
                "shipped_at": now_iso(),
                "writeback_status": wb_status,
                "writeback_message": wb_msg,
            }
        },
    )
    await db.shipments.update_one(
        {"id": inp.shipment_id},
        {
            "$set": {
                "store_order_id": order_id,
                "external_order_id": cur.get("external_order_id", ""),
                "store_source": cur.get("source", ""),
            }
        },
    )
    return {"ok": True, "writeback_status": wb_status, "writeback_message": wb_msg}


@ecommerce_router.post("/orders/{order_id}/retry-writeback")
async def retry_order_writeback(order_id: str, user=Depends(require_approved)):
    await _ensure_ecommerce_enabled(user)
    cur = await db.store_orders.find_one(_owner_filter(user, {"id": order_id}), {"_id": 0})
    if not cur:
        raise HTTPException(404, "Ordine non trovato")
    if cur.get("source") != "woocommerce":
        raise HTTPException(400, "La risincronizzazione API è disponibile per gli ordini WooCommerce.")
    if cur.get("status") != "shipped" or not cur.get("tracking_number"):
        raise HTTPException(400, "L'ordine non risulta ancora spedito con tracking.")

    wb = await _push_woocommerce_tracking(cur, cur["tracking_number"], cur.get("carrier_name") or cur.get("carrier_id", ""))
    wb_status = "synced" if wb["ok"] else "failed"
    await db.store_orders.update_one(
        {"id": order_id},
        {"$set": {"writeback_status": wb_status, "writeback_message": wb["message"]}},
    )
    return {"ok": wb["ok"], "writeback_status": wb_status, "writeback_message": wb["message"]}


# ---------------------------------------------------------------------------
# 6. Quotazione Massiva & Spedizione Massiva + Stampa Etichette Multi-pagina
# ---------------------------------------------------------------------------

def _order_to_quote_request(order: Dict[str, Any], sender_dict: Dict[str, str]):
    from server import QuoteRequest, Address, Parcel, OptionalServices, CustomsDocs

    rec = order.get("recipient") or {}
    cc = (rec.get("country") or "IT").strip().upper()[:2]
    is_extra_eu = cc not in EU_COUNTRIES
    cod_amt = float(order.get("cod_amount") or 0.0)
    val_amt = float(order.get("order_total") or 0.0)

    parcels_objs = [
        Parcel(
            length=max(1.0, float(p.get("length") or 30)),
            width=max(1.0, float(p.get("width") or 20)),
            height=max(1.0, float(p.get("height") or 15)),
            weight=max(0.1, float(p.get("weight") or 1)),
        )
        for p in (order.get("parcels") or [{"length": 30, "width": 20, "height": 15, "weight": 1}])
    ]

    return QuoteRequest(
        sender=Address(**sender_dict),
        recipient=Address(
            company_name=(rec.get("company_name") or "").strip(),
            address=(rec.get("address") or "").strip(),
            postal_code=(rec.get("postal_code") or "").strip(),
            city=(rec.get("city") or "").strip(),
            province=(rec.get("province") or "").strip().upper()[:2],
            country=cc,
            reference=(rec.get("reference") or order.get("external_order_id") or "").strip(),
            email=(rec.get("email") or "").strip(),
            phone=(rec.get("phone") or "").strip(),
        ),
        shipment_category="goods",
        parcel_type="pacco",
        parcels=parcels_objs,
        goods_description=(order.get("goods_description") or "Merce e-commerce")[:140],
        customs=CustomsDocs(
            required=is_extra_eu,
            incoterms="DAP",
            customs_value=val_amt if val_amt > 0 else (10.0 if is_extra_eu else 0.0),
            customs_currency=(order.get("currency") or "EUR").upper()[:3],
        ),
        services=OptionalServices(
            cod=(cod_amt > 0),
            cod_amount=cod_amt if cod_amt > 0 else 0.0,
        ),
        pickup_point=None,
    )


def _pick_option_for_bulk(full_quotes: Dict[str, Any], carrier_mode: str) -> Optional[Dict[str, Any]]:
    if (full_quotes.get("routing_meta") or {}).get("blocked_for_rfq"):
        return None
    primary = full_quotes.get("quotes") or []
    alts = full_quotes.get("alternative_quotes") or []
    pool = primary if primary else alts
    if not pool:
        return None

    mode = (carrier_mode or "auto").strip().lower()
    if mode != "auto":
        matched = [x for x in pool if x.get("carrier_id") == mode]
        return matched[0] if matched else None
    # "auto": rispetta già l'Autoscelta / Workflow Corrieri applicato da _compute_quotes_internal e sceglie il più conveniente
    return pool[0]


@ecommerce_router.post("/orders/bulk-quote")
async def bulk_quote_store_orders(inp: BulkQuoteOrdersInput, user=Depends(require_approved)):
    from server import _compute_quotes_internal

    await _ensure_ecommerce_enabled(user)
    if not inp.order_ids:
        raise HTTPException(400, "Seleziona almeno un ordine da quotare.")

    sender_dict = await _get_default_sender_for_user(user)
    if not (sender_dict["address"] and sender_dict["postal_code"] and sender_dict["city"]):
        raise HTTPException(
            400,
            "Indirizzo mittente predefinito incompleto. Compila la sede agenzia in 'Le Mie Preferenze' (o l'indirizzo cliente) prima della spedizione massiva.",
        )

    orders = await db.store_orders.find(
        _owner_filter(user, {"id": {"$in": inp.order_ids}, "status": "to_ship"}),
        {"_id": 0},
    ).to_list(200)

    items_out: List[Dict[str, Any]] = []
    total_price = 0.0
    quotable_count = 0

    for o in orders:
        rec = o.get("recipient") or {}
        if o.get("data_quality") == "error":
            items_out.append({
                "order_id": o["id"],
                "external_order_id": o.get("external_order_id", ""),
                "recipient_name": rec.get("company_name", ""),
                "destination": f"{rec.get('postal_code', '')} {rec.get('city', '')} ({rec.get('country', 'IT')})",
                "ok": False,
                "error": "Dati indirizzo incompleti: " + ", ".join(o.get("data_issues") or []),
            })
            continue

        cc = (rec.get("country") or "IT").upper()
        if cc not in EU_COUNTRIES:
            items_out.append({
                "order_id": o["id"],
                "external_order_id": o.get("external_order_id", ""),
                "recipient_name": rec.get("company_name", ""),
                "destination": f"{rec.get('postal_code', '')} {rec.get('city', '')} ({cc})",
                "ok": False,
                "error": "Destinazione Extra-UE: spedisci singolarmente per allegare/generare Fattura Proforma e documenti doganali.",
            })
            continue

        try:
            qr = _order_to_quote_request(o, sender_dict)
            full_q = await _compute_quotes_internal(qr, user)
            if (full_q.get("routing_meta") or {}).get("blocked_for_rfq"):
                items_out.append({
                    "order_id": o["id"],
                    "external_order_id": o.get("external_order_id", ""),
                    "recipient_name": rec.get("company_name", ""),
                    "destination": f"{rec.get('postal_code', '')} {rec.get('city', '')} ({cc})",
                    "ok": False,
                    "error": full_q["routing_meta"].get("block_reason") or "Bloccato da regola routing (richiede quotazione)",
                })
                continue

            chosen = _pick_option_for_bulk(full_q, inp.carrier_mode)
            if not chosen:
                items_out.append({
                    "order_id": o["id"],
                    "external_order_id": o.get("external_order_id", ""),
                    "recipient_name": rec.get("company_name", ""),
                    "destination": f"{rec.get('postal_code', '')} {rec.get('city', '')} ({cc})",
                    "ok": False,
                    "error": "Nessuna tariffa disponibile per il corriere/tratta selezionati.",
                })
                continue

            price_val = round(float(chosen.get("price") or 0.0), 2)
            total_price = round(total_price + price_val, 2)
            quotable_count += 1
            items_out.append({
                "order_id": o["id"],
                "external_order_id": o.get("external_order_id", ""),
                "recipient_name": rec.get("company_name", ""),
                "destination": f"{rec.get('postal_code', '')} {rec.get('city', '')} ({cc})",
                "ok": True,
                "carrier_id": chosen["carrier_id"],
                "carrier_name": chosen["carrier_name"],
                "service_type": chosen.get("service_type", ""),
                "price": price_val,
                "transit_days": chosen.get("transit_days", 1),
                "billed_weight": chosen.get("billed_weight", 1.0),
                "routing_note": (full_q.get("routing_meta") or {}).get("summary", ""),
            })
        except Exception as e:
            items_out.append({
                "order_id": o["id"],
                "external_order_id": o.get("external_order_id", ""),
                "recipient_name": rec.get("company_name", ""),
                "destination": f"{rec.get('postal_code', '')} {rec.get('city', '')} ({cc})",
                "ok": False,
                "error": str(e),
            })

    return {
        "items": items_out,
        "quotable_count": quotable_count,
        "failed_count": len(items_out) - quotable_count,
        "total_price": round(total_price, 2),
        "sender": sender_dict,
    }


@ecommerce_router.post("/orders/bulk-ship")
async def bulk_ship_store_orders(inp: BulkShipOrdersInput, user=Depends(require_approved)):
    from server import (
        _compute_quotes_internal,
        _zone_of,
        _classify_route_key,
        _resolve_tenant_carrier_options,
        _effective_user_billing_mode,
        _reserve_prepaid_funds_atomically,
        _rollback_reserved_prepaid_funds,
        _dispatch_shipment_to_carrier,
    )

    await _ensure_ecommerce_enabled(user)
    if not inp.order_ids:
        raise HTTPException(400, "Seleziona almeno un ordine da spedire.")

    rid = user.get("reseller_id")
    reseller_doc = await db.resellers.find_one({"id": rid}) if rid else None
    billing_mode = _effective_user_billing_mode(user, reseller_doc)
    if billing_mode == "instant":
        raise HTTPException(
            400,
            "La spedizione massiva è disponibile per account Prepagati (Wallet) o Fine Mese. Con pagamento Istantaneo spedisci gli ordini singolarmente cliccando 'Spedisci'.",
        )

    sender_dict = await _get_default_sender_for_user(user)
    if not (sender_dict["address"] and sender_dict["postal_code"] and sender_dict["city"]):
        raise HTTPException(400, "Indirizzo mittente predefinito incompleto. Compilalo prima di procedere.")

    orders = await db.store_orders.find(
        _owner_filter(user, {"id": {"$in": inp.order_ids}, "status": "to_ship"}),
        {"_id": 0},
    ).to_list(200)

    results: List[Dict[str, Any]] = []
    created_shipment_ids: List[str] = []
    succeeded = 0
    failed = 0

    for o in orders:
        rec = o.get("recipient") or {}
        cc = (rec.get("country") or "IT").upper()
        if o.get("data_quality") == "error":
            failed += 1
            results.append({"order_id": o["id"], "external_order_id": o.get("external_order_id", ""), "ok": False, "error": "Dati incompleti"})
            continue
        if cc not in EU_COUNTRIES:
            failed += 1
            results.append({"order_id": o["id"], "external_order_id": o.get("external_order_id", ""), "ok": False, "error": "Extra-UE: spedire singolarmente"})
            continue

        try:
            qr = _order_to_quote_request(o, sender_dict)
            full_q = await _compute_quotes_internal(qr, user)
            chosen = _pick_option_for_bulk(full_q, inp.carrier_mode)
            if not chosen:
                failed += 1
                err_txt = (full_q.get("routing_meta") or {}).get("block_reason") or "Nessuna tariffa disponibile"
                results.append({"order_id": o["id"], "external_order_id": o.get("external_order_id", ""), "ok": False, "error": err_txt})
                continue

            zone_info = _zone_of(qr.sender, qr.recipient)
            route_key = _classify_route_key(qr.sender.country, qr.recipient.country)
            options = await _resolve_tenant_carrier_options(user, zone_info["macro"], route_key)
            opt = options.get(chosen["carrier_id"])
            if not opt:
                failed += 1
                results.append({"order_id": o["id"], "external_order_id": o.get("external_order_id", ""), "ok": False, "error": "Configurazione corriere non trovata"})
                continue

            source_owner = opt["owner"]
            applied_fee = round(float(chosen.get("platform_fee") or 0.0), 2)
            shipment = {
                "id": new_id(),
                "source_channel": "portal",
                "store_order_id": o["id"],
                "external_order_id": o.get("external_order_id", ""),
                "store_source": o.get("source", ""),
                "idempotency_key": f"store-{o['id']}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
                "user_id": user["id"],
                "user_company_name": user.get("company_name", ""),
                "created_by_role": user.get("role", "user"),
                "reseller_id": rid,
                "on_master_codes": (source_owner == "admin"),
                "contract_owner": source_owner,
                "carrier_code_used": opt["code"],
                "applied_fee": applied_fee,
                "is_live": False,
                "tracking_number": "",
                "carrier_id": chosen["carrier_id"],
                "carrier_name": chosen["carrier_name"],
                "service_type": chosen.get("service_type", ""),
                "label_pdf_base64": "",
                "sender": qr.sender.model_dump(),
                "recipient": qr.recipient.model_dump(),
                "pickup_point": None,
                "shipment_category": "goods",
                "parcel_type": "pacco",
                "parcels": [p.model_dump() for p in qr.parcels],
                "goods_description": qr.goods_description,
                "customs": qr.customs.model_dump(exclude={"proforma_base64", "dae_base64", "dual_use_base64"}),
                "customs_docs_files": {},
                "services": qr.services.model_dump(),
                "billed_weight": chosen["billed_weight"],
                "volumetric_divisor": chosen.get("volumetric_divisor", 5000),
                "pricing_mode": chosen.get("pricing_mode", "markup"),
                "pricing_source": chosen.get("pricing_source", "markup"),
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
                "reseller_markup_percent": chosen["reseller_markup_percent"],
                "reseller_surcharge_markup_percent": chosen.get("reseller_surcharge_markup_percent", 0.0),
                "cost": chosen["reseller_cost"],
                "price": chosen["price"],
                "payment_mode": billing_mode,
                "status": "awaiting_payment",
                "tracking_events": [],
                "_pending_etd_docs": [],
                "created_at": now_iso(),
            }
            await db.shipments.insert_one(shipment)

            reservation = await _reserve_prepaid_funds_atomically(shipment, user, reseller_doc)
            try:
                shipment = await _dispatch_shipment_to_carrier(shipment, already_paid_instant=False)
            except HTTPException as exc:
                await _rollback_reserved_prepaid_funds(shipment, reservation, exc.detail)
                await db.shipments.update_one({"id": shipment["id"]}, {"$set": {"status": "failed"}})
                failed += 1
                results.append({"order_id": o["id"], "external_order_id": o.get("external_order_id", ""), "ok": False, "error": str(exc.detail)})
                continue

            tn = shipment.get("tracking_number", "")
            wb_status = "pending" if o.get("source") in ("woocommerce", "amazon") else "not_required"
            wb_msg = "Pronto per esportazione conferma Amazon" if o.get("source") == "amazon" else ""

            if o.get("source") == "woocommerce":
                wb = await _push_woocommerce_tracking(o, tn, shipment["carrier_name"])
                wb_status = "synced" if wb["ok"] else "failed"
                wb_msg = wb["message"]

            await db.store_orders.update_one(
                {"id": o["id"]},
                {
                    "$set": {
                        "status": "shipped",
                        "shipment_id": shipment["id"],
                        "tracking_number": tn,
                        "carrier_id": shipment["carrier_id"],
                        "carrier_name": shipment["carrier_name"],
                        "shipped_price": shipment["price"],
                        "shipped_at": now_iso(),
                        "writeback_status": wb_status,
                        "writeback_message": wb_msg,
                    }
                },
            )
            created_shipment_ids.append(shipment["id"])
            succeeded += 1
            results.append({
                "order_id": o["id"],
                "external_order_id": o.get("external_order_id", ""),
                "ok": True,
                "shipment_id": shipment["id"],
                "tracking_number": tn,
                "carrier_name": shipment["carrier_name"],
                "price": shipment["price"],
                "writeback_status": wb_status,
            })
        except HTTPException as he:
            failed += 1
            results.append({"order_id": o["id"], "external_order_id": o.get("external_order_id", ""), "ok": False, "error": str(he.detail)})
        except Exception as e:
            failed += 1
            results.append({"order_id": o["id"], "external_order_id": o.get("external_order_id", ""), "ok": False, "error": str(e)})

    return {
        "ok": True,
        "succeeded": succeeded,
        "failed": failed,
        "shipment_ids": created_shipment_ids,
        "results": results,
    }


def _render_fallback_label_pdf_bytes(s: Dict[str, Any]) -> bytes:
    from reportlab.lib.pagesizes import A6
    from reportlab.pdfgen import canvas
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rl_colors

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A6)
    w, h = A6
    c.setFillColor(rl_colors.HexColor("#0F172A"))
    c.rect(0, h - 20 * mm, w, 20 * mm, fill=1, stroke=0)
    c.setFillColor(rl_colors.white)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(6 * mm, h - 12 * mm, str(s.get("carrier_name", ""))[:22])
    c.setFont("Helvetica", 8.5)
    c.drawRightString(w - 6 * mm, h - 12 * mm, str(s.get("tracking_number", "")))
    c.setFillColor(rl_colors.black)
    y = h - 30 * mm
    c.setFont("Helvetica-Bold", 8); c.drawString(6 * mm, y, "MITTENTE"); y -= 4 * mm
    c.setFont("Helvetica", 9)
    snd = s.get("sender") or {}
    for line in [
        snd.get("company_name", ""),
        snd.get("address", ""),
        f"{snd.get('postal_code', '')} {snd.get('city', '')} {snd.get('province', '')} {snd.get('country', '')}",
    ]:
        c.drawString(6 * mm, y, line[:58]); y -= 4 * mm
    y -= 3 * mm
    c.setFont("Helvetica-Bold", 10); c.drawString(6 * mm, y, "DESTINATARIO"); y -= 5 * mm
    rec = s.get("recipient") or {}
    c.setFont("Helvetica-Bold", 11); c.drawString(6 * mm, y, str(rec.get("company_name", ""))[:38]); y -= 5 * mm
    c.setFont("Helvetica", 10); c.drawString(6 * mm, y, str(rec.get("address", ""))[:48]); y -= 4 * mm
    c.drawString(6 * mm, y, f"{rec.get('postal_code', '')} {rec.get('city', '')} {rec.get('province', '')}"); y -= 4 * mm
    c.setFont("Helvetica-Bold", 11); c.drawString(6 * mm, y, str(rec.get("country", "IT"))); y -= 6 * mm
    if s.get("external_order_id"):
        c.setFont("Helvetica", 8)
        c.drawString(6 * mm, y, f"Ordine: {s['external_order_id']}")
    c.setFont("Courier-Bold", 11)
    c.drawString(6 * mm, 12 * mm, "||| |||| || ||| |||| ||| ||||")
    c.drawString(6 * mm, 7 * mm, str(s.get("tracking_number", "")))
    c.showPage()
    c.save()
    return buf.getvalue()


@ecommerce_router.post("/orders/bulk-labels")
async def download_bulk_labels(inp: BulkLabelsInput, user=Depends(require_approved)):
    from server import tenant_filter

    await _ensure_ecommerce_enabled(user)
    clean_ids = [x for x in (inp.shipment_ids or []) if x]
    if not clean_ids:
        raise HTTPException(400, "Nessuna spedizione selezionata per la stampa.")

    ships = await db.shipments.find(
        tenant_filter(user, {"id": {"$in": clean_ids}}),
        {"_id": 0, "customs_docs_files": 0},
    ).to_list(300)
    if not ships:
        raise HTTPException(404, "Nessuna etichetta trovata.")

    pdf_blobs: List[tuple] = []
    for s in ships:
        tn = s.get("tracking_number") or s["id"][:8]
        if s.get("label_pdf_base64"):
            try:
                raw_b64 = s["label_pdf_base64"].split(",", 1)[-1]
                pdf_blobs.append((tn, base64.b64decode(raw_b64)))
                continue
            except Exception:
                pass
        pdf_blobs.append((tn, _render_fallback_label_pdf_bytes(s)))

    # Se è presente pypdf/PyPDF2 unisce tutto in un unico PDF multi-pagina pronto per stampante termica
    PdfWriter = None
    PdfReader = None
    try:
        from pypdf import PdfWriter as _W, PdfReader as _R
        PdfWriter, PdfReader = _W, _R
    except Exception:
        try:
            from PyPDF2 import PdfWriter as _W, PdfReader as _R
            PdfWriter, PdfReader = _W, _R
        except Exception:
            pass

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    if PdfWriter and PdfReader:
        writer = PdfWriter()
        for _, blob in pdf_blobs:
            try:
                rd = PdfReader(io.BytesIO(blob))
                for page in rd.pages:
                    writer.add_page(page)
            except Exception:
                pass
        out_buf = io.BytesIO()
        writer.write(out_buf)
        out_buf.seek(0)
        return StreamingResponse(
            out_buf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="etichette-ordini-{ts}.pdf"'},
        )

    # Fallback ZIP pulito se pypdf non è ancora in requirements.txt
    if len(pdf_blobs) == 1:
        tn, blob = pdf_blobs[0]
        return StreamingResponse(
            io.BytesIO(blob),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="label-{tn}.pdf"'},
        )

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for idx, (tn, blob) in enumerate(pdf_blobs, start=1):
            zf.writestr(f"{idx:03d}-label-{tn}.pdf", blob)
    zip_buf.seek(0)
    return StreamingResponse(
        zip_buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="etichette-ordini-{ts}.zip"'},
    )
