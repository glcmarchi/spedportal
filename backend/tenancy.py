from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from typing import Optional, Dict, Any, List
import os, re, uuid, random, io
from datetime import datetime, timezone, timedelta
import bcrypt
from motor.motor_asyncio import AsyncIOMotorClient
from openpyxl import Workbook

from carriers.base import get_live_carrier_ids
from carriers.gls import (
    default_gls_rate_card,
    empty_gls_rate_card,
    normalize_gls_rate_card,
    parse_gls_excel_rate_card,
    default_gls_limits,
)
from carriers.brt import (
    default_brt_rate_card,
    empty_brt_rate_card,
    normalize_brt_rate_card,
    parse_brt_excel_rate_card,
    default_brt_limits,
)
from carriers.poste import (
    default_poste_rate_card,
    empty_poste_rate_card,
    normalize_poste_rate_card,
    parse_poste_excel_rate_card,
)
from routing_engine import normalize_carrier_routing, default_carrier_routing

mongo_url = os.environ.get('MONGO_URL', 'mongodb://localhost:27017')
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get('DB_NAME', 'spedportal')]

DEMO_MODE = os.environ.get("DEMO_MODE", "false").strip().lower() in ("1", "true", "yes")

super_router = APIRouter(prefix="/api/super", tags=["super_admin"])
reseller_router = APIRouter(prefix="/api/reseller", tags=["reseller"])

ALL_CARRIERS = [
    {"id": "brt", "name": "BRT / DPD", "fields": ["customer_code", "password", "departure_depot"]},
    {"id": "gls", "name": "GLS", "fields": ["sede", "customer_code", "password", "contract_code"]},
    {"id": "dhl", "name": "DHL Express", "fields": ["account_number"]},
    {"id": "ups", "name": "UPS", "fields": ["account_number"]},
    {"id": "tnt", "name": "FedEx", "fields": ["account_number"]},
    {"id": "poste", "name": "Poste Italiane", "fields": ["client_id", "secret_key", "cdc"]},
]
VALID_CARRIER_IDS = {c["id"] for c in ALL_CARRIERS}
VALID_SCOPES = ("italy_only", "both", "europe_only")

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
    "gls": {
        "domestic": True,
        "europe_export": False,
        "europe_import": False,
        "europe_cross": False,
        "world_export": False,
        "world_import": False,
        "world_cross": False,
    },
    "brt": {
        "domestic": True,
        "europe_export": True,
        "europe_import": True,
        "europe_cross": True,
        "world_export": False,
        "world_import": False,
        "world_cross": False,
    },
    "poste": {
        "domestic": True,
        "europe_export": True,
        "europe_import": False,
        "europe_cross": False,
        "world_export": True,
        "world_import": False,
        "world_cross": False,
    },
    "dhl": {
        "domestic": True,
        "europe_export": True,
        "europe_import": True,
        "europe_cross": True,
        "world_export": True,
        "world_import": True,
        "world_cross": True,
    },
    "ups": {
        "domestic": True,
        "europe_export": True,
        "europe_import": True,
        "europe_cross": True,
        "world_export": True,
        "world_import": True,
        "world_cross": True,
    },
    "tnt": {
        "domestic": True,
        "europe_export": True,
        "europe_import": True,
        "europe_cross": True,
        "world_export": True,
        "world_import": True,
        "world_cross": True,
    },
}

DEFAULT_POSTE_LIMITS = {
    "max_parcel_weight_kg": 30.0,
    "intl_max_parcel_weight_kg": 70.0,
    "max_side_cm": 150.0,
    "max_sum_sides_cm": 225.0,
    "pudo_max_weight_kg": 15.0,
    "pudo_max_dimensions_cm": "36x37x56",
    "allow_multicollo_it": True,
    "allow_multicollo_intl": False,
}

CARRIER_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "brt": {
        "id": "brt",
        "name": "BRT / DPD",
        "domestic_only": False,
        "capabilities": CARRIER_CAPABILITIES["brt"],
        "auth_type": "credentials",
        "fields": [
            {"key": "customer_code", "label": "Codice Cliente BRT", "type": "text", "required": True},
            {"key": "password", "label": "Password WebService", "type": "password", "required": True},
            {"key": "departure_depot", "label": "Filiale Partenza", "type": "text", "required": True},
        ],
    },
    "gls": {
        "id": "gls",
        "name": "GLS Italy",
        "domestic_only": True,
        "capabilities": CARRIER_CAPABILITIES["gls"],
        "auth_type": "credentials",
        "fields": [
            {"key": "sede", "label": "Sede GLS (2 lettere)", "type": "text", "required": True},
            {"key": "customer_code", "label": "Codice Cliente", "type": "text", "required": True},
            {"key": "password", "label": "Password WebService", "type": "password", "required": True},
            {"key": "contract_code", "label": "Codice Contratto", "type": "text", "required": True},
        ],
    },
    "dhl": {
        "id": "dhl",
        "name": "DHL Express",
        "domestic_only": False,
        "capabilities": CARRIER_CAPABILITIES["dhl"],
        "auth_type": "account_link",
        "auth_note": "Inserisci il codice cliente DHL Express (9 cifre) collegato alle credenziali MyDHL API (DHL_API_KEY / DHL_API_SECRET) impostate su Render.",
        "fields": [
            {"key": "account_number", "label": "Codice Cliente DHL (9 cifre)", "type": "text", "required": True},
        ],
    },
    "ups": {
        "id": "ups",
        "name": "UPS",
        "domestic_only": False,
        "capabilities": CARRIER_CAPABILITIES["ups"],
        "auth_type": "account_link",
        "auth_note": "Inserisci il codice cliente UPS (6 caratteri) associato al tuo profilo UPS Developer.",
        "fields": [
            {"key": "account_number", "label": "Codice Cliente UPS (6 car.)", "type": "text", "required": True},
        ],
    },
    "tnt": {
        "id": "tnt",
        "name": "FedEx",
        "domestic_only": False,
        "capabilities": CARRIER_CAPABILITIES["tnt"],
        "auth_type": "account_link",
        "auth_note": "Inserisci il numero conto FedEx (9 cifre) collegato alle credenziali OAuth su Render.",
        "fields": [
            {"key": "account_number", "label": "Numero Conto FedEx (9 cifre)", "type": "text", "required": True},
        ],
    },
    "poste": {
        "id": "poste",
        "name": "Poste Italiane",
        "domestic_only": False,
        "capabilities": CARRIER_CAPABILITIES["poste"],
        "auth_type": "credentials",
        "fields": [
            {"key": "client_id", "label": "Client ID (PDB)", "type": "text", "required": True},
            {"key": "secret_key", "label": "Secret ID (PDB)", "type": "password", "required": True},
            {"key": "cdc", "label": "Centro di Costo (CDC)", "type": "text", "required": True},
        ],
    },
}

# Catalogo pacchetti modulari componibili
MODULAR_PACKAGES = {
    "ship_core": {
        "id": "ship_core",
        "name": "Ship Core · Spedizioni Dirette",
        "description": "Preventivatore, creazione lettere di vettura, rubrica, pacchi e chiusura manifest.",
        "default_monthly_fee": 0.0,
        "coming_soon": False,
    },
    "ecommerce_sync": {
        "id": "ecommerce_sync",
        "name": "E-commerce & Marketplace · Ordini Store",
        "description": "Coda unica Ordini da Spedire, import Excel/CSV massivo, sincronizzazione WooCommerce e Amazon File Sync (richiede Ship Core).",
        "default_monthly_fee": 29.0,
        "coming_soon": False,
    },
    "track_alert": {
        "id": "track_alert",
        "name": "Track & Alert · Control Tower",
        "description": "Importazione massiva spedizioni esterne, monitoraggio tracking centralizzato, eccezioni e notifiche.",
        "default_monthly_fee": 39.0,
        "coming_soon": False,
    },
    "customs_tools": {
        "id": "customs_tools",
        "name": "Trade & Dogana Tools",
        "description": "Validazione indirizzi internazionale, verifica EORI/VIES, stima dazi, generatore Proforma e Dual Use PDF.",
        "default_monthly_fee": 29.0,
        "coming_soon": False,
    },
    "agency_b2b": {
        "id": "agency_b2b",
        "name": "Agency B2B2B · Rete Clienti",
        "description": "Gestione sub-clienti, listini margini personalizzati, comunicazioni e fatturazione clienti (richiede Ship Core).",
        "default_monthly_fee": 59.0,
        "coming_soon": False,
    },
    "audit_invoices": {
        "id": "audit_invoices",
        "name": "Audit & Fatture · Controllo Costi",
        "description": "Riconciliazione fatture corrieri, analisi scostamenti peso/supplementi e conguagli automatici.",
        "default_monthly_fee": 49.0,
        "coming_soon": True,
    },
    "analytics_kpi": {
        "id": "analytics_kpi",
        "name": "Analytics & KPI · Reportistica",
        "description": "Statistiche avanzate di vendita, marginalità e performance corrieri.",
        "default_monthly_fee": 19.0,
        "coming_soon": True,
    },
}

DEFAULT_PACKAGES = {
    "ship_core": True,
    "ecommerce_sync": False,
    "track_alert": False,
    "customs_tools": False,
    "agency_b2b": False,
    "audit_invoices": False,
    "analytics_kpi": False,
}

