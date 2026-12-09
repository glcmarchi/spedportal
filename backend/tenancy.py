from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from pydantic import BaseModel, EmailStr, Field
from typing import Optional, Dict, Any, List
import os, re, uuid, random
from datetime import datetime, timezone
import bcrypt
from motor.motor_asyncio import AsyncIOMotorClient

from carriers.base import get_live_carrier_ids
from carriers.gls import (
    default_gls_rate_card,
    empty_gls_rate_card,
    normalize_gls_rate_card,
    parse_gls_excel_rate_card,
)

mongo_url = os.environ.get('MONGO_URL', 'mongodb://localhost:27017')
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get('DB_NAME', 'spedportal')]

DEMO_MODE = os.environ.get("DEMO_MODE", "false").strip().lower() in ("1", "true", "yes")

super_router = APIRouter(prefix="/api/super", tags=["super_admin"])
reseller_router = APIRouter(prefix="/api/reseller", tags=["reseller"])

ALL_CARRIERS = [
    {"id": "brt", "name": "BRT", "fields": ["customer_code", "password", "departure_depot"]},
    {"id": "gls", "name": "GLS", "fields": ["sede", "customer_code", "password", "contract_code"]},
    {"id": "dhl", "name": "DHL Express", "fields": ["account_number", "site_id", "password"]},
    {"id": "ups", "name": "UPS", "fields": ["account_number"]},
    {"id": "tnt", "name": "FedEx", "fields": ["account_number"]},
    {"id": "poste", "name": "Poste Italiane", "fields": ["client_id", "secret_key", "cdc"]},
]
VALID_CARRIER_IDS = {c["id"] for c in ALL_CARRIERS}

PLANS = {
    "basic": {"name": "Basic", "monthly_fee": 29.0, "default_per_shipment_fee": 0.35, "max_users": 25},
    "pro": {"name": "Pro", "monthly_fee": 79.0, "default_per_shipment_fee": 0.20, "max_users": 250},
    "enterprise": {"name": "Enterprise", "monthly_fee": 199.0, "default_per_shipment_fee": 0.10, "max_users": 10000},
}

DEFAULT_FEATURES = {
    "address_book": True,
    "manifests": True,
    "parcels": True,
    "sub_clients": True,
    "rate_tables": True,
    "broadcasts": True,
    "client_prepaid": True,
    "client_billing": True,
}

DEFAULT_SURCHARGES = {
    "insurance": True,
    "cod": True,
    "saturday_delivery": True,
    "neutral_delivery": True,
    "residential_delivery": True,
}

VALID_AUTO_PICKUP_MODES = ("manual", "external_sender", "always")


def visible_carriers_catalog() -> List[Dict[str, Any]]:
    if DEMO_MODE:
        return ALL_CARRIERS
    live_ids = get_live_carrier_ids()
    return [c for c in ALL_CARRIERS if c["id"] in live_ids]


def now_iso():
    return datetime.now(timezone.utc).isoformat()

def new_id():
    return str(uuid.uuid4())

def hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def normalize_markup_rule(raw: Any, fallback_flat: float = 0.0, fallback_surcharge: float = 0.0) -> Dict[str, Any]:
    if isinstance(raw, (int, float)):
        v = round(float(raw), 2)
        return {
            "mode": "flat",
            "flat": v,
            "domestic": v,
            "europe": v,
            "world": v,
            "surcharge_percent": round(float(fallback_surcharge), 2),
        }
    if isinstance(raw, dict):
        mode = "area" if raw.get("mode") == "area" else "flat"
        flat = round(float(raw.get("flat", fallback_flat) or 0.0), 2)
        return {
            "mode": mode,
            "flat": flat,
            "domestic": round(float(raw.get("domestic", flat) or 0.0), 2),
            "europe": round(float(raw.get("europe", flat) or 0.0), 2),
            "world": round(float(raw.get("world", flat) or 0.0), 2),
            "surcharge_percent": round(float(raw.get("surcharge_percent", fallback_surcharge) or 0.0), 2),
        }
    v = round(float(fallback_flat), 2)
    return {
        "mode": "flat",
        "flat": v,
        "domestic": v,
        "europe": v,
        "world": v,
        "surcharge_percent": round(float(fallback_surcharge), 2),
    }


