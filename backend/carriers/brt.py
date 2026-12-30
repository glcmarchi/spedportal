import os
import re
import io
import math
import logging
from datetime import datetime, date, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple
import httpx
import openpyxl

from carriers.base import CarrierProvider, register_provider

logger = logging.getLogger("spedportal.brt")

BRT_BASE_URL = os.environ.get(
    "BRT_BASE_URL",
    "https://api.brt.it/rest/v1",
).rstrip("/")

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

EU_DPD_COUNTRIES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE", "CH", "GB", "UK", "NO",
}

_IT_FIXED_HOLIDAYS = {
    (1, 1), (1, 6), (4, 25), (5, 1), (6, 2), (8, 15), (11, 1), (12, 8), (12, 25), (12, 26),
}

_BRT_ISLAND_HINTS = (
    "cagliari", "sassari", "olbia", "nuoro", "oristano", "alghero", "sardegna",
    "palermo", "catania", "messina", "siracusa", "trapani", "ragusa", "agrigento", "enna", "caltanissetta", "sicilia",
    "reggio calabria", "catanzaro", "cosenza", "crotone", "vibo valentia",
)

_BRT_EXCEPTION_KEYWORDS = (
    "giacenza",
    "mancata consegna",
    "non consegnat",
    "tentativo di consegna non riuscito",
    "assente",
    "indirizzo",
    "rifiutat",
    "blocc",
    "anomalia",
    "errore",
    "trasferimento dei dati",
    "disguido",
    "danneggi",
    "smarrit",
    "sospes",
    "impossibile consegnare",
    "destinatario chiuso",
    "chiuso per ferie",
    "irreperibile",
    "avviso lasciato",
    "ferma in filiale",
)


def default_brt_limits() -> Dict[str, Any]:
    return {
        "max_parcel_weight_kg": 50.0,
        "max_shipment_weight_kg": 500.0,
        "max_side_cm": 180.0,
        "max_sum_sides_cm": 300.0,
        "dpd_max_parcel_weight_kg": 31.5,
        "dpd_max_side_cm": 175.0,
        "dpd_max_sum_sides_cm": 300.0,
        "allow_multicollo": True,
    }


def normalize_brt_limits(raw: Any) -> Dict[str, Any]:
    base = default_brt_limits()
    if not isinstance(raw, dict):
        return base
    out = dict(base)
    for k in (
        "max_parcel_weight_kg", "max_shipment_weight_kg", "max_side_cm", "max_sum_sides_cm",
        "dpd_max_parcel_weight_kg", "dpd_max_side_cm", "dpd_max_sum_sides_cm",
    ):
        if k in raw and raw[k] is not None:
            try:
                out[k] = round(max(1.0, float(raw[k])), 1)
            except Exception:
                pass
    if "allow_multicollo" in raw:
        out["allow_multicollo"] = bool(raw["allow_multicollo"])
    return out


def default_brt_rate_card() -> Dict[str, Any]:
    return {
        "volumetric_kg_per_mc": 300,         # BRT Italia: 300 kg/m3 (divisore 3333)
        "europe_volumetric_kg_per_mc": 200,  # DPD Europa: 200 kg/m3 (divisore 5000)
        "tiers": [
            {"min_kg": 0.0, "max_kg": 3.0, "base_cost": 4.20, "extra_cost": 0.0},
            {"min_kg": 3.0, "max_kg": 5.0, "base_cost": 4.80, "extra_cost": 0.0},
            {"min_kg": 5.0, "max_kg": 10.0, "base_cost": 5.90, "extra_cost": 0.0},
            {"min_kg": 10.0, "max_kg": 20.0, "base_cost": 7.50, "extra_cost": 0.0},
            {"min_kg": 20.0, "max_kg": 30.0, "base_cost": 9.20, "extra_cost": 0.0},
            {"min_kg": 30.0, "max_kg": 50.0, "base_cost": 12.80, "extra_cost": 0.0},
            {"min_kg": 50.0, "max_kg": 75.0, "base_cost": 18.50, "extra_cost": 0.0},
            {"min_kg": 75.0, "max_kg": 100.0, "base_cost": 23.00, "extra_cost": 0.0},
        ],
        "over_max_per_kg": 0.25,
        "europe_tiers": [
            {"min_kg": 0.0, "max_kg": 3.0, "base_cost": 11.50, "extra_cost": 0.0},
            {"min_kg": 3.0, "max_kg": 5.0, "base_cost": 13.80, "extra_cost": 0.0},
            {"min_kg": 5.0, "max_kg": 10.0, "base_cost": 17.50, "extra_cost": 0.0},
            {"min_kg": 10.0, "max_kg": 20.0, "base_cost": 23.00, "extra_cost": 0.0},
            {"min_kg": 20.0, "max_kg": 30.0, "base_cost": 29.50, "extra_cost": 0.0},
            {"min_kg": 30.0, "max_kg": 50.0, "base_cost": 42.00, "extra_cost": 0.0},
        ],
        "europe_over_max_per_kg": 0.85,
        "fuel_percent": 8.0,
        "cod_fixed": 3.00,
        "cod_percent": 0.0,
        "islands_surcharge": 14.00,
        "remote_area_fixed": 4.50,
        "pickup_fixed": 2.50,
        "insurance_min": 3.00,
        "insurance_percent": 0.5,
        "residential_fixed": 1.80,
        "saturday_fixed": 7.50,
        "neutral_fixed": 1.50,
        "limits": default_brt_limits(),
    }