PLANS = {
    "ship_core": {"name": "Ship Core", "monthly_fee": 0.0, "default_per_shipment_fee": 0.25, "max_users": 25},
    "ecommerce_sync": {"name": "E-commerce & Marketplace", "monthly_fee": 29.0, "default_per_shipment_fee": 0.25, "max_users": 25},
    "track_alert": {"name": "Track & Alert", "monthly_fee": 39.0, "default_per_shipment_fee": 0.25, "max_users": 25},
    "customs_tools": {"name": "Trade & Dogana Tools", "monthly_fee": 29.0, "default_per_shipment_fee": 0.25, "max_users": 25},
    "agency_b2b": {"name": "Agency B2B2B", "monthly_fee": 59.0, "default_per_shipment_fee": 0.20, "max_users": 250},
    "full_suite": {"name": "Suite Completa", "monthly_fee": 132.0, "default_per_shipment_fee": 0.15, "max_users": 10000},
    "basic": {"name": "Ship Core", "monthly_fee": 0.0, "default_per_shipment_fee": 0.25, "max_users": 25},
    "full": {"name": "Ship Core + Parcels", "monthly_fee": 0.0, "default_per_shipment_fee": 0.25, "max_users": 25},
    "pro": {"name": "Agency B2B2B", "monthly_fee": 59.0, "default_per_shipment_fee": 0.20, "max_users": 250},
    "premium": {"name": "Agency B2B2B", "monthly_fee": 59.0, "default_per_shipment_fee": 0.20, "max_users": 250},
    "enterprise": {"name": "Suite Completa", "monthly_fee": 132.0, "default_per_shipment_fee": 0.15, "max_users": 10000},
}

DEFAULT_FEATURES = {
    "shipment_creation": True,
    "ecommerce_sync": False,
    "tracking_control": False,
    "customs_tools": False,
    "invoice_reconciliation": False,
    "analytics_kpi": False,
    "address_book": True,
    "manifests": True,
    "parcels": True,
    "sub_clients": False,
    "rate_tables": False,
    "broadcasts": False,
    "client_prepaid": False,
    "client_billing": False,
}

DEFAULT_SURCHARGES = {
    "insurance": True,
    "cod": True,
    "saturday_delivery": True,
    "neutral_delivery": True,
    "residential_delivery": True,
}

VALID_AUTO_PICKUP_MODES = ("manual", "external_sender", "always")


def sync_features_from_packages(packages: Dict[str, bool], cur_features: Optional[Dict[str, bool]] = None, billing_type: str = "prepaid") -> Dict[str, bool]:
    f = dict(DEFAULT_FEATURES)
    if isinstance(cur_features, dict):
        f.update(cur_features)

    has_ship = bool(packages.get("ship_core", False))
    has_ecom = has_ship and bool(packages.get("ecommerce_sync", False))
    has_track = bool(packages.get("track_alert", False))
    has_customs = bool(packages.get("customs_tools", False))
    has_audit = bool(packages.get("audit_invoices", False))
    has_agency = has_ship and bool(packages.get("agency_b2b", False))
    has_kpi = bool(packages.get("analytics_kpi", False))

    f["shipment_creation"] = has_ship
    f["ecommerce_sync"] = has_ecom
    f["tracking_control"] = has_track
    f["customs_tools"] = has_customs
    f["invoice_reconciliation"] = has_audit
    f["analytics_kpi"] = has_kpi

    f["address_book"] = has_ship
    f["manifests"] = has_ship
    f["parcels"] = has_ship and bool(f.get("parcels", True))

    f["sub_clients"] = has_agency
    f["rate_tables"] = has_agency
    f["broadcasts"] = has_agency
    f["client_billing"] = has_agency
    f["client_prepaid"] = has_agency and (billing_type == "postpaid") and bool(f.get("client_prepaid", True))
    return f


def infer_packages_from_legacy(r: Dict[str, Any]) -> Dict[str, bool]:
    raw_pkg = r.get("packages")
    if isinstance(raw_pkg, dict):
        out = {k: bool(raw_pkg.get(k, False)) for k in MODULAR_PACKAGES}
        if not out.get("ship_core"):
            out["agency_b2b"] = False
            out["ecommerce_sync"] = False
        return out
    feats = r.get("features") or {}
    has_ship = feats.get("shipment_creation", True) is not False
    has_agency = has_ship and bool(feats.get("sub_clients") or feats.get("rate_tables") or r.get("plan") in ("premium", "pro", "enterprise"))
    return {
        "ship_core": has_ship,
        "ecommerce_sync": has_ship and bool(feats.get("ecommerce_sync", False)),
        "track_alert": bool(feats.get("tracking_control", False)),
        "customs_tools": bool(feats.get("customs_tools", False)),
        "agency_b2b": has_agency,
        "audit_invoices": bool(feats.get("invoice_reconciliation", False)),
        "analytics_kpi": bool(feats.get("analytics_kpi", False)),
    }


def _default_next_renewal_date() -> str:
    now = datetime.now(timezone.utc)
    if now.month == 12:
        nxt = now.replace(year=now.year + 1, month=1, day=1)
    else:
        nxt = now.replace(month=now.month + 1, day=1)
    return nxt.strftime("%Y-%m-%d")


def default_carrier_routes(cid: str, legacy_brt_scope: Optional[str] = None) -> Dict[str, bool]:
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


def normalize_carrier_routes(
    cid: str,
    raw: Any,
    legacy_brt_scope: Optional[str] = None,
) -> Dict[str, bool]:
    caps = CARRIER_CAPABILITIES.get(cid) or {k: False for k in ROUTE_KEYS}
    if not isinstance(raw, dict):
        return default_carrier_routes(cid, legacy_brt_scope)
    return {
        k: bool(raw.get(k, False)) and bool(caps.get(k, False))
        for k in ROUTE_KEYS
    }


def intersect_carrier_routes(
    cid: str,
    parent_routes: Dict[str, bool],
    child_routes: Optional[Dict[str, bool]],
) -> Dict[str, bool]:
    p = normalize_carrier_routes(cid, parent_routes)
    if not isinstance(child_routes, dict):
        return p
    return {
        k: bool(p.get(k, False)) and bool(child_routes.get(k, False))
        for k in ROUTE_KEYS
    }


def routes_to_legacy_brt_scope(brt_routes: Dict[str, bool]) -> str:
    has_it = bool(brt_routes.get("domestic"))
    has_eu = any(brt_routes.get(k) for k in ("europe_export", "europe_import", "europe_cross"))
    if has_it and has_eu:
        return "both"
    if has_eu and not has_it:
        return "europe_only"
    return "italy_only"


def normalize_service_scope(raw: Optional[str], fallback: str = "both") -> str:
    sc = str(raw or "").strip().lower()
    return sc if sc in VALID_SCOPES else fallback


def intersect_service_scopes(parent_scope: str, child_scope: Optional[str]) -> str:
    p = normalize_service_scope(parent_scope, "both")
    if not child_scope:
        return p
    c = normalize_service_scope(child_scope, p)
    if p == "both":
        return c
    if p == "italy_only":
        return "italy_only"
    if p == "europe_only":
        return "europe_only"
    return p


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


def _filter_allowed_carrier_fields(carrier_id: str, raw_vals: Dict[str, Any]) -> Dict[str, Any]:
    allowed_keys = {f["key"] for f in (CARRIER_SCHEMAS.get(carrier_id, {}).get("fields") or [])}
    out: Dict[str, Any] = {}
    for k, v in (raw_vals or {}).items():
        if k in allowed_keys and v is not None and str(v).strip():
            out[k] = str(v).strip()
    if carrier_id == "brt":
        raw_ac = (raw_vals or {}).get("autoconfirm")
        if raw_ac is not None:
            out["autoconfirm"] = bool(raw_ac) if isinstance(raw_ac, bool) else str(raw_ac).strip().lower() in ("1", "true", "yes", "si")
        raw_sc = str((raw_vals or {}).get("service_scope") or "").strip().lower()
        if raw_sc in VALID_SCOPES:
            out["service_scope"] = raw_sc
    return out


def _extract_primary_carrier_code(carrier_id: str, vals: Dict[str, Any]) -> str:
    if not vals:
        return ""
    if carrier_id in ("dhl", "ups", "tnt") and vals.get("account_number"):
        return str(vals["account_number"])
    if carrier_id == "gls":
        return str(vals.get("contract_code") or vals.get("customer_code") or "")
    if carrier_id == "brt" and vals.get("customer_code"):
        return str(vals["customer_code"])
    if carrier_id == "poste":
        return str(vals.get("cdc") or vals.get("client_id") or "")
    for k, v in vals.items():
        if k not in ("autoconfirm", "service_scope") and v:
            return str(v)
    return ""


def _has_real_carrier_credentials(carrier_id: str, vals: Dict[str, Any]) -> bool:
    return bool(_extract_primary_carrier_code(carrier_id, vals))


from server import get_current_user, require_admin


async def require_super(user=Depends(get_current_user)):
    if user.get("role") != "super_admin":
        raise HTTPException(403, "Accesso riservato al Super Admin della piattaforma")
    return user


class CreateResellerInput(BaseModel):
    company_name: str
    slug: Optional[str] = None
    admin_email: EmailStr
    notification_email: Optional[str] = None
    admin_password: str = Field(min_length=8, max_length=128)
    vat_number: Optional[str] = ""
    phone: Optional[str] = ""
    address: Optional[str] = ""
    postal_code: Optional[str] = ""
    city: Optional[str] = ""
    province: Optional[str] = ""
    country: Optional[str] = "IT"
    plan: str = "ship_core"
    packages: Dict[str, bool] = {}
    package_fees: Dict[str, float] = {}
    monthly_fee: Optional[float] = None
    bundle_discount_percent: float = 0.0
    included_imports_limit: int = 500
    extra_import_fee: float = 0.03
    agency_max_subclients: int = 25
    next_renewal_date: Optional[str] = None
    cancellation_notice_days: int = 15
    contract_notes: Optional[str] = ""
    billing_type: str = "prepaid"
    subscription_billing_type: str = "instant"
    per_shipment_fee: Optional[float] = None
    fee_on_admin_codes: float = 0.50
    carrier_policies: Dict[str, str] = {}
    carrier_scopes: Dict[str, str] = {}
    carrier_routes: Dict[str, Dict[str, bool]] = {}
    admin_carrier_markups: Dict[str, Any] = {}
    features: Dict[str, bool] = {}
    enabled_surcharges: Dict[str, bool] = {}
    allow_ddp: bool = False