def _normalize_policy(pol: Optional[str]) -> str:
    if pol == "hybrid":
        return "reseller_only"
    if pol in ("admin_only", "reseller_only", "disabled"):
        return pol
    return "admin_only"


from server import get_current_user, require_admin


async def require_super(user=Depends(get_current_user)):
    if user.get("role") != "super_admin":
        raise HTTPException(403, "Accesso riservato al Super Admin della piattaforma")
    return user


class CreateResellerInput(BaseModel):
    company_name: str
    slug: str
    admin_email: EmailStr
    admin_password: str = Field(min_length=8, max_length=128)
    vat_number: Optional[str] = ""
    phone: Optional[str] = ""
    address: Optional[str] = ""
    postal_code: Optional[str] = ""
    city: Optional[str] = ""
    province: Optional[str] = ""
    country: Optional[str] = "IT"
    plan: str = "basic"
    billing_type: str = "prepaid"
    per_shipment_fee: Optional[float] = None
    fee_on_admin_codes: float = 0.50
    carrier_policies: Dict[str, str] = {}
    admin_carrier_markups: Dict[str, Any] = {}
    features: Dict[str, bool] = {}
    enabled_surcharges: Dict[str, bool] = {}
    allow_ddp: bool = False


class UpdateResellerInput(BaseModel):
    company_name: Optional[str] = None
    vat_number: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    province: Optional[str] = None
    country: Optional[str] = None
    plan: Optional[str] = None
    billing_type: Optional[str] = None
    per_shipment_fee: Optional[float] = None
    fee_on_admin_codes: Optional[float] = None
    carrier_policies: Optional[Dict[str, str]] = None
    admin_carrier_markups: Optional[Dict[str, Any]] = None
    features: Optional[Dict[str, bool]] = None
    enabled_surcharges: Optional[Dict[str, bool]] = None
    allow_ddp: Optional[bool] = None
    active: Optional[bool] = None


class ResellerProfileInput(BaseModel):
    company_name: Optional[str] = None
    vat_number: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    province: Optional[str] = None
    country: Optional[str] = None
    auto_pickup_mode: Optional[str] = None
    default_pickup_ready: Optional[str] = None
    default_pickup_close: Optional[str] = None


class CarrierCredInput(BaseModel):
    values: Dict[str, str]
    default_markup_percent: Optional[float] = None
    default_markup_rule: Optional[Dict[str, Any]] = None
    rate_card: Optional[Dict[str, Any]] = None


class AdminTopUpInput(BaseModel):
    amount: float
    note: Optional[str] = ""


def _enrich_reseller_doc(r: Dict[str, Any]) -> Dict[str, Any]:
    raw_pol = r.get("carrier_policies") or {}
    r["carrier_policies"] = {c["id"]: _normalize_policy(raw_pol.get(c["id"])) for c in ALL_CARRIERS}
    raw_mk = r.get("admin_carrier_markups") or {}
    r["admin_carrier_markups"] = {
        k: normalize_markup_rule(v, 0.0, 0.0)
        for k, v in raw_mk.items()
        if v is not None
    }
    r["enabled_surcharges"] = {**DEFAULT_SURCHARGES, **(r.get("enabled_surcharges") or {})}
    r["allow_ddp"] = bool(r.get("allow_ddp", False))
    r["auto_pickup_mode"] = r.get("auto_pickup_mode") if r.get("auto_pickup_mode") in VALID_AUTO_PICKUP_MODES else "manual"
    r["default_pickup_ready"] = r.get("default_pickup_ready") or "10:00"
    r["default_pickup_close"] = r.get("default_pickup_close") or "18:00"
    if r.get("billing_type") != "postpaid":
        r["features"] = {**DEFAULT_FEATURES, **(r.get("features") or {}), "client_prepaid": False}
    else:
        r["features"] = {**DEFAULT_FEATURES, **(r.get("features") or {})}
    return r