def empty_brt_rate_card() -> Dict[str, Any]:
    return {
        "volumetric_kg_per_mc": 300,
        "europe_volumetric_kg_per_mc": 200,
        "tiers": [{"min_kg": 0.0, "max_kg": 5.0, "base_cost": 0.0, "extra_cost": 0.0}],
        "over_max_per_kg": 0.0,
        "europe_tiers": [{"min_kg": 0.0, "max_kg": 5.0, "base_cost": 0.0, "extra_cost": 0.0}],
        "europe_over_max_per_kg": 0.0,
        "fuel_percent": 0.0,
        "cod_fixed": 0.0,
        "cod_percent": 0.0,
        "islands_surcharge": 0.0,
        "remote_area_fixed": 0.0,
        "pickup_fixed": 0.0,
        "insurance_min": 0.0,
        "insurance_percent": 0.0,
        "residential_fixed": 0.0,
        "saturday_fixed": 0.0,
        "neutral_fixed": 0.0,
        "limits": default_brt_limits(),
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


def normalize_brt_rate_card(raw: Any, use_empty_fallback: bool = False) -> Dict[str, Any]:
    base = empty_brt_rate_card() if use_empty_fallback else default_brt_rate_card()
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

    for num_key in (
        "over_max_per_kg", "europe_over_max_per_kg", "fuel_percent",
        "cod_fixed", "cod_percent", "islands_surcharge",
        "remote_area_fixed", "pickup_fixed",
        "insurance_min", "insurance_percent",
        "residential_fixed", "saturday_fixed", "neutral_fixed",
    ):
        if num_key in raw and raw[num_key] is not None:
            try:
                out[num_key] = round(max(0.0, float(raw[num_key])), 2)
            except Exception:
                pass
    out["limits"] = normalize_brt_limits(raw.get("limits"))
    return out


def parse_brt_excel_rate_card(file_bytes: bytes) -> Dict[str, Any]:
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb.active
    tiers: List[Dict[str, Any]] = []
    europe_tiers: List[Dict[str, Any]] = []
    fuel_pct: Optional[float] = None
    islands_val: Optional[float] = None
    cod_val: Optional[float] = None
    over_kg: Optional[float] = None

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
        if ("eccedenza" in joined or "oltre" in joined) and nums:
            over_kg = round(nums[-1], 2)
            continue

        if len(nums) >= 3 and 0 <= nums[0] < nums[1] <= 5000 and nums[2] > 0:
            item = {
                "min_kg": round(nums[0], 2),
                "max_kg": round(nums[1], 2),
                "base_cost": round(nums[2], 2),
                "extra_cost": round(nums[3], 2) if len(nums) >= 4 and nums[3] < nums[2] else 0.0,
            }
            if "europa" in joined or "dpd" in joined:
                europe_tiers.append(item)
            else:
                tiers.append(item)

    rc = default_brt_rate_card()
    if tiers:
        rc["tiers"] = _clean_tiers(tiers, rc["tiers"])
    if europe_tiers:
        rc["europe_tiers"] = _clean_tiers(europe_tiers, rc["europe_tiers"])
    if fuel_pct is not None:
        rc["fuel_percent"] = fuel_pct
    if islands_val is not None:
        rc["islands_surcharge"] = islands_val
    if cod_val is not None:
        rc["cod_fixed"] = cod_val
    if over_kg is not None:
        rc["over_max_per_kg"] = over_kg
    return rc


def _is_italian_island(postal_code: str) -> bool:
    cap = re.sub(r"\D", "", str(postal_code or ""))
    if len(cap) != 5:
        return False
    return cap[:2] in ITALY_ISLAND_PREFIXES or cap in ITALY_MINOR_ISLANDS_CAPS


def _is_autoconfirm_enabled(carrier_values: Optional[Dict[str, Any]]) -> bool:
    vals = carrier_values or {}
    raw = vals.get("autoconfirm", False)
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() in ("1", "true", "yes", "si")


def _brt_auth_block(account_number: str, carrier_values: Optional[Dict[str, Any]]) -> Tuple[str, str, int]:
    vals = carrier_values or {}
    user_id = (vals.get("customer_code") or account_number or "").strip()
    password = (vals.get("password") or "").strip()
    try:
        depot = int(re.sub(r"\D", "", str(vals.get("departure_depot") or "0")) or "0")
    except Exception:
        depot = 0
    return user_id, password, depot


def _brt_error_info(data: Any, status_code: int) -> Tuple[Optional[int], str]:
    if isinstance(data, dict):
        for wrap_key in ("createResponse", "confirmResponse", "deleteResponse", "ttParcelIdResponse", "ttShipmentIdResponse", "executionMessage"):
            sub = data.get(wrap_key) if wrap_key != "executionMessage" else data
            if isinstance(sub, dict):
                exec_msg = sub.get("executionMessage") if wrap_key != "executionMessage" else sub
                if isinstance(exec_msg, dict):
                    raw_code = exec_msg.get("code")
                    try:
                        code_int = int(raw_code) if raw_code is not None else None
                    except Exception:
                        code_int = None
                    desc = exec_msg.get("codeDesc") or exec_msg.get("message") or ""
                    if desc:
                        msg = f"BRT ({code_int}): {desc}" if code_int is not None else desc
                        return code_int, msg
        if data.get("message"):
            return None, str(data["message"])
    return None, f"Errore API BRT (HTTP {status_code})"


def _normalize_brt_date(ev_date: str) -> str:
    raw = (ev_date or "").strip()
    if not raw or raw.startswith("0000") or raw in ("0", "00.00.0000", "00/00/0000"):
        return ""
    m_iso = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", raw)
    if m_iso:
        y, mo, da = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if 2000 <= y <= 2100 and 1 <= mo <= 12 and 1 <= da <= 31:
            return f"{y:04d}-{mo:02d}-{da:02d}"
    m_dmy = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", raw)
    if m_dmy:
        da, mo, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        if 2000 <= y <= 2100 and 1 <= mo <= 12 and 1 <= da <= 31:
            return f"{y:04d}-{mo:02d}-{da:02d}"
    m_compact = re.match(r"^(\d{4})(\d{2})(\d{2})$", raw)
    if m_compact:
        y, mo, da = int(m_compact.group(1)), int(m_compact.group(2)), int(m_compact.group(3))
        if 2000 <= y <= 2100 and 1 <= mo <= 12 and 1 <= da <= 31:
            return f"{y:04d}-{mo:02d}-{da:02d}"
    m_short = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2})(?!\d)", raw)
    if m_short:
        da, mo, y = int(m_short.group(1)), int(m_short.group(2)), 2000 + int(m_short.group(3))
        if 1 <= mo <= 12 and 1 <= da <= 31:
            return f"{y:04d}-{mo:02d}-{da:02d}"
    return ""


def _normalize_brt_time(ev_time: str) -> str:
    t = (ev_time or "").strip().replace(".", ":")
    m = re.match(r"^(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?$", t)
    if m:
        return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
    m4 = re.match(r"^(\d{2})(\d{2})$", t)
    if m4:
        return f"{m4.group(1)}:{m4.group(2)}"
    return t[:5]