class UpdateResellerInput(BaseModel):
    company_name: Optional[str] = None
    notification_email: Optional[str] = None
    vat_number: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    province: Optional[str] = None
    country: Optional[str] = None
    plan: Optional[str] = None
    packages: Optional[Dict[str, bool]] = None
    package_fees: Optional[Dict[str, float]] = None
    monthly_fee: Optional[float] = None
    bundle_discount_percent: Optional[float] = None
    included_imports_limit: Optional[int] = None
    extra_import_fee: Optional[float] = None
    agency_max_subclients: Optional[int] = None
    next_renewal_date: Optional[str] = None
    cancellation_notice_days: Optional[int] = None
    contract_notes: Optional[str] = None
    billing_type: Optional[str] = None
    subscription_billing_type: Optional[str] = None
    per_shipment_fee: Optional[float] = None
    fee_on_admin_codes: Optional[float] = None
    carrier_policies: Optional[Dict[str, str]] = None
    carrier_scopes: Optional[Dict[str, str]] = None
    carrier_routes: Optional[Dict[str, Dict[str, bool]]] = None
    admin_carrier_markups: Optional[Dict[str, Any]] = None
    features: Optional[Dict[str, bool]] = None
    enabled_surcharges: Optional[Dict[str, bool]] = None
    allow_ddp: Optional[bool] = None
    active: Optional[bool] = None


class ResellerProfileInput(BaseModel):
    company_name: Optional[str] = None
    notification_email: Optional[str] = None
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
    customs_signature_base64: Optional[str] = None
    carrier_routing: Optional[Dict[str, Any]] = None


class UpgradeRequestInput(BaseModel):
    requested_packages: List[str] = []
    notes: Optional[str] = ""


class CarrierCredInput(BaseModel):
    values: Dict[str, Any] = {}
    default_markup_percent: Optional[float] = None
    default_markup_rule: Optional[Dict[str, Any]] = None
    rate_card: Optional[Dict[str, Any]] = None


class RateCardInput(BaseModel):
    rate_card: Dict[str, Any]


class AdminTopUpInput(BaseModel):
    amount: float
    note: Optional[str] = ""


def _compute_effective_monthly_fee(pkgs: Dict[str, bool], pkg_fees: Dict[str, float], discount_pct: float) -> float:
    gross = 0.0
    for k, meta in MODULAR_PACKAGES.items():
        if not pkgs.get(k):
            continue
        fee_val = float(pkg_fees.get(k, meta["default_monthly_fee"]) or 0.0)
        gross += fee_val
    disc = max(0.0, min(100.0, float(discount_pct or 0.0)))
    return round(gross * (1.0 - disc / 100.0), 2)


def _enrich_reseller_doc(r: Dict[str, Any]) -> Dict[str, Any]:
    raw_pol = r.get("carrier_policies") or {}
    r["carrier_policies"] = {c["id"]: _normalize_policy(raw_pol.get(c["id"])) for c in ALL_CARRIERS}
    raw_scopes = r.get("carrier_scopes") or {}
    legacy_brt = normalize_service_scope(raw_scopes.get("brt"), "both")

    raw_routes = r.get("carrier_routes") or {}
    norm_routes: Dict[str, Dict[str, bool]] = {}
    for c in ALL_CARRIERS:
        cid = c["id"]
        norm_routes[cid] = normalize_carrier_routes(
            cid,
            raw_routes.get(cid),
            legacy_brt_scope=legacy_brt if cid == "brt" else None,
        )
    r["carrier_routes"] = norm_routes
    r["carrier_scopes"] = {
        "brt": routes_to_legacy_brt_scope(norm_routes["brt"]),
    }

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
    r["carrier_routing"] = normalize_carrier_routing(r.get("carrier_routing"), allow_inherit=False)

    pkgs = infer_packages_from_legacy(r)
    if not pkgs.get("ship_core"):
        pkgs["agency_b2b"] = False
        pkgs["ecommerce_sync"] = False
    r["packages"] = pkgs

    raw_pkg_fees = r.get("package_fees") or {}
    norm_pkg_fees = {
        k: round(float(raw_pkg_fees.get(k, meta["default_monthly_fee"]) or 0.0), 2)
        for k, meta in MODULAR_PACKAGES.items()
    }
    r["package_fees"] = norm_pkg_fees
    r["bundle_discount_percent"] = round(float(r.get("bundle_discount_percent") or 0.0), 2)
    r["included_imports_limit"] = int(r.get("included_imports_limit") if r.get("included_imports_limit") is not None else 500)
    r["extra_import_fee"] = round(float(r.get("extra_import_fee") if r.get("extra_import_fee") is not None else 0.03), 4)
    r["agency_max_subclients"] = int(r.get("agency_max_subclients") if r.get("agency_max_subclients") is not None else 25)
    r["next_renewal_date"] = r.get("next_renewal_date") or _default_next_renewal_date()
    r["cancellation_notice_days"] = int(r.get("cancellation_notice_days") if r.get("cancellation_notice_days") is not None else 15)
    r["contract_notes"] = r.get("contract_notes") or ""

    sub_bt = r.get("subscription_billing_type")
    if sub_bt not in ("instant", "postpaid"):
        sub_bt = "postpaid" if r.get("billing_type") == "postpaid" else "instant"
    r["subscription_billing_type"] = sub_bt

    if r.get("monthly_fee") is None:
        r["monthly_fee"] = _compute_effective_monthly_fee(pkgs, norm_pkg_fees, r["bundle_discount_percent"])

    eff_billing = r.get("billing_type") or "prepaid"
    r["features"] = sync_features_from_packages(pkgs, r.get("features") or {}, billing_type=eff_billing)
    return r


def _default_rate_card_for(cid: str):
    if cid == "gls":
        return default_gls_rate_card()
    if cid == "brt":
        return default_brt_rate_card()
    if cid == "poste":
        return default_poste_rate_card()
    return None


def _default_values_for(cid: str) -> Dict[str, Any]:
    if cid == "brt":
        return {"autoconfirm": False, "service_scope": "both"}
    return {}


async def _ensure_master_carriers_doc() -> Dict[str, Any]:
    doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0})
    if not doc:
        doc = {
            "id": "master_carriers",
            "carriers": {
                c["id"]: {
                    "values": _default_values_for(c["id"]),
                    "status": "unconfigured",
                    "primary_code": "",
                    "default_markup_percent": 15.0,
                    "default_markup_rule": normalize_markup_rule(15.0, 15.0, 0.0),
                    "rate_card": _default_rate_card_for(c["id"]),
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
                    "values": _default_values_for(cid),
                    "status": "unconfigured",
                    "primary_code": "",
                    "default_markup_percent": 15.0,
                    "default_markup_rule": normalize_markup_rule(15.0, 15.0, 0.0),
                    "rate_card": _default_rate_card_for(cid),
                }
                changed = True
            else:
                entry = carriers[cid]
                cleaned_vals = _filter_allowed_carrier_fields(cid, entry.get("values") or {})
                if cid == "brt":
                    cleaned_vals.setdefault("autoconfirm", False)
                    cleaned_vals.setdefault("service_scope", "both")
                if cleaned_vals != (entry.get("values") or {}):
                    entry["values"] = cleaned_vals
                    entry["primary_code"] = _extract_primary_carrier_code(cid, cleaned_vals)
                    changed = True
                if "default_markup_rule" not in entry:
                    flat_v = float(entry.get("default_markup_percent", 15.0))
                    entry["default_markup_rule"] = normalize_markup_rule(flat_v, flat_v, 0.0)
                    changed = True
                if cid in ("gls", "brt", "poste") and not entry.get("rate_card"):
                    entry["rate_card"] = _default_rate_card_for(cid)
                    changed = True
        if changed:
            await db.system_settings.update_one({"id": "master_carriers"}, {"$set": {"carriers": carriers}})
            doc["carriers"] = carriers
    return doc


@super_router.get("/master-carriers")
async def get_master_carriers(_=Depends(require_super)):
    doc = await _ensure_master_carriers_doc()
    carriers_out = {}
    for c in ALL_CARRIERS:
        cid = c["id"]
        all_c = doc.get("carriers") or {}
        entry = dict(all_c.get(cid) or {})
        entry["values"] = _filter_allowed_carrier_fields(cid, entry.get("values") or {})
        if cid == "brt":
            entry["values"].setdefault("autoconfirm", False)
            entry["values"].setdefault("service_scope", "both")
        entry["primary_code"] = _extract_primary_carrier_code(cid, entry["values"])
        if cid == "gls":
            entry["rate_card"] = normalize_gls_rate_card(entry.get("rate_card"), use_empty_fallback=False)
        elif cid == "brt":
            entry["rate_card"] = normalize_brt_rate_card(entry.get("rate_card"), use_empty_fallback=False)
        elif cid == "poste":
            entry["rate_card"] = normalize_poste_rate_card(entry.get("rate_card"), use_empty_fallback=False)
        carriers_out[cid] = entry
    return {
        "schemas": CARRIER_SCHEMAS,
        "catalog": visible_carriers_catalog(),
        "carriers": carriers_out,
    }


@super_router.put("/master-carriers/{carrier_id}")
async def save_master_carrier(carrier_id: str, inp: CarrierCredInput, _=Depends(require_super)):
    if carrier_id not in VALID_CARRIER_IDS:
        raise HTTPException(404, "Corriere non supportato")
    await _ensure_master_carriers_doc()
    vals = _filter_allowed_carrier_fields(carrier_id, inp.values or {})

    cur_doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0})
    prev_entry = ((cur_doc or {}).get("carriers") or {}).get(carrier_id) or {}
    prev_clean = _filter_allowed_carrier_fields(carrier_id, prev_entry.get("values") or {})
    merged_vals = {**prev_clean, **vals} if vals else prev_clean
    if carrier_id == "brt":
        merged_vals.setdefault("autoconfirm", False)
        merged_vals.setdefault("service_scope", "both")

    if not _has_real_carrier_credentials(carrier_id, merged_vals) and inp.rate_card is None:
        raise HTTPException(400, "Inserisci almeno un codice contratto / credenziale")

    if inp.default_markup_rule is not None:
        rule = normalize_markup_rule(inp.default_markup_rule, 15.0, 0.0)
    elif inp.default_markup_percent is not None:
        rule = normalize_markup_rule(inp.default_markup_percent, 15.0, 0.0)
    else:
        rule = normalize_markup_rule(prev_entry.get("default_markup_rule") or prev_entry.get("default_markup_percent", 15.0), 15.0, 0.0)

    primary = _extract_primary_carrier_code(carrier_id, merged_vals)
    status_val = "verified" if _has_real_carrier_credentials(carrier_id, merged_vals) else prev_entry.get("status", "unconfigured")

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
    elif carrier_id == "brt":
        raw_rc = inp.rate_card if inp.rate_card is not None else prev_entry.get("rate_card")
        payload["rate_card"] = normalize_brt_rate_card(raw_rc, use_empty_fallback=False)
    elif carrier_id == "poste":
        raw_rc = inp.rate_card if inp.rate_card is not None else prev_entry.get("rate_card")
        payload["rate_card"] = normalize_poste_rate_card(raw_rc, use_empty_fallback=False)

    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {f"carriers.{carrier_id}": payload}},
    )
    return {"ok": True, "status": status_val, "primary_code": primary, "rate_card": payload.get("rate_card")}