async def _ensure_master_carriers_doc() -> Dict[str, Any]:
    doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0})
    if not doc:
        doc = {
            "id": "master_carriers",
            "carriers": {
                c["id"]: {
                    "values": {},
                    "status": "unconfigured",
                    "primary_code": "",
                    "default_markup_percent": 15.0,
                    "default_markup_rule": normalize_markup_rule(15.0, 15.0, 0.0),
                    "rate_card": default_gls_rate_card() if c["id"] == "gls" else None,
                }
                for c in ALL_CARRIERS
            },
        }
        await db.system_settings.insert_one(doc)
        doc.pop("_id", None)
    else:
        carriers = doc.get("carriers") or {}
        changed = False
        for c in ALL_CARRIERS:
            cid = c["id"]
            if cid not in carriers:
                carriers[cid] = {
                    "values": {},
                    "status": "unconfigured",
                    "primary_code": "",
                    "default_markup_percent": 15.0,
                    "default_markup_rule": normalize_markup_rule(15.0, 15.0, 0.0),
                    "rate_card": default_gls_rate_card() if cid == "gls" else None,
                }
                changed = True
            else:
                entry = carriers[cid]
                if "default_markup_rule" not in entry:
                    flat_v = float(entry.get("default_markup_percent", 15.0))
                    entry["default_markup_rule"] = normalize_markup_rule(flat_v, flat_v, 0.0)
                    changed = True
                if cid == "gls" and not entry.get("rate_card"):
                    entry["rate_card"] = default_gls_rate_card()
                    changed = True
        if changed:
            await db.system_settings.update_one({"id": "master_carriers"}, {"$set": {"carriers": carriers}})
            doc["carriers"] = carriers
    return doc


@super_router.get("/master-carriers")
async def get_master_carriers(_=Depends(require_super)):
    doc = await _ensure_master_carriers_doc()
    carriers_out = {}
    for c in visible_carriers_catalog():
        cid = c["id"]
        entry = dict((doc["carriers"] or {}).get(cid) or {})
        if cid == "gls":
            entry["rate_card"] = normalize_gls_rate_card(entry.get("rate_card"), use_empty_fallback=False)
        carriers_out[cid] = entry
    return {"catalog": visible_carriers_catalog(), "carriers": carriers_out}


@super_router.put("/master-carriers/{carrier_id}")
async def save_master_carrier(carrier_id: str, inp: CarrierCredInput, _=Depends(require_super)):
    if carrier_id not in VALID_CARRIER_IDS:
        raise HTTPException(404, "Corriere non supportato")
    await _ensure_master_carriers_doc()
    vals = {k: v.strip() for k, v in inp.values.items() if v and v.strip()}
    if not vals and inp.rate_card is None:
        raise HTTPException(400, "Inserisci almeno un codice contratto / credenziale")

    cur_doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0})
    prev_entry = ((cur_doc or {}).get("carriers") or {}).get(carrier_id) or {}
    merged_vals = vals if vals else (prev_entry.get("values") or {})

    if inp.default_markup_rule is not None:
        rule = normalize_markup_rule(inp.default_markup_rule, 15.0, 0.0)
    elif inp.default_markup_percent is not None:
        rule = normalize_markup_rule(inp.default_markup_percent, 15.0, 0.0)
    else:
        rule = normalize_markup_rule(prev_entry.get("default_markup_rule") or prev_entry.get("default_markup_percent", 15.0), 15.0, 0.0)

    primary = next(iter(merged_vals.values()), "")
    if carrier_id == "gls" and merged_vals.get("contract_code"):
        primary = merged_vals["contract_code"]
    elif carrier_id == "gls" and merged_vals.get("customer_code"):
        primary = merged_vals["customer_code"]

    status_val = "verified" if merged_vals else prev_entry.get("status", "unconfigured")

    payload: Dict[str, Any] = {
        "values": merged_vals,
        "status": status_val,
        "primary_code": primary,
        "default_markup_percent": rule["flat"],
        "default_markup_rule": rule,
        "verified_at": now_iso(),
    }

    if carrier_id == "gls":
        raw_rc = inp.rate_card if inp.rate_card is not None else prev_entry.get("rate_card")
        payload["rate_card"] = normalize_gls_rate_card(raw_rc, use_empty_fallback=False)

    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {f"carriers.{carrier_id}": payload}},
    )
    return {"ok": True, "status": status_val, "primary_code": primary, "rate_card": payload.get("rate_card")}


@super_router.post("/master-carriers/gls/upload-rate-card")
async def upload_master_gls_rate_card(file: UploadFile = File(...), _=Depends(require_super)):
    content = await file.read()
    try:
        parsed_rc = parse_gls_excel_rate_card(content)
    except Exception as e:
        raise HTTPException(400, f"Impossibile leggere il file Excel GLS: {e}")

    await _ensure_master_carriers_doc()
    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {"carriers.gls.rate_card": parsed_rc}},
    )
    return {"ok": True, "rate_card": parsed_rc}