def _normalize_brt_event_ts(ev_date: str, ev_time: str) -> str:
    d_iso = _normalize_brt_date(ev_date) or (ev_date or "").strip()
    t_iso = _normalize_brt_time(ev_time)
    return f"{d_iso} {t_iso}".strip()


def _is_it_business_day(d: date) -> bool:
    return d.weekday() < 5 and (d.month, d.day) not in _IT_FIXED_HOLIDAYS


def _next_or_same_it_business_day(d: date) -> date:
    cur = d
    while not _is_it_business_day(cur):
        cur += timedelta(days=1)
    return cur


def _add_it_business_days(d: date, days: int) -> date:
    cur = d
    added = 0
    while added < days:
        cur += timedelta(days=1)
        if _is_it_business_day(cur):
            added += 1
    return cur


def _extract_brt_estimated_delivery(
    tt: Dict[str, Any],
    bolla: Dict[str, Any],
    dati_consegna: Dict[str, Any],
    dati_sped: Dict[str, Any],
    events: Optional[List[Dict[str, Any]]] = None,
) -> Optional[str]:
    candidates = [
        dati_consegna.get("data_teorica_consegna"),
        dati_consegna.get("data_consegna_richiesta"),
        dati_consegna.get("data_consegna_prevista"),
        dati_consegna.get("data_consegna_stimata"),
        dati_consegna.get("data_consegna_programmata"),
        dati_consegna.get("data_prevista_consegna"),
        dati_sped.get("data_teorica_consegna"),
        dati_sped.get("data_consegna_prevista"),
        dati_sped.get("data_consegna_stimata"),
        dati_sped.get("data_consegna_richiesta"),
        bolla.get("data_teorica_consegna"),
        bolla.get("data_consegna_prevista"),
        bolla.get("data_consegna_stimata"),
        tt.get("data_teorica_consegna"),
        tt.get("data_consegna_prevista"),
    ]
    for raw in candidates:
        if not raw:
            continue
        norm = _normalize_brt_date(str(raw))
        if norm:
            return norm

    # Scansione dinamica di eventuali chiavi alternative in dati_consegna / dati_sped / bolla
    for container in (dati_consegna, dati_sped, bolla):
        if not isinstance(container, dict):
            continue
        for k, v in container.items():
            kl = str(k).lower()
            if "consegna" in kl and any(h in kl for h in ("teoric", "previst", "stimat", "programmat", "richiest")) and v:
                norm = _normalize_brt_date(str(v))
                if norm:
                    return norm

    # Eventuale data consegna citata nel testo degli eventi
    for ev in (events or []):
        lbl = ev.get("label") or ""
        if re.search(r"consegna\s+(?:prevista|stimata|programmata|teorica)", lbl, flags=re.IGNORECASE):
            norm = _normalize_brt_date(lbl)
            if norm:
                return norm
    return None


def _estimate_brt_fallback_delivery(
    events: List[Dict[str, Any]],
    status: str,
    dati_sped: Dict[str, Any],
    bolla: Dict[str, Any],
) -> Optional[str]:
    """Calcola una stima lavorativa se BRT non espone la data teorica e il collo è già in carico al corriere."""
    if not events or status in ("created", "delivered", "cancelled"):
        return None

    created_markers = ("dati spediz. trasmessi", "dati trasmessi", "etichetta")
    transit_events: List[Dict[str, Any]] = []
    for ev in events:
        low = (ev.get("label") or "").lower()
        if any(m in low for m in created_markers):
            continue
        if _normalize_brt_date(ev.get("ts") or ""):
            transit_events.append(ev)

    if not transit_events:
        return None

    # Se è già in consegna o arrivato nella filiale di destino
    for ev in transit_events:
        low = (ev.get("label") or "").lower()
        if "in consegna" in low or "out for delivery" in low:
            d_iso = _normalize_brt_date(ev.get("ts") or "")
            if d_iso:
                try:
                    return _next_or_same_it_business_day(date.fromisoformat(d_iso)).isoformat()
                except Exception:
                    pass
        if "arrivata in filiale" in low or "arrivato in filiale" in low:
            ts_str = ev.get("ts") or ""
            d_iso = _normalize_brt_date(ts_str)
            if d_iso:
                try:
                    d_obj = date.fromisoformat(d_iso)
                    m_hr = re.search(r"\b(\d{2}):\d{2}\b", ts_str)
                    hour = int(m_hr.group(1)) if m_hr else 8
                    if hour >= 14:
                        return _add_it_business_days(d_obj, 1).isoformat()
                    return _next_or_same_it_business_day(d_obj).isoformat()
                except Exception:
                    pass

    earliest = sorted(transit_events, key=lambda x: x.get("ts") or "")[0]
    d_iso = _normalize_brt_date(earliest.get("ts") or "")
    if not d_iso:
        return None
    try:
        base_d = date.fromisoformat(d_iso)
    except Exception:
        return None

    dest_obj = bolla.get("destinatario") if isinstance(bolla.get("destinatario"), dict) else {}
    dest_cc = (dest_obj.get("nazione") or dest_obj.get("sigla_nazione") or "IT").strip().upper()
    dest_cap = str(dest_obj.get("cap") or "").strip()
    dest_text = " ".join(
        str(x or "").lower()
        for x in (
            dati_sped.get("filiale_arrivo"),
            dest_obj.get("localita"),
            dest_obj.get("citta"),
            *(ev.get("location") for ev in transit_events),
        )
    )

    if dest_cc and dest_cc not in ("IT", "ITA", "ITALIA"):
        days_to_add = 3
    elif _is_italian_island(dest_cap) or any(h in dest_text for h in _BRT_ISLAND_HINTS):
        days_to_add = 2
    else:
        days_to_add = 1

    return _add_it_business_days(base_d, days_to_add).isoformat()


def _extract_brt_shipment_id(tt: Dict[str, Any], bolla: Dict[str, Any], dati_sped: Dict[str, Any]) -> Optional[str]:
    """Estrae il numero spedizione BRT a 12 cifre (Nspediz) per il link diretto su vas.brt.it senza login."""
    candidates = [
        dati_sped.get("spedizione_id"),
        dati_sped.get("numero_spedizione"),
        bolla.get("spedizione_id"),
        bolla.get("numero_spedizione"),
        tt.get("spedizione_id"),
    ]
    for raw in candidates:
        digits = re.sub(r"\D", "", str(raw or ""))
        if 10 <= len(digits) <= 14:
            return digits.zfill(12) if len(digits) < 12 else digits
    return None