@super_router.post("/master-carriers/{carrier_id}/authenticate")
async def authenticate_master_carrier(carrier_id: str, _=Depends(require_super)):
    if carrier_id not in VALID_CARRIER_IDS:
        raise HTTPException(404, "Corriere non supportato")
    await _ensure_master_carriers_doc()
    cur_doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0})
    entry = ((cur_doc or {}).get("carriers") or {}).get(carrier_id) or {}
    vals = _filter_allowed_carrier_fields(carrier_id, entry.get("values") or {})
    if not _has_real_carrier_credentials(carrier_id, vals):
        raise HTTPException(400, "Inserisci prima il codice cliente/conto del corriere")
    primary = _extract_primary_carrier_code(carrier_id, vals)
    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {
            f"carriers.{carrier_id}.values": vals,
            f"carriers.{carrier_id}.status": "verified",
            f"carriers.{carrier_id}.primary_code": primary,
            f"carriers.{carrier_id}.verified_at": now_iso(),
        }},
    )
    return {"ok": True, "status": "verified", "primary_code": primary}


@super_router.put("/master-carriers/gls/rate-card")
async def save_master_gls_rate_card_endpoint(inp: RateCardInput, _=Depends(require_super)):
    await _ensure_master_carriers_doc()
    norm_rc = normalize_gls_rate_card(inp.rate_card, use_empty_fallback=False)
    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {"carriers.gls.rate_card": norm_rc}},
    )
    return {"ok": True, "rate_card": norm_rc}


@super_router.post("/master-carriers/gls/import-xlsx")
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


@super_router.put("/master-carriers/brt/rate-card")
async def save_master_brt_rate_card_endpoint(inp: RateCardInput, _=Depends(require_super)):
    await _ensure_master_carriers_doc()
    norm_rc = normalize_brt_rate_card(inp.rate_card, use_empty_fallback=False)
    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {"carriers.brt.rate_card": norm_rc}},
    )
    return {"ok": True, "rate_card": norm_rc}


@super_router.post("/master-carriers/brt/import-xlsx")
@super_router.post("/master-carriers/brt/upload-rate-card")
async def upload_master_brt_rate_card(file: UploadFile = File(...), _=Depends(require_super)):
    content = await file.read()
    try:
        parsed_rc = parse_brt_excel_rate_card(content)
    except Exception as e:
        raise HTTPException(400, f"Impossibile leggere il file Excel BRT: {e}")

    await _ensure_master_carriers_doc()
    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {"carriers.brt.rate_card": parsed_rc}},
    )
    return {"ok": True, "rate_card": parsed_rc}


@super_router.put("/master-carriers/poste/rate-card")
async def save_master_poste_rate_card_endpoint(inp: RateCardInput, _=Depends(require_super)):
    await _ensure_master_carriers_doc()
    norm_rc = normalize_poste_rate_card(inp.rate_card, use_empty_fallback=False)
    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {"carriers.poste.rate_card": norm_rc}},
    )
    return {"ok": True, "rate_card": norm_rc}


@super_router.post("/master-carriers/poste/import-xlsx")
@super_router.post("/master-carriers/poste/upload-rate-card")
async def upload_master_poste_rate_card(file: UploadFile = File(...), _=Depends(require_super)):
    content = await file.read()
    try:
        parsed_rc = parse_poste_excel_rate_card(content)
    except Exception as e:
        raise HTTPException(400, f"Impossibile leggere il file Excel Poste: {e}")

    await _ensure_master_carriers_doc()
    await db.system_settings.update_one(
        {"id": "master_carriers"},
        {"$set": {"carriers.poste.rate_card": parsed_rc}},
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
            "values": _default_values_for(carrier_id),
            "status": "unconfigured",
            "primary_code": "",
            "default_markup_percent": 15.0,
            "default_markup_rule": normalize_markup_rule(15.0, 15.0, 0.0),
            "rate_card": _default_rate_card_for(carrier_id),
        }}},
    )
    return {"ok": True}


@super_router.get("/plans")
async def list_plans(_=Depends(require_super)):
    return {"plans": PLANS, "modular_packages": MODULAR_PACKAGES}


def _current_month_prefix() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


@super_router.get("/resellers")
async def list_resellers(_=Depends(require_super)):
    resellers = await db.resellers.find({}, {"_id": 0}).sort("created_at", -1).to_list(500)
    month_prefix = _current_month_prefix()
    for r in resellers:
        _enrich_reseller_doc(r)
        uc = await db.users.count_documents({"reseller_id": r["id"], "role": "user"})
        r["users_count"] = uc
        r["user_count"] = uc
        r["shipments_count"] = await db.shipments.count_documents({
            "reseller_id": r["id"],
            "source_channel": {"$ne": "imported"},
        })
        r["imported_month_count"] = await db.shipments.count_documents({
            "reseller_id": r["id"],
            "source_channel": "imported",
            "created_at": {"$regex": f"^{month_prefix}"},
        })
        ships = await db.shipments.find(
            {"reseller_id": r["id"], "source_channel": {"$ne": "imported"}},
            {"_id": 0, "applied_fee": 1, "price": 1},
        ).to_list(10000)
        r["fees_earned"] = round(sum(float(s.get("applied_fee") or 0) for s in ships), 2)
        r["gmv"] = round(sum(float(s.get("price") or 0) for s in ships), 2)
    return resellers


@super_router.get("/subscription-requests")
async def list_super_subscription_requests(_=Depends(require_super)):
    return await db.subscription_requests.find({"status": "pending"}, {"_id": 0}).sort("created_at", -1).to_list(100)


@super_router.post("/subscription-requests/{req_id}/approve")
async def approve_super_subscription_request(req_id: str, _=Depends(require_super)):
    req = await db.subscription_requests.find_one({"id": req_id, "status": "pending"})
    if not req:
        raise HTTPException(404, "Richiesta non trovata o già gestita")
    rid = req["reseller_id"]
    res = await db.resellers.find_one({"id": rid})
    if not res:
        raise HTTPException(404, "Reseller non trovato")
    _enrich_reseller_doc(res)

    pkgs = dict(res["packages"])
    for k in req.get("requested_packages") or []:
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
    await db.subscription_requests.update_one(
        {"id": req_id},
        {"$set": {"status": "approved", "approved_at": now_iso()}},
    )
    return {"ok": True, "monthly_fee": new_monthly}


@super_router.post("/subscription-requests/{req_id}/reject")
async def reject_super_subscription_request(req_id: str, _=Depends(require_super)):
    await db.subscription_requests.update_one(
        {"id": req_id, "status": "pending"},
        {"$set": {"status": "rejected", "rejected_at": now_iso()}},
    )
    return {"ok": True}