@super_router.delete("/master-carriers/{carrier_id}")
async def clear_master_carrier(carrier_id: str, _=Depends(require_super)):
    if carrier_id not in VALID_CARRIER_IDS:
        raise HTTPException(404, "Corriere non supportato")
    await _ensure_master_carriers_doc()
    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {f"carriers.{carrier_id}": {
            "values": {},
            "status": "unconfigured",
            "primary_code": "",
            "default_markup_percent": 15.0,
            "default_markup_rule": normalize_markup_rule(15.0, 15.0, 0.0),
            "rate_card": default_gls_rate_card() if carrier_id == "gls" else None,
        }}},
    )
    return {"ok": True}


@super_router.get("/plans")
async def list_plans(_=Depends(require_super)):
    return PLANS


@super_router.get("/resellers")
async def list_resellers(_=Depends(require_super)):
    resellers = await db.resellers.find({}, {"_id": 0}).sort("created_at", -1).to_list(500)
    for r in resellers:
        _enrich_reseller_doc(r)
        r["users_count"] = await db.users.count_documents({"reseller_id": r["id"], "role": "user"})
        r["shipments_count"] = await db.shipments.count_documents({"reseller_id": r["id"]})
        ships = await db.shipments.find({"reseller_id": r["id"]}, {"_id": 0, "applied_fee": 1, "price": 1}).to_list(10000)
        r["fees_earned"] = round(sum(float(s.get("applied_fee") or 0) for s in ships), 2)
        r["gmv"] = round(sum(float(s.get("price") or 0) for s in ships), 2)
    return resellers


@super_router.post("/resellers")
async def create_reseller(inp: CreateResellerInput, _=Depends(require_super)):
    slug = re.sub(r"[^a-z0-9-]", "", inp.slug.lower().strip())
    if not slug:
        raise HTTPException(400, "Slug non valido")
    if await db.resellers.find_one({"slug": slug}):
        raise HTTPException(400, "Slug già utilizzato da un altro reseller")
    admin_email_norm = inp.admin_email.lower().strip()
    if await db.users.find_one({"email": admin_email_norm}) or await db.resellers.find_one({"admin_email": admin_email_norm}):
        raise HTTPException(400, "Questa email amministratore è già registrata in questo ambiente")
    plan_info = PLANS.get(inp.plan, PLANS["basic"])
    policies = {c["id"]: _normalize_policy(inp.carrier_policies.get(c["id"])) for c in ALL_CARRIERS}
    clean_admin_mk = {
        k: normalize_markup_rule(v, 0.0, 0.0)
        for k, v in (inp.admin_carrier_markups or {}).items()
        if v is not None
    }
    b_type = inp.billing_type if inp.billing_type in ("prepaid", "postpaid") else "prepaid"
    features = {**DEFAULT_FEATURES, **inp.features}
    if b_type != "postpaid":
        features["client_prepaid"] = False
    surcharges = {**DEFAULT_SURCHARGES, **inp.enabled_surcharges}
    rid = new_id()
    reseller = {
        "id": rid,
        "company_name": inp.company_name,
        "slug": slug,
        "admin_email": admin_email_norm,
        "vat_number": inp.vat_number or "",
        "phone": inp.phone or "",
        "address": inp.address or "",
        "postal_code": inp.postal_code or "",
        "city": inp.city or "",
        "province": (inp.province or "").strip().upper()[:2],
        "country": (inp.country or "IT").strip().upper()[:2],
        "plan": inp.plan if inp.plan in PLANS else "basic",
        "monthly_fee": plan_info["monthly_fee"],
        "per_shipment_fee": inp.per_shipment_fee if inp.per_shipment_fee is not None else plan_info["default_per_shipment_fee"],
        "fee_on_admin_codes": round(float(inp.fee_on_admin_codes), 2),
        "billing_type": b_type,
        "credit_balance": 0.0,
        "carrier_policies": policies,
        "admin_carrier_markups": clean_admin_mk,
        "carrier_credentials": {},
        "features": features,
        "enabled_surcharges": surcharges,
        "allow_ddp": bool(inp.allow_ddp),
        "auto_pickup_mode": "manual",
        "default_pickup_ready": "10:00",
        "default_pickup_close": "18:00",
        "active": True,
        "created_at": now_iso(),
    }
    await db.resellers.insert_one(reseller)
    await db.users.insert_one({
        "id": new_id(),
        "email": admin_email_norm,
        "password": hash_pw(inp.admin_password),
        "company_name": inp.company_name,
        "phone": inp.phone or "",
        "role": "reseller_admin",
        "reseller_id": rid,
        "status": "approved",
        "billing_type": b_type,
        "rate_table_id": None,
        "credit_balance": 0.0,
        "created_at": now_iso(),
    })
    await db.rate_tables.insert_one({
        "id": new_id(),
        "reseller_id": rid,
        "name": "Listino Standard",
        "is_default": True,
        "carrier_markups": {c["id"]: normalize_markup_rule(20.0, 20.0, 0.0) for c in ALL_CARRIERS},
        "created_at": now_iso(),
    })
    reseller.pop("_id", None)
    return reseller


