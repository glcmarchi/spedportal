from fastapi import FastAPI, APIRouter, HTTPException, Depends, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os, io, uuid, logging, random, string, hashlib, base64, asyncio, re
from pathlib import Path
from pydantic import BaseModel, EmailStr, Field
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, timedelta
import bcrypt
import jwt as pyjwt
import stripe
import httpx
from reportlab.lib.pagesizes import A4, A6
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from reportlab.lib import colors as rl_colors
import openpyxl
from openpyxl.styles import Font, PatternFill

from carriers.base import get_provider, get_live_carrier_ids
import carriers.fedex  # noqa: F401 - registra FedExProvider nel registry
import carriers.ups    # noqa: F401 - registra UPSProvider nel registry
import carriers.gls    # noqa: F401 - registra GLSProvider nel registry
import carriers.dhl    # noqa: F401 - registra DHLProvider nel registry
import carriers.brt    # noqa: F401 - registra BRTProvider nel registry
import carriers.poste  # noqa: F401 - registra PosteProvider nel registry
from carriers.fedex import is_fedex_configured, get_fedex_transit_times

try:
    from pricing_engine import (
        normalize_rate_table_doc,
        build_rate_table_doc_fields,
        compute_billed_weight_for_divisor,
        compute_client_pricing,
    )
except ModuleNotFoundError:
    from price_engine import (
        normalize_rate_table_doc,
        build_rate_table_doc_fields,
        compute_billed_weight_for_divisor,
        compute_client_pricing,
    )

from routing_engine import (
    normalize_carrier_routing,
    default_carrier_routing,
    resolve_effective_routing,
    apply_carrier_routing,
)

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

JWT_SECRET = os.environ.get("JWT_SECRET", "").strip()
if not JWT_SECRET or JWT_SECRET == "change-me-spedportal-2026" or len(JWT_SECRET) < 32:
    raise RuntimeError(
        "ERRORE CRITICO AVVIO: variabile d'ambiente JWT_SECRET mancante, di default o inferiore a 32 caratteri."
    )

JWT_ALG = "HS256"
JWT_EXPIRE_HOURS = int(os.environ.get("JWT_EXPIRE_HOURS", "24"))
DEMO_MODE = os.environ.get("DEMO_MODE", "false").strip().lower() in ("1", "true", "yes")

mongo_url = os.environ.get('MONGO_URL', 'mongodb://localhost:27017')
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get('DB_NAME', 'spedportal')]

stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")

app = FastAPI(title="SpedPortal API")
api_router = APIRouter(prefix="/api")
security = HTTPBearer(auto_error=False)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("spedportal")

EU_COUNTRIES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE",
}
EUROPE_EXTRA_COUNTRIES = {"GB", "UK", "CH", "NO", "IS", "LI", "AL", "RS", "BA", "ME", "MK", "MD", "UA", "TR"}
ALL_EUROPE_SET = EU_COUNTRIES | EUROPE_EXTRA_COUNTRIES
NORTH_AMERICA_COUNTRIES = {"US", "CA", "MX"}
ALL_CARRIER_IDS = ["brt", "gls", "dhl", "ups", "tnt", "poste"]
DOMESTIC_ONLY_CARRIER_IDS = {"gls"}
VALID_BILLING_TYPES = ("instant", "prepaid", "postpaid")
VALID_USER_STATUSES = ("pending", "approved", "suspended")
VALID_SCOPES = ("italy_only", "both", "europe_only")
CLIENT_MODULE_KEYS = ("ecommerce_sync", "customs_tools", "track_alert")

ROUTE_KEYS = (
    "domestic",
    "europe_export",
    "europe_import",
    "europe_cross",
    "world_export",
    "world_import",
    "world_cross",
)

CARRIER_CAPABILITIES: Dict[str, Dict[str, bool]] = {
    "gls": {"domestic": True, "europe_export": False, "europe_import": False, "europe_cross": False, "world_export": False, "world_import": False, "world_cross": False},
    "brt": {"domestic": True, "europe_export": True, "europe_import": True, "europe_cross": True, "world_export": False, "world_import": False, "world_cross": False},
    "poste": {"domestic": True, "europe_export": True, "europe_import": False, "europe_cross": False, "world_export": True, "world_import": False, "world_cross": False},
    "dhl": {"domestic": True, "europe_export": True, "europe_import": True, "europe_cross": True, "world_export": True, "world_import": True, "world_cross": True},
    "ups": {"domestic": True, "europe_export": True, "europe_import": True, "europe_cross": True, "world_export": True, "world_import": True, "world_cross": True},
    "tnt": {"domestic": True, "europe_export": True, "europe_import": True, "europe_cross": True, "world_export": True, "world_import": True, "world_cross": True},
}


def _default_client_modules() -> Dict[str, bool]:
    return {k: False for k in CLIENT_MODULE_KEYS}


def _normalize_client_modules(
    raw: Any,
    reseller_packages: Optional[Dict[str, Any]] = None,
) -> Dict[str, bool]:
    src = raw if isinstance(raw, dict) else {}
    out: Dict[str, bool] = {}
    for k in CLIENT_MODULE_KEYS:
        req = bool(src.get(k, False))
        if isinstance(reseller_packages, dict):
            if k == "ecommerce_sync":
                allowed = bool(reseller_packages.get("ship_core", False)) and bool(reseller_packages.get("ecommerce_sync", False))
            else:
                allowed = bool(reseller_packages.get(k, False))
            out[k] = req and allowed
        else:
            out[k] = req
    return out


def _norm_scope(raw: Optional[str], fallback: str = "both") -> str:
    sc = str(raw or "").strip().lower()
    return sc if sc in VALID_SCOPES else fallback


def _default_routes_for(cid: str, legacy_brt_scope: Optional[str] = None) -> Dict[str, bool]:
    caps = CARRIER_CAPABILITIES.get(cid) or {k: False for k in ROUTE_KEYS}
    out = {k: bool(caps.get(k, False)) for k in ROUTE_KEYS}
    if cid == "brt" and legacy_brt_scope in VALID_SCOPES:
        if legacy_brt_scope == "italy_only":
            out["domestic"] = True
            out["europe_export"] = False
            out["europe_import"] = False
            out["europe_cross"] = False
        elif legacy_brt_scope == "europe_only":
            out["domestic"] = False
            out["europe_export"] = True
            out["europe_import"] = True
            out["europe_cross"] = True
    return out


def _normalize_routes(cid: str, raw: Any, legacy_brt_scope: Optional[str] = None) -> Dict[str, bool]:
    caps = CARRIER_CAPABILITIES.get(cid) or {k: False for k in ROUTE_KEYS}
    if not isinstance(raw, dict):
        return _default_routes_for(cid, legacy_brt_scope)
    return {k: bool(raw.get(k, False)) and bool(caps.get(k, False)) for k in ROUTE_KEYS}


def _intersect_routes(cid: str, parent_rt: Dict[str, bool], child_rt: Optional[Dict[str, bool]]) -> Dict[str, bool]:
    p = _normalize_routes(cid, parent_rt)
    if not isinstance(child_rt, dict):
        return p
    return {k: bool(p.get(k, False)) and bool(child_rt.get(k, False)) for k in ROUTE_KEYS}


def _routes_to_legacy_brt(brt_routes: Dict[str, bool]) -> str:
    has_it = bool(brt_routes.get("domestic"))
    has_eu = any(brt_routes.get(k) for k in ("europe_export", "europe_import", "europe_cross"))
    if has_it and has_eu:
        return "both"
    if has_eu and not has_it:
        return "europe_only"
    return "italy_only"


def _classify_route_key(sender_country: str, recipient_country: str) -> str:
    s = (sender_country or "IT").strip().upper()
    r = (recipient_country or "IT").strip().upper()
    if s == "IT" and r == "IT":
        return "domestic"
    if s == "IT" and r in ALL_EUROPE_SET:
        return "europe_export"
    if s in ALL_EUROPE_SET and r == "IT":
        return "europe_import"
    if s in ALL_EUROPE_SET and r in ALL_EUROPE_SET:
        return "europe_cross"
    if s == "IT":
        return "world_export"
    if r == "IT":
        return "world_import"
    return "world_cross"


def now_iso():
    return datetime.now(timezone.utc).isoformat()

def new_id():
    return str(uuid.uuid4())

def hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()

def verify_pw(pw: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), h.encode())
    except Exception:
        return False

def create_token(user_id: str, role: str) -> str:
    payload = {
        "sub": user_id,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRE_HOURS),
        "iat": datetime.now(timezone.utc),
    }
    return pyjwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)

def _reseller_has_agency_b2b(res: Optional[dict]) -> bool:
    if not res:
        return False
    pkgs = res.get("packages")
    if isinstance(pkgs, dict):
        return bool(pkgs.get("agency_b2b", False))
    feats = res.get("features") or {}
    return bool(feats.get("sub_clients") or feats.get("rate_tables") or res.get("plan") in ("premium", "pro", "enterprise"))

async def _ensure_account_active(user: dict):
    role = user.get("role")
    if role == "super_admin":
        return
    if not DEMO_MODE and user.get("status") == "suspended":
        raise HTTPException(403, "Account disattivato. Contatta l'amministratore.")
    rid = user.get("reseller_id")
    if rid:
        res = await db.resellers.find_one({"id": rid}, {"_id": 0, "active": 1, "packages": 1, "features": 1, "plan": 1})
        if res and not DEMO_MODE and res.get("active") is False:
            raise HTTPException(403, "Account agenzia temporaneamente sospeso. Contatta il supporto.")
        if role == "user" and not _reseller_has_agency_b2b(res):
            raise HTTPException(403, "Il portale sub-clienti (Agency B2B2B) non è attivo per questa agenzia. Contatta il tuo referente.")

async def get_current_user(creds: HTTPAuthorizationCredentials = Depends(security)):
    if not creds:
        raise HTTPException(401, "Missing token")
    try:
        payload = pyjwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALG])
    except Exception:
        raise HTTPException(401, "Token non valido o scaduto")
    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0, "password": 0})
    if not user:
        raise HTTPException(401, "Utente non trovato")
    await _ensure_account_active(user)
    return user

async def require_approved(user=Depends(get_current_user)):
    if user.get("role") == "user" and user.get("status") != "approved":
        raise HTTPException(403, "Account non ancora approvato")
    return user

async def require_admin(user=Depends(get_current_user)):
    if user.get("role") not in ("reseller_admin", "super_admin", "admin"):
        raise HTTPException(403, "Accesso riservato agli amministratori")
    return user

def tenant_filter(user, extra=None):
    f = dict(extra or {})
    role = user.get("role")
    if role == "super_admin":
        return f
    if role == "reseller_admin":
        f["reseller_id"] = user["reseller_id"]
        return f
    f["user_id"] = user["id"]
    return f


def _normalize_rule(raw: Any, fallback_flat: float = 0.0, fallback_surcharge: float = 0.0) -> Dict[str, Any]:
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


def _eval_markup_pair(rule: Any, zone_macro: str, fallback_surcharge: float = 0.0) -> Dict[str, float]:
    norm = _normalize_rule(rule, 0.0, fallback_surcharge)
    if norm["mode"] == "flat":
        freight_pct = norm["flat"]
    elif zone_macro == "NAZ":
        freight_pct = norm["domestic"]
    elif zone_macro in ("UE", "EUR-EXTRA"):
        freight_pct = norm["europe"]
    else:
        freight_pct = norm["world"]
    return {
        "freight_pct": round(freight_pct, 2),
        "surcharge_pct": round(norm.get("surcharge_percent", 0.0), 2),
    }


async def ensure_reseller_standard_rate_table(reseller_id: Optional[str]) -> Optional[Dict[str, Any]]:
    if not reseller_id:
        return None
    existing = await db.rate_tables.find_one({"reseller_id": reseller_id}, {"_id": 0})
    if existing:
        return existing
    doc = {
        "id": new_id(),
        "reseller_id": reseller_id,
        "name": "Listino Standard",
        "is_default": True,
        "pricing_mode": "markup",
        "carrier_scope": "unified",
        "volumetric_divisor": 5000,
        "carrier_markups": {cid: _normalize_rule(20.0, 20.0, 0.0) for cid in ALL_CARRIER_IDS},
        "created_at": now_iso(),
    }
    await db.rate_tables.insert_one(doc)
    doc.pop("_id", None)
    return doc


async def _get_reseller_enabled_carrier_ids(reseller_id: Optional[str]) -> List[str]:
    if not reseller_id:
        return list(ALL_CARRIER_IDS)
    res = await db.resellers.find_one({"id": reseller_id}, {"_id": 0, "carrier_policies": 1})
    policies = (res or {}).get("carrier_policies") or {}
    enabled = []
    for cid in ALL_CARRIER_IDS:
        pol = policies.get(cid, "admin_only")
        if pol != "disabled":
            enabled.append(cid)
    return enabled


async def _get_reseller_effective_packages(reseller_id: Optional[str]) -> Dict[str, bool]:
    from tenancy import infer_packages_from_legacy, MODULAR_PACKAGES
    if not reseller_id:
        return {k: True for k in MODULAR_PACKAGES}
    res = await db.resellers.find_one({"id": reseller_id}, {"_id": 0, "packages": 1, "features": 1, "plan": 1})
    if not res:
        return {k: False for k in MODULAR_PACKAGES}
    return infer_packages_from_legacy(res)


async def _get_reseller_effective_routes(reseller_id: Optional[str]) -> Dict[str, Dict[str, bool]]:
    master_doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0})
    master_brt_vals = (((master_doc or {}).get("carriers") or {}).get("brt") or {}).get("values") or {}
    master_brt_scope = _norm_scope(master_brt_vals.get("service_scope"), "both")

    base_map = {
        cid: _default_routes_for(cid, master_brt_scope if cid == "brt" else None)
        for cid in ALL_CARRIER_IDS
    }
    if not reseller_id:
        return base_map

    res = await db.resellers.find_one(
        {"id": reseller_id},
        {"_id": 0, "carrier_policies": 1, "carrier_scopes": 1, "carrier_routes": 1, "carrier_credentials": 1},
    )
    if not res:
        return base_map

    policies = res.get("carrier_policies") or {}
    res_routes = res.get("carrier_routes") or {}
    legacy_brt_sc = (res.get("carrier_scopes") or {}).get("brt")

    out: Dict[str, Dict[str, bool]] = {}
    for cid in ALL_CARRIER_IDS:
        pol = policies.get(cid, "admin_only")
        if pol == "hybrid":
            pol = "reseller_only"
        r_rt = _normalize_routes(
            cid,
            res_routes.get(cid),
            legacy_brt_scope=legacy_brt_sc if cid == "brt" else None,
        )
        if cid == "brt":
            if pol == "reseller_only":
                own_vals = (((res.get("carrier_credentials") or {}).get("brt") or {}).get("values") or {})
                own_sc = _norm_scope(own_vals.get("service_scope"), "both")
                r_rt = _intersect_routes("brt", _default_routes_for("brt", own_sc), r_rt)
            else:
                r_rt = _intersect_routes("brt", base_map["brt"], r_rt)
        out[cid] = r_rt
    return out


async def _validate_client_billing_allowed(reseller_id: Optional[str], requested_billing: str):
    if requested_billing != "prepaid":
        return
    if not reseller_id:
        return
    res = await db.resellers.find_one({"id": reseller_id}, {"_id": 0, "billing_type": 1})
    if (res or {}).get("billing_type") != "postpaid":
        raise HTTPException(
            400,
            "La modalità Prepagato per i sub-clienti è consentita solo ai Reseller con fatturazione a Fine Mese verso la piattaforma.",
        )


async def _validate_rate_table_ownership(reseller_id: Optional[str], rate_table_id: Optional[str]):
    if not rate_table_id:
        return
    q: Dict[str, Any] = {"id": rate_table_id}
    if reseller_id:
        q["reseller_id"] = reseller_id
    rt = await db.rate_tables.find_one(q, {"_id": 1})
    if not rt:
        raise HTTPException(400, "Listino margini non valido o non appartenente a questa agenzia")


class RegisterInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    company_name: str
    phone: Optional[str] = None
    reseller_slug: Optional[str] = None

class CreateClientInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    company_name: str
    phone: Optional[str] = ""
    address: Optional[str] = ""
    postal_code: Optional[str] = ""
    city: Optional[str] = ""
    province: Optional[str] = ""
    country: Optional[str] = "IT"
    billing_type: str = "instant"
    rate_table_id: Optional[str] = None
    allowed_carriers: Optional[List[str]] = None
    carrier_scopes: Optional[Dict[str, str]] = None
    carrier_routes: Optional[Dict[str, Dict[str, bool]]] = None
    carrier_routing: Optional[Dict[str, Any]] = None
    client_modules: Optional[Dict[str, bool]] = None

class LoginInput(BaseModel):
    email: EmailStr
    password: str

class ChangePasswordInput(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)

class Address(BaseModel):
    company_name: str
    address: str
    postal_code: str
    city: str
    province: Optional[str] = ""
    country: str
    reference: Optional[str] = ""
    email: Optional[str] = ""
    phone: Optional[str] = ""

class Parcel(BaseModel):
    length: float
    width: float
    height: float
    weight: float

class OptionalServices(BaseModel):
    insurance: bool = False
    insurance_value: float = 0
    neutral_delivery: bool = False
    cod: bool = False
    cod_amount: float = 0
    saturday_delivery: bool = False
    residential_delivery: bool = False
    pickup_requested: bool = False
    pickup_date: Optional[str] = ""
    pickup_ready_time: Optional[str] = "10:00"
    pickup_close_time: Optional[str] = "18:00"
    pickup_remarks: Optional[str] = ""

class PickupPointInfo(BaseModel):
    id: str
    carrier_id: str
    carrier_name: str
    type: Optional[str] = ""
    name: str
    address: str
    postal_code: str
    city: str
    province: Optional[str] = ""
    country: str = "IT"
    hours: Optional[str] = ""
    distance_km: Optional[float] = None
    lat: Optional[float] = None
    lng: Optional[float] = None

class CustomsDocs(BaseModel):
    required: bool = False
    incoterms: str = "DAP"
    proforma_name: Optional[str] = ""
    proforma_base64: Optional[str] = ""
    dae_name: Optional[str] = ""
    dae_base64: Optional[str] = ""
    dual_use_name: Optional[str] = ""
    dual_use_base64: Optional[str] = ""
    eori_number: Optional[str] = ""
    recipient_tax_id: Optional[str] = ""
    hs_code: Optional[str] = ""
    hs_duty_percent: Optional[float] = None
    customs_value: float = 0
    customs_currency: str = "EUR"

class QuoteRequest(BaseModel):
    sender: Address
    recipient: Address
    shipment_category: str = "goods"
    parcel_type: str = "pacco"
    parcels: List[Parcel]
    goods_description: str = ""
    customs: CustomsDocs = CustomsDocs()
    services: OptionalServices = OptionalServices()
    pickup_point: Optional[PickupPointInfo] = None

class CreateShipmentInput(BaseModel):
    quote: QuoteRequest
    carrier_id: str
    service_type: Optional[str] = ""
    is_alternative: bool = False
    expect_live: Optional[bool] = None
    origin_url: Optional[str] = ""
    idempotency_key: Optional[str] = None
    store_order_id: Optional[str] = None

class ValidateAddressInput(BaseModel):
    carrier_id: str
    address: Address

class SearchLocationsInput(BaseModel):
    address: Address
    carrier_id: Optional[str] = None
    radius_km: int = 15

class PickupRequestInput(BaseModel):
    pickup_date: str
    ready_time: str = "10:00"
    close_time: str = "18:00"
    remarks: Optional[str] = ""

class BulkDeleteImportedInput(BaseModel):
    shipment_ids: List[str]

class UpdateUserInput(BaseModel):
    company_name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    province: Optional[str] = None
    country: Optional[str] = None
    billing_type: Optional[str] = None
    rate_table_id: Optional[str] = None
    allowed_carriers: Optional[List[str]] = None
    carrier_scopes: Optional[Dict[str, str]] = None
    carrier_routes: Optional[Dict[str, Dict[str, bool]]] = None
    carrier_routing: Optional[Dict[str, Any]] = None
    client_modules: Optional[Dict[str, bool]] = None
    status: Optional[str] = None

class ClientTopUpInput(BaseModel):
    amount: float
    note: Optional[str] = ""

class RateTableInput(BaseModel):
    name: str
    pricing_mode: str = "markup"
    carrier_scope: str = "unified"
    volumetric_divisor: int = 5000
    carrier_markups: Dict[str, Any] = {}
    weight_bands_unified: Optional[Dict[str, Any]] = None
    weight_bands_by_carrier: Optional[Dict[str, Dict[str, Any]]] = None
    parcel_bands_unified: Optional[Dict[str, Any]] = None
    parcel_bands_by_carrier: Optional[Dict[str, Dict[str, Any]]] = None
    fuel_policy: Optional[Dict[str, Any]] = None
    other_surcharges_policy: Optional[Dict[str, Any]] = None
    default_rule: Optional[Dict[str, Any]] = None

class TopUpRequest(BaseModel):
    package_id: str
    origin_url: Optional[str] = ""

class TestEmailInput(BaseModel):
    to: EmailStr