def _extract_brt_return_tracking(events: List[Dict[str, Any]]) -> Optional[str]:
    for ev in events:
        lbl = ev.get("label") or ""
        low = lbl.lower()
        if any(k in low for k in ("reso", "restituit", "rientro")):
            m = re.search(r"(?:spediz(?:ione)?|codice|rif\.?|collo)\s*:?\s*([0-9]{12,18})", lbl, flags=re.IGNORECASE)
            if m:
                return m.group(1)
    return None


def _extract_brt_events_list(tt: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = tt.get("lista_eventi")
    if not raw and isinstance(tt.get("bolla"), dict):
        raw = tt["bolla"].get("lista_eventi")
    items: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                ev = entry.get("evento") if isinstance(entry.get("evento"), dict) else entry
                if isinstance(ev, dict):
                    items.append(ev)
    elif isinstance(raw, dict):
        ev = raw.get("evento")
        if isinstance(ev, list):
            items = [x for x in ev if isinstance(x, dict)]
        elif isinstance(ev, dict):
            items = [ev]
    return items


def _classify_brt_status(events: List[Dict[str, Any]], dati_consegna: Dict[str, Any]) -> str:
    latest = (events[0].get("label") or "").lower() if events else ""

    if latest:
        # 1) Reso al mittente
        if any(k in latest for k in ("restituit", "reso al mittente", "rientro al mittente", "ritorno al mittente")):
            return "return_to_sender"

        # 2) Consegnata al Locker / Fermopoint / Punto Ritiro ma non ancora ritirata dal cliente
        pickup_point_hints = (
            "fermopoint", "fermo point", "pudo", "locker", "punto di ritiro",
            "punto ritiro", "disponibile per il ritiro", "pronta per il ritiro",
            "pronto per il ritiro", "in attesa di ritiro", "fermo deposito",
            "consegnata al punto", "consegnato al punto", "presso il punto",
        )
        collected_hints = (
            "ritirata dal destinatario", "ritirato dal destinatario",
            "ritiro effettuato", "consegnata al destinatario", "consegnato al destinatario",
        )
        if any(k in latest for k in pickup_point_hints) and not any(c in latest for c in collected_hints):
            return "ready_for_pickup"

    # 3) Consegnata (al destinatario finale)
    if (dati_consegna.get("data_consegna_merce") or "").strip():
        return "delivered"

    for ev in events:
        low = (ev.get("label") or "").lower()
        if any(k in low for k in ("fermopoint", "fermo point", "pudo", "locker", "fermo deposito", "punto di ritiro", "punto ritiro")):
            continue
        if ("consegnat" in low or "delivered" in low) and not any(
            neg in low for neg in ("mancata consegna", "non consegnat", "tentativo", "in consegna", "restituit")
        ):
            return "delivered"

    if not events:
        return "in_transit"

    if any(k in latest for k in _BRT_EXCEPTION_KEYWORDS):
        return "exception"
    if any(k in latest for k in ("dogana", "customs")):
        return "in_customs"
    if "in consegna" in latest or "out for delivery" in latest:
        return "out_for_delivery"
    if any(k in latest for k in ("dati trasmessi", "dati spediz. trasmessi", "etichetta")) and len(events) == 1:
        return "created"
    return "in_transit"


async def _geocode_for_pudo_fallback(address: Dict[str, Any]) -> Tuple[float, float]:
    cc = (address.get("country") or "IT").strip().upper()
    cap = (address.get("postal_code") or "").strip()
    city = (address.get("city") or "").strip()
    try:
        async with httpx.AsyncClient(timeout=4.0, headers={"User-Agent": "SpedPortal-PudoGeo/1.0"}) as client:
            r = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"postalcode": cap, "city": city, "countrycodes": cc.lower(), "format": "json", "limit": 1},
            )
            if r.status_code == 200 and r.json():
                hit = r.json()[0]
                return float(hit["lat"]), float(hit["lon"])
    except Exception:
        pass
    return (45.4642, 9.1900) if cc == "IT" else (48.8566, 2.3522)


def check_brt_technical_feasibility(parcels: List[Dict[str, Any]], limits: Dict[str, Any], is_domestic: bool) -> bool:
    lim = normalize_brt_limits(limits)
    if not lim["allow_multicollo"] and len(parcels) > 1:
        return False
    tot_w = sum(max(0.1, float(p.get("weight", 0.1))) for p in parcels)
    if tot_w > lim["max_shipment_weight_kg"]:
        return False

    max_p_w = lim["max_parcel_weight_kg"] if is_domestic else lim["dpd_max_parcel_weight_kg"]
    max_side = lim["max_side_cm"] if is_domestic else lim["dpd_max_side_cm"]
    max_sum = lim["max_sum_sides_cm"] if is_domestic else lim["dpd_max_sum_sides_cm"]

    for p in parcels:
        w = float(p.get("weight", 0))
        l_s = float(p.get("length", 0))
        w_s = float(p.get("width", 0))
        h_s = float(p.get("height", 0))
        if w > max_p_w:
            return False
        if max(l_s, w_s, h_s) > max_side:
            return False
        if (l_s + w_s + h_s) > max_sum:
            return False
    return True


def _build_brt_surcharge_notes(
    insured_value: float,
    cod_amount: float,
    saturday_delivery: bool,
    neutral_delivery: bool,
    is_domestic: bool,
) -> List[Dict[str, str]]:
    notes: List[Dict[str, str]] = []
    if insured_value > 0:
        notes.append({
            "title": "Assicurazione Merce BRT / DPD",
            "description": (
                "Copertura assicurativa sul valore documentato del contenuto (richiede fattura/scontrino). "
                "In caso di danni visibili all'imballo è obbligatoria l'accettazione con riserva specifica."
            ),
        })
    if cod_amount > 0:
        notes.append({
            "title": "Contrassegno BRT / DPD (COD)",
            "description": (
                "Incasso alla consegna in contanti entro il limite legale (€ 4.999,99) oppure tramite "
                "assegno bancario/circolare intestato al mittente."
            ),
        })
    if saturday_delivery and is_domestic:
        notes.append({
            "title": "Consegna al Sabato BRT",
            "description": "Consegna nella giornata di sabato nei principali capoluoghi e località servite.",
        })
    if neutral_delivery:
        notes.append({
            "title": "Consegna Neutra BRT / DPD",
            "description": "Nessun riferimento commerciale del mittente reale sul documento di consegna al destinatario.",
        })
    return notes