@super_router.patch("/resellers/{rid}")
async def update_reseller(rid: str, inp: UpdateResellerInput, _=Depends(require_super)):
    cur = await db.resellers.find_one({"id": rid})
    if not cur:
        raise HTTPException(404, "Reseller non trovato")
    upd = inp.model_dump(exclude_unset=True)
    if not upd:
        raise HTTPException(400, "Nessun campo da aggiornare")
    if "plan" in upd and upd["plan"] in PLANS:
        upd["monthly_fee"] = PLANS[upd["plan"]]["monthly_fee"]
    if "features" in upd and upd["features"] is not None:
        upd["features"] = {**DEFAULT_FEATURES, **cur.get("features", {}), **upd["features"]}
    if "enabled_surcharges" in upd and upd["enabled_surcharges"] is not None:
        upd["enabled_surcharges"] = {**DEFAULT_SURCHARGES, **cur.get("enabled_surcharges", {}), **upd["enabled_surcharges"]}
    if "carrier_policies" in upd and upd["carrier_policies"] is not None:
        merged_pol = dict(cur.get("carrier_policies") or {})
        for k, v in upd["carrier_policies"].items():
            merged_pol[k] = _normalize_policy(v)
        upd["carrier_policies"] = merged_pol
    if "admin_carrier_markups" in upd and upd["admin_carrier_markups"] is not None:
        merged_mk = dict(cur.get("admin_carrier_markups") or {})
        for k, v in upd["admin_carrier_markups"].items():
            if v is None:
                merged_mk.pop(k, None)
            else:
                merged_mk[k] = normalize_markup_rule(v, 0.0, 0.0)
        upd["admin_carrier_markups"] = merged_mk
    if "province" in upd:
        upd["province"] = (upd["province"] or "").strip().upper()[:2]
    if "country" in upd:
        upd["country"] = (upd["country"] or "IT").strip().upper()[:2]

    effective_billing = upd.get("billing_type", cur.get("billing_type", "prepaid"))
    if effective_billing != "postpaid":
        base_feats = dict(upd.get("features") or cur.get("features") or DEFAULT_FEATURES)
        base_feats["client_prepaid"] = False
        upd["features"] = base_feats

    await db.resellers.update_one({"id": rid}, {"$set": upd})

    if "billing_type" in upd:
        await db.users.update_many(
            {"reseller_id": rid, "role": "reseller_admin"},
            {"$set": {"billing_type": upd["billing_type"]}},
        )
        if upd["billing_type"] != "postpaid":
            await db.users.update_many(
                {"reseller_id": rid, "role": "user", "billing_type": "prepaid"},
                {"$set": {"billing_type": "instant"}},
            )

    if any(k in upd for k in ("company_name", "phone")):
        u_sync = {}
        if "company_name" in upd:
            u_sync["company_name"] = upd["company_name"]
        if "phone" in upd:
            u_sync["phone"] = upd["phone"]
        await db.users.update_many({"reseller_id": rid, "role": "reseller_admin"}, {"$set": u_sync})
    return {"ok": True}