CREDIT_PACKAGES = {
    "credit_100": {"name": "Ricarica €100", "amount": 100.0},
    "credit_500": {"name": "Ricarica €500", "amount": 500.0},
    "credit_1000": {"name": "Ricarica €1000", "amount": 1000.0},
    "credit_2500": {"name": "Ricarica €2500", "amount": 2500.0},
}

@api_router.post("/auth/register")
async def register(inp: RegisterInput):
    email_norm = inp.email.lower().strip()
    if await db.users.find_one({"email": email_norm}) or await db.resellers.find_one({"admin_email": email_norm}):
        raise HTTPException(400, "Questa email è già registrata in questo ambiente")
    reseller = None
    if inp.reseller_slug:
        reseller = await db.resellers.find_one({"slug": inp.reseller_slug.lower(), "active": True})
        if not reseller:
            raise HTTPException(404, "Agenzia non trovata o non attiva")
        if not _reseller_has_agency_b2b(reseller):
            raise HTTPException(403, "Questa agenzia non ha abilitato le registrazioni dei sub-clienti.")
    else:
        all_active = await db.resellers.find({"active": True}).to_list(100)
        reseller = next((r for r in all_active if _reseller_has_agency_b2b(r)), None)
        if not reseller:
            raise HTTPException(403, "Nessuna agenzia disponibile per la registrazione clienti al momento.")
    reseller_id = reseller["id"]
    std_rt = await ensure_reseller_standard_rate_table(reseller_id)
    reseller_carriers = await _get_reseller_enabled_carrier_ids(reseller_id)
    eff_routes = await _get_reseller_effective_routes(reseller_id)
    eff_brt_scope = _routes_to_legacy_brt(eff_routes.get("brt", {}))
    user = {
        "id": new_id(),
        "email": email_norm,
        "password": hash_pw(inp.password),
        "company_name": inp.company_name,
        "phone": inp.phone or "",
        "address": "",
        "postal_code": "",
        "city": "",
        "province": "",
        "country": "IT",
        "role": "user",
        "reseller_id": reseller_id,
        "status": "pending",
        "billing_type": "instant",
        "rate_table_id": std_rt["id"] if std_rt else None,
        "allowed_carriers": reseller_carriers,
        "carrier_scopes": {"brt": eff_brt_scope},
        "carrier_routes": eff_routes,
        "carrier_routing": default_carrier_routing(allow_inherit=True),
        "client_modules": _default_client_modules(),
        "credit_balance": 0.0,
        "created_at": now_iso(),
    }
    await db.users.insert_one(user)
    try:
        await send_email(to=user["email"], subject="SpedPortal · Richiesta ricevuta",
                         html=tpl_registration(user["company_name"]))
        notif_to = await get_reseller_notification_email(reseller_id)
        if notif_to:
            await send_email(
                to=notif_to,
                subject=f"SpedPortal · Nuovo cliente registrato ({user['company_name']})",
                html=tpl_new_client_admin_alert(user["company_name"], user["email"], user.get("phone", "")),
            )
    except Exception:
        pass
    return {"ok": True, "message": "Registrazione ricevuta. In attesa di approvazione admin."}

@api_router.post("/auth/login")
async def login(inp: LoginInput):
    user = await db.users.find_one({"email": inp.email.lower().strip()})
    if not user or not verify_pw(inp.password, user["password"]):
        raise HTTPException(401, "Credenziali non valide")
    await _ensure_account_active(user)
    token = create_token(user["id"], user["role"])
    return {
        "token": token,
        "user": {
            "id": user["id"], "email": user["email"], "role": user["role"],
            "reseller_id": user.get("reseller_id"),
            "status": user.get("status", "pending"),
            "company_name": user.get("company_name", ""),
            "billing_type": user.get("billing_type", "instant"),
            "credit_balance": user.get("credit_balance", 0.0),
        },
    }

@api_router.post("/auth/change-password")
async def change_password(inp: ChangePasswordInput, user=Depends(get_current_user)):
    if DEMO_MODE:
        raise HTTPException(403, "Cambio password non consentito in ambiente Demo")
    u_doc = await db.users.find_one({"id": user["id"]})
    if not u_doc or not verify_pw(inp.current_password, u_doc["password"]):
        raise HTTPException(400, "La password attuale non è corretta")
    if inp.current_password == inp.new_password:
        raise HTTPException(400, "La nuova password deve essere diversa da quella attuale")
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {"password": hash_pw(inp.new_password), "password_updated_at": now_iso()}},
    )
    return {"ok": True}

@api_router.get("/auth/me")
async def me(user=Depends(get_current_user)):
    from tenancy import _enrich_reseller_doc, MODULAR_PACKAGES
    rid = user.get("reseller_id")
    eff_routes = await _get_reseller_effective_routes(rid)
    eff_brt_scope = _routes_to_legacy_brt(eff_routes.get("brt", {}))
    if user.get("role") == "super_admin":
        user["packages"] = {k: True for k in MODULAR_PACKAGES}
        user["features"] = {
            "shipment_creation": True, "ecommerce_sync": True, "tracking_control": True, "customs_tools": True,
            "invoice_reconciliation": True, "analytics_kpi": True,
            "address_book": True, "manifests": True, "parcels": True,
            "sub_clients": True, "rate_tables": True, "broadcasts": True,
            "client_prepaid": True, "client_billing": True,
        }
        user["enabled_surcharges"] = {
            "insurance": True, "cod": True, "saturday_delivery": True,
            "neutral_delivery": True, "residential_delivery": True,
        }
        user["allow_ddp"] = True
        user["can_manage_own_carriers"] = True
        user["auto_pickup_mode"] = "manual"
        user["default_pickup_ready"] = "10:00"
        user["default_pickup_close"] = "18:00"
        user["carrier_scopes"] = {"brt": eff_brt_scope}
        user["carrier_routes"] = eff_routes
        user["carrier_routing"] = default_carrier_routing(allow_inherit=False)
        user["effective_carrier_routing"] = default_carrier_routing(allow_inherit=False)
        user["client_modules"] = {k: True for k in CLIENT_MODULE_KEYS}
    elif rid:
        res = await db.resellers.find_one({"id": rid}, {"_id": 0})
        if res:
            _enrich_reseller_doc(res)
        res_billing = (res or {}).get("billing_type", "prepaid")
        pkgs = dict((res or {}).get("packages") or {"ship_core": True})
        feats = dict((res or {}).get("features", {}))

        user["subscription_billing_type"] = (res or {}).get("subscription_billing_type", "instant")
        user["monthly_fee"] = float((res or {}).get("monthly_fee") or 0.0)
        user["next_renewal_date"] = (res or {}).get("next_renewal_date", "")
        user["cancellation_notice_days"] = int((res or {}).get("cancellation_notice_days") or 15)
        user["enabled_surcharges"] = (res or {}).get("enabled_surcharges") or {
            "insurance": True, "cod": True, "saturday_delivery": True,
            "neutral_delivery": True, "residential_delivery": True,
        }
        user["allow_ddp"] = bool((res or {}).get("allow_ddp", False))
        user["reseller_name"] = (res or {}).get("company_name", "")
        user["reseller_slug"] = (res or {}).get("slug", "")
        user["reseller_plan"] = (res or {}).get("plan", "ship_core")
        user["reseller_billing_type"] = res_billing
        user["auto_pickup_mode"] = (res or {}).get("auto_pickup_mode", "manual")
        user["default_pickup_ready"] = (res or {}).get("default_pickup_ready", "10:00")
        user["default_pickup_close"] = (res or {}).get("default_pickup_close", "18:00")
        user["customs_signature_base64"] = (res or {}).get("customs_signature_base64", "")
        user["agency_address"] = {
            "company_name": (res or {}).get("company_name", ""),
            "address": (res or {}).get("address", ""),
            "postal_code": (res or {}).get("postal_code", ""),
            "city": (res or {}).get("city", ""),
            "province": (res or {}).get("province", ""),
            "country": (res or {}).get("country", "IT"),
        }

        res_routing = normalize_carrier_routing(
            (res or {}).get("carrier_routing"),
            allow_inherit=False,
            allow_block_rfq=False,
        )

        if user.get("role") == "user":
            eff_client_mods = _normalize_client_modules(user.get("client_modules"), pkgs)
            user["client_modules"] = eff_client_mods

            pkgs["ecommerce_sync"] = eff_client_mods["ecommerce_sync"]
            pkgs["customs_tools"] = eff_client_mods["customs_tools"]
            pkgs["track_alert"] = eff_client_mods["track_alert"]
            feats["ecommerce_sync"] = eff_client_mods["ecommerce_sync"]
            feats["customs_tools"] = eff_client_mods["customs_tools"]
            feats["tracking_control"] = eff_client_mods["track_alert"]

            user["packages"] = pkgs
            user["features"] = feats

            reseller_carriers = await _get_reseller_enabled_carrier_ids(rid)
            raw_allowed = user.get("allowed_carriers")
            if raw_allowed is None:
                user["allowed_carriers"] = reseller_carriers
            else:
                user["allowed_carriers"] = [c for c in raw_allowed if c in reseller_carriers]

            raw_u_routes = user.get("carrier_routes") or {}
            legacy_u_brt = (user.get("carrier_scopes") or {}).get("brt")
            u_routes_map: Dict[str, Dict[str, bool]] = {}
            for cid in ALL_CARRIER_IDS:
                child_rt = raw_u_routes.get(cid)
                if child_rt is None and cid == "brt" and legacy_u_brt:
                    child_rt = _default_routes_for("brt", legacy_u_brt)
                u_routes_map[cid] = _intersect_routes(cid, eff_routes[cid], child_rt)

            user["carrier_routes"] = u_routes_map
            user["carrier_scopes"] = {"brt": _routes_to_legacy_brt(u_routes_map["brt"])}

            raw_u_routing = user.get("carrier_routing")
            user["carrier_routing"] = (
                normalize_carrier_routing(raw_u_routing, allow_inherit=True, allow_block_rfq=True)
                if isinstance(raw_u_routing, dict)
                else default_carrier_routing(allow_inherit=False)
            )
            user["effective_carrier_routing"] = resolve_effective_routing(user, res)

            user["reseller_address"] = {
                "company_name": user.get("company_name", ""),
                "address": user.get("address", ""),
                "postal_code": user.get("postal_code", ""),
                "city": user.get("city", ""),
                "province": user.get("province", ""),
                "country": user.get("country", "IT"),
                "phone": user.get("phone", ""),
                "email": user.get("email", ""),
            }
        else:
            user["packages"] = pkgs
            user["features"] = feats
            user["carrier_routes"] = eff_routes
            user["carrier_scopes"] = {"brt": eff_brt_scope}
            user["carrier_routing"] = res_routing
            user["effective_carrier_routing"] = res_routing
            user["reseller_address"] = {
                "company_name": (res or {}).get("company_name", ""),
                "address": (res or {}).get("address", ""),
                "postal_code": (res or {}).get("postal_code", ""),
                "city": (res or {}).get("city", ""),
                "province": (res or {}).get("province", ""),
                "country": (res or {}).get("country", "IT"),
                "phone": (res or {}).get("phone", ""),
                "email": (res or {}).get("admin_email", user.get("email", "")),
            }
        if user.get("role") == "reseller_admin":
            user["billing_type"] = res_billing
            user["credit_balance"] = float((res or {}).get("credit_balance") or user.get("credit_balance") or 0.0)
        user["can_manage_own_carriers"] = bool(pkgs.get("ship_core", True))
    return user

@api_router.post("/super/test-email")
async def super_test_email(inp: TestEmailInput, user=Depends(get_current_user)):
    if user.get("role") != "super_admin":
        raise HTTPException(403, "Super admin only")
    api_key = os.environ.get("RESEND_API_KEY", "")
    from_addr = os.environ.get("EMAIL_FROM", "SpedPortal <onboarding@resend.dev>")
    if not api_key:
        return {"ok": False, "error": "RESEND_API_KEY non impostata su Render"}
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "from": from_addr,
                    "to": [inp.to],
                    "subject": "SpedPortal · Test Invio Email",
                    "html": "<p>Test invio email da SpedPortal riuscito correttamente.</p>",
                },
            )
            if r.status_code not in (200, 201):
                return {"ok": False, "status_code": r.status_code, "error": r.text}
            return {"ok": True, "id": r.json().get("id")}
    except Exception as e:
        logger.exception("Errore test email: %s", e)
        return {"ok": False, "error": "Errore connessione al servizio email"}

@api_router.get("/admin/users")
async def list_users(user=Depends(require_admin)):
    q = {"role": "user"}
    rid = user.get("reseller_id")
    if user.get("role") == "reseller_admin":
        q["reseller_id"] = rid
    std_rt = await ensure_reseller_standard_rate_table(rid)
    items = await db.users.find(q, {"_id": 0, "password": 0}).to_list(1000)
    reseller_cache: Dict[str, List[str]] = {}
    routes_cache: Dict[str, Dict[str, Dict[str, bool]]] = {}
    packages_cache: Dict[str, Dict[str, bool]] = {}

    for it in items:
        it_rid = it.get("reseller_id") or rid
        if it_rid:
            if it_rid not in reseller_cache:
                reseller_cache[it_rid] = await _get_reseller_enabled_carrier_ids(it_rid)
            if it_rid not in routes_cache:
                routes_cache[it_rid] = await _get_reseller_effective_routes(it_rid)
            if it_rid not in packages_cache:
                packages_cache[it_rid] = await _get_reseller_effective_packages(it_rid)
            allowed_for_res = reseller_cache[it_rid]
            parent_routes = routes_cache[it_rid]
            parent_pkgs = packages_cache[it_rid]
        else:
            allowed_for_res = list(ALL_CARRIER_IDS)
            parent_routes = await _get_reseller_effective_routes(None)
            parent_pkgs = await _get_reseller_effective_packages(None)

        if "allowed_carriers" not in it or it["allowed_carriers"] is None:
            it["allowed_carriers"] = list(allowed_for_res)
        else:
            it["allowed_carriers"] = [c for c in it["allowed_carriers"] if c in allowed_for_res]

        raw_u_routes = it.get("carrier_routes") or {}
        legacy_u_brt = (it.get("carrier_scopes") or {}).get("brt")
        u_routes_map: Dict[str, Dict[str, bool]] = {}
        for cid in ALL_CARRIER_IDS:
            child_rt = raw_u_routes.get(cid)
            if child_rt is None and cid == "brt" and legacy_u_brt:
                child_rt = _default_routes_for("brt", legacy_u_brt)
            u_routes_map[cid] = _intersect_routes(cid, parent_routes[cid], child_rt)

        it["carrier_routes"] = u_routes_map
        it["carrier_scopes"] = {"brt": _routes_to_legacy_brt(u_routes_map["brt"])}

        raw_u_routing = it.get("carrier_routing")
        it["carrier_routing"] = (
            normalize_carrier_routing(raw_u_routing, allow_inherit=True, allow_block_rfq=True)
            if isinstance(raw_u_routing, dict)
            else default_carrier_routing(allow_inherit=False)
        )
        it["client_modules"] = _normalize_client_modules(it.get("client_modules"), parent_pkgs)

        if not it.get("rate_table_id") and std_rt:
            it["rate_table_id"] = std_rt["id"]
    return items

@api_router.post("/admin/users")
async def create_client_user(inp: CreateClientInput, admin=Depends(require_admin)):
    email_norm = inp.email.lower().strip()
    if await db.users.find_one({"email": email_norm}) or await db.resellers.find_one({"admin_email": email_norm}):
        raise HTTPException(400, "Questa email è già registrata in questo ambiente")
    rid = admin.get("reseller_id")
    if not rid and admin.get("role") != "super_admin":
        raise HTTPException(400, "Agenzia Reseller non associata")
    if rid:
        res_doc = await db.resellers.find_one({"id": rid}, {"_id": 0, "packages": 1, "features": 1, "plan": 1})
        if not _reseller_has_agency_b2b(res_doc):
            raise HTTPException(403, "Attiva il pacchetto 'Agency B2B2B' per creare e gestire sub-clienti.")
    b_type = inp.billing_type if inp.billing_type in VALID_BILLING_TYPES else "instant"
    await _validate_client_billing_allowed(rid, b_type)
    await _validate_rate_table_ownership(rid if admin.get("role") != "super_admin" else None, inp.rate_table_id)
    std_rt = await ensure_reseller_standard_rate_table(rid)
    rt_id = inp.rate_table_id if inp.rate_table_id else (std_rt["id"] if std_rt else None)
    reseller_carriers = await _get_reseller_enabled_carrier_ids(rid)
    parent_routes = await _get_reseller_effective_routes(rid)
    parent_pkgs = await _get_reseller_effective_packages(rid)
    requested_carriers = inp.allowed_carriers if inp.allowed_carriers is not None else reseller_carriers
    clean_carriers = [c for c in requested_carriers if c in reseller_carriers]

    req_routes = inp.carrier_routes or {}
    legacy_brt = (inp.carrier_scopes or {}).get("brt")
    clean_routes: Dict[str, Dict[str, bool]] = {}
    for cid in ALL_CARRIER_IDS:
        child_rt = req_routes.get(cid)
        if child_rt is None and cid == "brt" and legacy_brt:
            child_rt = _default_routes_for("brt", legacy_brt)
        clean_routes[cid] = _intersect_routes(cid, parent_routes[cid], child_rt)

    clean_routing = (
        normalize_carrier_routing(inp.carrier_routing, allow_inherit=True, allow_block_rfq=True)
        if inp.carrier_routing is not None
        else default_carrier_routing(allow_inherit=True)
    )
    clean_modules = _normalize_client_modules(inp.client_modules, parent_pkgs)

    doc = {
        "id": new_id(),
        "email": email_norm,
        "password": hash_pw(inp.password),
        "company_name": inp.company_name,
        "phone": inp.phone or "",
        "address": inp.address or "",
        "postal_code": inp.postal_code or "",
        "city": inp.city or "",
        "province": (inp.province or "").strip().upper()[:2],
        "country": (inp.country or "IT").strip().upper()[:2],
        "role": "user",
        "reseller_id": rid,
        "status": "approved",
        "billing_type": b_type,
        "rate_table_id": rt_id,
        "allowed_carriers": clean_carriers,
        "carrier_routes": clean_routes,
        "carrier_scopes": {"brt": _routes_to_legacy_brt(clean_routes["brt"])},
        "carrier_routing": clean_routing,
        "client_modules": clean_modules,
        "credit_balance": 0.0,
        "created_at": now_iso(),
    }
    await db.users.insert_one(doc)
    doc.pop("_id", None)
    doc.pop("password", None)
    return doc

@api_router.patch("/admin/users/{user_id}")
async def update_user(user_id: str, inp: UpdateUserInput, admin=Depends(require_admin)):
    target = await db.users.find_one({"id": user_id})
    if not target:
        raise HTTPException(404, "Utente non trovato")
    if target.get("role") in ("super_admin", "reseller_admin"):
        raise HTTPException(403, "Non puoi modificare questo account")
    if admin.get("role") == "reseller_admin" and target.get("reseller_id") != admin.get("reseller_id"):
        raise HTTPException(403, "Non puoi gestire utenti di altri reseller")
    update = inp.model_dump(exclude_unset=True)
    if not update:
        raise HTTPException(400, "Nessun campo da aggiornare")
    if "status" in update and update["status"] not in VALID_USER_STATUSES:
        raise HTTPException(400, "Stato utente non valido")
    if "allowed_carriers" in update and update["allowed_carriers"] is not None:
        reseller_carriers = await _get_reseller_enabled_carrier_ids(target.get("reseller_id"))
        update["allowed_carriers"] = [c for c in update["allowed_carriers"] if c in reseller_carriers]

    if "carrier_routes" in update and update["carrier_routes"] is not None:
        parent_routes = await _get_reseller_effective_routes(target.get("reseller_id"))
        clean_routes: Dict[str, Dict[str, bool]] = {}
        for cid in ALL_CARRIER_IDS:
            clean_routes[cid] = _intersect_routes(cid, parent_routes[cid], update["carrier_routes"].get(cid))
        update["carrier_routes"] = clean_routes
        update["carrier_scopes"] = {"brt": _routes_to_legacy_brt(clean_routes["brt"])}
    elif "carrier_scopes" in update and update["carrier_scopes"] is not None:
        parent_routes = await _get_reseller_effective_routes(target.get("reseller_id"))
        req_brt_sc = (update["carrier_scopes"] or {}).get("brt")
        brt_rt = _intersect_routes("brt", parent_routes["brt"], _default_routes_for("brt", req_brt_sc))
        cur_u_routes = dict(target.get("carrier_routes") or {})
        cur_u_routes["brt"] = brt_rt
        update["carrier_routes"] = cur_u_routes
        update["carrier_scopes"] = {"brt": _routes_to_legacy_brt(brt_rt)}

    if "carrier_routing" in update and update["carrier_routing"] is not None:
        update["carrier_routing"] = normalize_carrier_routing(
            update["carrier_routing"],
            allow_inherit=True,
            allow_block_rfq=True,
        )

    if "client_modules" in update and update["client_modules"] is not None:
        parent_pkgs = await _get_reseller_effective_packages(target.get("reseller_id"))
        update["client_modules"] = _normalize_client_modules(update["client_modules"], parent_pkgs)

    if "rate_table_id" in update:
        await _validate_rate_table_ownership(
            target.get("reseller_id") if admin.get("role") != "super_admin" else None,
            update["rate_table_id"],
        )
    if "billing_type" in update:
        if update["billing_type"] not in VALID_BILLING_TYPES:
            raise HTTPException(400, "Modalità di pagamento non valida")
        await _validate_client_billing_allowed(target.get("reseller_id"), update["billing_type"])
    if "province" in update:
        update["province"] = (update["province"] or "").strip().upper()[:2]
    if "country" in update:
        update["country"] = (update["country"] or "IT").strip().upper()[:2]
    r = await db.users.update_one({"id": user_id}, {"$set": update})
    if r.matched_count == 0:
        raise HTTPException(500, "Aggiornamento fallito")
    if update.get("status") == "approved":
        u = await db.users.find_one({"id": user_id})
        if u and not u.get("welcome_email_sent"):
            try:
                await send_email(to=u["email"], subject="SpedPortal · Il tuo account è attivo",
                                 html=tpl_approved(u.get("company_name", ""), u["email"], f"{FRONTEND_URL}/login"))
                await db.users.update_one({"id": user_id}, {"$set": {"welcome_email_sent": True}})
            except Exception:
                pass
    return {"ok": True}

