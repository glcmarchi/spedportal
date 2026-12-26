import os
import re
import io
import math
import time
import base64
import logging
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
import httpx
import openpyxl

from carriers.base import CarrierProvider, register_provider

logger = logging.getLogger("spedportal.poste")

POSTE_COLLAUDO_BASE = "https://apid.gp.posteitaliane.it/dev/kindergarden"
POSTE_PROD_BASE = "https://apiw.gp.posteitaliane.it/gp/internet"

POSTE_COLLAUDO_SCOPE = "api://8f0f2c58-19a8-45ef-9f9e-8bcb0acc7657/.default"
POSTE_PROD_SCOPE = "https://postemarketplace.onmicrosoft.com/d6a78063-5570-4a87-bbd7-07326e6855d1/.default"

_TOKEN_CACHE: Dict[str, Dict[str, Any]] = {}

EU_POSTE_COUNTRIES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE",
}

ITALY_ISLAND_PREFIXES = (
    "07", "08", "09",  # Sardegna
    "90", "91", "92", "93", "94", "95", "96", "97", "98",  # Sicilia
)
ITALY_MINOR_ISLANDS_CAPS = {
    "04020", "04027", "57030", "57031", "57032", "57033", "57034", "57036",
    "57037", "57038", "57039", "58012", "58013", "58018", "71040",
    "80070", "80071", "80073", "80074", "80075", "80076", "80077",
    "80079", "80081", "90010", "91017", "91023", "92010", "98050", "98055",
}

ISO2_TO_ISO4: Dict[str, str] = {
    "IT": "ITA1", "SM": "SMR1", "VA": "VAT1",
    "AT": "AUT1", "BE": "BEL1", "BG": "BGR1", "HR": "HRV1", "CY": "CYP1",
    "CZ": "CZE1", "DK": "DNK1", "EE": "EST1", "FI": "FIN1", "FR": "FRA1",
    "DE": "GER1", "GR": "GRC1", "HU": "HUN1", "IE": "IRL1", "LV": "LVA1",
    "LT": "LTU1", "LU": "LUX1", "MT": "MLT1", "NL": "NLD1", "PL": "POL1",
    "PT": "POR1", "RO": "ROU1", "SK": "RSL1", "SI": "SVN1", "ES": "SPA1",
    "SE": "SWE1", "GB": "GBR1", "UK": "GBR1", "CH": "CHE1", "NO": "NOR1",
    "US": "USA1", "CA": "CAN1", "AU": "AUS1", "JP": "JPN1", "CN": "CHN1",
    "BR": "BRA1", "AR": "ARG1", "MX": "MEX1", "TR": "TUR1", "AE": "ARE1",
    "SA": "SAU1", "IN": "IND1", "KR": "KOR1", "SG": "SGP1", "HK": "HKG1",
    "ZA": "ZAF1", "IL": "ISR1", "TH": "THA1", "NZ": "NZL1",
}


def _to_iso4(iso2: str) -> str:
    cc = (iso2 or "IT").strip().upper()[:2]
    if cc in ISO2_TO_ISO4:
        return ISO2_TO_ISO4[cc]
    return f"{cc}1".ljust(4, "1")[:4]


def _is_italian_island(postal_code: str) -> bool:
    cap = re.sub(r"\D", "", str(postal_code or ""))
    if len(cap) != 5:
        return False
    return cap[:2] in ITALY_ISLAND_PREFIXES or cap in ITALY_MINOR_ISLANDS_CAPS


def _normalize_poste_date(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    m_iso = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m_iso:
        return f"{m_iso.group(1)}-{int(m_iso.group(2)):02d}-{int(m_iso.group(3)):02d}"
    m_it = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", s)
    if m_it:
        return f"{m_it.group(3)}-{int(m_it.group(2)):02d}-{int(m_it.group(1)):02d}"
    m_it2 = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2})(?:\s|$)", s)
    if m_it2:
        return f"20{m_it2.group(3)}-{int(m_it2.group(2)):02d}-{int(m_it2.group(1)):02d}"
    return ""