@super_router.post("/resellers/{rid}/topup")
async def super_topup_reseller(rid: str, inp: AdminTopUpInput, _=Depends(require_super)):
    cur = await db.resellers.find_one({"id": rid})
    if not cur:
        raise HTTPException(404, "Reseller non trovato")
    amount = round(float(inp.amount), 2)
    if amount == 0:
        raise HTTPException(400, "Importo non valido")
    await db.resellers.update_one({"id": rid}, {"$inc": {"credit_balance": amount}})
    await db.users.update_many(
        {"reseller_id": rid, "role": "reseller_admin"},
        {"$inc": {"credit_balance": amount}},
    )
    await db.reseller_ledger.insert_one({
        "id": new_id(),
        "reseller_id": rid,
        "type": "admin_topup" if amount > 0 else "admin_adjustment",
        "amount": amount,
        "note": inp.note or "Accredito manuale Super Admin",
        "created_at": now_iso(),
    })
    updated = await db.resellers.find_one({"id": rid}, {"_id": 0})
    return {"ok": True, "credit_balance": round(float(updated.get("credit_balance") or 0.0), 2)}


@super_router.get("/overview")
async def super_overview(_=Depends(require_super)):
    resellers = await db.resellers.find({}, {"_id": 0}).to_list(500)
    ships = await db.shipments.find({}, {"_id": 0, "price": 1, "applied_fee": 1, "on_master_codes": 1}).to_list(20000)
    users_count = await db.users.count_documents({"role": "user"})
    mrr = sum(float(r.get("monthly_fee") or 0) for r in resellers if r.get("active"))
    tx_fees = sum(float(s.get("applied_fee") or 0) for s in ships)
    master_ships = sum(1 for s in ships if s.get("on_master_codes"))
    own_ships = sum(1 for s in ships if not s.get("on_master_codes"))
    gmv = sum(float(s.get("price") or 0) for s in ships)
    return {
        "resellers_count": len(resellers),
        "active_resellers": sum(1 for r in resellers if r.get("active")),
        "users_count": users_count,
        "shipments_count": len(ships),
        "master_shipments_count": master_ships,
        "own_shipments_count": own_ships,
        "mrr": round(mrr, 2),
        "transaction_fees": round(tx_fees, 2),
        "total_platform_revenue": round(mrr + tx_fees, 2),
        "gmv": round(gmv, 2),
    }


@super_router.get("/platform-invoices")
async def list_platform_invoices(_=Depends(require_super)):
    return await db.platform_invoices.find({}, {"_id": 0}).sort("created_at", -1).to_list(500)


@super_router.post("/platform-invoices/generate/{rid}")
async def generate_platform_invoice(rid: str, _=Depends(require_super)):
    res = await db.resellers.find_one({"id": rid})
    if not res:
        raise HTTPException(404, "Reseller non trovato")
    ships = await db.shipments.find(
        {"reseller_id": rid, "platform_invoiced": {"$ne": True}, "status": {"$nin": ["cancelled", "awaiting_payment", "failed", "dispatch_failed"]}},
        {"_id": 0, "id": 1, "applied_fee": 1, "reseller_transport_cost": 1, "reseller_cost": 1, "on_master_codes": 1, "contract_owner": 1}
    ).to_list(5000)
    is_postpaid = res.get("billing_type") == "postpaid"
    subscription = float(res.get("monthly_fee") or 0)
    fees = sum(float(s.get("applied_fee") or 0) for s in ships)
    master_transport = 0.0
    if is_postpaid:
        for s in ships:
            owner = s.get("contract_owner", "admin" if s.get("on_master_codes", True) else "reseller")
            if owner == "admin":
                master_transport += float(s.get("reseller_transport_cost") or s.get("reseller_cost") or 0)
    subtotal = round(subscription + fees + master_transport, 2)
    vat = round(subtotal * 0.22, 2)
    inv = {
        "id": new_id(),
        "reseller_id": rid,
        "reseller_name": res["company_name"],
        "invoice_number": f"PLT-{datetime.now(timezone.utc).strftime('%Y%m')}-{random.randint(1000,9999)}",
        "billing_type": res.get("billing_type", "prepaid"),
        "subscription_amount": round(subscription, 2),
        "master_transport_amount": round(master_transport, 2),
        "fees_amount": round(fees, 2),
        "shipments_billed": len(ships),
        "subtotal": subtotal,
        "vat": vat,
        "grand_total": round(subtotal + vat, 2),
        "status": "issued",
        "created_at": now_iso(),
    }
    await db.platform_invoices.insert_one(inv)
    if ships:
        await db.shipments.update_many(
            {"id": {"$in": [s["id"] for s in ships]}},
            {"$set": {"platform_invoiced": True}},
        )
    inv.pop("_id", None)
    return inv