@api_router.post("/admin/users/{user_id}/topup")
async def admin_topup_client(user_id: str, inp: ClientTopUpInput, admin=Depends(require_admin)):
    target = await db.users.find_one({"id": user_id, "role": "user"})
    if not target:
        raise HTTPException(404, "Cliente non trovato")
    if admin.get("role") == "reseller_admin" and target.get("reseller_id") != admin.get("reseller_id"):
        raise HTTPException(403, "Cliente di altro reseller")
    await _validate_client_billing_allowed(target.get("reseller_id"), "prepaid")
    amount = round(float(inp.amount), 2)
    if amount == 0:
        raise HTTPException(400, "Importo non valido")
    await db.users.update_one({"id": user_id}, {"$inc": {"credit_balance": amount}})
    await db.ledger.insert_one({
        "id": new_id(),
        "user_id": user_id,
        "reseller_id": target.get("reseller_id"),
        "type": "reseller_topup" if amount > 0 else "reseller_adjustment",
        "amount": amount,
        "note": inp.note or "Accredito manuale agenzia",
        "created_at": now_iso(),
    })
    updated = await db.users.find_one({"id": user_id}, {"_id": 0})
    return {"ok": True, "credit_balance": round(float(updated.get("credit_balance") or 0.0), 2)}

@api_router.get("/admin/users-ledger")
async def admin_users_ledger(user_id: Optional[str] = None, admin=Depends(require_admin)):
    q: Dict[str, Any] = {}
    if admin.get("role") == "reseller_admin":
        q["reseller_id"] = admin.get("reseller_id")
    if user_id and user_id != "all":
        q["user_id"] = user_id
    entries = await db.ledger.find(q, {"_id": 0}).sort("created_at", -1).limit(300).to_list(300)
    u_ids = list({e["user_id"] for e in entries if e.get("user_id")})
    users_map = {}
    if u_ids:
        u_docs = await db.users.find({"id": {"$in": u_ids}}, {"_id": 0, "id": 1, "company_name": 1}).to_list(500)
        users_map = {u["id"]: u.get("company_name", "") for u in u_docs}
    for e in entries:
        e["company_name"] = users_map.get(e.get("user_id"), "")
    return entries


def _normalize_rate_table_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    return normalize_rate_table_doc(doc)


@api_router.get("/admin/rate-tables")
async def list_rate_tables(user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if rid:
        await ensure_reseller_standard_rate_table(rid)
    q = {} if user.get("role") == "super_admin" else {"reseller_id": rid}
    rows = await db.rate_tables.find(q, {"_id": 0}).to_list(500)
    return [_normalize_rate_table_doc(r) for r in rows]

@api_router.post("/admin/rate-tables")
async def create_rate_table(inp: RateTableInput, user=Depends(require_admin)):
    fields = build_rate_table_doc_fields(inp.model_dump())
    doc = {
        "id": new_id(),
        "reseller_id": user.get("reseller_id"),
        **fields,
        "created_at": now_iso(),
    }
    await db.rate_tables.insert_one(doc)
    doc.pop("_id", None)
    return doc

@api_router.put("/admin/rate-tables/{tid}")
async def update_rate_table(tid: str, inp: RateTableInput, user=Depends(require_admin)):
    fields = build_rate_table_doc_fields(inp.model_dump())
    q = {"id": tid} if user.get("role") == "super_admin" else {"id": tid, "reseller_id": user.get("reseller_id")}
    r = await db.rate_tables.update_one(q, {"$set": {**fields, "updated_at": now_iso()}})
    if r.matched_count == 0:
        raise HTTPException(404, "Profilo margini non trovato")
    return {"ok": True}

@api_router.delete("/admin/rate-tables/{tid}")
async def delete_rate_table(tid: str, user=Depends(require_admin)):
    q = {"id": tid} if user.get("role") == "super_admin" else {"id": tid, "reseller_id": user.get("reseller_id")}
    count = await db.rate_tables.count_documents({"reseller_id": user.get("reseller_id")}) if user.get("reseller_id") else 2
    if count <= 1:
        raise HTTPException(400, "Deve rimanere almeno un profilo margini per l'agenzia")
    await db.rate_tables.delete_one(q)
    return {"ok": True}

MOCK_CARRIERS = [
    {"id": "brt", "name": "BRT / DPD", "logo": "BRT", "color": "#c8102e"},
    {"id": "gls", "name": "GLS", "logo": "GLS", "color": "#003366"},
    {"id": "dhl", "name": "DHL Express", "logo": "DHL", "color": "#ffcc00"},
    {"id": "ups", "name": "UPS", "logo": "UPS", "color": "#5c3317"},
    {"id": "tnt", "name": "FedEx", "logo": "FDX", "color": "#4d148c"},
    {"id": "poste", "name": "Poste Italiane", "logo": "PI", "color": "#003399"},
]

@api_router.get("/carriers")
async def list_carriers(user=Depends(require_approved)):
    base_list = MOCK_CARRIERS if DEMO_MODE else [c for c in MOCK_CARRIERS if c["id"] in get_live_carrier_ids()]
    rid = user.get("reseller_id")
    if rid:
        res_enabled = set(await _get_reseller_enabled_carrier_ids(rid))
        base_list = [c for c in base_list if c["id"] in res_enabled]
    if user.get("role") == "user" and user.get("allowed_carriers") is not None:
        u_allowed = set(user.get("allowed_carriers") or [])
        base_list = [c for c in base_list if c["id"] in u_allowed]
    return base_list

def _zone_of(sender: Address, recipient: Address) -> dict:
    s = (sender.country or "IT").upper()
    r = (recipient.country or "IT").upper()
    if s == "IT" and r == "IT":
        try:
            fd = int((recipient.postal_code or "0")[0])
        except Exception:
            fd = 0
        sub = "NAZ-A" if fd <= 3 else ("NAZ-B" if fd <= 6 else "NAZ-C")
        return {"macro": "NAZ", "sub": sub, "is_extra_eu": False}
    if r in EU_COUNTRIES and (s in EU_COUNTRIES or s == "IT"):
        return {"macro": "UE", "sub": f"INT-{r}", "is_extra_eu": False}
    if r in EUROPE_EXTRA_COUNTRIES:
        return {"macro": "EUR-EXTRA", "sub": f"INT-{r}", "is_extra_eu": True}
    if r in NORTH_AMERICA_COUNTRIES:
        return {"macro": "USA-CA", "sub": f"INT-{r}", "is_extra_eu": True}
    return {"macro": "WORLD", "sub": f"INT-{r}", "is_extra_eu": True}

def _mock_carrier_breakdown(
    carrier_id: str,
    weight: float,
    zone_info: dict,
    parcels_count: int,
    services: OptionalServices,
    customs: CustomsDocs,
    is_extra_eu: bool,
) -> dict:
    base_map = {"brt": 4.5, "gls": 4.8, "dhl": 12.0, "ups": 11.0, "tnt": 10.5, "poste": 5.2}
    base = base_map.get(carrier_id, 8.0)
    mult = {"NAZ": 1.0, "UE": 1.9, "EUR-EXTRA": 2.3, "USA-CA": 2.8, "WORLD": 3.4}.get(zone_info["macro"], 2.0)
    freight = (base + weight * 0.85) * mult * max(1, parcels_count) * 0.85
    seed = int(hashlib.md5((carrier_id + zone_info["sub"]).encode()).hexdigest()[:4], 16) / 65535
    freight = round(freight * (0.9 + 0.25 * seed), 2)

    surcharge_items = []
    fuel = round(freight * 0.11, 2)
    surcharge_items.append({"type": "FUEL", "label": "Supplemento Carburante (Fuel)", "amount": fuel})
    if services.insurance:
        ins = round(max(3.5, services.insurance_value * 0.008), 2)
        surcharge_items.append({"type": "INSURANCE", "label": "Assicurazione", "amount": ins})
    if services.cod:
        cod_fee = round(max(4.0, services.cod_amount * 0.015), 2)
        surcharge_items.append({"type": "COD", "label": "Contrassegno (COD)", "amount": cod_fee})
    if services.saturday_delivery:
        surcharge_items.append({"type": "SATURDAY", "label": "Consegna al Sabato", "amount": 8.50})
    if services.residential_delivery:
        surcharge_items.append({"type": "RESIDENTIAL", "label": "Consegna Indirizzo Privato", "amount": 2.80})
    if services.neutral_delivery:
        surcharge_items.append({"type": "NEUTRAL", "label": "Consegna Neutra", "amount": 2.00})
    if services.pickup_requested:
        surcharge_items.append({"type": "PICKUP", "label": "Ritiro a Domicilio", "amount": 3.50})
    if is_extra_eu:
        surcharge_items.append({"type": "CUSTOMS", "label": "Oneri Sdoganamento Export", "amount": 8.00})
        if (customs.incoterms or "DAP").upper() == "DDP":
            surcharge_items.append({"type": "DDP", "label": "Gestione Resa DDP (Dazi Mittente)", "amount": 15.00})

    surcharges_total = round(sum(x["amount"] for x in surcharge_items), 2)
    return {
        "base_freight": freight,
        "surcharges_total": surcharges_total,
        "surcharge_items": surcharge_items,
        "total_cost": round(freight + surcharges_total, 2),
    }


def _compute_duty_estimate_for_option(
    dest_country: str,
    goods_value: float,
    shipping_cost: float,
    incoterms: str,
    hs_duty_percent: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    if goods_value <= 0:
        return None
    try:
        from customs_tools import COUNTRY_CARRIER_RULES
    except Exception:
        COUNTRY_CARRIER_RULES = {}

    cc = (dest_country or "US").strip().upper()
    rule = COUNTRY_CARRIER_RULES.get(cc, {
        "country_name": cc,
        "vat_name": "IVA / Imposta Locale Import",
        "vat_pct": 15.0,
        "de_minimis_eur": 50.0,
        "clearance_fee_eur": 20.0,
    })
    g_val = max(0.0, float(goods_value))
    s_val = max(0.0, float(shipping_cost))
    cif = round(g_val + s_val, 2)
    de_min = float(rule.get("de_minimis_eur", 50.0))
    below = g_val <= de_min
    duty_pct = 0.0 if below else max(0.0, float(hs_duty_percent if hs_duty_percent is not None else 5.0))
    est_duty = round(cif * (duty_pct / 100.0), 2)
    vat_pct = 0.0 if below else float(rule.get("vat_pct", 15.0))
    est_vat = round((cif + est_duty) * (vat_pct / 100.0), 2)
    clearance = 0.0 if below else float(rule.get("clearance_fee_eur", 20.0))
    inc = (incoterms or "DAP").upper()
    ddp_adv = 15.0 if inc == "DDP" else 0.0
    total = round(est_duty + est_vat + clearance + ddp_adv, 2)
    return {
        "destination_country": cc,
        "cif_value_eur": cif,
        "below_de_minimis": below,
        "de_minimis_eur": de_min,
        "duty_percent": duty_pct,
        "estimated_duty_eur": est_duty,
        "vat_name": rule.get("vat_name", "IVA / Tax"),
        "vat_percent": vat_pct,
        "estimated_vat_eur": est_vat,
        "carrier_clearance_eur": clearance,
        "ddp_advancement_eur": ddp_adv,
        "total_customs_estimate_eur": total,
        "payer": "mittente (DDP)" if inc == "DDP" else "destinatario (DAP)",
    }


async def _get_user_rate_table(user: dict) -> Optional[Dict[str, Any]]:
    if user.get("role") in ("reseller_admin", "super_admin", "admin"):
        return None
    rid = user.get("reseller_id")
    rate_table_id = user.get("rate_table_id")
    table = None
    if rate_table_id:
        table = await db.rate_tables.find_one({"id": rate_table_id}, {"_id": 0})
    if not table and rid:
        table = await ensure_reseller_standard_rate_table(rid)
    return _normalize_rate_table_doc(table) if table else None


async def _reseller_markup_for_carrier(user: dict, carrier_id: str, zone_macro: str) -> Dict[str, float]:
    if user.get("role") in ("reseller_admin", "super_admin", "admin"):
        return {"freight_pct": 0.0, "surcharge_pct": 0.0}

    table = await _get_user_rate_table(user)
    if table:
        rule = (table.get("carrier_markups") or {}).get(carrier_id)
        if rule:
            return _eval_markup_pair(rule, zone_macro, 0.0)
    return {"freight_pct": 20.0, "surcharge_pct": 0.0}


async def _resolve_tenant_carrier_options(
    user: dict,
    zone_macro: str = "NAZ",
    route_key: str = "domestic",
) -> dict:
    rid = user.get("reseller_id")
    master_doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0})
    master_carriers = (master_doc or {}).get("carriers") or {}
    live_ids = get_live_carrier_ids()
    eff_reseller_routes = await _get_reseller_effective_routes(rid)

    user_allowed = None
    if user.get("role") == "user" and user.get("allowed_carriers") is not None:
        user_allowed = set(user.get("allowed_carriers") or [])

    user_routes_raw = user.get("carrier_routes") or {} if user.get("role") == "user" else {}
    user_brt_legacy = (user.get("carrier_scopes") or {}).get("brt") if user.get("role") == "user" else None

    if not rid:
        out = {}
        for c in MOCK_CARRIERS:
            cid = c["id"]
            if not DEMO_MODE and cid not in live_ids:
                continue
            m = master_carriers.get(cid) or {}
            if m.get("status") == "verified" or DEMO_MODE:
                c_vals = dict(m.get("values") or {})
                rt_map = eff_reseller_routes.get(cid) or _default_routes_for(cid)
                if not rt_map.get(route_key, False):
                    continue
                if cid == "brt":
                    c_vals["service_scope"] = _routes_to_legacy_brt(rt_map)
                out[cid] = {
                    "owner": "admin",
                    "code": m.get("primary_code", "DEMO-CODE"),
                    "admin_markup_percent": 0.0,
                    "admin_surcharge_markup_percent": 0.0,
                    "platform_fee": 0.0,
                    "carrier_values": c_vals,
                    "rate_card": m.get("rate_card"),
                }
        return out

    res = await db.resellers.find_one({"id": rid}, {"_id": 0})
    if not res:
        return {}
    policies = res.get("carrier_policies") or {}
    custom_markups = res.get("admin_carrier_markups") or {}
    own_creds = res.get("carrier_credentials") or {}
    fee_admin = round(float(res.get("fee_on_admin_codes") or 0.0), 2)
    fee_own = round(float(res.get("per_shipment_fee") or 0.0), 2)
    out = {}

    for c in MOCK_CARRIERS:
        cid = c["id"]
        if not DEMO_MODE and cid not in live_ids:
            continue
        pol = policies.get(cid, "admin_only")
        if pol == "hybrid":
            pol = "reseller_only"
        if pol == "disabled":
            continue
        if user_allowed is not None and cid not in user_allowed:
            continue

        rt_map = eff_reseller_routes.get(cid) or _default_routes_for(cid)
        if user.get("role") == "user":
            child_rt = user_routes_raw.get(cid)
            if child_rt is None and cid == "brt" and user_brt_legacy:
                child_rt = _default_routes_for("brt", user_brt_legacy)
            rt_map = _intersect_routes(cid, rt_map, child_rt)

        if not rt_map.get(route_key, False):
            continue

        if pol == "admin_only":
            m = master_carriers.get(cid) or {}
            if m.get("status") == "verified" or DEMO_MODE:
                c_vals = dict(m.get("values") or {})
                if cid == "brt":
                    c_vals["service_scope"] = _routes_to_legacy_brt(rt_map)
                override = custom_markups.get(cid)
                if override is not None:
                    pair = _eval_markup_pair(override, zone_macro, 0.0)
                else:
                    master_rule = m.get("default_markup_rule") if m.get("default_markup_rule") is not None else float(m.get("default_markup_percent", 0.0))
                    pair = _eval_markup_pair(master_rule, zone_macro, 0.0)
                out[cid] = {
                    "owner": "admin",
                    "code": m.get("primary_code", "DEMO-MASTER"),
                    "admin_markup_percent": pair["freight_pct"],
                    "admin_surcharge_markup_percent": pair["surcharge_pct"],
                    "platform_fee": fee_admin,
                    "carrier_values": c_vals,
                    "rate_card": m.get("rate_card"),
                }
        elif pol == "reseller_only":
            o = own_creds.get(cid) or {}
            if o.get("status") == "verified" or DEMO_MODE:
                c_vals = dict(o.get("values") or {})
                if cid == "brt":
                    c_vals["service_scope"] = _routes_to_legacy_brt(rt_map)
                out[cid] = {
                    "owner": "reseller",
                    "code": o.get("primary_code", "DEMO-RESELLER"),
                    "admin_markup_percent": 0.0,
                    "admin_surcharge_markup_percent": 0.0,
                    "platform_fee": fee_own,
                    "carrier_values": c_vals,
                    "rate_card": o.get("rate_card"),
                }
    return out


async def _ensure_ddp_allowed(q: QuoteRequest, user: dict):
    if (q.customs.incoterms or "DAP").upper() != "DDP":
        return
    if user.get("role") == "super_admin":
        return
    rid = user.get("reseller_id")
    res = await db.resellers.find_one({"id": rid}, {"_id": 0, "allow_ddp": 1}) if rid else None
    if not (res or {}).get("allow_ddp", False):
        raise HTTPException(403, "La resa doganale DDP non è abilitata per questo account. Utilizza DAP oppure contatta l'amministratore.")


async def _ensure_ship_core_enabled(user: dict):
    if user.get("role") == "super_admin":
        return
    rid = user.get("reseller_id")
    if not rid:
        return
    res = await db.resellers.find_one({"id": rid}, {"_id": 0, "packages": 1, "features": 1})
    if not res:
        return
    pkgs = res.get("packages")
    if isinstance(pkgs, dict) and not pkgs.get("ship_core", False):
        raise HTTPException(403, "Il pacchetto 'Ship Core (Spedizioni Dirette)' non è attivo su questo account.")
    feats = res.get("features") or {}
    if feats.get("shipment_creation") is False:
        raise HTTPException(403, "La creazione di spedizioni dal portale non è abilitata su questo piano.")