class BRTProvider(CarrierProvider):
    """Connettore BRT Express (Italia) + DPD Network (Europa) via BRT REST API v1."""

    carrier_id = "brt"
    carrier_name = "BRT"

    def is_configured(self) -> bool:
        return True

    def _compute_billed_weight(self, parcels: List[Dict[str, Any]], kg_per_mc: float) -> float:
        real_w = sum(max(0.1, float(p.get("weight", 0.5))) for p in parcels)
        vol_w = sum(
            ((float(p.get("length", 20)) * float(p.get("width", 20)) * float(p.get("height", 15))) / 1_000_000.0) * kg_per_mc
            for p in parcels
        )
        return round(max(real_w, vol_w), 2)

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

        is_domestic = s_cc == "IT" and r_cc == "IT"
        is_europe_dpd = (not is_domestic) and (s_cc in EU_DPD_COUNTRIES or s_cc == "IT") and (r_cc in EU_DPD_COUNTRIES or r_cc == "IT")
        if not is_domestic and not is_europe_dpd:
            return []

        rc = normalize_brt_rate_card(rate_card, use_empty_fallback=False)
        if not check_brt_technical_feasibility(parcels, rc["limits"], is_domestic):
            return []

        kg_mc = rc["volumetric_kg_per_mc"] if is_domestic else rc["europe_volumetric_kg_per_mc"]
        billed_w = self._compute_billed_weight(parcels, kg_mc)
        tiers = rc["tiers"] if is_domestic else rc["europe_tiers"]
        over_per_kg = rc["over_max_per_kg"] if is_domestic else rc["europe_over_max_per_kg"]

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

        if is_domestic and _is_italian_island(recipient.get("postal_code", "")) and rc["islands_surcharge"] > 0:
            surcharge_list.append({
                "type": "ISLANDS",
                "label": "Addizionale Isole (Sicilia/Sardegna/Minori)",
                "amount": round(rc["islands_surcharge"], 2),
            })

        if cod_amount and cod_amount > 0:
            cod_fee = round(rc["cod_fixed"] + (cod_amount * (rc["cod_percent"] / 100.0)), 2)
            if cod_fee > 0:
                surcharge_list.append({
                    "type": "COD",
                    "label": "Contrassegno (COD)",
                    "amount": cod_fee,
                })

        if insured_value and insured_value > 0:
            ins_fee = round(max(rc["insurance_min"], insured_value * (rc["insurance_percent"] / 100.0)), 2)
            if ins_fee > 0:
                surcharge_list.append({
                    "type": "INSURANCE",
                    "label": "Assicurazione",
                    "amount": ins_fee,
                })

        if saturday_delivery and rc["saturday_fixed"] > 0:
            surcharge_list.append({
                "type": "SATURDAY",
                "label": "Consegna al Sabato",
                "amount": round(rc["saturday_fixed"], 2),
            })

        if residential_delivery and rc["residential_fixed"] > 0:
            surcharge_list.append({
                "type": "RESIDENTIAL",
                "label": "Consegna Indirizzo Privato",
                "amount": round(rc["residential_fixed"], 2),
            })

        if neutral_delivery and rc["neutral_fixed"] > 0:
            surcharge_list.append({
                "type": "NEUTRAL",
                "label": "Consegna Neutra",
                "amount": round(rc["neutral_fixed"], 2),
            })

        if pickup_requested and rc["pickup_fixed"] > 0:
            surcharge_list.append({
                "type": "PICKUP",
                "label": "Ritiro a Domicilio",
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
        total_cost = round(base_freight + surcharges_total, 2)
        surcharge_notes = _build_brt_surcharge_notes(
            insured_value, cod_amount, saturday_delivery, neutral_delivery, is_domestic
        )

        if is_domestic:
            is_isl = _is_italian_island(recipient.get("postal_code", ""))
            return [{
                "service_type": "BRT_EXPRESS",
                "service_name": "BRT Express Italia",
                "carrier_cost": total_cost,
                "base_charge": base_freight,
                "surcharges": surcharges_total,
                "surcharge_list": surcharge_list,
                "surcharge_notes": surcharge_notes,
                "currency": "EUR",
                "transit_days": 2 if is_isl else 1,
                "commit_hint": "Consegna 48h Isole / Sud" if is_isl else "Consegna espressa 24/48h",
                "rate_source": "rate_card",
            }]

        return [{
            "service_type": "BRT_DPD_EUROPE",
            "service_name": "DPD Euroexpress (Network BRT)",
            "carrier_cost": total_cost,
            "base_charge": base_freight,
            "surcharges": surcharges_total,
            "surcharge_list": surcharge_list,
            "surcharge_notes": surcharge_notes,
            "currency": "EUR",
            "transit_days": 3,
            "commit_hint": "Network stradale europeo DPD (2–4 gg lav.)",
            "rate_source": "rate_card",
        }]

    async def create_shipment(
        self,
        *,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        service_type: str = "BRT_EXPRESS",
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
        user_id, password, depot = _brt_auth_block(account_number, carrier_values)
        if not (user_id and password):
            raise RuntimeError("Credenziali BRT non configurate (Codice Cliente / Password WebService)")

        autoconfirm = _is_autoconfirm_enabled(carrier_values)
        r_cc = (recipient.get("country") or "IT").strip().upper()
        is_dpd = r_cc != "IT" or service_type == "BRT_DPD_EUROPE"
        numeric_ref = int(datetime.now(timezone.utc).strftime("%H%M%S%f")[:9])
        alpha_ref = f"SP{numeric_ref}"
        total_weight = round(sum(max(0.1, float(p.get("weight", 1.0))) for p in parcels), 2)

        consignee_addr = pickup_point.get("address") if pickup_point else recipient.get("address", "")
        consignee_cap = pickup_point.get("postal_code") if pickup_point else recipient.get("postal_code", "")
        consignee_city = pickup_point.get("city") if pickup_point else recipient.get("city", "")
        consignee_prov = (pickup_point.get("province") if pickup_point else recipient.get("province", "")) or ""

        create_data: Dict[str, Any] = {
            "network": "D" if is_dpd else "",
            "departureDepot": depot,
            "senderCustomerCode": int(re.sub(r"\D", "", user_id) or "0"),
            "deliveryFreightTypeCode": "DAP",
            "consigneeCompanyName": (recipient.get("company_name") or "Destinatario")[:35],
            "consigneeAddress": (consignee_addr or "")[:35],
            "consigneeZIPCode": (consignee_cap or "")[:9],
            "consigneeCity": (consignee_city or "")[:35],
            "consigneeProvinceAbbreviation": consignee_prov[:2].upper(),
            "consigneeCountryAbbreviationISOAlpha2": r_cc,
            "consigneeContactName": (recipient.get("reference") or recipient.get("company_name") or "")[:35],
            "consigneeTelephone": (recipient.get("phone") or "")[:16],
            "consigneeEMail": (recipient.get("email") or "")[:70],
            "numberOfParcels": len(parcels) or 1,
            "weightKG": total_weight,
            "numericSenderReference": numeric_ref,
            "alphanumericSenderReference": alpha_ref,
            "notes": (goods_description or "")[:70],
            "isCODMandatory": "1" if (cod_amount and cod_amount > 0) else "0",
            "cashOnDelivery": round(float(cod_amount or 0.0), 2) if (cod_amount and cod_amount > 0) else 0,
            "codPaymentType": "BM" if (cod_amount and cod_amount > 0) else "",
            "codCurrency": "EUR",
            "isAlertRequired": "1" if autoconfirm else "0",
        }

        if pickup_point and pickup_point.get("id") and not str(pickup_point["id"]).startswith("BRT-SBX"):
            create_data["pudoId"] = str(pickup_point["id"])[:20]

        if insured_value and insured_value > 0:
            create_data["insuranceAmount"] = round(float(insured_value), 2)
            create_data["insuranceAmountCurrency"] = "EUR"

        payload = {
            "account": {
                "userID": user_id,
                "password": password,
            },
            "createData": create_data,
            "isLabelRequired": 1,
            "labelParameters": {
                "outputType": "PDF",
                "offsetX": 0,
                "offsetY": 0,
                "isBorderRequired": "0",
                "isLogoRequired": "1",
                "isBarcodeControlRowRequired": "0",
            },
        }

        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                f"{BRT_BASE_URL}/shipments/shipment",
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json=payload,
            )
            try:
                data = resp.json()
            except Exception:
                data = {}

            cr = data.get("createResponse") or {}
            code_int, err_txt = _brt_error_info(data, resp.status_code)

            if resp.status_code not in (200, 201) or (code_int is not None and code_int < 0):
                logger.error("BRT create_shipment error: %s", err_txt)
                raise RuntimeError(err_txt)

            parcel_id = (
                cr.get("parcelNumberFrom")
                or (cr.get("labels", {}).get("label", [{}])[0].get("parcelID") if isinstance(cr.get("labels"), dict) else "")
                or f"BRT{numeric_ref}"
            )
            label_b64 = ""
            labels_obj = cr.get("labels") or {}
            label_list = labels_obj.get("label") or []
            if isinstance(label_list, list) and label_list:
                label_b64 = label_list[0].get("stream") or ""

            if autoconfirm:
                try:
                    await self.confirm_shipment(
                        account_number=account_number,
                        numeric_sender_reference=numeric_ref,
                        alphanumeric_sender_reference=alpha_ref,
                        carrier_values=carrier_values,
                    )
                except Exception as conf_err:
                    logger.warning("BRT autoconfirm warning (%s): %s", parcel_id, conf_err)

            return {
                "tracking_number": str(parcel_id).strip(),
                "numeric_sender_reference": numeric_ref,
                "alphanumeric_sender_reference": alpha_ref,
                "service_type": "BRT_DPD_EUROPE" if is_dpd else "BRT_EXPRESS",
                "service_name": "DPD Euroexpress (Network BRT)" if is_dpd else "BRT Express Italia",
                "label_pdf_base64": label_b64,
                "requires_manifest_close": not autoconfirm,
                "paperless_ok": False,
                "fallback_paper": customs_required,
            }

    async def confirm_shipment(
        self,
        *,
        account_number: str,
        numeric_sender_reference: int,
        alphanumeric_sender_reference: Optional[str] = None,
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        user_id, password, _ = _brt_auth_block(account_number, carrier_values)
        if not (user_id and password):
            raise RuntimeError("Credenziali BRT mancanti per conferma borderò")

        confirm_data: Dict[str, Any] = {
            "senderCustomerCode": int(re.sub(r"\D", "", user_id) or "0"),
            "numericSenderReference": int(numeric_sender_reference),
        }
        if alphanumeric_sender_reference:
            confirm_data["alphanumericSenderReference"] = str(alphanumeric_sender_reference)

        payload = {
            "account": {"userID": user_id, "password": password},
            "confirmData": confirm_data,
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.put(
                f"{BRT_BASE_URL}/shipments/shipment",
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json=payload,
            )
            data = resp.json() if resp.content else {}
            code_int, err_txt = _brt_error_info(data, resp.status_code)
            if resp.status_code not in (200, 201) or (code_int is not None and code_int < 0):
                raise RuntimeError(err_txt)
        return {"confirmed": True}

    async def cancel_shipment(
        self,
        *,
        account_number: str,
        tracking_number: str,
        sender_country_code: str = "IT",
        carrier_values: Optional[Dict[str, Any]] = None,
        numeric_sender_reference: Optional[int] = None,
        alphanumeric_sender_reference: Optional[str] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        user_id, password, _ = _brt_auth_block(account_number, carrier_values)
        if not (user_id and password):
            raise RuntimeError("Credenziali BRT mancanti per annullare la spedizione")

        ref_num = numeric_sender_reference
        if not ref_num:
            digits = re.sub(r"\D", "", str(tracking_number or ""))
            ref_num = int(digits[-9:]) if digits else 0

        alpha_ref = alphanumeric_sender_reference or (f"SP{ref_num}" if ref_num else "")

        delete_data: Dict[str, Any] = {
            "senderCustomerCode": int(re.sub(r"\D", "", user_id) or "0"),
            "numericSenderReference": int(ref_num),
        }
        if alpha_ref:
            delete_data["alphanumericSenderReference"] = alpha_ref

        payload = {
            "account": {"userID": user_id, "password": password},
            "deleteData": delete_data,
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.put(
                f"{BRT_BASE_URL}/shipments/delete",
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json=payload,
            )
            data = resp.json() if resp.content else {}
            code_int, err_txt = _brt_error_info(data, resp.status_code)

            if resp.status_code in (200, 201) and (code_int is None or code_int >= 0):
                return {"cancelled": True, "message": "Spedizione BRT annullata sui sistemi BRT"}

            if code_int == -151:
                notice = (
                    "Spedizione annullata su SpedPortal, ma il contratto BRT ha l'autoconferma attiva lato filiale "
                    "(codice -151: spedizione già acquisita). Procedura richiesta: NON affidare il collo al corriere "
                    "(BRT fattura solo i colli effettivamente ritirati/sparati) oppure richiedi lo storno amministrativo "
                    f"alla tua filiale BRT comunicando il segnacollo {tracking_number}."
                )
                return {
                    "cancelled": True,
                    "warning_notice": notice,
                    "message": notice,
                }

            raise RuntimeError(err_txt)

    async def track_shipment(
        self,
        tracking_number: str,
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        user_id, password, _ = _brt_auth_block("", carrier_values)
        raw_tn = (tracking_number or "").strip()
        if not (user_id and password and raw_tn):
            return None

        digits = re.sub(r"\D", "", raw_tn)
        endpoints: List[str] = []
        if len(digits) == 12:
            endpoints.append(f"{BRT_BASE_URL}/tracking/shipmentID/{digits}")
            endpoints.append(f"{BRT_BASE_URL}/tracking/parcelID/{digits}")
        elif len(digits) == 18:
            endpoints.append(f"{BRT_BASE_URL}/tracking/parcelID/{digits}")
        else:
            endpoints.append(f"{BRT_BASE_URL}/tracking/parcelID/{raw_tn}")

        headers = {
            "userID": user_id,
            "password": password,
            "Accept": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                for url in endpoints:
                    resp = await client.get(url, headers=headers)
                    if resp.status_code != 200:
                        logger.info("BRT tracking HTTP %s (%s)", resp.status_code, url)
                        continue
                    try:
                        data = resp.json()
                    except Exception:
                        continue

                    tt = data.get("ttParcelIdResponse") or data.get("ttShipmentIdResponse") or data
                    if not isinstance(tt, dict):
                        continue

                    exec_msg = tt.get("executionMessage") or {}
                    exec_code = exec_msg.get("code")
                    esito = tt.get("esito")
                    try:
                        code_int = int(exec_code) if exec_code is not None else 0
                    except Exception:
                        code_int = 0
                    try:
                        esito_int = int(esito) if esito is not None else 0
                    except Exception:
                        esito_int = 0

                    raw_events = _extract_brt_events_list(tt)
                    bolla = tt.get("bolla") or {}
                    dati_consegna = bolla.get("dati_consegna") or bolla.get("consegna") or {}
                    dati_sped = bolla.get("dati_spedizione") or {}

                    if (code_int < 0 or esito_int != 0) and not raw_events:
                        logger.info(
                            "BRT tracking %s non trovato/negato: esito=%s code=%s desc=%s",
                            raw_tn,
                            esito,
                            exec_code,
                            exec_msg.get("codeDesc") or exec_msg.get("message") or "",
                        )
                        continue

                    events: List[Dict[str, Any]] = []
                    for ev in raw_events:
                        ev_date = (ev.get("data") or "").strip()
                        ev_time = (ev.get("ora") or "").strip()
                        ev_desc = (ev.get("descrizione") or "").strip()
                        ev_fil = (ev.get("filiale") or "").strip()
                        ev_id = str(ev.get("id") or "BRT").strip()
                        if not ev_desc and not ev_date:
                            continue
                        events.append({
                            "ts": _normalize_brt_event_ts(ev_date, ev_time),
                            "code": ev_id,
                            "label": ev_desc or ev_id,
                            "location": ev_fil,
                        })

                    if not events:
                        st1 = (dati_sped.get("descrizione_stato_sped_parte1") or dati_sped.get("stato_sped_parte1") or "").strip()
                        st2 = (dati_sped.get("descrizione_stato_sped_parte2") or dati_sped.get("stato_sped_parte2") or "").strip()
                        st_txt = " · ".join(x for x in (st1, st2) if x)
                        if st_txt:
                            events.append({
                                "ts": _normalize_brt_event_ts(dati_sped.get("data_spedizione") or "", ""),
                                "code": "BRT_STATUS",
                                "label": st_txt,
                                "location": (dati_sped.get("filiale_arrivo") or "").strip(),
                            })

                    if not events:
                        continue

                    events.sort(key=lambda x: x.get("ts") or "", reverse=True)
                    mapped_status = _classify_brt_status(events, dati_consegna)
                    signed_by = (dati_consegna.get("firmatario") or dati_consegna.get("firma") or "").strip()
                    est_deliv = (
                        _extract_brt_estimated_delivery(tt, bolla, dati_consegna, dati_sped, events)
                        or _estimate_brt_fallback_delivery(events, mapped_status, dati_sped, bolla)
                    )
                    carrier_ship_id = _extract_brt_shipment_id(tt, bolla, dati_sped)
                    return_trk = _extract_brt_return_tracking(events)
                    actual_deliv = _normalize_brt_event_ts(
                        dati_consegna.get("data_consegna_merce") or "",
                        dati_consegna.get("ora_consegna_merce") or "",
                    )

                    return {
                        "status": mapped_status,
                        "events": events,
                        "estimated_delivery": est_deliv or None,
                        "signed_by": signed_by or None,
                        "actual_delivery": actual_deliv or None,
                        "carrier_shipment_id": carrier_ship_id or None,
                        "return_tracking_number": return_trk or None,
                    }
        except Exception as e:
            logger.warning("BRT tracking warning (%s): %s", raw_tn, e)
            return None
        return None

    async def search_locations(
        self,
        address: Dict[str, Any],
        radius_km: int = 15,
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Cerca punti di ritiro BRT Fermopoint / DPD Pickup Point per CAP/Città."""
        user_id, password, _ = _brt_auth_block("", carrier_values)
        cc = (address.get("country") or "IT").strip().upper()
        cap = (address.get("postal_code") or "").strip()
        city = (address.get("city") or "").strip()
        prov = (address.get("province") or "").strip().upper()

        if not (user_id and password):
            return []

        if cc != "IT" and cc not in EU_DPD_COUNTRIES:
            return []

        is_dpd = cc != "IT"
        brand_id = "dpd" if is_dpd else "brt"
        brand_name = "DPD Pickup" if is_dpd else "BRT"
        type_label = "DPD Pickup Point" if is_dpd else "BRT Fermopoint / PUDO"

        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.get(
                    f"{BRT_BASE_URL}/pudo/v1/open/pickup/get-pudo-by-address",
                    headers={
                        "userID": user_id,
                        "password": password,
                        "Accept": "application/json",
                    },
                    params={
                        "countryCode": cc,
                        "zipCode": cap,
                        "city": city,
                        "maxDistanceSearch": max(5000, min(50000, int(radius_km or 15) * 1000)),
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    pudo_list = data.get("pudo") or data.get("pudos") or []
                    out: List[Dict[str, Any]] = []
                    for p in pudo_list[:15]:
                        pid = str(p.get("pudoId") or p.get("id") or "").strip()
                        pname = (p.get("pointName") or p.get("name") or f"{brand_name} {pid}").strip()
                        dist_m = p.get("distanceFromPoint") or p.get("distance")
                        dist_km = round(float(dist_m) / 1000.0, 2) if dist_m is not None else None
                        out.append({
                            "id": pid,
                            "carrier_id": brand_id,
                            "carrier_name": brand_name,
                            "type": type_label,
                            "name": pname,
                            "address": (p.get("street") or p.get("address") or "").strip(),
                            "postal_code": (p.get("zipCode") or cap).strip(),
                            "city": (p.get("city") or city).strip(),
                            "province": (p.get("province") or prov)[:2].upper(),
                            "country": (p.get("countryCode") or cc).strip().upper(),
                            "distance_km": dist_km,
                            "hours": (p.get("openingHours") or "Lun-Sab 08:30-19:30").strip(),
                            "lat": p.get("latitude"),
                            "lng": p.get("longitude"),
                        })
                    if out:
                        return out
        except Exception as e:
            logger.info("BRT PUDO API fallback: %s", e)

        lat, lng = await _geocode_for_pudo_fallback(address)
        return [
            {
                "id": f"BRT-SBX-{cap or '001'}A",
                "carrier_id": brand_id,
                "carrier_name": brand_name,
                "type": f"{type_label} (Test)",
                "name": f"{brand_name} Fermopoint - Edicola Tabacchi {city or cap}",
                "address": "Via Nazionale 12" if cc == "IT" else "Hauptstraße 14",
                "postal_code": cap or ("20121" if cc == "IT" else "10115"),
                "city": city or ("Milano" if cc == "IT" else "Berlin"),
                "province": prov,
                "country": cc,
                "distance_km": 0.6,
                "hours": "Lun-Sab 08:00-19:30",
                "lat": round(lat + 0.0022, 6),
                "lng": round(lng + 0.0018, 6),
            },
            {
                "id": f"BRT-SBX-{cap or '001'}B",
                "carrier_id": brand_id,
                "carrier_name": brand_name,
                "type": f"{type_label} (Test)",
                "name": f"{brand_name} Point - Cartoleria Centrale {city or cap}",
                "address": "Corso Italia 45" if cc == "IT" else "Bahnhofstraße 8",
                "postal_code": cap or ("20121" if cc == "IT" else "10115"),
                "city": city or ("Milano" if cc == "IT" else "Berlin"),
                "province": prov,
                "country": cc,
                "distance_km": 1.3,
                "hours": "Lun-Ven 08:30-19:00 · Sab 09:00-13:00",
                "lat": round(lat - 0.0019, 6),
                "lng": round(lng - 0.0024, 6),
            },
        ]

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
        user_id, password, depot = _brt_auth_block(account_number, carrier_values)
        if not (user_id and password):
            raise RuntimeError("Credenziali BRT non configurate per la prenotazione ritiro")

        payload = {
            "account": {"userID": user_id, "password": password},
            "pickupData": {
                "departureDepot": depot,
                "senderCustomerCode": int(re.sub(r"\D", "", user_id) or "0"),
                "pickupDate": pickup_date,
                "readyTime": ready_time,
                "closeTime": close_time,
                "companyName": (sender.get("company_name") or "Mittente")[:35],
                "address": (sender.get("address") or "")[:35],
                "zipCode": (sender.get("postal_code") or "")[:9],
                "city": (sender.get("city") or "")[:35],
                "province": (sender.get("province") or "")[:2].upper(),
                "numberOfParcels": package_count or 1,
                "weightKG": round(float(total_weight or 1.0), 2),
                "notes": (remarks or f"Spedizione {tracking_number}")[:70],
            },
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{BRT_BASE_URL}/shipments/pickup",
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json=payload,
            )
            data = resp.json() if resp.content else {}
            if resp.status_code not in (200, 201):
                _, err_txt = _brt_error_info(data, resp.status_code)
                raise RuntimeError(err_txt)
            conf = (data.get("pickupResponse") or {}).get("pickupCode") or f"BRTPK{datetime.now(timezone.utc).strftime('%H%M%S')}"
            return {
                "confirmation_code": str(conf),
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
        user_id, password, _ = _brt_auth_block(account_number, carrier_values)
        if not (user_id and password and confirmation_code):
            raise RuntimeError("Dati insufficienti per annullare il ritiro BRT")

        payload = {
            "account": {"userID": user_id, "password": password},
            "pickupCode": confirmation_code.strip(),
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.put(
                f"{BRT_BASE_URL}/shipments/pickup/delete",
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json=payload,
            )
            if resp.status_code not in (200, 204):
                data = resp.json() if resp.content else {}
                _, err_txt = _brt_error_info(data, resp.status_code)
                raise RuntimeError(err_txt)

        return {"cancelled": True, "message": "Ritiro BRT annullato"}


brt_provider = register_provider(BRTProvider())