@reseller_router.get("/profile")
async def get_reseller_profile(user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        return {"company_name": user.get("company_name", "SpedPortal Admin"), "role": "super_admin"}
    res = await db.resellers.find_one({"id": rid}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Profilo reseller non trovato")
    _enrich_reseller_doc(res)
    res["plan_details"] = PLANS.get(res.get("plan", "basic"))
    res["platform_invoices"] = await db.platform_invoices.find({"reseller_id": rid}, {"_id": 0}).sort("created_at", -1).to_list(100)
    res["ledger"] = await db.reseller_ledger.find({"reseller_id": rid}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)
    return res


@reseller_router.patch("/profile")
async def update_reseller_profile(inp: ResellerProfileInput, user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Profilo agenzia non associato")
    upd = inp.model_dump(exclude_unset=True)
    if not upd:
        raise HTTPException(400, "Nessun campo da aggiornare")
    if "province" in upd:
        upd["province"] = (upd["province"] or "").strip().upper()[:2]
    if "country" in upd:
        upd["country"] = (upd["country"] or "IT").strip().upper()[:2]
    if "auto_pickup_mode" in upd and upd["auto_pickup_mode"] not in VALID_AUTO_PICKUP_MODES:
        raise HTTPException(400, "Modalità ritiro automatico non valida")
    await db.resellers.update_one({"id": rid}, {"$set": upd})
    u_sync = {}
    if "company_name" in upd:
        u_sync["company_name"] = upd["company_name"]
    if "phone" in upd:
        u_sync["phone"] = upd["phone"]
    if u_sync:
        await db.users.update_many({"reseller_id": rid, "role": "reseller_admin"}, {"$set": u_sync})
    return {"ok": True}


@reseller_router.get("/carriers")
async def get_reseller_carriers(user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        return {"catalog": visible_carriers_catalog(), "policies": {}, "credentials": {}}
    res = await db.resellers.find_one({"id": rid}, {"_id": 0})
    policies = res.get("carrier_policies") or {}
    creds = dict(res.get("carrier_credentials") or {})

    if "gls" in creds:
        gls_entry = dict(creds["gls"])
        gls_entry["rate_card"] = normalize_gls_rate_card(gls_entry.get("rate_card"), use_empty_fallback=True)
        creds["gls"] = gls_entry

    return {
        "catalog": visible_carriers_catalog(),
        "policies": {c["id"]: _normalize_policy(policies.get(c["id"])) for c in visible_carriers_catalog()},
        "credentials": creds,
        "fee_on_admin_codes": res.get("fee_on_admin_codes", 0.50),
        "per_shipment_fee": res.get("per_shipment_fee", 0.25),
    }


@reseller_router.put("/carriers/{carrier_id}")
async def save_reseller_carrier(carrier_id: str, inp: CarrierCredInput, user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Reseller non associato")
    if carrier_id not in VALID_CARRIER_IDS:
        raise HTTPException(404, "Corriere non supportato")
    res = await db.resellers.find_one({"id": rid})
    pol = _normalize_policy((res.get("carrier_policies") or {}).get(carrier_id))
    if pol != "reseller_only":
        raise HTTPException(403, "Questo corriere non è configurato in modalità 'Codici Propri Reseller'")
    vals = {k: v.strip() for k, v in inp.values.items() if v and v.strip()}
    prev_entry = ((res.get("carrier_credentials") or {}).get(carrier_id)) or {}
    merged_vals = vals if vals else (prev_entry.get("values") or {})
    if not merged_vals and inp.rate_card is None:
        raise HTTPException(400, "Inserisci almeno un codice contratto / credenziale")

    primary = next(iter(merged_vals.values()), "")
    if carrier_id == "gls" and merged_vals.get("contract_code"):
        primary = merged_vals["contract_code"]
    elif carrier_id == "gls" and merged_vals.get("customer_code"):
        primary = merged_vals["customer_code"]

    status_val = "verified" if merged_vals else prev_entry.get("status", "unconfigured")
    payload: Dict[str, Any] = {
        "values": merged_vals,
        "status": status_val,
        "primary_code": primary,
        "verified_at": now_iso(),
    }
    if carrier_id == "gls":
        raw_rc = inp.rate_card if inp.rate_card is not None else prev_entry.get("rate_card")
        payload["rate_card"] = normalize_gls_rate_card(raw_rc, use_empty_fallback=True)

    await db.resellers.update_one(
        {"id": rid},
        {"$set": {f"carrier_credentials.{carrier_id}": payload}},
    )
    return {"ok": True, "status": status_val, "primary_code": primary, "rate_card": payload.get("rate_card")}


@reseller_router.post("/carriers/gls/upload-rate-card")
async def upload_reseller_gls_rate_card(file: UploadFile = File(...), user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Reseller non associato")
    res = await db.resellers.find_one({"id": rid})
    pol = _normalize_policy((res.get("carrier_policies") or {}).get("gls"))
    if pol != "reseller_only":
        raise HTTPException(403, "GLS non è configurato in modalità 'Codici Propri Reseller'")

    content = await file.read()
    try:
        parsed_rc = parse_gls_excel_rate_card(content)
    except Exception as e:
        raise HTTPException(400, f"Impossibile leggere il file Excel GLS: {e}")

    await db.resellers.update_one(
        {"id": rid},
        {"$set": {"carrier_credentials.gls.rate_card": parsed_rc}},
    )
    return {"ok": True, "rate_card": parsed_rc}


@reseller_router.delete("/carriers/{carrier_id}")
async def delete_reseller_carrier(carrier_id: str, user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Reseller non associato")
    await db.resellers.update_one(
        {"id": rid},
        {"$unset": {f"carrier_credentials.{carrier_id}": ""}},
    )
    return {"ok": True}


async def bootstrap_multitenant():
    await _ensure_master_carriers_doc()
    if not DEMO_MODE:
        return

    demo_policies = {c["id"]: "admin_only" for c in ALL_CARRIERS}
    demo_features = dict(DEFAULT_FEATURES)
    demo_surcharges = dict(DEFAULT_SURCHARGES)

    existing = await db.resellers.find_one({"slug": "default"})
    if not existing:
        rid = new_id()
        await db.resellers.insert_one({
            "id": rid,
            "company_name": "SpedPortal Demo",
            "slug": "default",
            "admin_email": "agency@spedportal.it",
            "vat_number": "IT12345678901",
            "phone": "+39 02 1234567",
            "address": "Via Dante 10",
            "postal_code": "20121",
            "city": "Milano",
            "province": "MI",
            "country": "IT",
            "plan": "enterprise",
            "monthly_fee": PLANS["enterprise"]["monthly_fee"],
            "per_shipment_fee": PLANS["enterprise"]["default_per_shipment_fee"],
            "fee_on_admin_codes": 0.50,
            "billing_type": "postpaid",
            "credit_balance": 0.0,
            "carrier_policies": demo_policies,
            "admin_carrier_markups": {},
            "carrier_credentials": {},
            "features": demo_features,
            "enabled_surcharges": demo_surcharges,
            "allow_ddp": True,
            "auto_pickup_mode": "manual",
            "default_pickup_ready": "10:00",
            "default_pickup_close": "18:00",
            "active": True,
            "created_at": now_iso(),
        })
        await db.users.insert_one({
            "id": new_id(),
            "email": "agency@spedportal.it",
            "password": hash_pw("Agency@2026"),
            "company_name": "SpedPortal Demo",
            "phone": "+39 02 1234567",
            "role": "reseller_admin",
            "reseller_id": rid,
            "status": "approved",
            "billing_type": "postpaid",
            "rate_table_id": None,
            "credit_balance": 0.0,
            "created_at": now_iso(),
        })
        await db.rate_tables.insert_one({
            "id": new_id(),
            "reseller_id": rid,
            "name": "Listino Standard",
            "is_default": True,
            "carrier_markups": {c["id"]: normalize_markup_rule(20.0, 20.0, 0.0) for c in ALL_CARRIERS},
            "created_at": now_iso(),
        })
    else:
        await db.resellers.update_one(
            {"id": existing["id"]},
            {"$set": {
                "plan": "enterprise",
                "monthly_fee": PLANS["enterprise"]["monthly_fee"],
                "billing_type": "postpaid",
                "carrier_policies": demo_policies,
                "features": demo_features,
                "enabled_surcharges": demo_surcharges,
                "allow_ddp": True,
                "active": True,
            }},
        )