def _build_quote_option(
    cid: str,
    carrier_label: str,
    color: str,
    service_type: str,
    is_live: bool,
    carrier_cost: float,
    raw_freight: float,
    raw_surcharge_items: List[Dict[str, Any]],
    transit: int,
    commit_hint: str,
    billed_weight: float,
    zone_macro: str,
    opt: dict,
    reseller_mk_pair: Optional[Dict[str, float]] = None,
    missing_surcharges: Optional[List[str]] = None,
    rate_source: str = "api",
    surcharge_notes: Optional[List[Dict[str, str]]] = None,
    duty_estimate: Optional[Dict[str, Any]] = None,
    rate_table: Optional[Dict[str, Any]] = None,
    parcels: Optional[List[Dict[str, Any]]] = None,
) -> dict:
    admin_freight_pct = opt["admin_markup_percent"] if opt["owner"] == "admin" else 0.0
    admin_surch_pct = opt.get("admin_surcharge_markup_percent", 0.0) if opt["owner"] == "admin" else 0.0

    mult_admin_freight = 1 + admin_freight_pct / 100.0
    mult_admin_surch = 1 + admin_surch_pct / 100.0
    platform_fee = round(float(opt.get("platform_fee") or 0.0), 2)

    reseller_base_freight = round(raw_freight * mult_admin_freight, 2)
    reseller_surcharge_items = [
        {**item, "amount": round(item["amount"] * mult_admin_surch, 2)}
        for item in raw_surcharge_items
    ]
    reseller_surcharges_total = round(sum(x["amount"] for x in reseller_surcharge_items), 2)
    reseller_transport_cost = round(reseller_base_freight + reseller_surcharges_total, 2)
    reseller_cost = round(reseller_transport_cost + platform_fee, 2)

    pricing = compute_client_pricing(
        rate_table=rate_table,
        carrier_id=cid,
        zone_macro=zone_macro,
        parcels=parcels,
        default_billed_weight=billed_weight,
        reseller_base_freight=reseller_base_freight,
        reseller_surcharge_items=reseller_surcharge_items,
        reseller_surcharges_total=reseller_surcharges_total,
        platform_fee=platform_fee,
        reseller_cost=reseller_cost,
    )

    return {
        "option_key": f"{cid}:{service_type}{':alt' if missing_surcharges else ''}",
        "carrier_id": cid,
        "carrier_name": carrier_label,
        "color": color,
        "service_type": service_type,
        "is_live": is_live,
        "rate_source": rate_source,
        "is_alternative": bool(missing_surcharges),
        "missing_surcharges": list(missing_surcharges or []),
        "surcharge_notes": list(surcharge_notes or []),
        "carrier_cost": carrier_cost,
        "admin_markup_percent": admin_freight_pct,
        "admin_surcharge_markup_percent": admin_surch_pct,
        "reseller_base_freight": reseller_base_freight,
        "reseller_surcharges_total": reseller_surcharges_total,
        "reseller_surcharge_items": reseller_surcharge_items,
        "reseller_transport_cost": reseller_transport_cost,
        "platform_fee": platform_fee,
        "reseller_cost": reseller_cost,
        "reseller_markup_percent": pricing["reseller_markup_percent"],
        "reseller_surcharge_markup_percent": pricing["reseller_surcharge_markup_percent"],
        "pricing_mode": pricing["pricing_mode"],
        "pricing_source": pricing["pricing_source"],
        "volumetric_divisor": pricing["volumetric_divisor"],
        "cost": reseller_cost,
        "price": pricing["client_price"],
        "transit_days": transit,
        "commit_hint": commit_hint,
        "billed_weight": pricing["client_billed_weight"],
        "zone": zone_macro,
        "contract_owner": opt["owner"],
        "duty_estimate": duty_estimate,
    }


def _requested_optional_surcharge_labels(svc: OptionalServices) -> List[str]:
    labels: List[str] = []
    if svc.saturday_delivery:
        labels.append("Consegna al Sabato")
    if svc.cod and svc.cod_amount > 0:
        labels.append("Contrassegno (COD)")
    if svc.insurance and svc.insurance_value > 0:
        labels.append("Assicurazione")
    if svc.neutral_delivery:
        labels.append("Consegna Neutra")
    return labels


def _default_live_surcharge_notes(cid: str, svc: OptionalServices) -> List[Dict[str, str]]:
    notes: List[Dict[str, str]] = []
    if svc.insurance and svc.insurance_value > 0:
        notes.append({
            "title": f"Assicurazione Merce ({cid.upper()})",
            "description": "Copertura sul valore dichiarato della merce (richiede fattura/documento fiscale comprovante il valore).",
        })
    if svc.cod and svc.cod_amount > 0:
        notes.append({
            "title": f"Contrassegno ({cid.upper()})",
            "description": "Incasso alla consegna secondo le modalità e i massimali previsti dal vettore.",
        })
    if svc.saturday_delivery:
        notes.append({
            "title": f"Consegna al Sabato ({cid.upper()})",
            "description": "Consegna nella giornata di sabato nei CAP serviti dal network.",
        })
    return notes


async def _compute_quotes_internal(q: QuoteRequest, user: dict, bypass_routing: bool = False) -> dict:
    await _ensure_ship_core_enabled(user)
    await _ensure_ddp_allowed(q, user)
    total_weight = sum(p.weight for p in q.parcels)
    vol_weight = sum((p.length * p.width * p.height) / 5000.0 for p in q.parcels)
    billed_weight = max(total_weight, vol_weight)
    zone_info = _zone_of(q.sender, q.recipient)
    route_key = _classify_route_key(q.sender.country, q.recipient.country)
    is_docs = q.shipment_category == "documents" or q.parcel_type in ("documenti", "busta_documenti")
    customs_needed = zone_info["is_extra_eu"] and not is_docs
    options = await _resolve_tenant_carrier_options(user, zone_info["macro"], route_key)

    parcels_dicts = [p.model_dump() for p in q.parcels]
    user_rate_table = await _get_user_rate_table(user)
    display_billed_weight = (
        compute_billed_weight_for_divisor(parcels_dicts, int(user_rate_table.get("volumetric_divisor", 5000)))
        if user_rate_table and user_rate_table.get("pricing_mode") in ("weight_bands", "parcel_bands")
        else billed_weight
    )

    effective_recipient = q.recipient.model_dump()
    if q.pickup_point:
        effective_recipient["address"] = q.pickup_point.address
        effective_recipient["postal_code"] = q.pickup_point.postal_code
        effective_recipient["city"] = q.pickup_point.city
        effective_recipient["province"] = q.pickup_point.province or effective_recipient.get("province", "")
        effective_recipient["country"] = q.pickup_point.country or effective_recipient.get("country", "IT")

    quotes: List[Dict[str, Any]] = []
    alternative_quotes: List[Dict[str, Any]] = []
    warnings: List[str] = []

    optional_labels = _requested_optional_surcharge_labels(q.services)

    def _attach_duty(opt_dict: dict) -> dict:
        if customs_needed and q.customs.customs_value > 0:
            opt_dict["duty_estimate"] = _compute_duty_estimate_for_option(
                dest_country=q.recipient.country,
                goods_value=q.customs.customs_value,
                shipping_cost=opt_dict.get("price", 0.0),
                incoterms=q.customs.incoterms,
                hs_duty_percent=q.customs.hs_duty_percent,
            )
        return opt_dict

    for c in MOCK_CARRIERS:
        cid = c["id"]
        if q.pickup_point and q.pickup_point.carrier_id:
            pt_cid = "brt" if q.pickup_point.carrier_id == "dpd" else q.pickup_point.carrier_id
            if cid != pt_cid:
                continue
        opt = options.get(cid)
        if not opt:
            continue

        provider = get_provider(cid)

        if provider and provider.is_configured() and (not DEMO_MODE or cid in ("gls", "brt", "poste")):
            if not opt["code"] and not DEMO_MODE:
                continue

            if cid in ("gls", "brt", "poste"):
                try:
                    rates = await provider.get_rates(
                        account_number=opt["code"],
                        sender=q.sender.model_dump(),
                        recipient=effective_recipient,
                        parcels=parcels_dicts,
                        parcel_type=q.parcel_type,
                        insured_value=q.services.insurance_value if q.services.insurance else 0.0,
                        saturday_delivery=q.services.saturday_delivery,
                        residential_delivery=False if q.pickup_point else q.services.residential_delivery,
                        cod_amount=q.services.cod_amount if q.services.cod else 0.0,
                        neutral_delivery=q.services.neutral_delivery,
                        pickup_requested=q.services.pickup_requested,
                        carrier_values=opt.get("carrier_values"),
                        rate_card=opt.get("rate_card"),
                    )
                    for lr in rates:
                        r_src = lr.get("rate_source", "rate_card")
                        quotes.append(_attach_duty(
                            _build_quote_option(
                                cid=cid,
                                carrier_label=lr["service_name"],
                                color=c["color"],
                                service_type=lr["service_type"],
                                is_live=(not DEMO_MODE and r_src == "api"),
                                carrier_cost=lr["carrier_cost"],
                                raw_freight=lr["base_charge"],
                                raw_surcharge_items=list(lr["surcharge_list"]),
                                transit=lr["transit_days"],
                                commit_hint=lr.get("commit_hint", ""),
                                billed_weight=billed_weight,
                                zone_macro=zone_info["macro"],
                                opt=opt,
                                missing_surcharges=None,
                                rate_source=r_src,
                                surcharge_notes=lr.get("surcharge_notes") or _default_live_surcharge_notes(cid, q.services),
                                rate_table=user_rate_table,
                                parcels=parcels_dicts,
                            )
                        ))
                except Exception as e:
                    warnings.append(f"{c['name']}: {e}")
                continue

            attempts: List[Dict[str, Any]] = [
                {
                    "parcel_type": q.parcel_type,
                    "insured_value": q.services.insurance_value if q.services.insurance else 0.0,
                    "saturday_delivery": q.services.saturday_delivery,
                    "residential_delivery": False if q.pickup_point else q.services.residential_delivery,
                    "cod_amount": q.services.cod_amount if q.services.cod else 0.0,
                    "neutral_delivery": q.services.neutral_delivery,
                    "missing": [],
                }
            ]

            if q.services.saturday_delivery or q.services.neutral_delivery:
                step2_missing = []
                if q.services.saturday_delivery:
                    step2_missing.append("Consegna al Sabato")
                if q.services.neutral_delivery:
                    step2_missing.append("Consegna Neutra")
                attempts.append({
                    "parcel_type": q.parcel_type,
                    "insured_value": q.services.insurance_value if q.services.insurance else 0.0,
                    "saturday_delivery": False,
                    "residential_delivery": False if q.pickup_point else q.services.residential_delivery,
                    "cod_amount": q.services.cod_amount if q.services.cod else 0.0,
                    "neutral_delivery": False,
                    "missing": step2_missing,
                })

            all_missing = list(optional_labels)
            if q.services.residential_delivery and not q.pickup_point:
                all_missing.append("Consegna Residenziale")
            if all_missing or q.parcel_type != "pacco":
                attempts.append({
                    "parcel_type": "pacco",
                    "insured_value": 0.0,
                    "saturday_delivery": False,
                    "residential_delivery": False,
                    "cod_amount": 0.0,
                    "neutral_delivery": False,
                    "missing": all_missing if all_missing else ["Imballaggio Standard"],
                })

            matched_rates = []
            matched_cfg = attempts[0]
            last_err: Optional[str] = None

            for cfg in attempts:
                try:
                    rates = await provider.get_rates(
                        account_number=opt["code"],
                        sender=q.sender.model_dump(),
                        recipient=effective_recipient,
                        parcels=parcels_dicts,
                        parcel_type=cfg["parcel_type"],
                        customs_required=customs_needed,
                        incoterms=q.customs.incoterms,
                        customs_value=q.customs.customs_value,
                        customs_currency=q.customs.customs_currency,
                        hs_code=q.customs.hs_code or "",
                        goods_description=q.goods_description,
                        insured_value=cfg["insured_value"],
                        saturday_delivery=cfg["saturday_delivery"],
                        residential_delivery=cfg["residential_delivery"],
                        cod_amount=cfg["cod_amount"],
                        neutral_delivery=cfg["neutral_delivery"],
                        pickup_requested=q.services.pickup_requested,
                        carrier_values=opt.get("carrier_values"),
                    )
                    if rates:
                        matched_rates = rates
                        matched_cfg = cfg
                        break
                except Exception as e:
                    last_err = str(e)
                    logger.info("%s Rate API tentativo (%s): %s", provider.carrier_name, cfg["missing"], last_err)

            if matched_rates:
                is_alt = len(matched_cfg["missing"]) > 0
                target_bucket = alternative_quotes if is_alt else quotes
                for lr in matched_rates:
                    carrier_cost = lr["carrier_cost"]
                    raw_freight = lr["base_charge"]
                    raw_surcharge_items = list(lr["surcharge_list"])
                    if matched_cfg["neutral_delivery"] and cid != "dhl":
                        raw_surcharge_items.append({"type": "NEUTRAL", "label": "Consegna Neutra", "amount": 2.00})
                        carrier_cost = round(carrier_cost + 2.00, 2)
                    if customs_needed and (q.customs.incoterms or "DAP").upper() == "DDP" and cid != "dhl":
                        raw_surcharge_items.append({"type": "DDP", "label": "Gestione Resa DDP (Dazi Mittente)", "amount": 15.00})
                        carrier_cost = round(carrier_cost + 15.00, 2)

                    target_bucket.append(_attach_duty(
                        _build_quote_option(
                            cid=cid,
                            carrier_label=lr["service_name"],
                            color=c["color"],
                            service_type=lr["service_type"],
                            is_live=True,
                            carrier_cost=carrier_cost,
                            raw_freight=raw_freight,
                            raw_surcharge_items=raw_surcharge_items,
                            transit=lr["transit_days"],
                            commit_hint=lr.get("commit_hint", ""),
                            billed_weight=billed_weight,
                            zone_macro=zone_info["macro"],
                            opt=opt,
                            missing_surcharges=matched_cfg["missing"] if is_alt else None,
                            rate_source="api",
                            surcharge_notes=_default_live_surcharge_notes(cid, q.services) if not is_alt else [],
                            rate_table=user_rate_table,
                            parcels=parcels_dicts,
                        )
                    ))
            elif last_err:
                warnings.append(f"{provider.carrier_name}: {last_err}")
        else:
            bk = _mock_carrier_breakdown(cid, billed_weight, zone_info, len(q.parcels), q.services, q.customs, customs_needed)
            transit = 1 if zone_info["macro"] == "NAZ" else (3 if cid in ["dhl", "ups"] else 5)
            hint = "Consegna standard entro fine giornata (Simulazione Demo)" if DEMO_MODE else "Consegna standard entro fine giornata"
            quotes.append(_attach_duty(
                _build_quote_option(
                    cid=cid,
                    carrier_label=c["name"],
                    color=c["color"],
                    service_type="STANDARD",
                    is_live=False,
                    carrier_cost=bk["total_cost"],
                    raw_freight=bk["base_freight"],
                    raw_surcharge_items=bk["surcharge_items"],
                    transit=transit,
                    commit_hint=hint,
                    billed_weight=billed_weight,
                    zone_macro=zone_info["macro"],
                    opt=opt,
                    missing_surcharges=None,
                    rate_source="demo" if DEMO_MODE else "rate_card",
                    surcharge_notes=_default_live_surcharge_notes(cid, q.services),
                    rate_table=user_rate_table,
                    parcels=parcels_dicts,
                )
            ))

    quotes.sort(key=lambda x: x["price"])
    alternative_quotes.sort(key=lambda x: x["price"])

    if bypass_routing:
        routed = {
            "quotes": quotes,
            "alternative_quotes": alternative_quotes,
            "routing_meta": {
                "applied_mode": "all",
                "matched_rule": None,
                "fallback_used": None,
                "blocked_for_rfq": False,
                "block_reason": "",
                "summary": "",
                "auto_select_single": False,
            },
        }
    else:
        rid = user.get("reseller_id")
        res_doc_for_routing = await db.resellers.find_one({"id": rid}, {"_id": 0, "carrier_routing": 1}) if rid else None
        eff_routing = resolve_effective_routing(user, res_doc_for_routing)
        routed = apply_carrier_routing(
            quotes=quotes,
            alternative_quotes=alternative_quotes,
            routing_config=eff_routing,
            zone_macro=zone_info["macro"],
            billed_weight=display_billed_weight,
            user_role=user.get("role", "user"),
        )

    return {
        "quotes": routed["quotes"],
        "alternative_quotes": routed["alternative_quotes"],
        "routing_meta": routed["routing_meta"],
        "missing_surcharge_labels": optional_labels,
        "warnings": warnings,
        "billed_weight": round(display_billed_weight, 2),
        "zone": zone_info["macro"],
        "route_key": route_key,
        "is_extra_eu": customs_needed,
    }


def _sanitize_quote_list_for_user(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "option_key": item["option_key"],
            "carrier_id": item["carrier_id"],
            "carrier_name": item["carrier_name"],
            "service_type": item["service_type"],
            "color": item["color"],
            "is_alternative": item.get("is_alternative", False),
            "missing_surcharges": item.get("missing_surcharges", []),
            "surcharge_notes": item.get("surcharge_notes", []),
            "duty_estimate": item.get("duty_estimate"),
            "price": item["price"],
            "transit_days": item["transit_days"],
            "commit_hint": item.get("commit_hint", ""),
            "billed_weight": item["billed_weight"],
            "zone": item["zone"],
        }
        for item in items
    ]


@api_router.post("/shipments/quote")
async def quote_shipment(q: QuoteRequest, user=Depends(require_approved)):
    full = await _compute_quotes_internal(q, user)
    if user.get("role") == "user":
        rm = full.get("routing_meta") or {}
        blocked = bool(rm.get("blocked_for_rfq"))
        client_routing_meta = {
            "blocked_for_rfq": blocked,
            "block_reason": (
                "Per questa spedizione è prevista una quotazione personalizzata da parte della tua agenzia. "
                "Invia subito la richiesta con i dati già compilati per ricevere la nostra migliore offerta dedicata."
                if blocked
                else ""
            ),
            "summary": "",
            "auto_select_single": bool(rm.get("auto_select_single", False)),
        }
        return {
            "quotes": _sanitize_quote_list_for_user(full["quotes"]),
            "alternative_quotes": _sanitize_quote_list_for_user(full["alternative_quotes"]),
            "routing_meta": client_routing_meta,
            "missing_surcharge_labels": full["missing_surcharge_labels"],
            "warnings": [],
            "billed_weight": full["billed_weight"],
            "zone": full["zone"],
            "route_key": full["route_key"],
            "is_extra_eu": full["is_extra_eu"],
        }
    return full


def _demo_pickup_locations(address: Address, options: dict) -> List[Dict[str, Any]]:
    cc = (address.country or "IT").strip().upper()
    cap = (address.postal_code or ("20121" if cc == "IT" else "10001")).strip()
    city = (address.city or ("Milano" if cc == "IT" else "New York")).strip()
    prov = (address.province or ("MI" if cc == "IT" else "")).strip().upper()

    demo_list: List[Dict[str, Any]] = []
    if "brt" in options:
        is_dpd = cc != "IT"
        demo_list.append({
            "id": "BRT-PUDO-01",
            "carrier_id": "dpd" if is_dpd else "brt",
            "carrier_name": "DPD Pickup" if is_dpd else "BRT",
            "type": "DPD Pickup Point (Demo)" if is_dpd else "BRT Fermopoint / PUDO (Demo)",
            "name": f"{'DPD Pickup' if is_dpd else 'BRT Fermopoint'} - Edicola Centrale {city}",
            "address": "Via Dante 15" if cc == "IT" else "10 Rue de Rivoli",
            "postal_code": cap,
            "city": city,
            "province": prov,
            "country": cc,
            "distance_km": 0.7,
            "hours": "Lun-Sab 08:00-19:30",
            "lat": 45.4665 if cc == "IT" else 48.8566,
            "lng": 9.1845 if cc == "IT" else 2.3522,
        })
    if cc == "IT" and "gls" in options:
        demo_list.append({
            "id": "MI1",
            "carrier_id": "gls",
            "carrier_name": "GLS Italy",
            "type": "Fermo Deposito GLS (Demo)",
            "name": f"GLS Fermo Deposito - Sede {city}",
            "address": "Via delle Industrie 18",
            "postal_code": cap,
            "city": city,
            "province": prov,
            "country": "IT",
            "distance_km": 1.4,
            "hours": "Lun-Ven 08:30-18:30 · Sab 09:00-12:00",
            "lat": 45.4642,
            "lng": 9.1900,
        })
    if "poste" in options:
        demo_list.append({
            "id": "Z1625",
            "carrier_id": "poste",
            "carrier_name": "Poste Italiane",
            "type": "Punto Poste Locker (Demo)" if cc == "IT" else "Locker Estero Poste (Demo)",
            "name": f"Punto Poste / Locker {city}",
            "address": "Via Roma 22" if cc == "IT" else "25 Avenue Mozart",
            "postal_code": cap,
            "city": city,
            "province": prov,
            "country": cc,
            "distance_km": 0.5,
            "hours": "24/7 Self-Service Locker",
            "lat": 45.4650 if cc == "IT" else 48.8540,
            "lng": 9.1890 if cc == "IT" else 2.2750,
        })
    if "dhl" in options:
        demo_list.append({
            "id": "DHL-SP-01",
            "carrier_id": "dhl",
            "carrier_name": "DHL Express",
            "type": "DHL ServicePoint / Locker (Demo)",
            "name": f"DHL ServicePoint Express {city}",
            "address": "Via Torino 24" if cc == "IT" else "100 Broadway",
            "postal_code": cap,
            "city": city,
            "province": prov,
            "country": cc,
            "distance_km": 0.8,
            "hours": "Lun-Sab 08:00-20:00",
            "lat": 45.4628 if cc == "IT" else 40.7081,
            "lng": 9.1872 if cc == "IT" else -74.0112,
        })
    if "ups" in options:
        demo_list.append({
            "id": "U998877",
            "carrier_id": "ups",
            "carrier_name": "UPS",
            "type": "UPS Access Point (Demo)",
            "name": f"UPS Access Point - Edicola Tabacchi {city}",
            "address": "Corso Vittorio Emanuele 42" if cc == "IT" else "350 5th Ave",
            "postal_code": cap,
            "city": city,
            "province": prov,
            "country": cc,
            "distance_km": 0.6,
            "hours": "Lun-Sab 07:30-20:00",
            "lat": 45.4654 if cc == "IT" else 40.7484,
            "lng": 9.1859 if cc == "IT" else -73.9857,
        })
    if "tnt" in options:
        demo_list.append({
            "id": "FDX-LOCKER-01",
            "carrier_id": "tnt",
            "carrier_name": "FedEx",
            "type": "FedEx Locker / Point (Demo)",
            "name": f"FedEx Self-Service Locker {city} Centro",
            "address": "Piazza della Repubblica 12" if cc == "IT" else "200 Park Ave",
            "postal_code": cap,
            "city": city,
            "province": prov,
            "country": cc,
            "distance_km": 1.1,
            "hours": "24/7 Self-Service Locker",
            "lat": 45.4781 if cc == "IT" else 40.7536,
            "lng": 9.1965 if cc == "IT" else -73.9766,
        })
    return demo_list