@super_router.post("/resellers")
async def create_reseller(inp: CreateResellerInput, _=Depends(require_super)):
    raw_slug = inp.slug or inp.company_name
    slug = re.sub(r"[^a-z0-9-]", "-", raw_slug.lower().strip()).strip("-")
    slug = re.sub(r"-+", "-", slug) or f"reseller-{new_id()[:6]}"
    if await db.resellers.find_one({"slug": slug}):
        slug = f"{slug}-{new_id()[:4]}"
    admin_email_norm = inp.admin_email.lower().strip()
    if await db.users.find_one({"email": admin_email_norm}) or await db.resellers.find_one({"admin_email": admin_email_norm}):
        raise HTTPException(400, "Questa email amministratore è già registrata in questo ambiente")

    pkgs = {
        k: bool((inp.packages or DEFAULT_PACKAGES).get(k, False)) and not meta.get("coming_soon")
        for k, meta in MODULAR_PACKAGES.items()
    }
    if not any(pkgs.values()):
        pkgs["ship_core"] = True
    if not pkgs.get("ship_core"):
        pkgs["agency_b2b"] = False
        pkgs["ecommerce_sync"] = False

    pkg_fees = {
        k: round(float((inp.package_fees or {}).get(k, meta["default_monthly_fee"]) or 0.0), 2)
        for k, meta in MODULAR_PACKAGES.items()
    }
    disc_pct = round(float(inp.bundle_discount_percent or 0.0), 2)
    eff_monthly = round(float(inp.monthly_fee), 2) if inp.monthly_fee is not None else _compute_effective_monthly_fee(pkgs, pkg_fees, disc_pct)

    policies = {c["id"]: _normalize_policy(inp.carrier_policies.get(c["id"])) for c in ALL_CARRIERS}
    legacy_brt = normalize_service_scope((inp.carrier_scopes or {}).get("brt"), "both")

    routes_map: Dict[str, Dict[str, bool]] = {}
    for c in ALL_CARRIERS:
        cid = c["id"]
        routes_map[cid] = normalize_carrier_routes(
            cid,
            (inp.carrier_routes or {}).get(cid),
            legacy_brt_scope=legacy_brt if cid == "brt" else None,
        )
    scopes = {"brt": routes_to_legacy_brt_scope(routes_map["brt"])}

    clean_admin_mk = {
        k: normalize_markup_rule(v, 0.0, 0.0)
        for k, v in (inp.admin_carrier_markups or {}).items()
        if v is not None
    }
    b_type = inp.billing_type if inp.billing_type in ("prepaid", "postpaid", "instant") else "prepaid"
    sub_b_type = inp.subscription_billing_type if inp.subscription_billing_type in ("instant", "postpaid") else "instant"
    features = sync_features_from_packages(pkgs, inp.features, billing_type=b_type)
    surcharges = {**DEFAULT_SURCHARGES, **inp.enabled_surcharges}
    rid = new_id()
    reseller = {
        "id": rid,
        "company_name": inp.company_name,
        "slug": slug,
        "admin_email": admin_email_norm,
        "notification_email": (inp.notification_email or admin_email_norm).strip().lower(),
        "vat_number": inp.vat_number or "",
        "phone": inp.phone or "",
        "address": inp.address or "",
        "postal_code": inp.postal_code or "",
        "city": inp.city or "",
        "province": (inp.province or "").strip().upper()[:2],
        "country": (inp.country or "IT").strip().upper()[:2],
        "plan": inp.plan or "modular",
        "packages": pkgs,
        "package_fees": pkg_fees,
        "bundle_discount_percent": disc_pct,
        "monthly_fee": eff_monthly,
        "included_imports_limit": max(0, int(inp.included_imports_limit)),
        "extra_import_fee": round(max(0.0, float(inp.extra_import_fee)), 4),
        "agency_max_subclients": max(1, int(inp.agency_max_subclients)),
        "next_renewal_date": (inp.next_renewal_date or "").strip() or _default_next_renewal_date(),
        "cancellation_notice_days": max(0, int(inp.cancellation_notice_days)),
        "contract_notes": (inp.contract_notes or "").strip(),
        "per_shipment_fee": inp.per_shipment_fee if inp.per_shipment_fee is not None else 0.20,
        "fee_on_admin_codes": round(float(inp.fee_on_admin_codes), 2),
        "billing_type": b_type,
        "subscription_billing_type": sub_b_type,
        "credit_balance": 0.0,
        "carrier_policies": policies,
        "carrier_scopes": scopes,
        "carrier_routes": routes_map,
        "admin_carrier_markups": clean_admin_mk,
        "carrier_credentials": {},
        "carrier_routing": default_carrier_routing(allow_inherit=False),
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
    reseller["admin_credentials"] = {"email": admin_email_norm, "password": inp.admin_password}
    return reseller


@super_router.patch("/resellers/{rid}")
async def update_reseller(rid: str, inp: UpdateResellerInput, _=Depends(require_super)):
    cur = await db.resellers.find_one({"id": rid})
    if not cur:
        raise HTTPException(404, "Reseller non trovato")
    upd = inp.model_dump(exclude_unset=True)
    if not upd:
        raise HTTPException(400, "Nessun campo da aggiornare")

    enriched_cur = _enrich_reseller_doc(dict(cur))
    effective_billing = upd.get("billing_type", enriched_cur.get("billing_type", "prepaid"))

    pkgs = dict(enriched_cur["packages"])
    if "packages" in upd and upd["packages"] is not None:
        for k, meta in MODULAR_PACKAGES.items():
            if k in upd["packages"]:
                pkgs[k] = bool(upd["packages"][k]) and not meta.get("coming_soon")
        if not pkgs.get("ship_core"):
            pkgs["agency_b2b"] = False
            pkgs["ecommerce_sync"] = False
        upd["packages"] = pkgs

    pkg_fees = dict(enriched_cur["package_fees"])
    if "package_fees" in upd and upd["package_fees"] is not None:
        for k in MODULAR_PACKAGES:
            if k in upd["package_fees"]:
                pkg_fees[k] = round(float(upd["package_fees"][k] or 0.0), 2)
        upd["package_fees"] = pkg_fees

    disc_pct = round(float(upd.get("bundle_discount_percent", enriched_cur["bundle_discount_percent"]) or 0.0), 2)
    if "monthly_fee" in upd and upd["monthly_fee"] is not None:
        upd["monthly_fee"] = round(float(upd["monthly_fee"]), 2)
    elif any(k in upd for k in ("packages", "package_fees", "bundle_discount_percent")):
        upd["monthly_fee"] = _compute_effective_monthly_fee(pkgs, pkg_fees, disc_pct)

    merged_feats = {**enriched_cur["features"], **(upd.get("features") or {})}
    upd["features"] = sync_features_from_packages(pkgs, merged_feats, billing_type=effective_billing)

    if "enabled_surcharges" in upd and upd["enabled_surcharges"] is not None:
        upd["enabled_surcharges"] = {**DEFAULT_SURCHARGES, **cur.get("enabled_surcharges", {}), **upd["enabled_surcharges"]}
    if "carrier_policies" in upd and upd["carrier_policies"] is not None:
        merged_pol = dict(cur.get("carrier_policies") or {})
        for k, v in upd["carrier_policies"].items():
            merged_pol[k] = _normalize_policy(v)
        upd["carrier_policies"] = merged_pol

    if "carrier_routes" in upd and upd["carrier_routes"] is not None:
        merged_routes = dict(enriched_cur.get("carrier_routes") or {})
        for cid, r_obj in upd["carrier_routes"].items():
            if cid in VALID_CARRIER_IDS:
                merged_routes[cid] = normalize_carrier_routes(cid, r_obj)
        upd["carrier_routes"] = merged_routes
        upd["carrier_scopes"] = {"brt": routes_to_legacy_brt_scope(merged_routes.get("brt", {}))}
    elif "carrier_scopes" in upd and upd["carrier_scopes"] is not None:
        merged_sc = dict(cur.get("carrier_scopes") or {})
        for k, v in upd["carrier_scopes"].items():
            merged_sc[k] = normalize_service_scope(v, "both")
        upd["carrier_scopes"] = merged_sc
        if "brt" in merged_sc:
            merged_routes = dict(enriched_cur.get("carrier_routes") or {})
            merged_routes["brt"] = default_carrier_routes("brt", merged_sc["brt"])
            upd["carrier_routes"] = merged_routes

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


async def _compute_reseller_billing_data(rid: str, date_from: str = "", date_to: str = "") -> Dict[str, Any]:
    res = await db.resellers.find_one({"id": rid}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Reseller non trovato")
    _enrich_reseller_doc(res)

    q: Dict[str, Any] = {
        "reseller_id": rid,
        "status": {"$nin": ["cancelled", "awaiting_payment", "failed", "dispatch_failed"]},
    }
    if date_from or date_to:
        dt_q: Dict[str, Any] = {}
        if date_from:
            dt_q["$gte"] = f"{date_from.strip()}T00:00:00"
        if date_to:
            dt_q["$lte"] = f"{date_to.strip()}T23:59:59"
        q["created_at"] = dt_q

    ships = await db.shipments.find(q, {"_id": 0}).sort("created_at", -1).to_list(10000)
    users_list = await db.users.find({"reseller_id": rid}, {"_id": 0}).to_list(2000)
    users_by_id = {u["id"]: u for u in users_list}

    amount_due_standard = 0.0
    admin_margin_earned = 0.0
    fees_due_master = 0.0
    amount_due_premium = 0.0
    imported_count = 0
    origin_groups: Dict[str, Dict[str, Any]] = {}

    for s in ships:
        if s.get("source_channel") == "imported":
            imported_count += 1
            s["_calc_transport_due"] = 0.0
            s["_calc_fee_due"] = 0.0
            s["_calc_admin_due"] = 0.0
            continue

        owner = s.get("contract_owner") or ("admin" if s.get("on_master_codes", True) else "reseller")
        fee_val = round(float(s.get("applied_fee") or 0.0), 2)
        if owner == "admin":
            trans_val = round(float(s.get("reseller_transport_cost") or s.get("reseller_cost") or 0.0), 2)
            base_c = round(float(s.get("carrier_cost") or trans_val), 2)
            adm_margin = round(max(0.0, trans_val - base_c), 2)
            amount_due_standard += trans_val
            admin_margin_earned += adm_margin
            fees_due_master += fee_val
        else:
            trans_val = 0.0
            amount_due_premium += fee_val

        tot_line = round(trans_val + fee_val, 2)
        s["_calc_transport_due"] = trans_val
        s["_calc_fee_due"] = fee_val
        s["_calc_admin_due"] = tot_line

        uid = s.get("user_id") or rid
        u_obj = users_by_id.get(uid)
        is_direct = (not u_obj) or (u_obj.get("role") == "reseller_admin")
        g_key = f"direct:{rid}" if is_direct else f"user:{uid}"
        g_name = f"{res.get('company_name', 'Reseller')} (Dirette)" if is_direct else (u_obj.get("company_name") or s.get("user_company_name") or u_obj.get("email") or "Sub-Cliente")
        if g_key not in origin_groups:
            origin_groups[g_key] = {
                "group_key": g_key,
                "company_name": g_name,
                "is_reseller_direct": is_direct,
                "client_billing_type": (u_obj or {}).get("billing_type", "instant"),
                "shipments_count": 0,
                "transport_due": 0.0,
                "fees_due": 0.0,
                "total_due": 0.0,
            }
        grp = origin_groups[g_key]
        grp["shipments_count"] += 1
        grp["transport_due"] = round(grp["transport_due"] + trans_val, 2)
        grp["fees_due"] = round(grp["fees_due"] + fee_val, 2)
        grp["total_due"] = round(grp["total_due"] + tot_line, 2)

    inc_limit = int(res.get("included_imports_limit") or 0)
    extra_fee_unit = float(res.get("extra_import_fee") or 0.0)
    overage_imports = max(0, imported_count - inc_limit)
    import_overage_due = round(overage_imports * extra_fee_unit, 2)
    subscription_due = round(float(res.get("monthly_fee") or 0.0), 2) if res.get("subscription_billing_type") == "postpaid" else 0.0

    fees_due_total = round(fees_due_master + amount_due_premium + import_overage_due, 2)
    amount_due_total = round(amount_due_standard + fees_due_total + subscription_due, 2)
    ledger = await db.reseller_ledger.find({"reseller_id": rid}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)

    return {
        "reseller": res,
        "shipments_total": len(ships),
        "imported_shipments_count": imported_count,
        "overage_imports_count": overage_imports,
        "import_overage_due": import_overage_due,
        "subscription_due": subscription_due,
        "amount_due_standard": round(amount_due_standard, 2),
        "admin_margin_earned": round(admin_margin_earned, 2),
        "fees_due_master": round(fees_due_master, 2),
        "amount_due_premium": round(amount_due_premium, 2),
        "fees_due_total": fees_due_total,
        "amount_due_total": amount_due_total,
        "breakdown_by_origin": list(origin_groups.values()),
        "recent_shipments": [s for s in ships if s.get("source_channel") != "imported"][:200],
        "ledger": ledger,
    }


@super_router.get("/resellers/{rid}/billing")
async def get_reseller_billing(rid: str, date_from: str = "", date_to: str = "", _=Depends(require_super)):
    return await _compute_reseller_billing_data(rid, date_from=date_from, date_to=date_to)


@super_router.get("/resellers/{rid}/billing/export")
async def export_reseller_billing(rid: str, date_from: str = "", date_to: str = "", _=Depends(require_super)):
    report = await _compute_reseller_billing_data(rid, date_from=date_from, date_to=date_to)
    wb = Workbook()
    ws = wb.active
    ws.title = "Contabilita"
    ws.append(["Data", "Tracking", "Origine", "Corriere", "Contratto", "Trasporto (€)", "Comm. Piatt. (€)", "Totale (€)"])
    for s in report["recent_shipments"]:
        owner = s.get("contract_owner") or ("admin" if s.get("on_master_codes", True) else "reseller")
        ws.append([
            (s.get("created_at") or "")[:10],
            s.get("tracking_number", ""),
            s.get("user_company_name") or report["reseller"].get("company_name", ""),
            s.get("carrier_name", ""),
            "Admin" if owner == "admin" else "Reseller",
            float(s.get("_calc_transport_due") or 0),
            float(s.get("_calc_fee_due") or 0),
            float(s.get("_calc_admin_due") or 0),
        ])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    slug = report["reseller"].get("slug") or "reseller"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=contabilita-{slug}.xlsx"},
    )


@reseller_router.get("/accounting")
async def get_reseller_accounting(
    client_id: str = "",
    date_from: str = "",
    date_to: str = "",
    user=Depends(require_admin),
):
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Reseller non associato")

    sub_users = await db.users.find({"reseller_id": rid, "role": "user"}, {"_id": 0}).to_list(2000)
    sub_map = {u["id"]: u for u in sub_users}
    sub_ids = list(sub_map.keys())

    if not sub_ids:
        return {
            "totals": {
                "reseller_cost_total": 0.0,
                "fees_total": 0.0,
                "client_price_total": 0.0,
                "margin_total": 0.0,
                "shipments_count": 0,
            },
            "clients_summary": [],
            "shipments": [],
        }

    target_ids = [client_id] if (client_id and client_id in sub_map) else sub_ids
    q: Dict[str, Any] = {
        "reseller_id": rid,
        "user_id": {"$in": target_ids},
        "source_channel": {"$ne": "imported"},
        "status": {"$nin": ["cancelled", "awaiting_payment", "failed", "dispatch_failed"]},
    }
    if date_from or date_to:
        dt_q: Dict[str, Any] = {}
        if date_from:
            dt_q["$gte"] = f"{date_from.strip()}T00:00:00"
        if date_to:
            dt_q["$lte"] = f"{date_to.strip()}T23:59:59"
        q["created_at"] = dt_q

    ships = await db.shipments.find(q, {"_id": 0}).sort("created_at", -1).to_list(10000)

    summary_map: Dict[str, Dict[str, Any]] = {}
    for uid in target_ids:
        u = sub_map[uid]
        summary_map[uid] = {
            "user_id": uid,
            "company_name": u.get("company_name") or u.get("email") or "Sub-Cliente",
            "billing_type": u.get("billing_type") or "instant",
            "shipments_count": 0,
            "reseller_cost_total": 0.0,
            "fees_total": 0.0,
            "client_price_total": 0.0,
            "unbilled_amount": 0.0,
            "unbilled_count": 0,
            "margin_total": 0.0,
        }

    tot_reseller_cost = 0.0
    tot_fees = 0.0
    tot_client_price = 0.0
    tot_margin = 0.0

    for s in ships:
        uid = s.get("user_id")
        if uid not in summary_map:
            continue
        fee_val = round(float(s.get("applied_fee") or 0.0), 2)
        res_cost = round(float(s.get("reseller_cost") or (float(s.get("reseller_transport_cost") or 0.0) + fee_val)), 2)
        cli_price = round(float(s.get("price") or 0.0), 2)
        margin_val = round(cli_price - res_cost, 2)

        s["_reseller_cost"] = res_cost
        s["_applied_fee"] = fee_val
        s["_margin"] = margin_val
        s["user_company_name"] = summary_map[uid]["company_name"]

        grp = summary_map[uid]
        grp["shipments_count"] += 1
        grp["reseller_cost_total"] = round(grp["reseller_cost_total"] + res_cost, 2)
        grp["fees_total"] = round(grp["fees_total"] + fee_val, 2)
        grp["client_price_total"] = round(grp["client_price_total"] + cli_price, 2)
        grp["margin_total"] = round(grp["margin_total"] + margin_val, 2)

        if grp["billing_type"] == "postpaid" and not s.get("invoiced"):
            grp["unbilled_amount"] = round(grp["unbilled_amount"] + cli_price, 2)
            grp["unbilled_count"] += 1

        tot_reseller_cost += res_cost
        tot_fees += fee_val
        tot_client_price += cli_price
        tot_margin += margin_val

    return {
        "totals": {
            "reseller_cost_total": round(tot_reseller_cost, 2),
            "fees_total": round(tot_fees, 2),
            "client_price_total": round(tot_client_price, 2),
            "margin_total": round(tot_margin, 2),
            "shipments_count": len(ships),
        },
        "clients_summary": list(summary_map.values()),
        "shipments": ships[:300],
    }


@super_router.get("/overview")
async def super_overview(_=Depends(require_super)):
    resellers = await db.resellers.find({}, {"_id": 0}).to_list(500)
    ships = await db.shipments.find(
        {"source_channel": {"$ne": "imported"}},
        {"_id": 0, "price": 1, "applied_fee": 1, "on_master_codes": 1},
    ).to_list(20000)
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
    _enrich_reseller_doc(res)
    ships = await db.shipments.find(
        {
            "reseller_id": rid,
            "source_channel": {"$ne": "imported"},
            "platform_invoiced": {"$ne": True},
            "status": {"$nin": ["cancelled", "awaiting_payment", "failed", "dispatch_failed"]},
        },
        {"_id": 0, "id": 1, "applied_fee": 1, "reseller_transport_cost": 1, "reseller_cost": 1, "on_master_codes": 1, "contract_owner": 1}
    ).to_list(5000)
    is_postpaid = res.get("billing_type") == "postpaid"
    subscription = float(res.get("monthly_fee") or 0) if res.get("subscription_billing_type") == "postpaid" else 0.0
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


@reseller_router.get("/subscription")
async def get_reseller_subscription(user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        return {
            "role": "super_admin",
            "packages": {k: True for k in MODULAR_PACKAGES},
            "carrier_policies": {c["id"]: "admin_only" for c in ALL_CARRIERS},
            "modular_packages": MODULAR_PACKAGES,
            "monthly_fee": 0.0,
            "subscription_billing_type": "postpaid",
            "usage": {"imported_this_month": 0, "included_imports_limit": 999999, "extra_import_fee": 0.0, "subclients_count": 0, "agency_max_subclients": 999999},
        }
    res = await db.resellers.find_one({"id": rid}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Profilo reseller non trovato")
    _enrich_reseller_doc(res)

    month_prefix = _current_month_prefix()
    imported_month = await db.shipments.count_documents({
        "reseller_id": rid,
        "source_channel": "imported",
        "created_at": {"$regex": f"^{month_prefix}"},
    })
    subclients_cnt = await db.users.count_documents({"reseller_id": rid, "role": "user"})
    inc_limit = int(res.get("included_imports_limit") or 0)
    extra_fee = float(res.get("extra_import_fee") or 0.0)
    overage_cnt = max(0, imported_month - inc_limit)
    overage_cost = round(overage_cnt * extra_fee, 2)

    invoices = await db.platform_invoices.find({"reseller_id": rid}, {"_id": 0}).sort("created_at", -1).to_list(50)
    upgrade_reqs = await db.subscription_requests.find({"reseller_id": rid}, {"_id": 0}).sort("created_at", -1).limit(10).to_list(10)

    return {
        "reseller_id": rid,
        "company_name": res.get("company_name", ""),
        "billing_type": res.get("billing_type", "prepaid"),
        "subscription_billing_type": res.get("subscription_billing_type", "instant"),
        "credit_balance": round(float(res.get("credit_balance") or 0.0), 2),
        "packages": res["packages"],
        "carrier_policies": res["carrier_policies"],
        "package_fees": res["package_fees"],
        "bundle_discount_percent": res["bundle_discount_percent"],
        "monthly_fee": res["monthly_fee"],
        "fee_on_admin_codes": res.get("fee_on_admin_codes", 0.50),
        "per_shipment_fee": res.get("per_shipment_fee", 0.20),
        "next_renewal_date": res["next_renewal_date"],
        "cancellation_notice_days": res["cancellation_notice_days"],
        "contract_notes": res["contract_notes"],
        "modular_packages": MODULAR_PACKAGES,
        "usage": {
            "month": month_prefix,
            "imported_this_month": imported_month,
            "included_imports_limit": inc_limit,
            "extra_import_fee": extra_fee,
            "overage_count": overage_cnt,
            "overage_estimated_cost": overage_cost,
            "subclients_count": subclients_cnt,
            "agency_max_subclients": res["agency_max_subclients"],
        },
        "platform_invoices": invoices,
        "upgrade_requests": upgrade_reqs,
    }


@reseller_router.post("/subscription/upgrade-checkout")
async def checkout_subscription_upgrade(inp: UpgradeRequestInput, user=Depends(require_admin)):
    import stripe
    from mail import FRONTEND_URL

    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Reseller non associato")
    res = await db.resellers.find_one({"id": rid}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Reseller non trovato")
    _enrich_reseller_doc(res)

    if res.get("subscription_billing_type") != "instant":
        raise HTTPException(400, "Il tuo piano pacchetti è regolato a fine mese: usa la richiesta di attivazione.")

    valid_reqs = [
        p for p in inp.requested_packages
        if p in MODULAR_PACKAGES and not MODULAR_PACKAGES[p].get("coming_soon") and not res["packages"].get(p)
    ]
    if not valid_reqs:
        raise HTTPException(400, "Seleziona almeno un modulo disponibile da attivare")

    if "agency_b2b" in valid_reqs and not res["packages"].get("ship_core") and "ship_core" not in valid_reqs:
        raise HTTPException(400, "Il modulo Agency B2B2B richiede l'attivazione del modulo Ship Core.")
    if "ecommerce_sync" in valid_reqs and not res["packages"].get("ship_core") and "ship_core" not in valid_reqs:
        raise HTTPException(400, "Il modulo E-commerce & Marketplace richiede l'attivazione del modulo Ship Core.")

    disc = float(res.get("bundle_discount_percent") or 0.0)
    added_gross = sum(float(res["package_fees"].get(k, MODULAR_PACKAGES[k]["default_monthly_fee"]) or 0.0) for k in valid_reqs)
    added_net = round(added_gross * (1.0 - disc / 100.0), 2)
    vat = round(added_net * 0.22, 2)
    grand_total = round(added_net + vat, 2)

    if grand_total <= 0:
        pkgs = dict(res["packages"])
        for k in valid_reqs:
            pkgs[k] = True
        new_monthly = _compute_effective_monthly_fee(pkgs, res["package_fees"], disc)
        new_feats = sync_features_from_packages(pkgs, res.get("features") or {}, billing_type=res.get("billing_type", "prepaid"))
        await db.resellers.update_one({"id": rid}, {"$set": {"packages": pkgs, "monthly_fee": new_monthly, "features": new_feats}})
        return {"activated_immediately": True}

    if not stripe.api_key:
        raise HTTPException(400, "Gateway di pagamento istantaneo (Stripe) non configurato")

    names_str = ", ".join(MODULAR_PACKAGES[k]["name"] for k in valid_reqs)
    origin = FRONTEND_URL.rstrip("/")
    try:
        session = stripe.checkout.Session.create(
            mode="payment",
            line_items=[{
                "price_data": {
                    "currency": "eur",
                    "product_data": {
                        "name": f"Attivazione Moduli SpedPortal: {names_str}",
                        "description": f"Canone mensile + IVA 22% (Imponibile € {added_net:.2f} + IVA € {vat:.2f})",
                    },
                    "unit_amount": int(round(grand_total * 100)),
                },
                "quantity": 1,
            }],
            success_url=f"{origin}/payment/success?session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=f"{origin}/admin/subscription",
            metadata={
                "kind": "package_upgrade",
                "reseller_id": rid,
                "user_id": user["id"],
                "packages": ",".join(valid_reqs),
            },
        )
    except Exception as e:
        raise HTTPException(500, f"Errore inizializzazione pagamento Stripe: {e}")

    await db.payment_transactions.insert_one({
        "session_id": session.id,
        "kind": "package_upgrade",
        "user_id": user["id"],
        "reseller_id": rid,
        "requested_packages": valid_reqs,
        "subtotal": added_net,
        "vat": vat,
        "amount": grand_total,
        "currency": "eur",
        "status": "initiated",
        "payment_status": "pending",
        "created_at": now_iso(),
        "updated_at": now_iso(),
    })
    return {"checkout_url": session.url, "session_id": session.id}


@reseller_router.post("/subscription/upgrade-request")
async def request_subscription_upgrade(inp: UpgradeRequestInput, user=Depends(require_admin)):
    from mail import send_email

    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Reseller non associato")
    res = await db.resellers.find_one({"id": rid}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Reseller non trovato")
    _enrich_reseller_doc(res)

    valid_reqs = [
        p for p in inp.requested_packages
        if p in MODULAR_PACKAGES and not MODULAR_PACKAGES[p].get("coming_soon")
    ]
    if not valid_reqs:
        raise HTTPException(400, "Seleziona almeno un modulo disponibile da attivare")

    if "agency_b2b" in valid_reqs and not res["packages"].get("ship_core") and "ship_core" not in valid_reqs:
        raise HTTPException(400, "Il modulo Agency B2B2B richiede l'attivazione del modulo Ship Core.")
    if "ecommerce_sync" in valid_reqs and not res["packages"].get("ship_core") and "ship_core" not in valid_reqs:
        raise HTTPException(400, "Il modulo E-commerce & Marketplace richiede l'attivazione del modulo Ship Core.")

    clean_notes = (inp.notes or "").strip()
    doc = {
        "id": new_id(),
        "reseller_id": rid,
        "reseller_name": res.get("company_name", ""),
        "reseller_email": res.get("admin_email", ""),
        "requested_packages": valid_reqs,
        "notes": clean_notes,
        "status": "pending",
        "created_at": now_iso(),
    }
    await db.subscription_requests.insert_one(doc)
    doc.pop("_id", None)

    try:
        s_doc = await db.system_settings.find_one({"id": "platform_settings"}, {"_id": 0})
        super_to = (s_doc or {}).get("notification_email") or "admin@spedportal.it"
        pkg_names = ", ".join(MODULAR_PACKAGES[k]["name"] for k in valid_reqs)
        notes_html = f"<p>Note: {clean_notes}</p>" if clean_notes else ""
        await send_email(
            to=super_to,
            subject=f"SpedPortal · Richiesta Upgrade Moduli ({res.get('company_name', '')})",
            html=(
                f"<p>Il reseller <b>{res.get('company_name', '')}</b> ({res.get('admin_email', '')}) ha richiesto "
                f"l'attivazione dei seguenti moduli (fatturazione fine mese):</p>"
                f"<p><b>{pkg_names}</b></p>"
                f"{notes_html}"
                f"<p>Accedi al Pannello Super Admin per approvare l'attivazione.</p>"
            ),
        )
    except Exception:
        pass

    return {"ok": True, "request": doc}


@reseller_router.get("/profile")
async def get_reseller_profile(user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        return {"company_name": user.get("company_name", "SpedPortal Admin"), "role": "super_admin"}
    res = await db.resellers.find_one({"id": rid}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Profilo reseller non trovato")
    _enrich_reseller_doc(res)
    res["plan_details"] = PLANS.get(res.get("plan", "ship_core"))
    res["platform_invoices"] = await db.platform_invoices.find({"reseller_id": rid}, {"_id": 0}).sort("created_at", -1).to_list(100)
    res["ledger"] = await db.reseller_ledger.find({"reseller_id": rid}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)
    return res


@reseller_router.patch("/profile")
@reseller_router.put("/profile")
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
    if "carrier_routing" in upd:
        upd["carrier_routing"] = normalize_carrier_routing(upd["carrier_routing"], allow_inherit=False)
    await db.resellers.update_one({"id": rid}, {"$set": upd})
    u_sync = {}
    if "company_name" in upd:
        u_sync["company_name"] = upd["company_name"]
    if "phone" in upd:
        u_sync["phone"] = upd["phone"]
    if u_sync:
        await db.users.update_many({"reseller_id": rid, "role": "reseller_admin"}, {"$set": u_sync})
    return {"ok": True}


def _extract_limits_summary(master_doc: Dict[str, Any]) -> Dict[str, Any]:
    m_carriers = (master_doc or {}).get("carriers") or {}
    gls_rc = normalize_gls_rate_card((m_carriers.get("gls") or {}).get("rate_card"), use_empty_fallback=False)
    brt_rc = normalize_brt_rate_card((m_carriers.get("brt") or {}).get("rate_card"), use_empty_fallback=False)
    poste_rc = normalize_poste_rate_card((m_carriers.get("poste") or {}).get("rate_card"), use_empty_fallback=False)
    return {
        "gls": gls_rc.get("limits") or default_gls_limits(),
        "brt": brt_rc.get("limits") or default_brt_limits(),
        "poste": poste_rc.get("limits") or DEFAULT_POSTE_LIMITS,
        "dhl": {"note": "Limiti standard DHL Express (max 70 kg/collo, 300 cm)"},
        "ups": {"note": "Limiti standard UPS (max 70 kg/collo, 274 cm lato lungo)"},
        "tnt": {"note": "Limiti standard FedEx Express/Economy (max 68 kg/collo)"},
    }


@reseller_router.get("/carriers")
async def get_reseller_carriers(user=Depends(require_admin)):
    rid = user.get("reseller_id")
    master_doc = await _ensure_master_carriers_doc()
    limits_map = _extract_limits_summary(master_doc)

    if not rid:
        m_brt_scope = normalize_service_scope(
            (((master_doc.get("carriers") or {}).get("brt") or {}).get("values") or {}).get("service_scope"),
            "both",
        )
        all_routes = {c["id"]: default_carrier_routes(c["id"], m_brt_scope if c["id"] == "brt" else None) for c in ALL_CARRIERS}
        return {
            "schemas": CARRIER_SCHEMAS,
            "catalog": visible_carriers_catalog(),
            "policies": {},
            "carrier_scopes": {"brt": m_brt_scope},
            "carrier_routes": all_routes,
            "carrier_limits": limits_map,
            "credentials": {},
        }

    res = await db.resellers.find_one({"id": rid}, {"_id": 0})
    _enrich_reseller_doc(res)
    policies = res.get("carrier_policies") or {}
    res_routes = res.get("carrier_routes") or {}
    creds = dict(res.get("carrier_credentials") or {})

    master_brt_scope = normalize_service_scope(
        (((master_doc.get("carriers") or {}).get("brt") or {}).get("values") or {}).get("service_scope"),
        "both",
    )

    for cid, entry in list(creds.items()):
        if isinstance(entry, dict):
            e_copy = dict(entry)
            e_copy["values"] = _filter_allowed_carrier_fields(cid, e_copy.get("values") or {})
            if cid == "brt":
                e_copy["values"].setdefault("autoconfirm", False)
                e_copy["values"].setdefault("service_scope", "both")
            e_copy["primary_code"] = _extract_primary_carrier_code(cid, e_copy["values"])
            if cid == "gls":
                e_copy["rate_card"] = normalize_gls_rate_card(e_copy.get("rate_card"), use_empty_fallback=True)
            elif cid == "brt":
                e_copy["rate_card"] = normalize_brt_rate_card(e_copy.get("rate_card"), use_empty_fallback=True)
            elif cid == "poste":
                e_copy["rate_card"] = normalize_poste_rate_card(e_copy.get("rate_card"), use_empty_fallback=True)
            creds[cid] = e_copy

    effective_routes: Dict[str, Dict[str, bool]] = {}
    for c in ALL_CARRIERS:
        cid = c["id"]
        pol = _normalize_policy(policies.get(cid))
        r_rt = normalize_carrier_routes(cid, res_routes.get(cid))
        if cid == "brt":
            if pol == "reseller_only":
                own_sc = normalize_service_scope(((creds.get("brt") or {}).get("values") or {}).get("service_scope"), "both")
                r_rt = intersect_carrier_routes("brt", default_carrier_routes("brt", own_sc), r_rt)
            else:
                r_rt = intersect_carrier_routes("brt", default_carrier_routes("brt", master_brt_scope), r_rt)
        effective_routes[cid] = r_rt

    effective_brt_scope = routes_to_legacy_brt_scope(effective_routes.get("brt", {}))

    catalog = visible_carriers_catalog()
    pol_map = {c["id"]: _normalize_policy(policies.get(c["id"])) for c in catalog}
    carriers_list = [
        {"carrier_id": c["id"], "name": c["name"], "policy": pol_map[c["id"]]}
        for c in catalog
        if pol_map[c["id"]] != "disabled"
    ]

    return {
        "schemas": CARRIER_SCHEMAS,
        "catalog": catalog,
        "carriers": carriers_list,
        "policies": pol_map,
        "carrier_scopes": {"brt": effective_brt_scope},
        "carrier_routes": effective_routes,
        "carrier_limits": limits_map,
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
    vals = _filter_allowed_carrier_fields(carrier_id, inp.values or {})
    prev_entry = ((res.get("carrier_credentials") or {}).get(carrier_id)) or {}
    prev_clean = _filter_allowed_carrier_fields(carrier_id, prev_entry.get("values") or {})
    merged_vals = {**prev_clean, **vals} if vals else prev_clean
    if carrier_id == "brt":
        merged_vals.setdefault("autoconfirm", False)
        merged_vals.setdefault("service_scope", "both")

    if not _has_real_carrier_credentials(carrier_id, merged_vals) and inp.rate_card is None:
        raise HTTPException(400, "Inserisci almeno un codice contratto / credenziale")

    primary = _extract_primary_carrier_code(carrier_id, merged_vals)
    status_val = "verified" if _has_real_carrier_credentials(carrier_id, merged_vals) else prev_entry.get("status", "unconfigured")
    payload: Dict[str, Any] = {
        "values": merged_vals,
        "status": status_val,
        "primary_code": primary,
        "verified_at": now_iso(),
    }
    if carrier_id == "gls":
        raw_rc = inp.rate_card if inp.rate_card is not None else prev_entry.get("rate_card")
        payload["rate_card"] = normalize_gls_rate_card(raw_rc, use_empty_fallback=True)
    elif carrier_id == "brt":
        raw_rc = inp.rate_card if inp.rate_card is not None else prev_entry.get("rate_card")
        payload["rate_card"] = normalize_brt_rate_card(raw_rc, use_empty_fallback=True)
    elif carrier_id == "poste":
        raw_rc = inp.rate_card if inp.rate_card is not None else prev_entry.get("rate_card")
        payload["rate_card"] = normalize_poste_rate_card(raw_rc, use_empty_fallback=True)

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


@reseller_router.post("/carriers/brt/upload-rate-card")
async def upload_reseller_brt_rate_card(file: UploadFile = File(...), user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Reseller non associato")
    res = await db.resellers.find_one({"id": rid})
    pol = _normalize_policy((res.get("carrier_policies") or {}).get("brt"))
    if pol != "reseller_only":
        raise HTTPException(403, "BRT non è configurato in modalità 'Codici Propri Reseller'")

    content = await file.read()
    try:
        parsed_rc = parse_brt_excel_rate_card(content)
    except Exception as e:
        raise HTTPException(400, f"Impossibile leggere il file Excel BRT: {e}")

    await db.resellers.update_one(
        {"id": rid},
        {"$set": {"carrier_credentials.brt.rate_card": parsed_rc}},
    )
    return {"ok": True, "rate_card": parsed_rc}


@reseller_router.post("/carriers/poste/upload-rate-card")
async def upload_reseller_poste_rate_card(file: UploadFile = File(...), user=Depends(require_admin)):
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Reseller non associato")
    res = await db.resellers.find_one({"id": rid})
    pol = _normalize_policy((res.get("carrier_policies") or {}).get("poste"))
    if pol != "reseller_only":
        raise HTTPException(403, "Poste Italiane non è configurato in modalità 'Codici Propri Reseller'")

    content = await file.read()
    try:
        parsed_rc = parse_poste_excel_rate_card(content)
    except Exception as e:
        raise HTTPException(400, f"Impossibile leggere il file Excel Poste: {e}")

    await db.resellers.update_one(
        {"id": rid},
        {"$set": {"carrier_credentials.poste.rate_card": parsed_rc}},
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
    demo_routes = {c["id"]: default_carrier_routes(c["id"]) for c in ALL_CARRIERS}
    demo_packages = {k: not meta.get("coming_soon") for k, meta in MODULAR_PACKAGES.items()}
    demo_pkg_fees = {k: meta["default_monthly_fee"] for k, meta in MODULAR_PACKAGES.items()}
    demo_features = sync_features_from_packages(demo_packages, {}, billing_type="postpaid")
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
            "plan": "full_suite",
            "packages": demo_packages,
            "package_fees": demo_pkg_fees,
            "bundle_discount_percent": 15.0,
            "monthly_fee": _compute_effective_monthly_fee(demo_packages, demo_pkg_fees, 15.0),
            "included_imports_limit": 2500,
            "extra_import_fee": 0.03,
            "agency_max_subclients": 250,
            "next_renewal_date": _default_next_renewal_date(),
            "cancellation_notice_days": 15,
            "contract_notes": "Piano Demo Suite Completa",
            "per_shipment_fee": 0.15,
            "fee_on_admin_codes": 0.50,
            "billing_type": "postpaid",
            "subscription_billing_type": "postpaid",
            "credit_balance": 0.0,
            "carrier_policies": demo_policies,
            "carrier_scopes": {"brt": "both"},
            "carrier_routes": demo_routes,
            "admin_carrier_markups": {},
            "carrier_credentials": {},
            "carrier_routing": default_carrier_routing(allow_inherit=False),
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
                "plan": "full_suite",
                "packages": demo_packages,
                "package_fees": demo_pkg_fees,
                "bundle_discount_percent": 15.0,
                "monthly_fee": _compute_effective_monthly_fee(demo_packages, demo_pkg_fees, 15.0),
                "included_imports_limit": 2500,
                "extra_import_fee": 0.03,
                "billing_type": "postpaid",
                "subscription_billing_type": "postpaid",
                "carrier_policies": demo_policies,
                "carrier_scopes": {"brt": "both"},
                "carrier_routes": demo_routes,
                "features": demo_features,
                "enabled_surcharges": demo_surcharges,
                "allow_ddp": True,
                "active": True,
            }},
        )