def _normalize_poste_ts(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    d_iso = _normalize_poste_date(s)
    m_t = re.search(r"(\d{1,2})[:.](\d{2})(?::\d{2})?", s[8:] if len(s) > 8 else s)
    t_str = f"{int(m_t.group(1)):02d}:{int(m_t.group(2)):02d}" if m_t else ""
    if d_iso:
        return f"{d_iso} {t_str}".strip()
    return s


def _extract_poste_return_tracking(events: List[Dict[str, Any]], original_tn: str = "") -> Optional[str]:
    orig_clean = re.sub(r"\s+", "", (original_tn or "").strip().upper())
    for ev in events:
        lbl = ev.get("label") or ""
        low = lbl.lower()
        if not any(k in low for k in ("reso", "restituit", "restituzione", "rientro")):
            continue
        m = re.search(r"(?:codice|spediz(?:ione)?|ldv|lettera)\s*[:#]?\s*([A-Z0-9]{10,20})", lbl, flags=re.IGNORECASE)
        if m:
            cand = m.group(1).strip().upper()
            if cand != orig_clean:
                return cand
    return None


def _classify_poste_status(events: List[Dict[str, Any]]) -> str:
    if not events:
        return "in_transit"

    latest = (events[0].get("label") or "").lower()

    # 1) Reso al mittente
    if any(k in latest for k in (
        "restituit", "in restituzione", "reso al mittente",
        "rientro al mittente", "ritorno al mittente",
    )):
        return "return_to_sender"

    # 2) Consegnata al Punto Poste / Locker / Ufficio Postale ma non ancora ritirata dal cliente
    pickup_point_hints = (
        "punto poste", "locker", "fermo posta", "fermoposta", "ufficio postale",
        "disponibile per il ritiro", "disponibile al ritiro", "pronto per il ritiro",
        "pronta per il ritiro", "in attesa di ritiro", "punto di ritiro", "punto ritiro",
        "consegnata al punto", "consegnato al punto", "disponibile presso",
    )
    collected_hints = (
        "ritirata dal destinatario", "ritirato dal destinatario",
        "ritiro effettuato", "consegnata al destinatario", "consegnato al destinatario",
        "consegnata a mano", "ritirata allo sportello", "ritirato allo sportello",
    )
    if any(k in latest for k in pickup_point_hints) and not any(c in latest for c in collected_hints):
        return "ready_for_pickup"

    # 3) Anomalie / Giacenze / Tentativi falliti
    if any(k in latest for k in (
        "giacenza", "mancata consegna", "non consegnat", "assente",
        "rifiutat", "indirizzo", "anomalia", "blocc",
    )):
        return "exception"
    if any(k in latest for k in ("dogana", "sdoganament", "customs")):
        return "in_customs"
    if "in consegna" in latest or "out for delivery" in latest:
        return "out_for_delivery"

    for ev in events:
        low = (ev.get("label") or "").lower()
        if any(k in low for k in ("punto poste", "locker", "fermo posta", "fermoposta", "ufficio postale", "punto di ritiro", "punto ritiro")):
            if not any(c in low for c in collected_hints):
                continue
        if ("consegnat" in low or "delivered" in low) and not any(
            neg in low for neg in ("mancata consegna", "non consegnat", "tentativo", "in consegna", "restituit")
        ):
            return "delivered"

    if any(k in latest for k in ("prenotat", "etichetta", "dati trasmessi")) and len(events) == 1:
        return "created"
    return "in_transit"


def default_poste_limits() -> Dict[str, Any]:
    return {
        "max_parcel_weight_kg": 30.0,
        "intl_max_parcel_weight_kg": 70.0,
        "max_side_cm": 150.0,
        "max_sum_sides_cm": 225.0,
        "intl_max_side_cm": 200.0,
        "intl_max_sum_sides_cm": 330.0,
        "pudo_max_weight_kg": 15.0,
        "pudo_max_dimensions_cm": "36x37x56",
        "allow_multicollo_it": True,
        "allow_multicollo_intl": False,
    }


def normalize_poste_limits(raw: Any) -> Dict[str, Any]:
    base = default_poste_limits()
    if not isinstance(raw, dict):
        return base
    out = dict(base)
    for k in (
        "max_parcel_weight_kg", "intl_max_parcel_weight_kg",
        "max_side_cm", "max_sum_sides_cm",
        "intl_max_side_cm", "intl_max_sum_sides_cm",
        "pudo_max_weight_kg",
    ):
        if k in raw and raw[k] is not None:
            try:
                out[k] = round(max(1.0, float(raw[k])), 1)
            except Exception:
                pass
    if "pudo_max_dimensions_cm" in raw and raw["pudo_max_dimensions_cm"]:
        out["pudo_max_dimensions_cm"] = str(raw["pudo_max_dimensions_cm"]).strip()[:20]
    if "allow_multicollo_it" in raw:
        out["allow_multicollo_it"] = bool(raw["allow_multicollo_it"])
    if "allow_multicollo_intl" in raw:
        out["allow_multicollo_intl"] = bool(raw["allow_multicollo_intl"])
    return out


def default_poste_rate_card() -> Dict[str, Any]:
    return {
        "volumetric_kg_per_mc": 300.0,
        "europe_volumetric_kg_per_mc": 200.0,
        "tiers": [
            {"min_kg": 0.0, "max_kg": 2.0, "base_cost": 4.50, "extra_cost": 0.0},
            {"min_kg": 2.0, "max_kg": 5.0, "base_cost": 5.20, "extra_cost": 0.0},
            {"min_kg": 5.0, "max_kg": 10.0, "base_cost": 6.40, "extra_cost": 0.0},
            {"min_kg": 10.0, "max_kg": 20.0, "base_cost": 7.90, "extra_cost": 0.0},
            {"min_kg": 20.0, "max_kg": 30.0, "base_cost": 9.80, "extra_cost": 0.0},
        ],
        "express_surcharge_it": 1.60,
        "over_max_per_kg": 0.35,
        "europe_tiers": [
            {"min_kg": 0.0, "max_kg": 2.0, "base_cost": 12.50, "extra_cost": 0.0},
            {"min_kg": 2.0, "max_kg": 5.0, "base_cost": 15.80, "extra_cost": 0.0},
            {"min_kg": 5.0, "max_kg": 10.0, "base_cost": 21.00, "extra_cost": 0.0},
            {"min_kg": 10.0, "max_kg": 20.0, "base_cost": 29.50, "extra_cost": 0.0},
            {"min_kg": 20.0, "max_kg": 30.0, "base_cost": 39.00, "extra_cost": 0.0},
        ],
        "europe_over_max_per_kg": 1.10,
        "world_tiers": [
            {"min_kg": 0.0, "max_kg": 2.0, "base_cost": 22.00, "extra_cost": 0.0},
            {"min_kg": 2.0, "max_kg": 5.0, "base_cost": 31.00, "extra_cost": 0.0},
            {"min_kg": 5.0, "max_kg": 10.0, "base_cost": 46.00, "extra_cost": 0.0},
            {"min_kg": 10.0, "max_kg": 20.0, "base_cost": 68.00, "extra_cost": 0.0},
            {"min_kg": 20.0, "max_kg": 30.0, "base_cost": 92.00, "extra_cost": 0.0},
        ],
        "world_over_max_per_kg": 2.50,
        "fuel_percent": 5.0,
        "cod_fixed": 3.50,
        "cod_percent": 0.0,
        "islands_surcharge": 6.50,
        "oversize_fixed": 4.50,
        "pickup_fixed": 2.00,
        "insurance_min": 3.50,
        "insurance_percent": 0.6,
        "residential_fixed": 0.0,
        "saturday_fixed": 6.00,
        "neutral_fixed": 0.0,
        "limits": default_poste_limits(),
    }


def empty_poste_rate_card() -> Dict[str, Any]:
    return {
        "volumetric_kg_per_mc": 300.0,
        "europe_volumetric_kg_per_mc": 200.0,
        "tiers": [{"min_kg": 0.0, "max_kg": 5.0, "base_cost": 0.0, "extra_cost": 0.0}],
        "express_surcharge_it": 0.0,
        "over_max_per_kg": 0.0,
        "europe_tiers": [{"min_kg": 0.0, "max_kg": 5.0, "base_cost": 0.0, "extra_cost": 0.0}],
        "europe_over_max_per_kg": 0.0,
        "world_tiers": [{"min_kg": 0.0, "max_kg": 5.0, "base_cost": 0.0, "extra_cost": 0.0}],
        "world_over_max_per_kg": 0.0,
        "fuel_percent": 0.0,
        "cod_fixed": 0.0,
        "cod_percent": 0.0,
        "islands_surcharge": 0.0,
        "oversize_fixed": 0.0,
        "pickup_fixed": 0.0,
        "insurance_min": 0.0,
        "insurance_percent": 0.0,
        "residential_fixed": 0.0,
        "saturday_fixed": 0.0,
        "neutral_fixed": 0.0,
        "limits": default_poste_limits(),
    }


def _clean_tiers(raw_tiers: Any, fallback_tiers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cleaned: List[Dict[str, Any]] = []
    if isinstance(raw_tiers, list):
        for t in raw_tiers:
            if not isinstance(t, dict):
                continue
            try:
                mn = float(t.get("min_kg", 0))
                mx = float(t.get("max_kg", 0))
                bc = float(t.get("base_cost", 0))
                ex = float(t.get("extra_cost", 0) or 0)
                if mx > mn and bc >= 0:
                    cleaned.append({
                        "min_kg": round(mn, 2),
                        "max_kg": round(mx, 2),
                        "base_cost": round(bc, 2),
                        "extra_cost": round(ex, 2),
                    })
            except Exception:
                continue
    cleaned.sort(key=lambda x: (x["max_kg"], x["min_kg"]))
    return cleaned if cleaned else [dict(x) for x in fallback_tiers]


def normalize_poste_rate_card(raw: Any, use_empty_fallback: bool = False) -> Dict[str, Any]:
    base = empty_poste_rate_card() if use_empty_fallback else default_poste_rate_card()
    if not isinstance(raw, dict):
        return base

    out = dict(base)
    out["volumetric_kg_per_mc"] = max(50.0, float(raw.get("volumetric_kg_per_mc") or base["volumetric_kg_per_mc"]))
    out["europe_volumetric_kg_per_mc"] = max(
        50.0,
        float(raw.get("europe_volumetric_kg_per_mc") or base["europe_volumetric_kg_per_mc"]),
    )
    out["tiers"] = _clean_tiers(raw.get("tiers"), base["tiers"])
    out["europe_tiers"] = _clean_tiers(raw.get("europe_tiers"), base["europe_tiers"])
    out["world_tiers"] = _clean_tiers(raw.get("world_tiers"), base["world_tiers"])

    for num_key in (
        "express_surcharge_it", "over_max_per_kg",
        "europe_over_max_per_kg", "world_over_max_per_kg",
        "fuel_percent", "cod_fixed", "cod_percent",
        "islands_surcharge", "oversize_fixed", "pickup_fixed",
        "insurance_min", "insurance_percent",
        "residential_fixed", "saturday_fixed", "neutral_fixed",
    ):
        if num_key in raw and raw[num_key] is not None:
            try:
                out[num_key] = round(max(0.0, float(raw[num_key])), 2)
            except Exception:
                pass
    out["limits"] = normalize_poste_limits(raw.get("limits"))
    return out


def parse_poste_excel_rate_card(file_bytes: bytes) -> Dict[str, Any]:
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb.active
    tiers: List[Dict[str, Any]] = []
    europe_tiers: List[Dict[str, Any]] = []
    world_tiers: List[Dict[str, Any]] = []
    fuel_pct: Optional[float] = None
    islands_val: Optional[float] = None
    cod_val: Optional[float] = None

    for row in ws.iter_rows(values_only=True):
        cells = [str(c).strip() if c is not None else "" for c in row]
        joined = " ".join(cells).lower()
        nums: List[float] = []
        for c in row:
            if isinstance(c, (int, float)) and not isinstance(c, bool):
                nums.append(float(c))
            elif isinstance(c, str):
                m = re.search(r"(\d+[.,]\d+|\d+)", c.replace("€", "").replace("%", ""))
                if m:
                    try:
                        nums.append(float(m.group(1).replace(",", ".")))
                    except Exception:
                        pass

        if ("carburante" in joined or "fuel" in joined) and nums:
            fuel_pct = round(nums[-1], 2)
            continue
        if "isole" in joined and nums:
            islands_val = round(nums[-1], 2)
            continue
        if ("contrassegno" in joined or "cod" in joined) and nums:
            cod_val = round(nums[-1], 2)
            continue

        if len(nums) >= 3 and 0 <= nums[0] < nums[1] <= 5000 and nums[2] > 0:
            item = {
                "min_kg": round(nums[0], 2),
                "max_kg": round(nums[1], 2),
                "base_cost": round(nums[2], 2),
                "extra_cost": round(nums[3], 2) if len(nums) >= 4 and nums[3] < nums[2] else 0.0,
            }
            if "mondo" in joined or "extra" in joined:
                world_tiers.append(item)
            elif "europa" in joined or "ue" in joined:
                europe_tiers.append(item)
            else:
                tiers.append(item)

    rc = default_poste_rate_card()
    if tiers:
        rc["tiers"] = _clean_tiers(tiers, rc["tiers"])
    if europe_tiers:
        rc["europe_tiers"] = _clean_tiers(europe_tiers, rc["europe_tiers"])
    if world_tiers:
        rc["world_tiers"] = _clean_tiers(world_tiers, rc["world_tiers"])
    if fuel_pct is not None:
        rc["fuel_percent"] = fuel_pct
    if islands_val is not None:
        rc["islands_surcharge"] = islands_val
    if cod_val is not None:
        rc["cod_fixed"] = cod_val
    return rc


def _poste_env_config(carrier_values: Optional[Dict[str, Any]]) -> Tuple[str, str, str, str, str]:
    vals = carrier_values or {}
    client_id = (vals.get("client_id") or os.environ.get("POSTE_CLIENT_ID") or "").strip()
    secret_key = (vals.get("secret_key") or os.environ.get("POSTE_SECRET_KEY") or "").strip()
    cdc = (vals.get("cdc") or os.environ.get("POSTE_CDC") or "").strip()

    custom_base = os.environ.get("POSTE_BASE_URL", "").strip().rstrip("/")
    env_mode = os.environ.get("POSTE_ENV", "collaudo").strip().lower()
    is_prod = env_mode in ("production", "prod") or ("apiw.gp.posteitaliane.it" in custom_base)

    base_url = custom_base or (POSTE_PROD_BASE if is_prod else POSTE_COLLAUDO_BASE)
    scope = POSTE_PROD_SCOPE if is_prod else POSTE_COLLAUDO_SCOPE
    return client_id, secret_key, cdc, base_url, scope


async def _get_poste_token(client_id: str, secret_key: str, base_url: str, scope: str) -> str:
    cache_key = f"{base_url}:{client_id}"
    cached = _TOKEN_CACHE.get(cache_key)
    if cached and cached.get("expires_at", 0) > time.time() + 60:
        return cached["token"]

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{base_url}/user/sessions",
            headers={
                "POSTE_clientID": client_id,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={
                "clientId": client_id,
                "secretId": secret_key,
                "scope": scope,
                "grantType": "client_credentials",
            },
        )
        data = resp.json() if resp.content else {}
        token = data.get("access_token")
        if resp.status_code != 200 or not token:
            err_msg = data.get("error_description") or data.get("message") or f"Autenticazione Poste fallita (HTTP {resp.status_code})"
            raise RuntimeError(err_msg)

        expires_in = int(data.get("expires_in") or 3599)
        _TOKEN_CACHE[cache_key] = {
            "token": token,
            "expires_at": time.time() + expires_in,
        }
        return token


def _split_street_and_number(full_addr: str) -> Tuple[str, str]:
    s = (full_addr or "").strip()
    m = re.search(r"^(.*?)[,\s]+(\d+[A-Za-z0-9/-]{0,3})$", s)
    if m:
        return m.group(1).strip()[:40], m.group(2).strip()[:4]
    return s[:40], "SNC"


def _sanitize_phone(phone: str, fallback: str = "+39000000000") -> str:
    cleaned = re.sub(r"[^\d+]", "", str(phone or ""))
    if len(re.sub(r"\D", "", cleaned)) < 6:
        return fallback
    return cleaned[:15]


class PosteProvider(CarrierProvider):
    """Connettore Poste Italiane — Poste Delivery Business REST API v1.9."""

    carrier_id = "poste"
    carrier_name = "Poste Italiane"

    def is_configured(self) -> bool:
        return True

    def _compute_billed_weight(self, parcels: List[Dict[str, Any]], kg_per_mc: float) -> float:
        real_w = sum(max(0.1, float(p.get("weight", 0.5))) for p in parcels)
        vol_w = sum(
            ((float(p.get("length", 20)) * float(p.get("width", 20)) * float(p.get("height", 15))) / 1_000_000.0) * kg_per_mc
            for p in parcels
        )
        return round(max(real_w, vol_w), 2)

    async def _fetch_real_transit_days(
        self,
        *,
        sender_cap: str,
        recipient_cap: str,
        product_short: str,
        carrier_values: Optional[Dict[str, Any]],
    ) -> Optional[int]:
        client_id, secret_key, _, base_url, scope = _poste_env_config(carrier_values)
        if not (client_id and secret_key and sender_cap and recipient_cap):
            return None
        try:
            token = await _get_poste_token(client_id, secret_key, base_url, scope)
            ts_now = str(int(time.time()))
            payload = {
                "body": [
                    {
                        "references": {
                            "acceptanceChannel": "SDA",
                            "products": [{"code": product_short}],
                        },
                        "properties": {
                            "overTimeLimit": False,
                            "capOri": re.sub(r"\D", "", sender_cap)[:5],
                            "capDest": re.sub(r"\D", "", recipient_cap)[:5],
                            "acceptanceDate": ts_now,
                            "frazionario": "",
                            "startDate": ts_now,
                        },
                    }
                ]
            }
            async with httpx.AsyncClient(timeout=6.0) as client:
                r = await client.post(
                    f"{base_url}/postalandlogistics/parcel/transitTime",
                    headers={
                        "POSTE_clientID": client_id,
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                if r.status_code == 200:
                    body_list = (r.json() or {}).get("body") or []
                    if body_list:
                        tt_list = ((body_list[0].get("result") or {}).get("transittimes") or [])
                        if tt_list and tt_list[0].get("transittime"):
                            return max(1, int(tt_list[0]["transittime"]))
        except Exception as e:
            logger.debug("Poste transitTime fallback: %s", e)
        return None

    async def get_rates(
        self,
        *,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        parcel_type: str = "pacco",
        insured_value: float = 0.0,
        saturday_delivery: bool = False,
        residential_delivery: bool = False,
        cod_amount: float = 0.0,
        neutral_delivery: bool = False,
        pickup_requested: bool = False,
        carrier_values: Optional[Dict[str, Any]] = None,
        rate_card: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> List[Dict[str, Any]]:
        s_cc = (sender.get("country") or "IT").strip().upper()
        r_cc = (recipient.get("country") or "IT").strip().upper()
        if s_cc != "IT":
            return []

        is_domestic = r_cc == "IT"
        is_europe = (not is_domestic) and (r_cc in EU_POSTE_COUNTRIES or r_cc in ("GB", "UK", "CH", "NO"))

        rc = normalize_poste_rate_card(rate_card, use_empty_fallback=False)
        lim = normalize_poste_limits(rc.get("limits"))

        if is_domestic and not lim["allow_multicollo_it"] and len(parcels) > 1:
            return []
        if not is_domestic and not lim["allow_multicollo_intl"] and len(parcels) > 1:
            return []

        for p in parcels:
            w = float(p.get("weight", 0))
            l_side = float(p.get("length", 0))
            w_side = float(p.get("width", 0))
            h_side = float(p.get("height", 0))
            max_side = max(l_side, w_side, h_side)
            sum_sides = l_side + w_side + h_side
            if is_domestic:
                if w > lim["max_parcel_weight_kg"] or max_side > lim["max_side_cm"] or sum_sides > lim["max_sum_sides_cm"]:
                    return []
            else:
                if w > lim["intl_max_parcel_weight_kg"] or max_side > lim["intl_max_side_cm"] or sum_sides > lim["intl_max_sum_sides_cm"]:
                    return []

        kg_mc = rc["volumetric_kg_per_mc"] if is_domestic else rc["europe_volumetric_kg_per_mc"]
        billed_w = self._compute_billed_weight(parcels, kg_mc)

        if is_domestic:
            tiers = rc["tiers"]
            over_per_kg = rc["over_max_per_kg"]
        elif is_europe:
            tiers = rc["europe_tiers"]
            over_per_kg = rc["europe_over_max_per_kg"]
        else:
            tiers = rc["world_tiers"]
            over_per_kg = rc["world_over_max_per_kg"]

        base_freight = 0.0
        matched = False
        for t in tiers:
            if billed_w <= t["max_kg"]:
                base_freight = round(float(t["base_cost"]) + float(t.get("extra_cost") or 0.0), 2)
                matched = True
                break
        if not matched and tiers:
            last = tiers[-1]
            extra_kg = math.ceil(max(0.0, billed_w - float(last["max_kg"])))
            base_freight = round(float(last["base_cost"]) + float(last.get("extra_cost") or 0.0) + extra_kg * over_per_kg, 2)

        surcharge_list: List[Dict[str, Any]] = []
        surcharge_notes: List[Dict[str, str]] = []

        is_isl = is_domestic and _is_italian_island(recipient.get("postal_code", ""))
        if is_isl and rc["islands_surcharge"] > 0:
            surcharge_list.append({
                "type": "ISLANDS",
                "label": "Addizionale Isole / Laguna",
                "amount": round(rc["islands_surcharge"], 2),
            })

        is_oversize = any(
            max(float(p.get("length", 0)), float(p.get("width", 0)), float(p.get("height", 0))) > 100.0
            or (float(p.get("length", 0)) + float(p.get("width", 0)) + float(p.get("height", 0))) > 150.0
            for p in parcels
        )
        if is_oversize and rc["oversize_fixed"] > 0:
            surcharge_list.append({
                "type": "OVERSIZE",
                "label": "Supplemento Collo Voluminoso / Fuori Misura",
                "amount": round(rc["oversize_fixed"], 2),
            })

        if cod_amount and cod_amount > 0:
            if not is_domestic and not is_europe:
                return []
            if cod_amount > 12499.0:
                return []
            cod_fee = round(rc["cod_fixed"] + (cod_amount * (rc["cod_percent"] / 100.0)), 2)
            if cod_fee > 0:
                surcharge_list.append({
                    "type": "COD",
                    "label": "Contrassegno Poste (APT000918)",
                    "amount": cod_fee,
                })
            surcharge_notes.append({
                "title": "Contrassegno Poste Italiane (APT000918)",
                "description": (
                    "Incasso alla consegna tramite contanti fino a € 2.999,00 oppure assegno bancario/circolare "
                    "intestato al mittente fino a € 12.499,00 (Italia)."
                ),
            })

        if insured_value and insured_value > 0:
            if insured_value > 50000.0:
                return []
            ins_fee = round(max(rc["insurance_min"], insured_value * (rc["insurance_percent"] / 100.0)), 2)
            if ins_fee > 0:
                surcharge_list.append({
                    "type": "INSURANCE",
                    "label": "Copertura Full Poste (APT000919)",
                    "amount": ins_fee,
                })
            surcharge_notes.append({
                "title": "Copertura Full Poste Italiane (APT000919)",
                "description": (
                    "Copertura assicurativa sul valore dichiarato della merce fino a € 50.000,00. "
                    "Richiede documento fiscale/fattura comprovante il valore del contenuto."
                ),
            })

        if saturday_delivery:
            if not is_domestic:
                return []
            if rc["saturday_fixed"] > 0:
                surcharge_list.append({
                    "type": "SATURDAY",
                    "label": "Consegna al Sabato Poste",
                    "amount": round(rc["saturday_fixed"], 2),
                })
            surcharge_notes.append({
                "title": "Consegna al Sabato Poste Italiane",
                "description": "Consegna garantita nella giornata di sabato nei CAP abilitati dal network SDA/Poste.",
            })

        if residential_delivery and rc["residential_fixed"] > 0:
            surcharge_list.append({
                "type": "RESIDENTIAL",
                "label": "Consegna Indirizzo Privato",
                "amount": round(rc["residential_fixed"], 2),
            })

        if pickup_requested and rc["pickup_fixed"] > 0:
            surcharge_list.append({
                "type": "PICKUP",
                "label": "Ritiro a Domicilio Poste",
                "amount": round(rc["pickup_fixed"], 2),
            })

        if rc["fuel_percent"] > 0:
            fuel_amt = round(base_freight * (rc["fuel_percent"] / 100.0), 2)
            if fuel_amt > 0:
                surcharge_list.append({
                    "type": "FUEL",
                    "label": f"Supplemento Carburante ({rc['fuel_percent']}%)",
                    "amount": fuel_amt,
                })

        surcharges_total = round(sum(x["amount"] for x in surcharge_list), 2)
        total_std = round(base_freight + surcharges_total, 2)

        if is_domestic:
            tt_std = await self._fetch_real_transit_days(
                sender_cap=sender.get("postal_code", ""),
                recipient_cap=recipient.get("postal_code", ""),
                product_short="PBS",
                carrier_values=carrier_values,
            )
            tt_exp = await self._fetch_real_transit_days(
                sender_cap=sender.get("postal_code", ""),
                recipient_cap=recipient.get("postal_code", ""),
                product_short="PBE",
                carrier_values=carrier_values,
            )
            results = [
                {
                    "service_type": "APT000902",
                    "service_name": "Poste Delivery Business Standard",
                    "carrier_cost": total_std,
                    "base_charge": base_freight,
                    "surcharges": surcharges_total,
                    "surcharge_list": list(surcharge_list),
                    "surcharge_notes": surcharge_notes,
                    "currency": "EUR",
                    "transit_days": tt_std or (3 if is_isl else 2),
                    "commit_hint": "Consegna 2–4 giorni lavorativi",
                    "rate_source": "rate_card",
                }
            ]
            exp_surch = float(rc.get("express_surcharge_it") or 0.0)
            if exp_surch > 0:
                exp_base = round(base_freight + exp_surch, 2)
                exp_fuel = round(exp_base * (rc["fuel_percent"] / 100.0), 2) if rc["fuel_percent"] > 0 else 0.0
                exp_list = [x for x in surcharge_list if x["type"] != "FUEL"]
                if exp_fuel > 0:
                    exp_list.append({
                        "type": "FUEL",
                        "label": f"Supplemento Carburante ({rc['fuel_percent']}%)",
                        "amount": exp_fuel,
                    })
                exp_surch_tot = round(sum(x["amount"] for x in exp_list), 2)
                results.append({
                    "service_type": "APT000901",
                    "service_name": "Poste Delivery Business Express",
                    "carrier_cost": round(exp_base + exp_surch_tot, 2),
                    "base_charge": exp_base,
                    "surcharges": exp_surch_tot,
                    "surcharge_list": exp_list,
                    "surcharge_notes": surcharge_notes,
                    "currency": "EUR",
                    "transit_days": tt_exp or (2 if is_isl else 1),
                    "commit_hint": "Consegna espressa 24/48h",
                    "rate_source": "rate_card",
                })
            return results

        if is_europe:
            return [
                {
                    "service_type": "APT001013",
                    "service_name": "Poste Delivery International Plus (UE)",
                    "carrier_cost": total_std,
                    "base_charge": base_freight,
                    "surcharges": surcharges_total,
                    "surcharge_list": surcharge_list,
                    "surcharge_notes": surcharge_notes,
                    "currency": "EUR",
                    "transit_days": 3,
                    "commit_hint": "Consegna Europa 2–4 gg lav. (Network DHL/Poste)",
                    "rate_source": "rate_card",
                }
            ]

        return [
            {
                "service_type": "APT000903",
                "service_name": "Poste Delivery Internazionale Express",
                "carrier_cost": total_std,
                "base_charge": base_freight,
                "surcharges": surcharges_total,
                "surcharge_list": surcharge_list,
                "surcharge_notes": surcharge_notes,
                "currency": "EUR",
                "transit_days": 4,
                "commit_hint": "Spedizione aerea internazionale 3–6 gg lav.",
                "rate_source": "rate_card",
            }
        ]

    async def create_shipment(
        self,
        *,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        service_type: str = "APT000902",
        parcel_type: str = "pacco",
        goods_description: str = "",
        customs_required: bool = False,
        incoterms: str = "DAP",
        customs_value: float = 0.0,
        customs_currency: str = "EUR",
        hs_code: str = "",
        etd_docs: Optional[List[Dict[str, Any]]] = None,
        insured_value: float = 0.0,
        saturday_delivery: bool = False,
        residential_delivery: bool = False,
        cod_amount: float = 0.0,
        pickup_point: Optional[Dict[str, Any]] = None,
        carrier_values: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        client_id, secret_key, cdc, base_url, scope = _poste_env_config(carrier_values)
        if not (client_id and secret_key and cdc):
            raise RuntimeError("Credenziali Poste Italiane incomplete (Client ID, Secret Key, Centro di Costo CDC)")

        token = await _get_poste_token(client_id, secret_key, base_url, scope)
        s_cc = (sender.get("country") or "IT").strip().upper()
        r_cc = (recipient.get("country") or "IT").strip().upper()
        is_domestic = r_cc == "IT"

        product_code = service_type if service_type in ("APT000901", "APT000902", "APT000903", "APT000904", "APT001013") else (
            "APT000902" if is_domestic else ("APT001013" if r_cc in EU_POSTE_COUNTRIES else "APT000903")
        )

        declared_list = []
        for p in parcels:
            w_grams = max(100, int(round(float(p.get("weight", 1.0)) * 1000)))
            item_obj: Dict[str, Any] = {
                "weight": w_grams,
                "height": str(max(1, int(round(float(p.get("height", 10)))))),
                "length": str(max(1, int(round(float(p.get("length", 20)))))),
                "width": str(max(1, int(round(float(p.get("width", 20)))))),
            }
            if not is_domestic:
                item_obj["description"] = (goods_description or "Commercial Goods")[:30]
                item_obj["contentCode"] = "91" if parcel_type == "busta_documenti" else "11"
                item_obj["packagingCode"] = "B" if parcel_type in ("busta_documenti", "busta_imbottita") else "C"
                item_obj["nationality"] = s_cc
            declared_list.append(item_obj)

        services_map: Dict[str, Any] = {}
        if cod_amount and cod_amount > 0:
            pay_mode = "CON" if cod_amount <= 2999.0 else "ABM"
            services_map["APT000918"] = {
                "amount": f"{float(cod_amount):.2f}",
                "paymentMode": pay_mode,
            }
        if insured_value and insured_value > 0:
            services_map["APT000919"] = {
                "amount": f"{float(insured_value):.2f}",
            }
        if saturday_delivery and is_domestic:
            services_map["APT000909"] = {}

        if pickup_point:
            pt_type = (pickup_point.get("type") or "").upper()
            office_code = (pickup_point.get("id") or "").strip()
            if "LOCKER" in pt_type:
                services_map["APT000948"] = {"officeCode": office_code} if office_code else {}
            elif "FERMOPOSTA" in pt_type or "UFFICIO" in pt_type:
                services_map["APT000947"] = {"officeCode": office_code} if office_code else {}
            else:
                services_map["APT000949"] = {"officeCode": office_code} if office_code else {}

        s_street, s_num = _split_street_and_number(sender.get("address", ""))
        r_addr_raw = pickup_point.get("address") if pickup_point else recipient.get("address", "")
        r_street, r_num = _split_street_and_number(r_addr_raw)

        sender_block: Dict[str, Any] = {
            "zipCode": (sender.get("postal_code") or "")[:7],
            "addressId": "",
            "streetNumber": s_num,
            "city": (sender.get("city") or "")[:30],
            "address": s_street,
            "country": _to_iso4(s_cc),
            "countryName": "Italia" if s_cc == "IT" else s_cc,
            "nameSurname": (sender.get("company_name") or "Mittente")[:35],
            "contactName": (sender.get("reference") or sender.get("company_name") or "Referente")[:35],
            "province": (sender.get("province") or "")[:2].upper(),
            "email": (sender.get("email") or "spedizioni@spedportal.it")[:50],
            "phone": _sanitize_phone(sender.get("phone", "")),
            "cellphone": _sanitize_phone(sender.get("phone", "")),
            "note1": "",
            "note2": "",
        }

        receiver_block: Dict[str, Any] = {
            "zipCode": (pickup_point.get("postal_code") if pickup_point else recipient.get("postal_code", ""))[:7],
            "addressId": "",
            "streetNumber": r_num,
            "city": (pickup_point.get("city") if pickup_point else recipient.get("city", ""))[:30],
            "address": r_street,
            "country": _to_iso4(r_cc),
            "countryName": "Italia" if r_cc == "IT" else r_cc,
            "nameSurname": (recipient.get("company_name") or "Destinatario")[:35],
            "contactName": (recipient.get("reference") or recipient.get("company_name") or "Destinatario")[:35],
            "province": (pickup_point.get("province") if pickup_point else recipient.get("province", ""))[:2].upper(),
            "email": (recipient.get("email") or "cliente@spedportal.it")[:50],
            "phone": _sanitize_phone(recipient.get("phone", "")),
            "cellphone": _sanitize_phone(recipient.get("phone", "")),
            "note1": (goods_description or "")[:20],
            "note2": "",
        }

        waybill_data: Dict[str, Any] = {
            "declared": declared_list,
            "content": (goods_description or "Merce")[:30],
            "services": services_map,
            "sender": sender_block,
            "receiver": receiver_block,
        }

        if not is_domestic:
            sender_block["countryIso2"] = s_cc
            sender_block["ue"] = True
            receiver_block["countryIso2"] = r_cc
            receiver_block["ue"] = r_cc in EU_POSTE_COUNTRIES
            intl_block: Dict[str, Any] = {
                "receiverType": "retailDelivery" if residential_delivery else "businessDelivery",
                "contentCode": "91" if parcel_type == "busta_documenti" else "11",
                "note": (goods_description or "Goods")[:30],
            }
            if customs_required:
                intl_block["currency"] = (customs_currency or "EUR")[:3].upper()
                intl_block["waybillTotalValue"] = f"{max(1.0, float(customs_value or 10.0)):.2f}"
            waybill_data["international"] = intl_block

        client_ref = datetime.now(timezone.utc).strftime("SP%H%M%S%f")[:15]
        ship_dt = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000+0000")

        payload = {
            "costCenterCode": cdc,
            "paperless": False,
            "shipmentDate": ship_dt,
            "waybills": [
                {
                    "clientReferenceId": client_ref,
                    "printFormat": "A4",
                    "product": product_code,
                    "data": waybill_data,
                }
            ],
        }

        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                f"{base_url}/postalandlogistics/parcel/waybill",
                headers={
                    "POSTE_clientID": client_id,
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json=payload,
            )
            data = resp.json() if resp.content else {}
            res_obj = data.get("result") or {}
            err_code = res_obj.get("errorCode", 0)
            wb_list = data.get("waybills") or []
            wb0 = wb_list[0] if wb_list else {}
            wb_err = wb0.get("errorCode", 0)

            if resp.status_code not in (200, 201) or err_code != 0 or wb_err != 0:
                desc = wb0.get("errorDescription") or res_obj.get("errorDescription") or data.get("message") or f"Errore Poste HTTP {resp.status_code}"
                raise RuntimeError(f"Poste Italiane: {desc}")

            waybill_code = (wb0.get("code") or wb0.get("internationalCode") or client_ref).strip()
            download_url = (wb0.get("downloadURL") or "").strip()
            label_b64 = ""
            if download_url:
                try:
                    pdf_resp = await client.get(download_url)
                    if pdf_resp.status_code == 200 and pdf_resp.content:
                        label_b64 = base64.b64encode(pdf_resp.content).decode("ascii")
                except Exception as dl_err:
                    logger.warning("Download PDF etichetta Poste non riuscito (%s): %s", waybill_code, dl_err)

            svc_names = {
                "APT000901": "Poste Delivery Business Express",
                "APT000902": "Poste Delivery Business Standard",
                "APT000903": "Poste Delivery Internazionale Express",
                "APT000904": "Poste Delivery Internazionale Standard",
                "APT001013": "Poste Delivery International Plus",
            }
            return {
                "tracking_number": waybill_code,
                "service_type": product_code,
                "service_name": svc_names.get(product_code, "Poste Delivery Business"),
                "label_pdf_base64": label_b64,
                "paperless_ok": False,
                "fallback_paper": customs_required,
            }

    async def cancel_shipment(
        self,
        *,
        account_number: str,
        tracking_number: str,
        sender_country_code: str = "IT",
        carrier_values: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        notice = (
            f"Spedizione {tracking_number} annullata su SpedPortal. Nota operativa Poste Italiane: "
            "le API Poste Delivery Business non richiedono cancellazione telematica della lettera di vettura "
            "e fatturano esclusivamente i colli effettivamente accettati/ritirati."
        )
        return {
            "cancelled": True,
            "warning_notice": notice,
            "message": notice,
        }

    async def track_shipment(
        self,
        tracking_number: str,
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        client_id, secret_key, _, base_url, scope = _poste_env_config(carrier_values)
        if not (client_id and secret_key and tracking_number):
            return None
        try:
            token = await _get_poste_token(client_id, secret_key, base_url, scope)
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    f"{base_url}/postalandlogistics/parcel/tracking",
                    headers={
                        "POSTE_clientID": client_id,
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "arg0": {
                            "shipmentsData": [
                                {"waybillNumber": tracking_number.strip(), "lastTracingState": "N"}
                            ],
                            "statusDescription": "E",
                            "customerType": "DQ",
                        }
                    },
                )
                if resp.status_code != 200:
                    return None
                ret = (resp.json() or {}).get("return") or {}
                ship_list = ret.get("shipment") or []
                if not ship_list:
                    return None
                sh0 = ship_list[0]
                trk_events = sh0.get("tracking") or []
                if isinstance(trk_events, dict):
                    trk_events = [trk_events]

                events: List[Dict[str, Any]] = []
                for ev in trk_events:
                    phase = (ev.get("phase") or "").strip()
                    desc = (ev.get("StatusDescription") or ev.get("statusDescription") or ev.get("synthesisStatusDescription") or "").strip()
                    office = (ev.get("officeDescription") or "").strip()
                    ts_str = _normalize_poste_ts(ev.get("data") or "")
                    code_st = (ev.get("status") or "POSTE").strip()
                    label = desc or phase or code_st
                    if not label:
                        continue
                    events.append({
                        "ts": ts_str,
                        "code": code_st,
                        "label": label,
                        "location": office,
                    })

                if not events:
                    return None

                events.sort(key=lambda x: x.get("ts") or "", reverse=True)
                mapped_status = _classify_poste_status(events)

                est_deliv = ""
                for k in ("expectedDeliveryDate", "estimatedDeliveryDate", "dataPrevistaConsegna", "deliveryDate"):
                    if sh0.get(k):
                        est_deliv = _normalize_poste_date(str(sh0[k]))
                        if est_deliv:
                            break

                signed_by = (sh0.get("signer") or sh0.get("firmatario") or sh0.get("receivedBy") or "").strip()
                actual_deliv = events[0].get("ts") if mapped_status == "delivered" else None
                return_trk = _extract_poste_return_tracking(events, tracking_number)

                return {
                    "status": mapped_status,
                    "events": events,
                    "estimated_delivery": est_deliv or None,
                    "actual_delivery": actual_deliv or None,
                    "signed_by": signed_by or None,
                    "return_tracking_number": return_trk or None,
                }
        except Exception as e:
            logger.warning("Poste tracking warning: %s", e)
            return None

    async def search_locations(
        self,
        address: Dict[str, Any],
        radius_km: int = 15,
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        client_id, secret_key, _, base_url, scope = _poste_env_config(carrier_values)
        cc = (address.get("country") or "IT").strip().upper()
        cap = re.sub(r"\D", "", str(address.get("postal_code") or ""))[:5]
        city = (address.get("city") or "").strip()

        if not (client_id and secret_key):
            return []

        if cc == "IT":
            if not cap:
                return []
            try:
                token = await _get_poste_token(client_id, secret_key, base_url, scope)
                out: List[Dict[str, Any]] = []
                seen_codes = set()
                service_types = [
                    ("RTZ", "Punto Poste"),
                    ("APT", "Punto Poste Locker"),
                    ("FMP", "Ufficio Postale / Fermo Posta"),
                ]
                async with httpx.AsyncClient(timeout=15.0) as client:
                    for svc_code, svc_label in service_types:
                        resp = await client.post(
                            f"{base_url}/postalandlogistics/parcel/deliveryPoint",
                            headers={
                                "POSTE_clientID": client_id,
                                "Authorization": f"Bearer {token}",
                                "Content-Type": "application/json",
                            },
                            json={"arg0": {"zipCode": cap, "serviceType": svc_code}},
                        )
                        if resp.status_code != 200:
                            continue
                        ret = (resp.json() or {}).get("return") or {}
                        dp_list = ret.get("deliveryPoint") or []
                        for dp in dp_list[:8]:
                            ocode = (dp.get("officeCode") or "").strip()
                            if not ocode or ocode in seen_codes:
                                continue
                            seen_codes.add(ocode)
                            try:
                                lat_v = float(str(dp.get("YDegree") or "").strip())
                                lng_v = float(str(dp.get("XDegree") or "").strip())
                            except Exception:
                                lat_v, lng_v = None, None

                            open_m = (dp.get("openTimeMon") or "").strip()[:5]
                            close_m = (dp.get("closeTimeMon") or "").strip()[:5]
                            open_s = (dp.get("openTimeSat") or "").strip()[:5]
                            close_s = (dp.get("closeTimeSat") or "").strip()[:5]
                            hours_parts = []
                            if open_m and close_m:
                                hours_parts.append(f"Lun-Ven {open_m}-{close_m}")
                            if open_s and close_s:
                                hours_parts.append(f"Sab {open_s}-{close_s}")

                            out.append({
                                "id": ocode,
                                "carrier_id": "poste",
                                "carrier_name": "Poste Italiane",
                                "type": svc_label,
                                "name": (dp.get("officeDescription") or f"{svc_label} {ocode}").strip(),
                                "address": (dp.get("address") or "").strip(),
                                "postal_code": (dp.get("zipCode") or cap).strip(),
                                "city": (dp.get("place") or city).strip(),
                                "province": (dp.get("province") or "").strip()[:2].upper(),
                                "country": "IT",
                                "distance_km": None,
                                "hours": " · ".join(hours_parts) or "Orari ufficio/esercizio",
                                "lat": lat_v,
                                "lng": lng_v,
                            })
                return out
            except Exception as e:
                logger.warning("Poste deliveryPoint warning: %s", e)
                return []

        try:
            token = await _get_poste_token(client_id, secret_key, base_url, scope)
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{base_url}/postalandlogistics/parcel/locationFinder",
                    headers={
                        "POSTE_clientID": client_id,
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                    },
                    params={
                        "countryCode": cc,
                        "postalCode": address.get("postal_code", ""),
                        "addressLocality": city,
                        "providerType": "parcel",
                        "limit": 12,
                    },
                )
                if resp.status_code != 200:
                    return []
                locs = (resp.json() or {}).get("locations") or []
                out_intl: List[Dict[str, Any]] = []
                for item in locs:
                    loc_meta = item.get("location") or {}
                    ids = loc_meta.get("ids") or []
                    lid = ids[0].get("locationId") if ids else ""
                    place = item.get("place") or {}
                    addr_obj = place.get("address") or {}
                    geo_obj = place.get("geo") or {}
                    dist_m = item.get("distance")
                    out_intl.append({
                        "id": str(lid),
                        "carrier_id": "poste",
                        "carrier_name": "Poste Italiane (Intl Plus)",
                        "type": "Locker Estero" if loc_meta.get("type") == "locker" else "Punto Ritiro Estero",
                        "name": (item.get("name") or f"Poste Intl Point {lid}").strip(),
                        "address": (addr_obj.get("streetAddress") or "").strip(),
                        "postal_code": (addr_obj.get("postalCode") or "").strip(),
                        "city": (addr_obj.get("addressLocality") or city).strip(),
                        "province": "",
                        "country": (addr_obj.get("countryCode") or cc).strip().upper(),
                        "distance_km": round(float(dist_m) / 1000.0, 2) if dist_m is not None else None,
                        "hours": "Orari esercizio locale",
                        "lat": geo_obj.get("latitude"),
                        "lng": geo_obj.get("longitude"),
                    })
                return out_intl
        except Exception as e:
            logger.warning("Poste locationFinder warning: %s", e)
            return []

    async def schedule_pickup(
        self,
        *,
        account_number: str,
        sender: Dict[str, Any],
        recipient_country: str,
        tracking_number: str,
        package_count: int,
        total_weight: float,
        pickup_date: str,
        ready_time: str = "10:00",
        close_time: str = "18:00",
        remarks: str = "",
        carrier_values: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        client_id, secret_key, _, base_url, scope = _poste_env_config(carrier_values)
        if not (client_id and secret_key):
            raise RuntimeError("Credenziali Poste Italiane mancanti per prenotazione ritiro")

        token = await _get_poste_token(client_id, secret_key, base_url, scope)
        s_street, s_num = _split_street_and_number(sender.get("address", ""))
        hour_int = int((ready_time or "10:00").split(":")[0] or 10)
        time_slot = "AM" if hour_int < 13 else "PM"

        payload = {
            "pickup": {
                "item": [
                    {
                        "operation": "I",
                        "bookingType": "RIT0001",
                        "bookingId": "",
                        "pickupId": "",
                        "shipmentId": tracking_number,
                        "customerShipmentId": "",
                        "where": {
                            "item": [
                                {
                                    "givenName": (sender.get("company_name") or "Mittente")[:40],
                                    "surname": (sender.get("reference") or "")[:40],
                                    "streetNumber": s_num,
                                    "streetName": s_street[:60],
                                    "streetType": "",
                                    "town": (sender.get("city") or "")[:40],
                                    "region": (sender.get("province") or "")[:3].upper(),
                                    "postCode": (sender.get("postal_code") or "")[:10],
                                    "country": "ITA",
                                    "phone": _sanitize_phone(sender.get("phone", "")),
                                    "email": (sender.get("email") or "")[:241],
                                }
                            ]
                        },
                        "content": {
                            "item": [
                                {
                                    "containerType": "P",
                                    "tipocontText": "pacchi",
                                    "quantity": max(1, int(package_count or 1)),
                                    "weight": round(float(total_weight or 1.0), 2),
                                    "height": 20,
                                    "width": 20,
                                    "length": 30,
                                }
                            ]
                        },
                        "bulky": "",
                        "pickupDate": pickup_date,
                        "timeSlot": time_slot,
                        "note1": (remarks or "")[:255],
                        "note2": "",
                        "note3": "",
                    }
                ]
            }
        }

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{base_url}/postalandlogistics/parcel/pickup",
                headers={
                    "POSTE_clientID": client_id,
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            data = resp.json() if resp.content else {}
            res_items = (data.get("result") or {}).get("item") or []
            res0 = res_items[0] if res_items else {}
            if resp.status_code not in (200, 201) or res0.get("result") == "KO":
                err_desc = res0.get("errorDescription") or f"Errore prenotazione ritiro Poste (HTTP {resp.status_code})"
                raise RuntimeError(err_desc)

            booking_id = (data.get("bookingId") or f"PSTPK{datetime.now(timezone.utc).strftime('%H%M%S')}").strip()
            return {
                "confirmation_code": booking_id,
                "location": (sender.get("postal_code") or "").strip(),
            }

    async def cancel_pickup(
        self,
        *,
        account_number: str,
        confirmation_code: str,
        scheduled_date: str,
        location: str = "",
        carrier_values: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        client_id, secret_key, _, base_url, scope = _poste_env_config(carrier_values)
        if not (client_id and secret_key and confirmation_code):
            raise RuntimeError("Dati insufficienti per annullare il ritiro Poste")

        token = await _get_poste_token(client_id, secret_key, base_url, scope)
        payload = {
            "pickup": {
                "item": [
                    {
                        "operation": "A",
                        "bookingType": "RIT0001",
                        "bookingId": confirmation_code.strip(),
                        "pickupId": confirmation_code.strip(),
                        "pickupDate": scheduled_date,
                        "timeSlot": "AMPM",
                    }
                ]
            }
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{base_url}/postalandlogistics/parcel/pickup",
                headers={
                    "POSTE_clientID": client_id,
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            data = resp.json() if resp.content else {}
            res_items = (data.get("result") or {}).get("item") or []
            res0 = res_items[0] if res_items else {}
            if resp.status_code not in (200, 201) or res0.get("result") == "KO":
                err_desc = res0.get("errorDescription") or f"Errore annullamento ritiro Poste (HTTP {resp.status_code})"
                raise RuntimeError(err_desc)

        return {"cancelled": True, "message": "Ritiro Poste Italiane annullato"}


poste_provider = register_provider(PosteProvider())