@api_router.post("/shipments/locations")
async def search_pickup_locations(inp: SearchLocationsInput, user=Depends(require_approved)):
    cc = (inp.address.country or "IT").strip().upper()
    zone_macro = "NAZ" if cc == "IT" else ("UE" if cc in EU_COUNTRIES else "WORLD")
    route_key = "domestic" if cc == "IT" else ("europe_export" if cc in ALL_EUROPE_SET else "world_export")
    options = await _resolve_tenant_carrier_options(user, zone_macro, route_key)

    if DEMO_MODE:
        demo_locs = _demo_pickup_locations(inp.address, options)
        if inp.carrier_id:
            demo_locs = [l for l in demo_locs if l["carrier_id"] == inp.carrier_id]
        return {"locations": demo_locs}

    norm_filter_cid = "brt" if inp.carrier_id == "dpd" else inp.carrier_id
    target_cids = [norm_filter_cid] if norm_filter_cid else list(options.keys())
    tasks = []
    for cid in target_cids:
        if cid not in options:
            continue
        provider = get_provider(cid)
        if not provider or not hasattr(provider, "search_locations"):
            continue
        c_vals = (options.get(cid) or {}).get("carrier_values") or {}
        if cid == "gls":
            tasks.append(provider.search_locations(inp.address.model_dump(), carrier_values=c_vals))
        elif cid in ("dhl", "brt", "poste"):
            tasks.append(provider.search_locations(inp.address.model_dump(), radius_km=inp.radius_km, carrier_values=c_vals))
        else:
            tasks.append(provider.search_locations(inp.address.model_dump(), radius_km=inp.radius_km))

    if not tasks:
        return {"locations": []}

    batches = await asyncio.gather(*tasks, return_exceptions=True)
    merged: List[Dict[str, Any]] = []
    for b in batches:
        if isinstance(b, list):
            merged.extend(b)

    if inp.carrier_id in ("brt", "dpd"):
        merged = [m for m in merged if m.get("carrier_id") == inp.carrier_id]

    merged.sort(key=lambda x: (x.get("distance_km") is None, x.get("distance_km") or 999.0))
    return {"locations": merged}


@api_router.post("/shipments/transit-times")
async def check_transit_times(q: QuoteRequest, _=Depends(require_approved)):
    if DEMO_MODE:
        return {"services": []}
    items = await get_fedex_transit_times(
        sender=q.sender.model_dump(),
        recipient=q.recipient.model_dump(),
        parcels=[p.model_dump() for p in q.parcels],
    )
    return {"services": items}


async def _validate_generic_address_osm(addr: Address) -> Dict[str, Any]:
    cc = (addr.country or "IT").strip().upper()
    cap = (addr.postal_code or "").strip().upper()
    city = (addr.city or "").strip()
    street = (addr.address or "").strip()
    if not (cap and city):
        return {"supported": False}

    street_clean = re.sub(r"\d+", "", street).strip(" ,.-")
    if len(street_clean) < 3:
        return {"supported": False}

    try:
        async with httpx.AsyncClient(timeout=4.5, headers={"User-Agent": "SpedPortal-CarrierAddr/1.0"}) as client:
            r = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={
                    "street": street,
                    "postalcode": cap,
                    "city": city,
                    "countrycodes": cc.lower(),
                    "format": "json",
                    "limit": 1,
                },
            )
            if r.status_code != 200:
                return {"supported": False}
            hits = r.json() or []
            if hits:
                return {
                    "supported": True,
                    "resolved": True,
                    "classification": "UNKNOWN",
                    "is_residential": False,
                    "messages": [],
                }
            return {
                "supported": True,
                "resolved": False,
                "classification": "UNKNOWN",
                "is_residential": False,
                "messages": [f"Verifica via/civico '{street}' per {cap} {city} ({cc}): non trovato nello stradario."],
            }
    except Exception:
        return {"supported": False}


@api_router.post("/shipments/validate-address")
async def validate_shipment_address(inp: ValidateAddressInput, user=Depends(require_approved)):
    if DEMO_MODE:
        return {"supported": False}
    if inp.carrier_id in ("brt", "dhl", "poste"):
        return await _validate_generic_address_osm(inp.address)
    provider = get_provider(inp.carrier_id)
    if not provider or not provider.is_configured():
        return {"supported": False}
    if inp.carrier_id == "gls":
        opts = await _resolve_tenant_carrier_options(user, "NAZ", "domestic")
        gls_vals = (opts.get("gls") or {}).get("carrier_values") or {}
        return await provider.validate_address(inp.address.model_dump(), carrier_values=gls_vals)
    return await provider.validate_address(inp.address.model_dump())


def _tracking_number(carrier_id: str) -> str:
    return f"{carrier_id.upper()}{''.join(random.choices(string.digits, k=10))}"


def _extract_carrier_vals(entry: Optional[dict]) -> Dict[str, Any]:
    if not isinstance(entry, dict):
        return {}
    vals = dict(entry.get("values") or {})
    for k in (
        "customer_code", "password", "departure_depot",
        "sede", "contract_code",
        "client_id", "secret_key", "cdc",
        "site_id", "api_key", "api_secret",
    ):
        if entry.get(k) and not vals.get(k):
            vals[k] = entry[k]
    if entry.get("primary_code") and not vals.get("customer_code"):
        vals["customer_code"] = entry["primary_code"]
    return vals


async def _get_shipment_carrier_values(shipment: dict) -> Dict[str, Any]:
    cid = shipment.get("carrier_id", "")
    owner = shipment.get("contract_owner", "admin" if shipment.get("on_master_codes", True) else "reseller")
    rid = shipment.get("reseller_id")
    if rid:
        if owner == "reseller":
            res = await db.resellers.find_one({"id": rid}, {"_id": 0, "carrier_credentials": 1})
            own_vals = _extract_carrier_vals(((res or {}).get("carrier_credentials") or {}).get(cid))
            if own_vals:
                return own_vals
        elif owner == "external":
            res = await db.resellers.find_one(
                {"id": rid},
                {"_id": 0, "packages": 1, "features": 1, "carrier_policies": 1, "carrier_credentials": 1},
            ) or {}
            pkgs = res.get("packages") or {}
            feats = res.get("features") or {}
            has_ship_core = bool(pkgs.get("ship_core", False) or feats.get("shipment_creation", False))
            pol = (res.get("carrier_policies") or {}).get(cid, "admin_only")
            if has_ship_core and pol in ("reseller_only", "hybrid"):
                own_vals = _extract_carrier_vals((res.get("carrier_credentials") or {}).get(cid))
                if own_vals:
                    return own_vals
    master_doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0})
    return _extract_carrier_vals(((master_doc or {}).get("carriers") or {}).get(cid))


async def _issue_single_shipment_invoice(shipment: dict) -> dict:
    existing = await db.invoices.find_one({"shipment_ids": shipment["id"]}, {"_id": 0})
    if existing:
        return existing
    total = round(float(shipment.get("price") or 0.0), 2)
    vat = round(total * 0.22, 2)
    grand = round(total + vat, 2)
    inv_num = f"FT-{datetime.now(timezone.utc).strftime('%Y%m')}-{random.randint(1000,9999)}"
    inv = {
        "id": new_id(),
        "user_id": shipment["user_id"],
        "reseller_id": shipment.get("reseller_id"),
        "invoice_number": inv_num,
        "shipment_ids": [shipment["id"]],
        "total": total,
        "vat": vat,
        "grand_total": grand,
        "payment_mode": "instant",
        "created_at": now_iso(),
        "status": "paid",
    }
    await db.invoices.insert_one(inv)
    await db.shipments.update_one({"id": shipment["id"]}, {"$set": {"invoice_id": inv["id"]}})
    inv.pop("_id", None)
    return inv


async def _sync_store_order_after_dispatch(shipment: dict):
    so_id = (shipment.get("store_order_id") or "").strip()
    if not so_id:
        return
    try:
        from ecommerce_orders import _push_woocommerce_tracking

        cur = await db.store_orders.find_one({"id": so_id, "user_id": shipment["user_id"]}, {"_id": 0})
        if not cur or cur.get("status") == "shipped":
            return
        tn = shipment.get("tracking_number", "")
        cname = shipment.get("carrier_name", "")
        wb_status = "pending" if cur.get("source") in ("woocommerce", "amazon") else "not_required"
        wb_msg = "Pronto per esportazione conferma Amazon" if cur.get("source") == "amazon" else ""
        if cur.get("source") == "woocommerce":
            wb = await _push_woocommerce_tracking(cur, tn, cname)
            wb_status = "synced" if wb.get("ok") else "failed"
            wb_msg = wb.get("message", "")
        await db.store_orders.update_one(
            {"id": so_id},
            {
                "$set": {
                    "status": "shipped",
                    "shipment_id": shipment["id"],
                    "tracking_number": tn,
                    "carrier_id": shipment.get("carrier_id", ""),
                    "carrier_name": cname,
                    "shipped_price": shipment.get("price", 0.0),
                    "shipped_at": now_iso(),
                    "writeback_status": wb_status,
                    "writeback_message": wb_msg,
                }
            },
        )
        await db.shipments.update_one(
            {"id": shipment["id"]},
            {
                "$set": {
                    "external_order_id": cur.get("external_order_id", ""),
                    "store_source": cur.get("source", ""),
                }
            },
        )
    except Exception as e:
        logger.warning("Sync store_order %s dopo dispatch fallita: %s", so_id, e)


async def _sync_rfq_after_dispatch(shipment: dict):
    rfq_id = (shipment.get("rfq_id") or "").strip()
    if not rfq_id:
        return
    try:
        from html import escape
        from rfq_quotes import _tpl_rfq_status_update

        cur = await db.quote_requests.find_one({"id": rfq_id}, {"_id": 0})
        if not cur or cur.get("status") == "converted":
            return
        tn = shipment.get("tracking_number", "")
        cname = shipment.get("carrier_name", "")
        offered_price = float(shipment.get("price") or 0.0)
        await db.quote_requests.update_one(
            {"id": rfq_id},
            {
                "$set": {
                    "status": "converted",
                    "shipment_id": shipment["id"],
                    "tracking_number": tn,
                    "converted_at": now_iso(),
                    "updated_at": now_iso(),
                }
            },
        )
        rid = cur.get("reseller_id")
        if rid:
            try:
                agency_to = await get_reseller_notification_email(rid)
                if agency_to:
                    url = f"{FRONTEND_URL.rstrip('/')}/shipments/{shipment['id']}"
                    await send_email(
                        to=agency_to,
                        subject=f"SpedPortal · Offerta {cur.get('code', '')} pagata e convertita ({tn})",
                        html=_tpl_rfq_status_update(
                            "Offerta Pagata & Etichetta Emessa",
                            cur.get("code", ""),
                            (
                                f"<p>Il cliente <b>{escape(cur.get('client_company_name', ''))}</b> ha pagato l&apos;offerta "
                                f"e generato automaticamente la spedizione <b>{escape(tn)}</b> "
                                f"({escape(cname)}) a <b>€ {offered_price:.2f}</b>.</p>"
                            ),
                            url,
                            cta="Apri Dettaglio Spedizione →",
                        ),
                    )
            except Exception:
                pass
    except Exception as e:
        logger.warning("Sync RFQ %s dopo dispatch fallita: %s", rfq_id, e)


async def _reserve_prepaid_funds_atomically(
    shipment: dict,
    user_doc: dict,
    reseller_doc: Optional[dict],
) -> Dict[str, Any]:
    rid = shipment.get("reseller_id")
    creator_role = shipment.get("created_by_role", user_doc.get("role", "user"))
    creator_name = shipment.get("user_company_name", user_doc.get("company_name", ""))
    price = round(float(shipment.get("price") or 0.0), 2)
    source = shipment.get("contract_owner", "admin")
    applied_fee = round(float(shipment.get("applied_fee") or 0.0), 2)
    reseller_transport = round(float(shipment.get("reseller_transport_cost") or shipment.get("reseller_cost") or 0.0), 2)
    admin_charge_to_reseller = round(reseller_transport + applied_fee, 2) if source == "admin" else applied_fee

    reserved_user = False
    reserved_reseller = False

    if creator_role == "user" and user_doc.get("billing_type") == "prepaid" and price > 0:
        res_u = await db.users.update_one(
            {"id": user_doc["id"], "credit_balance": {"$gte": price}},
            {"$inc": {"credit_balance": -price}},
        )
        if res_u.modified_count == 0:
            raise HTTPException(402, "Credito insufficiente. Ricarica il tuo saldo prepagato.")
        reserved_user = True
        await db.ledger.insert_one({
            "id": new_id(), "user_id": user_doc["id"], "reseller_id": rid,
            "type": "shipment_charge", "amount": -price,
            "note": f"Prenotazione spedizione {shipment['id'][:8]} ({shipment['carrier_name']})",
            "shipment_id": shipment["id"], "created_at": now_iso(),
        })

    if reseller_doc and reseller_doc.get("billing_type") == "prepaid" and admin_charge_to_reseller > 0:
        res_r = await db.resellers.update_one(
            {"id": rid, "credit_balance": {"$gte": admin_charge_to_reseller}},
            {"$inc": {"credit_balance": -admin_charge_to_reseller}},
        )
        if res_r.modified_count == 0:
            if reserved_user:
                await db.users.update_one({"id": user_doc["id"]}, {"$inc": {"credit_balance": price}})
                await db.ledger.insert_one({
                    "id": new_id(), "user_id": user_doc["id"], "reseller_id": rid,
                    "type": "shipment_refund", "amount": price,
                    "note": f"Storno prenotazione {shipment['id'][:8]}",
                    "shipment_id": shipment["id"], "created_at": now_iso(),
                })
            if creator_role == "reseller_admin":
                raise HTTPException(402, "Credito piattaforma insufficiente. Ricarica il tuo Wallet.")
            raise HTTPException(402, "Servizio temporaneamente sospeso per credito agenzia esaurito.")

        reserved_reseller = True
        await db.users.update_many(
            {"reseller_id": rid, "role": "reseller_admin"},
            {"$inc": {"credit_balance": -admin_charge_to_reseller}},
        )
        origin_tag = f"Sub-cliente {creator_name}" if creator_role == "user" else "Spedizione Reseller"
        fee_note = f" · incl. Comm. Piattaforma €{applied_fee:.2f}" if applied_fee > 0 else ""
        await db.reseller_ledger.insert_one({
            "id": new_id(), "reseller_id": rid, "shipment_id": shipment["id"],
            "created_by_role": creator_role,
            "client_company_name": creator_name if creator_role == "user" else "",
            "type": "shipment_charge" if source == "admin" else "label_fee",
            "amount": -admin_charge_to_reseller,
            "note": f"{origin_tag} · {shipment['id'][:8]} ({shipment['carrier_name']}){fee_note}",
            "created_at": now_iso(),
        })

    return {
        "reserved_user": reserved_user,
        "reserved_reseller": reserved_reseller,
        "user_amount": price,
        "reseller_amount": admin_charge_to_reseller,
    }


async def _rollback_reserved_prepaid_funds(shipment: dict, reservation: Dict[str, Any], reason: str):
    rid = shipment.get("reseller_id")
    if reservation.get("reserved_user") and reservation.get("user_amount", 0) > 0:
        amt = reservation["user_amount"]
        await db.users.update_one({"id": shipment["user_id"]}, {"$inc": {"credit_balance": amt}})
        await db.ledger.insert_one({
            "id": new_id(), "user_id": shipment["user_id"], "reseller_id": rid,
            "type": "shipment_refund", "amount": amt,
            "note": f"Rimborso automatico errore corriere ({reason[:60]})",
            "shipment_id": shipment["id"], "created_at": now_iso(),
        })
    if reservation.get("reserved_reseller") and reservation.get("reseller_amount", 0) > 0 and rid:
        ramt = reservation["reseller_amount"]
        await db.resellers.update_one({"id": rid}, {"$inc": {"credit_balance": ramt}})
        await db.users.update_many({"reseller_id": rid, "role": "reseller_admin"}, {"$inc": {"credit_balance": ramt}})
        await db.reseller_ledger.insert_one({
            "id": new_id(), "reseller_id": rid, "shipment_id": shipment["id"],
            "created_by_role": shipment.get("created_by_role", "user"),
            "client_company_name": shipment.get("user_company_name", "") if shipment.get("created_by_role") == "user" else "",
            "type": "shipment_refund", "amount": ramt,
            "note": f"Rimborso automatico errore corriere ({reason[:60]})",
            "created_at": now_iso(),
        })


def _next_business_day_str() -> str:
    dt = datetime.now(timezone.utc) + timedelta(days=1)
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt.strftime("%Y-%m-%d")


async def _dispatch_shipment_to_carrier(shipment: dict, already_paid_instant: bool = False) -> dict:
    if shipment.get("tracking_number") and shipment.get("status") == "created":
        return shipment

    cid = shipment["carrier_id"]
    code_used = shipment.get("carrier_code_used", "")
    customs_needed = bool((shipment.get("customs") or {}).get("required", False))

    tracking_num = _tracking_number(cid)
    label_b64 = ""
    is_live_shipment = False
    paperless_ok = False
    fallback_paper = customs_needed
    requires_manifest_close = False
    numeric_sender_ref = None
    alphanumeric_sender_ref = None

    etd_docs = shipment.pop("_pending_etd_docs", None) or []
    provider = get_provider(cid)
    s_info = shipment.get("services") or {}
    pickup_pt = shipment.get("pickup_point")
    c_vals = await _get_shipment_carrier_values(shipment)

    if provider and not DEMO_MODE:
        if not provider.is_configured() or not code_used:
            err_txt = f"Credenziali {provider.carrier_name} non configurate"
            if already_paid_instant:
                await db.shipments.update_one(
                    {"id": shipment["id"]},
                    {"$set": {"status": "dispatch_failed", "dispatch_error": err_txt}},
                )
            raise HTTPException(400, err_txt)
        try:
            c_info = shipment.get("customs") or {}
            ship_res = await provider.create_shipment(
                account_number=code_used,
                sender=shipment["sender"],
                recipient=shipment["recipient"],
                parcels=shipment["parcels"],
                service_type=shipment.get("service_type") or "",
                parcel_type=shipment.get("parcel_type", "pacco"),
                goods_description=shipment.get("goods_description", ""),
                customs_required=customs_needed,
                incoterms=c_info.get("incoterms", "DAP"),
                customs_value=float(c_info.get("customs_value") or 0.0),
                customs_currency=c_info.get("customs_currency", "EUR"),
                hs_code=c_info.get("hs_code", ""),
                etd_docs=etd_docs,
                insured_value=float(s_info.get("insurance_value") or 0.0) if s_info.get("insurance") else 0.0,
                saturday_delivery=bool(s_info.get("saturday_delivery", False)),
                residential_delivery=bool(s_info.get("residential_delivery", False)),
                cod_amount=float(s_info.get("cod_amount") or 0.0) if s_info.get("cod") else 0.0,
                pickup_point=pickup_pt,
                carrier_values=c_vals,
            )
            if ship_res.get("tracking_number"):
                tracking_num = ship_res["tracking_number"]
            label_b64 = ship_res.get("label_pdf_base64", "")
            is_live_shipment = True
            paperless_ok = bool(ship_res.get("paperless_ok", False))
            fallback_paper = bool(ship_res.get("fallback_paper", False))
            requires_manifest_close = bool(ship_res.get("requires_manifest_close", False))
            numeric_sender_ref = ship_res.get("numeric_sender_reference")
            alphanumeric_sender_ref = ship_res.get("alphanumeric_sender_reference")
        except Exception as e:
            logger.exception("Errore creazione spedizione %s: %s", provider.carrier_name, e)
            err_msg = str(e)
            if already_paid_instant:
                await db.shipments.update_one(
                    {"id": shipment["id"]},
                    {"$set": {"status": "dispatch_failed", "dispatch_error": err_msg}},
                )
            raise HTTPException(502, err_msg)

    if cid == "gls":
        requires_manifest_close = True
    elif cid == "brt" and DEMO_MODE:
        requires_manifest_close = not bool((c_vals or {}).get("autoconfirm", False))

    customs_saved = dict(shipment.get("customs") or {})
    customs_saved["paperless_ok"] = paperless_ok
    customs_saved["fallback_paper"] = fallback_paper

    events = [
        {
            "ts": now_iso(),
            "code": "created",
            "label": "Spedizione creata / Etichetta generata" + (f" · Punto ritiro: {pickup_pt.get('name')}" if pickup_pt else ""),
            "location": (shipment.get("sender") or {}).get("city", ""),
        }
    ]

    pickup_doc = None
    if s_info.get("pickup_requested"):
        pk_date = (s_info.get("pickup_date") or "").strip() or _next_business_day_str()
        pk_ready = (s_info.get("pickup_ready_time") or "10:00").strip()
        pk_close = (s_info.get("pickup_close_time") or "18:00").strip()
        pk_remarks = (s_info.get("pickup_remarks") or "").strip()
        total_weight = sum(float(p.get("weight", 1)) for p in (shipment.get("parcels") or []))
        pkg_count = len(shipment.get("parcels") or []) or 1

        if not DEMO_MODE and provider and is_live_shipment and provider.is_configured():
            try:
                pk_kwargs: Dict[str, Any] = {
                    "account_number": code_used,
                    "sender": shipment["sender"],
                    "recipient_country": (shipment.get("recipient") or {}).get("country", "IT"),
                    "tracking_number": tracking_num,
                    "package_count": pkg_count,
                    "total_weight": total_weight,
                    "pickup_date": pk_date,
                    "ready_time": pk_ready,
                    "close_time": pk_close,
                    "remarks": pk_remarks,
                }
                if cid in ("dhl", "brt", "poste"):
                    pk_kwargs["carrier_values"] = c_vals
                pk_res = await provider.schedule_pickup(**pk_kwargs)
                pickup_doc = {
                    "status": "scheduled",
                    "confirmation_code": pk_res["confirmation_code"],
                    "location": pk_res.get("location", ""),
                    "scheduled_date": pk_date,
                    "ready_time": pk_ready,
                    "close_time": pk_close,
                    "remarks": pk_remarks,
                    "created_at": now_iso(),
                }
                events.append({
                    "ts": now_iso(),
                    "code": "pickup_scheduled",
                    "label": f"Ritiro automatico prenotato per il {pk_date} ({pk_ready}-{pk_close}) · Cod. {pickup_doc['confirmation_code']}",
                    "location": (shipment.get("sender") or {}).get("city", ""),
                })
            except Exception as pk_err:
                logger.warning("Prenotazione ritiro automatico non riuscita (%s): %s", tracking_num, pk_err)
                events.append({
                    "ts": now_iso(),
                    "code": "pickup_warning",
                    "label": f"Etichetta creata, ma prenotazione ritiro automatico non riuscita: {pk_err}",
                    "location": (shipment.get("sender") or {}).get("city", ""),
                })
        else:
            pickup_doc = {
                "status": "scheduled",
                "confirmation_code": f"PK{random.randint(100000, 999999)}",
                "location": "",
                "scheduled_date": pk_date,
                "ready_time": pk_ready,
                "close_time": pk_close,
                "remarks": pk_remarks,
                "created_at": now_iso(),
            }
            events.append({
                "ts": now_iso(),
                "code": "pickup_scheduled",
                "label": f"Ritiro prenotato per il {pk_date} ({pk_ready}-{pk_close}) · Cod. {pickup_doc['confirmation_code']}",
                "location": (shipment.get("sender") or {}).get("city", ""),
            })

    updates: Dict[str, Any] = {
        "tracking_number": tracking_num,
        "label_pdf_base64": label_b64,
        "is_live": is_live_shipment,
        "requires_manifest_close": requires_manifest_close,
        "customs": customs_saved,
        "status": "created",
        "dispatch_error": "",
        "tracking_events": events,
    }
    if numeric_sender_ref is not None:
        updates["numeric_sender_reference"] = numeric_sender_ref
    if alphanumeric_sender_ref is not None:
        updates["alphanumeric_sender_reference"] = alphanumeric_sender_ref
    if pickup_doc:
        updates["pickup"] = pickup_doc

    await db.shipments.update_one(
        {"id": shipment["id"]},
        {"$set": updates, "$unset": {"_pending_etd_docs": ""}},
    )
    shipment.update(updates)
    return shipment


def _effective_user_billing_mode(user: dict, reseller_doc: Optional[dict]) -> str:
    if user.get("role") == "super_admin":
        return "postpaid"
    if user.get("role") == "reseller_admin":
        return (reseller_doc or {}).get("billing_type") or user.get("billing_type") or "prepaid"
    return user.get("billing_type") or "instant"


@api_router.post("/shipments")
async def create_shipment(inp: CreateShipmentInput, user=Depends(require_approved)):
    await _ensure_ship_core_enabled(user)
    idem_key = (inp.idempotency_key or "").strip()
    if idem_key:
        existing_ship = await db.shipments.find_one(
            {"user_id": user["id"], "idempotency_key": idem_key},
            {"_id": 0, "label_pdf_base64": 0, "_pending_etd_docs": 0, "customs_docs_files": 0},
        )
        if existing_ship:
            if existing_ship.get("status") == "awaiting_payment" and existing_ship.get("checkout_url"):
                return {
                    "requires_payment": True,
                    "checkout_url": existing_ship["checkout_url"],
                    "session_id": existing_ship.get("stripe_session_id", ""),
                    "shipment": _sanitize_shipment_for_role(existing_ship, user.get("role", "user")),
                }
            return _sanitize_shipment_for_role(existing_ship, user.get("role", "user"))

    effective_quote = inp.quote.model_copy(deep=True)
    if inp.is_alternative:
        effective_quote.parcel_type = "pacco"
        effective_quote.services.saturday_delivery = False
        effective_quote.services.cod = False
        effective_quote.services.cod_amount = 0
        effective_quote.services.insurance = False
        effective_quote.services.insurance_value = 0
        effective_quote.services.neutral_delivery = False

    full_quotes = await _compute_quotes_internal(effective_quote, user)
    if (full_quotes.get("routing_meta") or {}).get("blocked_for_rfq"):
        raise HTTPException(
            400,
            "Per questa spedizione è prevista una quotazione dedicata da parte della tua agenzia."
            if user.get("role") == "user"
            else (
                full_quotes["routing_meta"].get("block_reason")
                or "Questa spedizione richiede una quotazione dedicata da parte dell'agenzia."
            ),
        )

    all_candidates = full_quotes["quotes"] + full_quotes["alternative_quotes"]
    matching = [q for q in all_candidates if q["carrier_id"] == inp.carrier_id]
    chosen = None
    if inp.service_type:
        chosen = next((q for q in matching if q.get("service_type") == inp.service_type), None)
    if not chosen and matching:
        chosen = matching[0]
    if not chosen:
        raise HTTPException(400, "Servizio corriere non disponibile o non più quotabile per questa tratta")

    zone_info = _zone_of(effective_quote.sender, effective_quote.recipient)
    route_key = _classify_route_key(effective_quote.sender.country, effective_quote.recipient.country)
    options = await _resolve_tenant_carrier_options(user, zone_info["macro"], route_key)
    opt = options.get(inp.carrier_id)
    if not opt:
        raise HTTPException(400, "Configurazione corriere non trovata")

    source = opt["owner"]
    code_used = opt["code"]
    applied_fee = round(float(chosen.get("platform_fee") or 0.0), 2)

    carrier_cost = chosen["carrier_cost"]
    reseller_transport_cost = chosen["reseller_transport_cost"]
    reseller_cost = chosen["reseller_cost"]
    price = chosen["price"]

    rid = user.get("reseller_id")
    reseller_doc = await db.resellers.find_one({"id": rid}) if rid else None
    billing_mode = _effective_user_billing_mode(user, reseller_doc)

    etd_docs = []
    customs_docs_files: Dict[str, Any] = {}
    if full_quotes["is_extra_eu"]:
        if effective_quote.customs.proforma_base64:
            etd_docs.append({
                "doc_type": "PRO_FORMA_INVOICE",
                "content_type": "application/pdf",
                "base64": effective_quote.customs.proforma_base64,
            })
            customs_docs_files["proforma"] = {
                "filename": effective_quote.customs.proforma_name or "proforma.pdf",
                "base64": effective_quote.customs.proforma_base64,
            }
        if effective_quote.customs.dae_base64:
            etd_docs.append({
                "doc_type": "OTHER",
                "content_type": "application/pdf",
                "base64": effective_quote.customs.dae_base64,
            })
            customs_docs_files["dae"] = {
                "filename": effective_quote.customs.dae_name or "dae.pdf",
                "base64": effective_quote.customs.dae_base64,
            }
        if effective_quote.customs.dual_use_base64:
            etd_docs.append({
                "doc_type": "OTHER",
                "content_type": "application/pdf",
                "base64": effective_quote.customs.dual_use_base64,
            })
            customs_docs_files["dual_use"] = {
                "filename": effective_quote.customs.dual_use_name or "dual_use.pdf",
                "base64": effective_quote.customs.dual_use_base64,
            }

    customs_saved = effective_quote.customs.model_dump(exclude={"proforma_base64", "dae_base64", "dual_use_base64"})
    customs_saved["required"] = full_quotes["is_extra_eu"]
    customs_saved["has_proforma"] = "proforma" in customs_docs_files
    customs_saved["has_dae"] = "dae" in customs_docs_files
    customs_saved["has_dual_use"] = "dual_use" in customs_docs_files

    creator_role = user.get("role", "user")
    creator_name = user.get("company_name", "")

    shipment = {
        "id": new_id(),
        "source_channel": "portal",
        "store_order_id": (inp.store_order_id or "").strip() or None,
        "idempotency_key": idem_key or None,
        "user_id": user["id"],
        "user_company_name": creator_name,
        "created_by_role": creator_role,
        "reseller_id": rid,
        "on_master_codes": (source == "admin"),
        "contract_owner": source,
        "carrier_code_used": code_used,
        "applied_fee": applied_fee,
        "is_live": False,
        "tracking_number": "",
        "carrier_id": inp.carrier_id,
        "carrier_name": chosen["carrier_name"],
        "service_type": chosen.get("service_type", ""),
        "label_pdf_base64": "",
        "sender": effective_quote.sender.model_dump(),
        "recipient": effective_quote.recipient.model_dump(),
        "pickup_point": effective_quote.pickup_point.model_dump() if effective_quote.pickup_point else None,
        "shipment_category": effective_quote.shipment_category,
        "parcel_type": effective_quote.parcel_type,
        "parcels": [p.model_dump() for p in effective_quote.parcels],
        "goods_description": effective_quote.goods_description,
        "customs": customs_saved,
        "customs_docs_files": customs_docs_files,
        "services": effective_quote.services.model_dump(),
        "billed_weight": chosen["billed_weight"],
        "volumetric_divisor": chosen.get("volumetric_divisor", 5000),
        "pricing_mode": chosen.get("pricing_mode", "markup"),
        "pricing_source": chosen.get("pricing_source", "markup"),
        "zone": chosen["zone"],
        "carrier_cost": carrier_cost,
        "admin_markup_percent": chosen["admin_markup_percent"],
        "admin_surcharge_markup_percent": chosen.get("admin_surcharge_markup_percent", 0.0),
        "reseller_base_freight": chosen["reseller_base_freight"],
        "reseller_surcharges_total": chosen["reseller_surcharges_total"],
        "reseller_surcharge_items": chosen["reseller_surcharge_items"],
        "reseller_transport_cost": reseller_transport_cost,
        "platform_fee": applied_fee,
        "reseller_cost": reseller_cost,
        "reseller_markup_percent": chosen["reseller_markup_percent"],
        "reseller_surcharge_markup_percent": chosen.get("reseller_surcharge_markup_percent", 0.0),
        "cost": reseller_cost,
        "price": price,
        "payment_mode": billing_mode,
        "status": "awaiting_payment",
        "tracking_events": [],
        "_pending_etd_docs": etd_docs,
        "created_at": now_iso(),
    }
    await db.shipments.insert_one(shipment)

    if billing_mode == "instant":
        if not stripe.api_key:
            raise HTTPException(400, "Gateway di pagamento istantaneo (Stripe) non configurato su Render")
        origin = FRONTEND_URL.rstrip("/")
        success_url = f"{origin}/payment/success?session_id={{CHECKOUT_SESSION_ID}}"
        cancel_url = f"{origin}/payment/cancel"
        try:
            session = stripe.checkout.Session.create(
                mode="payment",
                line_items=[{
                    "price_data": {
                        "currency": "eur",
                        "product_data": {
                            "name": f"Spedizione {chosen['carrier_name']} ({effective_quote.sender.city} → {effective_quote.recipient.city})",
                        },
                        "unit_amount": int(round(price * 100)),
                    },
                    "quantity": 1,
                }],
                success_url=success_url,
                cancel_url=cancel_url,
                metadata={
                    "kind": "shipment_instant",
                    "shipment_id": shipment["id"],
                    "user_id": user["id"],
                    "amount": str(price),
                },
            )
        except Exception as e:
            logger.exception("Errore creazione sessione Stripe: %s", e)
            raise HTTPException(500, "Errore durante l'inizializzazione del pagamento")

        await db.shipments.update_one(
            {"id": shipment["id"]},
            {"$set": {"stripe_session_id": session.id, "checkout_url": session.url}},
        )
        await db.payment_transactions.insert_one({
            "session_id": session.id,
            "kind": "shipment_instant",
            "shipment_id": shipment["id"],
            "user_id": user["id"],
            "reseller_id": rid,
            "amount": price,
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

    reservation = await _reserve_prepaid_funds_atomically(shipment, user, reseller_doc)
    try:
        shipment = await _dispatch_shipment_to_carrier(shipment, already_paid_instant=False)
        await _sync_store_order_after_dispatch(shipment)
    except HTTPException as exc:
        await _rollback_reserved_prepaid_funds(shipment, reservation, exc.detail)
        await db.shipments.update_one({"id": shipment["id"]}, {"$set": {"status": "failed"}})
        raise

    shipment.pop("_id", None)
    shipment.pop("label_pdf_base64", None)
    shipment.pop("customs_docs_files", None)
    return _sanitize_shipment_for_role(shipment, creator_role)


@api_router.get("/shipments/{sid}/customs-doc/{doc_kind}")
async def download_shipment_customs_doc(sid: str, doc_kind: str, user=Depends(require_approved)):
    if doc_kind not in ("proforma", "dae", "dual_use"):
        raise HTTPException(400, "Tipo documento non valido")
    q = tenant_filter(user, {"id": sid})
    s = await db.shipments.find_one(q, {"_id": 0, "customs_docs_files": 1, "tracking_number": 1})
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    doc_entry = ((s.get("customs_docs_files") or {}).get(doc_kind))
    if not doc_entry or not doc_entry.get("base64"):
        raise HTTPException(404, "Documento doganale non presente in archivio")
    raw_b64 = doc_entry["base64"].split(",", 1)[-1]
    pdf_bytes = base64.b64decode(raw_b64)
    filename = doc_entry.get("filename") or f"{doc_kind}-{s.get('tracking_number', sid[:8])}.pdf"
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@api_router.post("/shipments/{sid}/retry-dispatch")
async def retry_failed_dispatch(sid: str, user=Depends(require_approved)):
    q = tenant_filter(user, {"id": sid})
    ship = await db.shipments.find_one(q)
    if not ship:
        raise HTTPException(404, "Spedizione non trovata")
    if ship.get("status") not in ("dispatch_failed", "paid_dispatch_pending"):
        raise HTTPException(400, "La spedizione non è in stato di attesa emissione")

    rid = ship.get("reseller_id")
    reseller_doc = await db.resellers.find_one({"id": rid}) if rid else None
    owner = await db.users.find_one({"id": ship["user_id"]})
    reservation = await _reserve_prepaid_funds_atomically(ship, owner or user, reseller_doc)
    try:
        ship = await _dispatch_shipment_to_carrier(ship, already_paid_instant=True)
        await _issue_single_shipment_invoice(ship)
        await _sync_store_order_after_dispatch(ship)
        await _sync_rfq_after_dispatch(ship)
    except HTTPException as exc:
        await _rollback_reserved_prepaid_funds(ship, reservation, exc.detail)
        raise

    ship.pop("_id", None)
    ship.pop("label_pdf_base64", None)
    ship.pop("customs_docs_files", None)
    return _sanitize_shipment_for_role(ship, user.get("role", "user"))


def _sanitize_shipment_for_role(s: dict, role: str) -> dict:
    if role == "user":
        for secret_k in (
            "cost", "carrier_cost", "reseller_cost", "reseller_transport_cost",
            "platform_fee", "applied_fee",
            "reseller_base_freight", "reseller_surcharges_total", "reseller_surcharge_items",
            "admin_markup_percent", "admin_surcharge_markup_percent",
            "reseller_markup_percent", "reseller_surcharge_markup_percent",
        ):
            s.pop(secret_k, None)
    return s


async def _sync_live_tracking(s: dict, force: bool = False) -> dict:
    skip_statuses = ("cancelled", "awaiting_payment", "dispatch_failed", "paid_dispatch_pending", "failed")
    if not force:
        skip_statuses = skip_statuses + ("delivered",)
    if s.get("status") in skip_statuses:
        return s

    provider = get_provider(s.get("carrier_id", ""))
    if DEMO_MODE or not provider or not provider.is_configured():
        if DEMO_MODE and not s.get("is_live") and s.get("source_channel") != "imported":
            s["status"] = _simulate_status(s)
        return s

    cid = s.get("carrier_id")
    if cid in ("gls", "dhl", "brt", "poste"):
        c_vals = await _get_shipment_carrier_values(s)
        live = await provider.track_shipment(s.get("tracking_number", ""), carrier_values=c_vals)
    else:
        live = await provider.track_shipment(s.get("tracking_number", ""))

    if live:
        updates: Dict[str, Any] = {
            "status": live["status"],
            "tracking_last_sync": now_iso(),
        }
        if live.get("events"):
            updates["tracking_events"] = live["events"]
        if live.get("estimated_delivery"):
            updates["estimated_delivery"] = live["estimated_delivery"]
        if live.get("actual_delivery"):
            updates["actual_delivery"] = live["actual_delivery"]
        if live.get("signed_by"):
            updates["signed_by"] = live["signed_by"]
        if live.get("carrier_shipment_id"):
            updates["carrier_shipment_id"] = live["carrier_shipment_id"]
        if live.get("return_tracking_number"):
            updates["return_tracking_number"] = live["return_tracking_number"]
        await db.shipments.update_one({"id": s["id"]}, {"$set": updates})
        s.update(updates)
    return s


@api_router.get("/shipments")
async def list_shipments(user=Depends(require_approved)):
    q = tenant_filter(user, {"status": {"$nin": ["awaiting_payment", "failed"]}})
    proj = {"_id": 0, "label_pdf_base64": 0, "_pending_etd_docs": 0, "customs_docs_files": 0}
    if user.get("role") == "user":
        proj.update({
            "cost": 0, "carrier_cost": 0, "reseller_cost": 0, "reseller_transport_cost": 0,
            "platform_fee": 0, "applied_fee": 0,
            "reseller_base_freight": 0, "reseller_surcharges_total": 0, "reseller_surcharge_items": 0,
            "admin_markup_percent": 0, "admin_surcharge_markup_percent": 0,
            "reseller_markup_percent": 0, "reseller_surcharge_markup_percent": 0,
        })
    ships = await db.shipments.find(q, proj).sort("created_at", -1).to_list(1000)

    user_ids = list({s.get("user_id") for s in ships if s.get("user_id")})
    users_info: Dict[str, Dict[str, Any]] = {}
    if user_ids:
        u_docs = await db.users.find({"id": {"$in": user_ids}}, {"_id": 0, "id": 1, "role": 1, "company_name": 1}).to_list(1000)
        users_info = {u["id"]: u for u in u_docs}

    for s in ships:
        u_rec = users_info.get(s.get("user_id"))
        if u_rec:
            s["created_by_role"] = u_rec.get("role", s.get("created_by_role", "user"))
            if not s.get("user_company_name"):
                s["user_company_name"] = u_rec.get("company_name", "")
        if DEMO_MODE and s.get("status") not in ("cancelled", "dispatch_failed", "paid_dispatch_pending") and not s.get("is_live") and s.get("source_channel") != "imported":
            s["status"] = _simulate_status(s)
    return ships


@api_router.post("/shipments/imported/delete-bulk")
async def delete_imported_shipments_bulk(inp: BulkDeleteImportedInput, user=Depends(require_admin)):
    clean_ids = list({str(x).strip() for x in (inp.shipment_ids or []) if str(x).strip()})
    if not clean_ids:
        raise HTTPException(400, "Nessuna spedizione selezionata")

    q = tenant_filter(user, {"id": {"$in": clean_ids}, "source_channel": "imported"})
    matched_docs = await db.shipments.find(q, {"_id": 0, "id": 1}).to_list(5000)
    matched_ids = [d["id"] for d in matched_docs]
    if not matched_ids:
        raise HTTPException(404, "Nessuna spedizione importata eliminabile trovata")

    del_ships = await db.shipments.delete_many({"id": {"$in": matched_ids}})
    del_alerts = await db.ct_alerts.delete_many({"shipment_id": {"$in": matched_ids}})
    await db.shipments.update_many(
        {"return_shipment_id": {"$in": matched_ids}},
        {"$unset": {"return_shipment_id": ""}},
    )
    await db.ct_alerts.update_many(
        {"return_shipment_id": {"$in": matched_ids}},
        {"$unset": {"return_shipment_id": ""}},
    )
    return {
        "ok": True,
        "deleted_shipments": del_ships.deleted_count,
        "deleted_alerts": del_alerts.deleted_count,
    }


@api_router.delete("/shipments/{sid}")
async def delete_imported_shipment(sid: str, user=Depends(require_admin)):
    q = tenant_filter(user, {"id": sid})
    s = await db.shipments.find_one(q, {"_id": 0, "id": 1, "source_channel": 1})
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    if s.get("source_channel") != "imported":
        raise HTTPException(400, "Solo le spedizioni importate possono essere eliminate definitivamente")

    await db.shipments.delete_one({"id": sid})
    del_alerts = await db.ct_alerts.delete_many({"shipment_id": sid})
    await db.shipments.update_many({"return_shipment_id": sid}, {"$unset": {"return_shipment_id": ""}})
    await db.ct_alerts.update_many({"return_shipment_id": sid}, {"$unset": {"return_shipment_id": ""}})
    return {"ok": True, "deleted_shipments": 1, "deleted_alerts": del_alerts.deleted_count}


@api_router.get("/shipments/{sid}")
async def get_shipment(sid: str, user=Depends(require_approved)):
    q = tenant_filter(user, {"id": sid})
    proj = {"_id": 0, "label_pdf_base64": 0, "_pending_etd_docs": 0, "customs_docs_files": 0}
    s = await db.shipments.find_one(q, proj)
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    u_rec = await db.users.find_one({"id": s.get("user_id")}, {"_id": 0, "role": 1, "company_name": 1})
    if u_rec:
        s["created_by_role"] = u_rec.get("role", s.get("created_by_role", "user"))
        if not s.get("user_company_name"):
            s["user_company_name"] = u_rec.get("company_name", "")
    s = await _sync_live_tracking(s)
    return _sanitize_shipment_for_role(s, user.get("role", "user"))


@api_router.post("/shipments/{sid}/track/refresh")
async def refresh_shipment_tracking(sid: str, user=Depends(require_approved)):
    q = tenant_filter(user, {"id": sid})
    proj = {"_id": 0, "label_pdf_base64": 0, "_pending_etd_docs": 0, "customs_docs_files": 0}
    s = await db.shipments.find_one(q, proj)
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    s = await _sync_live_tracking(s, force=True)
    return _sanitize_shipment_for_role(s, user.get("role", "user"))


@api_router.post("/shipments/{sid}/pickup")
async def book_shipment_pickup(sid: str, inp: PickupRequestInput, user=Depends(require_approved)):
    q = tenant_filter(user, {"id": sid})
    s = await db.shipments.find_one(q, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    if s.get("source_channel") == "imported":
        raise HTTPException(400, "Impossibile prenotare un ritiro per una spedizione importata da sistema esterno")

    current_status = (
        _simulate_status(s)
        if (DEMO_MODE and not s.get("is_live") and s.get("status") != "cancelled")
        else s.get("status")
    )
    if current_status == "cancelled":
        raise HTTPException(400, "Impossibile prenotare un ritiro per una spedizione annullata")
    if s.get("pickup", {}).get("status") == "scheduled":
        raise HTTPException(400, "Esiste già un ritiro attivo per questa spedizione")

    total_weight = sum(float(p.get("weight", 1)) for p in (s.get("parcels") or []))
    pkg_count = len(s.get("parcels") or []) or 1
    cid = s.get("carrier_id", "")
    provider = get_provider(cid)

    if not DEMO_MODE and provider and s.get("is_live") and provider.is_configured():
        try:
            pk_kwargs: Dict[str, Any] = {
                "account_number": s.get("carrier_code_used", ""),
                "sender": s.get("sender") or {},
                "recipient_country": (s.get("recipient") or {}).get("country", "IT"),
                "tracking_number": s.get("tracking_number", ""),
                "package_count": pkg_count,
                "total_weight": total_weight,
                "pickup_date": inp.pickup_date,
                "ready_time": inp.ready_time,
                "close_time": inp.close_time,
                "remarks": inp.remarks or "",
            }
            if cid in ("dhl", "brt", "poste"):
                pk_kwargs["carrier_values"] = await _get_shipment_carrier_values(s)
            pk = await provider.schedule_pickup(**pk_kwargs)
            pickup_doc = {
                "status": "scheduled",
                "confirmation_code": pk["confirmation_code"],
                "location": pk.get("location", ""),
                "scheduled_date": inp.pickup_date,
                "ready_time": inp.ready_time,
                "close_time": inp.close_time,
                "remarks": inp.remarks or "",
                "created_at": now_iso(),
            }
        except Exception as e:
            raise HTTPException(502, str(e))
    else:
        pickup_doc = {
            "status": "scheduled",
            "confirmation_code": f"PK{random.randint(100000, 999999)}",
            "location": "",
            "scheduled_date": inp.pickup_date,
            "ready_time": inp.ready_time,
            "close_time": inp.close_time,
            "remarks": inp.remarks or "",
            "created_at": now_iso(),
        }

    ev = {
        "ts": now_iso(),
        "code": "pickup_scheduled",
        "label": f"Ritiro prenotato per il {inp.pickup_date} ({inp.ready_time}-{inp.close_time}) · Cod. {pickup_doc['confirmation_code']}",
        "location": (s.get("sender") or {}).get("city", ""),
    }
    await db.shipments.update_one(
        {"id": sid},
        {"$set": {"pickup": pickup_doc}, "$push": {"tracking_events": ev}},
    )
    updated = await db.shipments.find_one({"id": sid}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    return _sanitize_shipment_for_role(updated, user.get("role", "user"))


@api_router.post("/shipments/{sid}/pickup/cancel")
async def cancel_shipment_pickup(sid: str, user=Depends(require_approved)):
    q = tenant_filter(user, {"id": sid})
    s = await db.shipments.find_one(q, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    if not s:
        raise HTTPException(404, "Spedizione non trovata")

    pk = s.get("pickup") or {}
    if pk.get("status") != "scheduled":
        raise HTTPException(400, "Nessun ritiro attivo da annullare")

    cid = s.get("carrier_id", "")
    provider = get_provider(cid)
    if not DEMO_MODE and provider and s.get("is_live") and provider.is_configured():
        try:
            cp_kwargs: Dict[str, Any] = {
                "account_number": s.get("carrier_code_used", ""),
                "confirmation_code": pk.get("confirmation_code", ""),
                "scheduled_date": pk.get("scheduled_date", ""),
                "location": pk.get("location", ""),
            }
            if cid in ("dhl", "brt", "poste"):
                cp_kwargs["carrier_values"] = await _get_shipment_carrier_values(s)
            await provider.cancel_pickup(**cp_kwargs)
        except Exception as e:
            raise HTTPException(502, str(e))

    ev = {
        "ts": now_iso(),
        "code": "pickup_cancelled",
        "label": f"Ritiro {pk.get('confirmation_code', '')} annullato",
        "location": (s.get("sender") or {}).get("city", ""),
    }
    await db.shipments.update_one(
        {"id": sid},
        {
            "$set": {"pickup.status": "cancelled", "pickup.cancelled_at": now_iso()},
            "$push": {"tracking_events": ev},
        },
    )
    updated = await db.shipments.find_one({"id": sid}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    return _sanitize_shipment_for_role(updated, user.get("role", "user"))


@api_router.post("/shipments/{sid}/cancel")
async def cancel_shipment(sid: str, user=Depends(require_approved)):
    q = tenant_filter(user, {"id": sid})
    s = await db.shipments.find_one(q, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    if s.get("source_channel") == "imported":
        raise HTTPException(400, "Impossibile annullare una spedizione importata da sistema esterno")

    current_status = (
        _simulate_status(s)
        if (DEMO_MODE and not s.get("is_live") and s.get("status") != "cancelled")
        else s.get("status")
    )
    if current_status == "cancelled":
        raise HTTPException(400, "Spedizione già annullata")
    if current_status != "created":
        raise HTTPException(400, "Impossibile annullare: la spedizione è già stata affidata al corriere")

    cancel_warning = None
    provider = get_provider(s.get("carrier_id", ""))
    if not DEMO_MODE and provider and s.get("is_live") and provider.is_configured():
        account_num = s.get("carrier_code_used", "")
        sender_country = (s.get("sender") or {}).get("country", "IT")
        c_vals = await _get_shipment_carrier_values(s)
        try:
            cancel_kwargs: Dict[str, Any] = {
                "account_number": account_num,
                "tracking_number": s.get("tracking_number", ""),
                "sender_country_code": sender_country,
                "carrier_values": c_vals,
            }
            if s.get("carrier_id") == "brt":
                if s.get("numeric_sender_reference"):
                    cancel_kwargs["numeric_sender_reference"] = s["numeric_sender_reference"]
                if s.get("alphanumeric_sender_reference"):
                    cancel_kwargs["alphanumeric_sender_reference"] = s["alphanumeric_sender_reference"]
            cancel_res = await provider.cancel_shipment(**cancel_kwargs)
            if isinstance(cancel_res, dict) and cancel_res.get("warning_notice"):
                cancel_warning = cancel_res["warning_notice"]
        except Exception as e:
            raise HTTPException(502, str(e))

    actor_role = user.get("role", "user")
    actor_label = (
        "Annullata dall'Agenzia (Reseller)"
        if actor_role == "reseller_admin"
        else ("Annullata dall'Amministratore" if actor_role == "super_admin" else "Annullata dal Cliente")
    )

    cancel_event = {
        "ts": now_iso(),
        "code": "cancelled",
        "label": f"Spedizione annullata prima del ritiro · {actor_label}" + (f" · {cancel_warning}" if cancel_warning else ""),
        "location": (s.get("sender") or {}).get("city", ""),
    }

    set_doc: Dict[str, Any] = {
        "status": "cancelled",
        "requires_manifest_close": False,
        "cancelled_at": now_iso(),
        "cancelled_by_role": actor_role,
        "cancelled_by_name": user.get("company_name", ""),
    }
    if cancel_warning:
        set_doc["cancel_warning"] = cancel_warning

    lock_res = await db.shipments.update_one(
        {"id": sid, "status": {"$ne": "cancelled"}},
        {
            "$set": set_doc,
            "$push": {"tracking_events": cancel_event},
        },
    )
    if lock_res.modified_count == 0:
        raise HTTPException(400, "Spedizione già annullata")

    owner_user = await db.users.find_one({"id": s["user_id"]})
    refund_amount = round(float(s.get("price") or 0.0), 2)

    if owner_user and owner_user.get("role") == "user" and refund_amount > 0:
        if owner_user.get("billing_type") == "prepaid":
            await db.users.update_one({"id": s["user_id"]}, {"$inc": {"credit_balance": refund_amount}})
            await db.ledger.insert_one({
                "id": new_id(), "user_id": s["user_id"], "reseller_id": s.get("reseller_id"),
                "type": "shipment_refund", "amount": refund_amount,
                "note": f"Rimborso annullamento {s.get('tracking_number', '')} ({actor_label})",
                "shipment_id": sid, "created_at": now_iso(),
            })
        elif s.get("payment_mode") == "instant" and s.get("stripe_session_id") and stripe.api_key:
            try:
                sess = stripe.checkout.Session.retrieve(s["stripe_session_id"])
                if getattr(sess, "payment_intent", None):
                    stripe.Refund.create(payment_intent=sess.payment_intent)
                    await db.shipments.update_one({"id": sid}, {"$set": {"stripe_refunded": True}})
            except Exception as e:
                logger.exception("Errore rimborso Stripe su annullamento %s: %s", sid, e)

    rid = s.get("reseller_id")
    reseller_doc = await db.resellers.find_one({"id": rid}) if rid else None
    if reseller_doc and reseller_doc.get("billing_type") == "prepaid":
        owner_contract = s.get("contract_owner", "admin" if s.get("on_master_codes", True) else "reseller")
        res_transport = float(s.get("reseller_transport_cost") or s.get("reseller_cost") or 0.0)
        fee_paid = float(s.get("applied_fee") or 0.0)
        res_refund = round(res_transport + fee_paid, 2) if owner_contract == "admin" else fee_paid
        if res_refund > 0:
            await db.resellers.update_one({"id": rid}, {"$inc": {"credit_balance": res_refund}})
            await db.users.update_many({"reseller_id": rid, "role": "reseller_admin"}, {"$inc": {"credit_balance": res_refund}})
            await db.reseller_ledger.insert_one({
                "id": new_id(), "reseller_id": rid, "shipment_id": sid,
                "created_by_role": s.get("created_by_role", "user"),
                "client_company_name": s.get("user_company_name", "") if s.get("created_by_role") == "user" else "",
                "type": "shipment_refund", "amount": res_refund,
                "note": f"Rimborso annullamento {s.get('tracking_number', '')}",
                "created_at": now_iso(),
            })

    updated = await db.shipments.find_one({"id": sid}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    return _sanitize_shipment_for_role(updated, user.get("role", "user"))


def _simulate_status(s: dict) -> str:
    if s.get("status") in ("cancelled", "awaiting_payment", "dispatch_failed", "paid_dispatch_pending", "failed"):
        return s["status"]
    try:
        created = datetime.fromisoformat(s["created_at"])
    except Exception:
        return "created"
    age_min = (datetime.now(timezone.utc) - created).total_seconds() / 60.0
    seed = int(hashlib.md5(s["id"].encode()).hexdigest()[:2], 16) % 4
    if s.get("customs", {}).get("required") and 5 < age_min < 60 and seed == 0:
        return "in_customs"
    if age_min < 2:
        return "created"
    if age_min < 15:
        return "in_transit"
    if age_min < 60:
        return "out_for_delivery" if seed >= 2 else "in_transit"
    return "delivered"

@api_router.get("/shipments/{sid}/label")
async def download_label(sid: str, user=Depends(require_approved)):
    q = tenant_filter(user, {"id": sid})
    s = await db.shipments.find_one(q, {"_id": 0, "customs_docs_files": 0})
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    if s.get("source_channel") == "imported":
        raise HTTPException(400, "Spedizione importata da sistema esterno: etichetta PDF non disponibile")

    if s.get("label_pdf_base64"):
        pdf_bytes = base64.b64decode(s["label_pdf_base64"])
        return StreamingResponse(
            io.BytesIO(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=label-{s['tracking_number']}.pdf"},
        )

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A6)
    w, h = A6
    c.setFillColor(rl_colors.HexColor("#0F172A"))
    c.rect(0, h - 20 * mm, w, 20 * mm, fill=1, stroke=0)
    c.setFillColor(rl_colors.white)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(6 * mm, h - 12 * mm, f"{s['carrier_name']}")
    c.setFont("Helvetica", 9)
    c.drawRightString(w - 6 * mm, h - 12 * mm, s["tracking_number"])
    c.setFillColor(rl_colors.black)
    y = h - 30 * mm
    c.setFont("Helvetica-Bold", 8); c.drawString(6 * mm, y, "MITTENTE"); y -= 4 * mm
    c.setFont("Helvetica", 9)
    for line in [s["sender"]["company_name"], s["sender"]["address"],
                 f"{s['sender']['postal_code']} {s['sender']['city']} {s['sender'].get('province', '')} {s['sender']['country']}"]:
        c.drawString(6 * mm, y, line[:60]); y -= 4 * mm
    y -= 3 * mm
    c.setFont("Helvetica-Bold", 10); c.drawString(6 * mm, y, "DESTINATARIO"); y -= 5 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(6 * mm, y, s["recipient"]["company_name"][:40]); y -= 5 * mm
    c.setFont("Helvetica", 10)
    c.drawString(6 * mm, y, s["recipient"]["address"][:50]); y -= 4 * mm
    c.drawString(6 * mm, y, f"{s['recipient']['postal_code']} {s['recipient']['city']} {s['recipient'].get('province', '')}"); y -= 4 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(6 * mm, y, s["recipient"]["country"]); y -= 8 * mm
    c.setFont("Courier-Bold", 12)
    c.drawString(6 * mm, 12 * mm, "||| |||| || ||| |||| ||| ||||")
    c.drawString(6 * mm, 7 * mm, s["tracking_number"])
    c.setFont("Helvetica", 7)
    c.drawRightString(w - 6 * mm, 5 * mm, f"Peso: {s['billed_weight']} kg  Colli: {len(s['parcels'])}")
    c.showPage(); c.save()
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf",
                             headers={"Content-Disposition": f"attachment; filename=label-{s['tracking_number']}.pdf"})

@api_router.get("/shipments/export/xlsx")
async def export_shipments(user=Depends(require_approved)):
    q = tenant_filter(user, {"status": {"$nin": ["awaiting_payment", "failed"]}})
    ships = await db.shipments.find(q, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0}).sort("created_at", -1).to_list(5000)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Spedizioni"
    headers = ["Data", "Tracking", "Corriere", "Canale", "Origine", "Contratto", "Codice Usato", "Mittente", "Destinatario", "Città", "Prov.", "Nazione",
               "Colli", "Peso (kg)", "Zona", "Prezzo (€)", "Stato"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F172A")
    for s in ships:
        owner = s.get("contract_owner", "admin" if s.get("on_master_codes", True) else "reseller")
        st = (
            _simulate_status(s)
            if (DEMO_MODE and not s.get("is_live") and s.get("source_channel") != "imported" and s.get("status") != "cancelled")
            else s.get("status")
        )
        origin = s.get("user_company_name", "Cliente") if s.get("created_by_role") == "user" else "Reseller"
        ch_label = "Importata" if s.get("source_channel") == "imported" else "Portale"
        ws.append([
            s.get("created_at", ""), s.get("tracking_number", ""), s.get("carrier_name", ""),
            ch_label,
            origin,
            "Esterno" if owner == "external" else ("Piattaforma" if owner == "admin" else "Proprio"),
            s.get("carrier_code_used", ""),
            s.get("sender", {}).get("company_name", ""),
            s.get("recipient", {}).get("company_name", ""),
            s.get("recipient", {}).get("city", ""),
            s.get("recipient", {}).get("province", ""),
            s.get("recipient", {}).get("country", ""),
            len(s.get("parcels", [])), s.get("billed_weight", 0),
            s.get("zone", ""), s.get("price", 0), st,
        ])
    for i, _ in enumerate(ws.columns, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 18
    buf = io.BytesIO()
    wb.save(buf); buf.seek(0)
    return StreamingResponse(buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=spedizioni.xlsx"})

@api_router.get("/wallet/balance")
async def wallet_balance(user=Depends(require_approved)):
    if user.get("role") == "reseller_admin" and user.get("reseller_id"):
        res = await db.resellers.find_one({"id": user["reseller_id"]}, {"_id": 0})
        ledger = await db.reseller_ledger.find({"reseller_id": user["reseller_id"]}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)

        ship_ids = list({m.get("shipment_id") for m in ledger if m.get("shipment_id")})
        ship_map: Dict[str, Dict[str, Any]] = {}
        if ship_ids:
            s_docs = await db.shipments.find(
                {"id": {"$in": ship_ids}},
                {"_id": 0, "id": 1, "user_id": 1, "created_by_role": 1, "user_company_name": 1},
            ).to_list(500)
            u_ids = list({x.get("user_id") for x in s_docs if x.get("user_id")})
            u_docs = await db.users.find({"id": {"$in": u_ids}}, {"_id": 0, "id": 1, "role": 1, "company_name": 1}).to_list(500) if u_ids else []
            u_map = {u["id"]: u for u in u_docs}
            for x in s_docs:
                u_info = u_map.get(x.get("user_id")) or {}
                ship_map[x["id"]] = {
                    "role": u_info.get("role") or x.get("created_by_role", "user"),
                    "company_name": u_info.get("company_name") or x.get("user_company_name", ""),
                }

        for m in ledger:
            sid = m.get("shipment_id")
            if sid and sid in ship_map:
                m["created_by_role"] = ship_map[sid]["role"]
                if ship_map[sid]["role"] == "user":
                    m["client_company_name"] = ship_map[sid]["company_name"]

        return {
            "balance": float((res or {}).get("credit_balance") or 0.0),
            "ledger": ledger,
            "billing_type": (res or {}).get("billing_type", "prepaid"),
        }
    u = await db.users.find_one({"id": user["id"]}, {"_id": 0, "password": 0})
    ledger = await db.ledger.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)
    return {"balance": u.get("credit_balance", 0.0), "ledger": ledger,
            "billing_type": u.get("billing_type", "instant")}

@api_router.get("/wallet/packages")
async def wallet_packages(_=Depends(require_approved)):
    return [{"id": k, **v} for k, v in CREDIT_PACKAGES.items()]

@api_router.post("/wallet/topup")
async def wallet_topup(inp: TopUpRequest, user=Depends(require_approved)):
    if not stripe.api_key:
        raise HTTPException(400, "Chiave Stripe non configurata in backend/.env")
    pkg = CREDIT_PACKAGES.get(inp.package_id)
    if not pkg:
        raise HTTPException(400, "Pacchetto non valido")
    origin = FRONTEND_URL.rstrip("/")
    success_url = f"{origin}/payment/success?session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{origin}/payment/cancel"
    try:
        session = stripe.checkout.Session.create(
            mode="payment",
            line_items=[{"price_data": {"currency": "eur", "product_data": {"name": pkg["name"]}, "unit_amount": int(pkg["amount"] * 100)}, "quantity": 1}],
            success_url=success_url, cancel_url=cancel_url,
            metadata={"user_id": user["id"], "package_id": inp.package_id, "amount": str(pkg["amount"])},
        )
    except Exception as e:
        logger.exception("Errore Stripe topup: %s", e)
        raise HTTPException(500, "Errore inizializzazione pagamento Stripe")
    await db.payment_transactions.insert_one({
        "session_id": session.id, "user_id": user["id"], "reseller_id": user.get("reseller_id"),
        "package_id": inp.package_id, "amount": pkg["amount"], "currency": "eur",
        "status": "initiated", "payment_status": "pending",
        "created_at": now_iso(), "updated_at": now_iso(),
    })
    return {"checkout_url": session.url, "session_id": session.id}


async def _process_confirmed_stripe_transaction(rec: dict):
    kind = rec.get("kind", "wallet_topup")
    session_id = rec["session_id"]

    if kind == "package_upgrade" and rec.get("reseller_id"):
        from tenancy import (
            _enrich_reseller_doc,
            MODULAR_PACKAGES,
            _compute_effective_monthly_fee,
            sync_features_from_packages,
        )
        rid = rec["reseller_id"]
        res = await db.resellers.find_one({"id": rid})
        if res:
            _enrich_reseller_doc(res)
            pkgs = dict(res["packages"])
            for k in rec.get("requested_packages") or []:
                if k in MODULAR_PACKAGES and not MODULAR_PACKAGES[k].get("coming_soon"):
                    pkgs[k] = True
            if not pkgs.get("ship_core"):
                pkgs["agency_b2b"] = False
                pkgs["ecommerce_sync"] = False
            new_monthly = _compute_effective_monthly_fee(pkgs, res["package_fees"], res["bundle_discount_percent"])
            new_feats = sync_features_from_packages(pkgs, res.get("features") or {}, billing_type=res.get("billing_type", "prepaid"))
            await db.resellers.update_one(
                {"id": rid},
                {"$set": {"packages": pkgs, "monthly_fee": new_monthly, "features": new_feats}},
            )
            sub_net = round(float(rec.get("subtotal") or 0.0), 2)
            vat_val = round(float(rec.get("vat") or round(sub_net * 0.22, 2)), 2)
            grand_val = round(float(rec.get("amount") or round(sub_net + vat_val, 2)), 2)
            await db.platform_invoices.insert_one({
                "id": new_id(),
                "reseller_id": rid,
                "reseller_name": res.get("company_name", ""),
                "invoice_number": f"PLT-{datetime.now(timezone.utc).strftime('%Y%m')}-{random.randint(1000,9999)}",
                "billing_type": "instant",
                "subscription_amount": sub_net,
                "master_transport_amount": 0.0,
                "fees_amount": 0.0,
                "shipments_billed": 0,
                "subtotal": sub_net,
                "vat": vat_val,
                "grand_total": grand_val,
                "status": "paid",
                "stripe_session_id": session_id,
                "created_at": now_iso(),
            })
        return

    if kind == "shipment_instant" and rec.get("shipment_id"):
        ship = await db.shipments.find_one({"id": rec["shipment_id"]})
        owner = await db.users.find_one({"id": rec["user_id"]})
        if ship and owner:
            await db.shipments.update_one(
                {"id": ship["id"], "status": "awaiting_payment"},
                {"$set": {"status": "paid_dispatch_pending", "paid_at": now_iso()}},
            )
            rid = ship.get("reseller_id")
            reseller_doc = await db.resellers.find_one({"id": rid}) if rid else None
            reservation = await _reserve_prepaid_funds_atomically(ship, owner, reseller_doc)
            try:
                ship = await _dispatch_shipment_to_carrier(ship, already_paid_instant=True)
                await _issue_single_shipment_invoice(ship)
                await _sync_store_order_after_dispatch(ship)
                await _sync_rfq_after_dispatch(ship)
            except HTTPException as exc:
                await _rollback_reserved_prepaid_funds(ship, reservation, exc.detail)
                logger.error("Dispatch fallito dopo pagamento per spedizione %s: %s", ship["id"], exc.detail)
        return

    amount = round(float(rec.get("amount") or 0.0), 2)
    u_doc = await db.users.find_one({"id": rec["user_id"]})
    if u_doc and u_doc.get("role") == "reseller_admin" and u_doc.get("reseller_id"):
        await db.resellers.update_one({"id": u_doc["reseller_id"]}, {"$inc": {"credit_balance": amount}})
        await db.users.update_many(
            {"reseller_id": u_doc["reseller_id"], "role": "reseller_admin"},
            {"$inc": {"credit_balance": amount}},
        )
        await db.reseller_ledger.insert_one({
            "id": new_id(), "reseller_id": u_doc["reseller_id"],
            "type": "stripe_topup", "amount": amount,
            "note": "Ricarica online", "session_id": session_id, "created_at": now_iso(),
        })
    else:
        await db.users.update_one({"id": rec["user_id"]}, {"$inc": {"credit_balance": amount}})
        await db.ledger.insert_one({
            "id": new_id(), "user_id": rec["user_id"], "reseller_id": rec.get("reseller_id"),
            "type": "topup", "amount": amount,
            "note": "Ricarica online", "session_id": session_id, "created_at": now_iso(),
        })


@api_router.get("/payments/status/{session_id}")
async def payment_status(session_id: str, user=Depends(get_current_user)):
    rec = await db.payment_transactions.find_one({"session_id": session_id, "user_id": user["id"]}, {"_id": 0})
    if not rec:
        raise HTTPException(404, "Transazione non trovata")

    kind = rec.get("kind", "wallet_topup")

    if rec.get("payment_status") != "paid" and stripe.api_key:
        try:
            s = stripe.checkout.Session.retrieve(session_id)
            if s.payment_status == "paid" or s.status == "complete":
                result = await db.payment_transactions.update_one(
                    {"session_id": session_id, "payment_status": {"$ne": "paid"}},
                    {"$set": {"status": "completed", "payment_status": "paid", "updated_at": now_iso()}},
                )
                if result.modified_count > 0:
                    await _process_confirmed_stripe_transaction(rec)
                rec = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
        except HTTPException:
            raise
        except Exception as e:
            logger.exception("Stripe status error: %s", e)

    resp_payload: Dict[str, Any] = {
        "session_id": rec["session_id"],
        "kind": kind,
        "status": rec["status"],
        "payment_status": rec["payment_status"],
        "amount": rec.get("amount", 0),
    }
    if kind == "shipment_instant" and rec.get("shipment_id"):
        ship = await db.shipments.find_one({"id": rec["shipment_id"]}, {"_id": 0, "label_pdf_base64": 0, "_pending_etd_docs": 0, "customs_docs_files": 0})
        if ship:
            resp_payload["shipment"] = _sanitize_shipment_for_role(ship, user.get("role", "user"))
    return resp_payload

@api_router.post("/stripe/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    try:
        event = stripe.Webhook.construct_event(payload, sig, STRIPE_WEBHOOK_SECRET)
    except Exception:
        raise HTTPException(400, "Invalid signature")
    obj = event["data"]["object"]
    if event["type"] == "checkout.session.completed":
        result = await db.payment_transactions.update_one(
            {"session_id": obj["id"], "payment_status": {"$ne": "paid"}},
            {"$set": {"status": "completed", "payment_status": "paid", "updated_at": now_iso()}},
        )
        if result.modified_count > 0:
            rec = await db.payment_transactions.find_one({"session_id": obj["id"]})
            if rec:
                await _process_confirmed_stripe_transaction(rec)
    return {"status": "ok"}

@api_router.get("/invoices")
async def list_invoices(user=Depends(require_approved)):
    return await db.invoices.find(tenant_filter(user), {"_id": 0}).sort("created_at", -1).to_list(500)

@api_router.post("/admin/invoices/generate/{user_id}")
async def generate_invoice(user_id: str, admin=Depends(require_admin)):
    target = await db.users.find_one({"id": user_id})
    if not target:
        raise HTTPException(404, "Utente non trovato")
    if admin.get("role") == "reseller_admin" and target.get("reseller_id") != admin.get("reseller_id"):
        raise HTTPException(403, "Utente di altro reseller")
    ships = await db.shipments.find(
        {"user_id": user_id, "source_channel": {"$ne": "imported"}, "invoice_id": {"$exists": False}, "status": {"$nin": ["cancelled", "awaiting_payment", "failed", "dispatch_failed"]}},
        {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0}
    ).to_list(1000)
    if not ships:
        raise HTTPException(400, "Nessuna spedizione da fatturare")
    total = sum(s["price"] for s in ships)
    invoice_number = f"FT-{datetime.now(timezone.utc).strftime('%Y%m')}-{random.randint(1000,9999)}"
    invoice = {
        "id": new_id(), "user_id": user_id, "reseller_id": target.get("reseller_id"),
        "invoice_number": invoice_number, "shipment_ids": [s["id"] for s in ships],
        "total": round(total, 2), "vat": round(total * 0.22, 2), "grand_total": round(total * 1.22, 2),
        "created_at": now_iso(), "status": "issued",
    }
    await db.invoices.insert_one(invoice)
    await db.shipments.update_many({"id": {"$in": [s["id"] for s in ships]}}, {"$set": {"invoice_id": invoice["id"]}})
    invoice.pop("_id", None)
    return invoice

@api_router.get("/invoices/{iid}/pdf")
async def invoice_pdf(iid: str, user=Depends(require_approved)):
    inv = await db.invoices.find_one(tenant_filter(user, {"id": iid}), {"_id": 0})
    if not inv:
        raise HTTPException(404, "Fattura non trovata")
    ships = await db.shipments.find({"id": {"$in": inv["shipment_ids"]}}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0}).to_list(1000)
    u = await db.users.find_one({"id": inv["user_id"]}, {"_id": 0, "password": 0})
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    c.setFillColor(rl_colors.HexColor("#0F172A")); c.rect(0, H - 30 * mm, W, 30 * mm, fill=1, stroke=0)
    c.setFillColor(rl_colors.HexColor("#EA580C")); c.rect(0, H - 30 * mm, 4 * mm, 30 * mm, fill=1, stroke=0)
    c.setFillColor(rl_colors.white); c.setFont("Helvetica-Bold", 20); c.drawString(15 * mm, H - 15 * mm, "FATTURA")
    c.setFont("Helvetica", 11); c.drawString(15 * mm, H - 22 * mm, f"N. {inv['invoice_number']}")
    c.drawRightString(W - 15 * mm, H - 15 * mm, "SpedPortal S.r.l.")
    c.setFont("Helvetica", 9); c.drawRightString(W - 15 * mm, H - 22 * mm, f"Data: {inv['created_at'][:10]}")
    c.setFillColor(rl_colors.black); y = H - 45 * mm
    c.setFont("Helvetica-Bold", 10); c.drawString(15 * mm, y, "Cliente:"); y -= 5 * mm
    c.setFont("Helvetica", 10); c.drawString(15 * mm, y, (u or {}).get("company_name", "")); y -= 4 * mm
    c.drawString(15 * mm, y, (u or {}).get("email", "")); y -= 10 * mm
    c.setFont("Helvetica-Bold", 9); c.setFillColor(rl_colors.HexColor("#F1F5F9"))
    c.rect(15 * mm, y - 2, W - 30 * mm, 6 * mm, fill=1, stroke=0); c.setFillColor(rl_colors.black)
    c.drawString(17 * mm, y, "Data"); c.drawString(38 * mm, y, "Tracking"); c.drawString(72 * mm, y, "Corriere")
    c.drawString(100 * mm, y, "Destinatario"); c.drawRightString(W - 17 * mm, y, "Prezzo €"); y -= 6 * mm
    c.setFont("Helvetica", 8)
    for s in ships:
        if y < 40 * mm:
            c.showPage(); y = H - 20 * mm
        c.drawString(17 * mm, y, s.get("created_at", "")[:10])
        c.drawString(38 * mm, y, s.get("tracking_number", ""))
        c.drawString(72 * mm, y, s.get("carrier_name", "")[:14])
        c.drawString(100 * mm, y, s.get("recipient", {}).get("company_name", "")[:28])
        c.drawRightString(W - 17 * mm, y, f"{s.get('price', 0):.2f}"); y -= 5 * mm
    y -= 4 * mm; c.setFont("Helvetica-Bold", 10)
    c.drawRightString(W - 40 * mm, y, "Imponibile:"); c.drawRightString(W - 17 * mm, y, f"€ {inv['total']:.2f}"); y -= 5 * mm
    c.drawRightString(W - 40 * mm, y, "IVA 22%:"); c.drawRightString(W - 17 * mm, y, f"€ {inv['vat']:.2f}"); y -= 5 * mm
    c.setFont("Helvetica-Bold", 12); c.setFillColor(rl_colors.HexColor("#EA580C"))
    c.drawRightString(W - 40 * mm, y, "TOTALE:"); c.drawRightString(W - 17 * mm, y, f"€ {inv['grand_total']:.2f}")
    c.showPage(); c.save(); buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={inv['invoice_number']}.pdf"})

@app.on_event("startup")
async def bootstrap():
    try:
        await db.shipments.create_index(
            [("user_id", 1), ("idempotency_key", 1)],
            unique=True,
            partialFilterExpression={"idempotency_key": {"$type": "string"}},
        )
    except Exception as e:
        logger.warning("Index idempotency_key notice: %s", e)

    admin = await db.users.find_one({"email": "admin@spedportal.it"})
    if not admin:
        await db.users.insert_one({
            "id": new_id(), "email": "admin@spedportal.it", "password": hash_pw("Admin@2026"),
            "company_name": "SpedPortal Admin", "phone": "", "role": "super_admin",
            "reseller_id": None, "status": "approved", "billing_type": "postpaid",
            "rate_table_id": None, "credit_balance": 0.0, "created_at": now_iso(),
        })
        logger.info("Super Admin seeded: admin@spedportal.it / Admin@2026")
    await bootstrap_multitenant()
    all_resellers = await db.resellers.find({}, {"_id": 0, "id": 1}).to_list(1000)
    for r in all_resellers:
        await ensure_reseller_standard_rate_table(r["id"])

@api_router.get("/")
async def root():
    return {
        "service": "SpedPortal API",
        "status": "ok",
        "demo_mode": DEMO_MODE,
        "live_carriers": sorted(list(get_live_carrier_ids())) if not DEMO_MODE else ALL_CARRIER_IDS,
    }


# =========================================================================
# ANTI-FRODE TRACKING: Verifica spedizioni cancellate ma affidate al corriere
# =========================================================================

ACTIVE_MOVEMENT_STATUSES = {
    "in_transit", "picked_up", "out_for_delivery", "in_customs",
    "ready_for_pickup", "return_to_sender", "delivered",
}


async def _run_cancelled_shipments_audit() -> Dict[str, Any]:
    cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    q = {
        "status": "cancelled",
        "is_live": True,
        "cancelled_but_shipped": {"$ne": True},
        "created_at": {"$gte": cutoff_iso},
    }
    candidates = await db.shipments.find(q, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0}).to_list(300)
    checked = 0
    flagged = 0
    details: List[Dict[str, Any]] = []

    s_doc = await db.system_settings.find_one({"id": "platform_settings"}, {"_id": 0})
    super_to = (s_doc or {}).get("notification_email") or "admin@spedportal.it"

    for s in candidates:
        cid = s.get("carrier_id", "")
        tn = (s.get("tracking_number") or "").strip()
        if not cid or not tn:
            continue
        provider = get_provider(cid)
        if DEMO_MODE or not provider or not provider.is_configured():
            continue

        checked += 1
        try:
            if cid in ("gls", "dhl", "brt", "poste"):
                c_vals = await _get_shipment_carrier_values(s)
                live = await provider.track_shipment(tn, carrier_values=c_vals)
            else:
                live = await provider.track_shipment(tn)
        except Exception as e:
            logger.warning("Audit cancelled track error (%s): %s", tn, e)
            continue

        if not live:
            continue
        detected_status = (live.get("status") or "").lower()
        if detected_status not in ACTIVE_MOVEMENT_STATUSES:
            continue

        flagged += 1
        sid = s["id"]
        rid = s.get("reseller_id")
        is_subclient = s.get("created_by_role") == "user"
        client_name = s.get("user_company_name") or "Sub-cliente"
        recharged_amount = 0.0

        reseller_doc = await db.resellers.find_one({"id": rid}) if rid else None
        if reseller_doc and reseller_doc.get("billing_type") == "prepaid":
            owner_contract = s.get("contract_owner", "admin" if s.get("on_master_codes", True) else "reseller")
            res_transport = float(s.get("reseller_transport_cost") or s.get("reseller_cost") or 0.0)
            fee_paid = float(s.get("applied_fee") or 0.0)
            recharged_amount = round(res_transport + fee_paid, 2) if owner_contract == "admin" else fee_paid
            if recharged_amount > 0:
                await db.resellers.update_one({"id": rid}, {"$inc": {"credit_balance": -recharged_amount}})
                await db.users.update_many(
                    {"reseller_id": rid, "role": "reseller_admin"},
                    {"$inc": {"credit_balance": -recharged_amount}},
                )
                await db.reseller_ledger.insert_one({
                    "id": new_id(),
                    "reseller_id": rid,
                    "shipment_id": sid,
                    "created_by_role": s.get("created_by_role", "user"),
                    "client_company_name": client_name if is_subclient else "",
                    "type": "cancelled_shipped_recharge",
                    "amount": -recharged_amount,
                    "note": f"Ri-addebito automatico: spedizione {tn} partita nonostante annullamento",
                    "created_at": now_iso(),
                })

        ev = {
            "ts": now_iso(),
            "code": "cancelled_but_shipped",
            "label": f"⚠️ Anomalia rilevata: spedizione affidata al corriere nonostante annullamento (stato corriere: {detected_status})",
            "location": "",
        }
        await db.shipments.update_one(
            {"id": sid},
            {
                "$set": {
                    "status": detected_status,
                    "cancelled_but_shipped": True,
                    "fraud_detected_at": now_iso(),
                    "fraud_detected_status": detected_status,
                },
                "$push": {"tracking_events": ev},
            },
        )

        res_name = (reseller_doc or {}).get("company_name") or rid or "N/D"
        recharge_txt = (
            f"Ri-addebitati <b>€ {recharged_amount:.2f}</b> sul Wallet del Reseller."
            if recharged_amount > 0
            else "Spedizione rimessa in conteggio per la fatturazione di fine mese."
        )
        try:
            await send_email(
                to=super_to,
                subject=f"⚠️ SpedPortal · Anomalia Annullamento ({tn})",
                html=(
                    f"<p>Rilevato movimento reale su una spedizione precedentemente annullata:</p>"
                    f"<ul>"
                    f"<li><b>Tracking:</b> {tn} ({s.get('carrier_name', cid)})</li>"
                    f"<li><b>Stato rilevato:</b> {detected_status}</li>"
                    f"<li><b>Agenzia Reseller:</b> {res_name}</li>"
                    f"<li><b>Origine:</b> {'Sub-cliente ' + client_name if is_subclient else 'Reseller diretto'}</li>"
                    f"</ul>"
                    f"<p>{recharge_txt}</p>"
                ),
            )
        except Exception:
            pass

        if is_subclient and rid:
            try:
                res_to = await get_reseller_notification_email(rid)
                if res_to:
                    await send_email(
                        to=res_to,
                        subject=f"⚠️ SpedPortal · Spedizione sub-cliente partita dopo annullamento ({tn})",
                        html=(
                            f"<p>Il sistema di controllo tracking ha rilevato che la spedizione <b>{tn}</b> "
                            f"({s.get('carrier_name', cid)}) del tuo sub-cliente <b>{client_name}</b> "
                            f"risulta affidata al corriere (stato: <b>{detected_status}</b>) nonostante fosse stata annullata.</p>"
                            f"<p>{recharge_txt}</p>"
                            f"<p>Ti invitiamo a verificare con il cliente per l'eventuale ri-addebito diretto.</p>"
                        ),
                    )
            except Exception:
                pass

        details.append({
            "shipment_id": sid,
            "tracking_number": tn,
            "carrier": s.get("carrier_name", cid),
            "detected_status": detected_status,
            "recharged_amount": recharged_amount,
            "reseller_name": res_name,
        })

    return {"checked": checked, "flagged": flagged, "details": details}


@api_router.post("/super/audit-cancelled-shipments")
async def super_audit_cancelled_shipments(user=Depends(get_current_user)):
    if user.get("role") != "super_admin":
        raise HTTPException(403, "Accesso riservato al Super Admin")
    return await _run_cancelled_shipments_audit()


app.include_router(api_router)
from extras import extra_router
from mail import (
    mail_router, send_email, tpl_registration, tpl_approved,
    tpl_new_client_admin_alert, get_reseller_notification_email, FRONTEND_URL,
)
from tenancy import super_router, reseller_router, bootstrap_multitenant
from health import health_router
from imports import imports_router

app.include_router(extra_router)
app.include_router(mail_router)
app.include_router(super_router)
app.include_router(reseller_router)
app.include_router(health_router)
app.include_router(imports_router)

from customs_tools import customs_router
app.include_router(customs_router)

from control_tower import control_tower_router
app.include_router(control_tower_router)

from ecommerce_orders import ecommerce_router
app.include_router(ecommerce_router)

from rfq_quotes import rfq_router
app.include_router(rfq_router)

app.add_middleware(
    CORSMiddleware, allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"], allow_headers=["*"],
)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
