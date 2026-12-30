import os
import io
import re
import html
import uuid
import base64
import logging
import asyncio
import xml.etree.ElementTree as ET
from datetime import datetime, date, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple
import httpx
import openpyxl

from carriers.base import CarrierProvider, register_provider

logger = logging.getLogger("spedportal.gls")

GLS_WS_BASE_URL = os.environ.get(
    "GLS_WS_BASE_URL",
    "https://labelservice.gls-italy.com/ilswebservice.asmx",
).rstrip("/")
GLS_CHECK_ADDRESS_URL = os.environ.get(
    "GLS_CHECK_ADDRESS_URL",
    "https://checkaddress.gls-italy.com/wscheckaddress.asmx",
).rstrip("/")
GLS_TRACKING_URL = os.environ.get(
    "GLS_TRACKING_URL",
    "https://infoweb.gls-italy.com/XML/get_xml_track.php",
).rstrip("/")
GLS_PUBLIC_REST_URL = os.environ.get(
    "GLS_PUBLIC_REST_URL",
    "https://gls-group.com/app/service/open/rest/IT/it/rstt001",
).rstrip("/")
GLS_PUBLIC_WEB_URL = os.environ.get(
    "GLS_PUBLIC_WEB_URL",
    "https://www.gls-italy.com/",
).rstrip("/")

SARDEGNA_PROVINCES = {"CA", "NU", "OR", "SS", "SU"}
SICILIA_PROVINCES = {"AG", "CL", "CT", "EN", "ME", "PA", "RG", "SR", "TP"}

MINOR_ISLANDS_PREFIXES = (
    "04020", "04027",  # Ponza, Ventotene
    "07024",           # La Maddalena
    "25050",           # Monte Isola
    "30010", "30100", "30121", "30122", "30123", "30124", "30125", "30126", "30132", "30133", "30135", "30141", "30142",
    "57030", "57031", "57032", "57033", "57034", "57036", "57037", "57038", "57039",
    "58012", "58013",
    "71040",
    "80070", "80071", "80073", "80074", "80075", "80076", "80077", "80079",
    "90010", "91017", "91023", "92010", "98050", "98052", "98055",
)

DEFAULT_REMOTE_AREA_CAPS = [
    # Zone extradoganali / alpine remote
    "22060",  # Campione d'Italia
    "23030",  # Livigno / Valdidentro / Valfurva
    "23020", "23024", "23032", "23038",
    "32020", "32040", "32041", "32043", "32045", "32046",  # Dolomiti Bellunesi
    "38020", "38024", "38026", "38029", "38030", "38032", "38036", "38039", "38080", "38086",  # Trentino montano
    "39010", "39013", "39015", "39016", "39020", "39024", "39026", "39027", "39028", "39030", "39040", "39050",  # Alto Adige montano
    "11010", "11012", "11013", "11014", "11016", "11017", "11020", "11021", "11022", "11025", "11028",  # Valle d'Aosta montana
    "10050", "10052", "10054", "10056", "10058", "10060", "10080",  # Alta Val di Susa / Chisone
    "12010", "12013", "12015", "12020", "12021", "12023", "12070",  # Valli Cuneesi
    "18020", "18025", "18030",  # Entroterra Imperiese
    # Appennino centrale / Abruzzo / Molise / Lazio / Marche / Umbria
    "67010", "67012", "67014", "67015", "67017", "67020", "67021", "67022", "67023", "67024",
    "67025", "67026", "67027", "67028", "67030", "67032", "67033", "67034", "67035", "67036",
    "67037", "67038", "67039", "67040", "67042", "67045", "67046", "67047", "67048", "67049",
    "67050", "67052", "67053", "67054", "67055", "67056", "67058", "67059", "67060", "67061",
    "67062", "67063", "67064", "67066", "67067", "67068", "67069",
    "64010", "64030", "64040", "64045", "64047", "64049",  # Gran Sasso / Monti della Laga
    "66010", "66011", "66014", "66015", "66018", "66030", "66040", "66045", "66046", "66047", "66050",
    "86010", "86020", "86030", "86040", "86070", "86080", "86081", "86082", "86086", "86088", "86090",
    "02010", "02012", "02013", "02014", "02016", "02017", "02018", "02020", "02021", "02022", "02023",
    "06043", "06046", "06047", "61040", "62030", "62036", "62039", "63096",
    # Appennino meridionale / Basilicata / Calabria / Campania interna
    "85010", "85012", "85013", "85017", "85020", "85030", "85031", "85032", "85033", "85034",
    "85035", "85036", "85037", "85038", "85040", "85042", "85043", "85044", "85045", "85046",
    "85047", "85048", "85049", "85050", "85052", "85055", "85056", "85057", "85058", "85059",
    "87010", "87012", "87013", "87014", "87016", "87020", "87040", "87050", "87052", "87054",
    "87055", "87056", "87058", "87060", "87070", "88040", "88050", "88060", "89010", "89020", "89030", "89040", "89050",
    "83010", "83040", "83050", "84020", "84030", "84040", "84050", "84060", "84070", "71010", "71020", "71030",
]

_IT_FIXED_HOLIDAYS = {
    (1, 1), (1, 6), (4, 25), (5, 1), (6, 2), (8, 15), (11, 1), (12, 8), (12, 25), (12, 26),
}

_GLS_ISLAND_HINTS = (
    "cagliari", "sassari", "olbia", "nuoro", "oristano", "alghero", "sardegna",
    "palermo", "catania", "messina", "siracusa", "trapani", "ragusa", "agrigento", "enna", "caltanissetta", "sicilia",
    "reggio calabria", "catanzaro", "cosenza", "crotone", "vibo valentia",
)

_GLS_EXCEPTION_KEYWORDS = (
    "giacenza",
    "mancata consegna",
    "non consegnat",
    "tentativo di consegna non riuscito",
    "assente",
    "rifiutat",
    "indirizzo",
    "anomalia",
    "blocc",
    "non è stato possibile",
    "non e' stato possibile",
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
    "ferma in sede",
)


def default_gls_limits() -> Dict[str, Any]:
    return {
        "max_parcel_weight_kg": 70.0,
        "max_shipment_weight_kg": 500.0,
        "max_side_cm": 200.0,
        "max_sum_sides_cm": 300.0,
        "allow_multicollo": True,
    }


def normalize_gls_limits(raw: Any) -> Dict[str, Any]:
    base = default_gls_limits()
    if not isinstance(raw, dict):
        return base
    out = dict(base)
    for k in ("max_parcel_weight_kg", "max_shipment_weight_kg", "max_side_cm", "max_sum_sides_cm"):
        if k in raw and raw[k] is not None:
            try:
                out[k] = round(max(1.0, float(raw[k])), 1)
            except Exception:
                pass
    if "allow_multicollo" in raw:
        out["allow_multicollo"] = bool(raw["allow_multicollo"])
    return out


def default_gls_rate_card() -> Dict[str, Any]:
    """Listino precompilato per il Super Admin (codice Master)."""
    return {
        "volumetric_kg_per_mc": 250.0,
        "tiers": [
            {"min_kg": 0.0, "max_kg": 5.0, "base_cost": 3.50, "extra_cost": 0.0},
            {"min_kg": 5.0, "max_kg": 7.0, "base_cost": 3.90, "extra_cost": 0.0},
            {"min_kg": 7.0, "max_kg": 14.0, "base_cost": 6.00, "extra_cost": 0.0},
            {"min_kg": 14.0, "max_kg": 25.0, "base_cost": 7.00, "extra_cost": 0.0},
            {"min_kg": 25.0, "max_kg": 35.0, "base_cost": 7.80, "extra_cost": 0.0},
            {"min_kg": 35.0, "max_kg": 55.0, "base_cost": 12.00, "extra_cost": 0.0},
            {"min_kg": 55.0, "max_kg": 75.0, "base_cost": 22.00, "extra_cost": 0.0},
            {"min_kg": 75.0, "max_kg": 100.0, "base_cost": 24.00, "extra_cost": 0.0},
        ],
        "over_max_per_kg": 0.24,
        "fuel_percent": 6.0,
        "cod_fixed": 2.00,
        "cod_percent": 0.0,
        "islands_surcharge": 17.00,
        "sardinia_first_tier_override": 3.50,
        "remote_area_fixed": 0.0,
        "remote_area_caps": list(DEFAULT_REMOTE_AREA_CAPS),
        "oversize_fixed": 5.00,
        "insurance_min": 0.0,
        "insurance_percent": 0.0,
        "residential_fixed": 0.0,
        "saturday_fixed": 0.0,
        "neutral_fixed": 0.0,
        "pickup_fixed": 0.0,
        "limits": default_gls_limits(),
    }


def empty_gls_rate_card() -> Dict[str, Any]:
    """Listino vuoto di partenza per il Reseller (nessuna tariffa Admin esposta)."""
    return {
        "volumetric_kg_per_mc": 250.0,
        "tiers": [
            {"min_kg": 0.0, "max_kg": 5.0, "base_cost": 0.0, "extra_cost": 0.0},
        ],
        "over_max_per_kg": 0.0,
        "fuel_percent": 0.0,
        "cod_fixed": 0.0,
        "cod_percent": 0.0,
        "islands_surcharge": 0.0,
        "sardinia_first_tier_override": None,
        "remote_area_fixed": 0.0,
        "remote_area_caps": list(DEFAULT_REMOTE_AREA_CAPS),
        "oversize_fixed": 0.0,
        "insurance_min": 0.0,
        "insurance_percent": 0.0,
        "residential_fixed": 0.0,
        "saturday_fixed": 0.0,
        "neutral_fixed": 0.0,
        "pickup_fixed": 0.0,
        "limits": default_gls_limits(),
    }


def _normalize_caps_list(raw_caps: Any) -> List[str]:
    if not raw_caps:
        return list(DEFAULT_REMOTE_AREA_CAPS)
    if isinstance(raw_caps, str):
        parts = re.split(r"[,;\s\n]+", raw_caps)
    elif isinstance(raw_caps, list):
        parts = [str(x) for x in raw_caps]
    else:
        return list(DEFAULT_REMOTE_AREA_CAPS)
    cleaned = []
    seen = set()
    for p in parts:
        digits = re.sub(r"\D", "", p.strip())
        if len(digits) == 5 and digits not in seen:
            seen.add(digits)
            cleaned.append(digits)
    return cleaned if cleaned else list(DEFAULT_REMOTE_AREA_CAPS)


def normalize_gls_rate_card(raw: Optional[Dict[str, Any]], use_empty_fallback: bool = False) -> Dict[str, Any]:
    base = empty_gls_rate_card() if use_empty_fallback else default_gls_rate_card()
    if not raw or not isinstance(raw, dict):
        return base

    vol = float(raw.get("volumetric_kg_per_mc") or base["volumetric_kg_per_mc"])
    if vol <= 0:
        vol = 250.0

    raw_tiers = raw.get("tiers")
    tiers: List[Dict[str, float]] = []
    if isinstance(raw_tiers, list) and len(raw_tiers) > 0:
        for t in raw_tiers:
            if not isinstance(t, dict):
                continue
            min_k = round(max(0.0, float(t.get("min_kg", 0.0) or 0.0)), 2)
            max_k = round(max(min_k + 0.1, float(t.get("max_kg", min_k + 5.0) or (min_k + 5.0))), 2)
            b_cost = round(max(0.0, float(t.get("base_cost", 0.0) or 0.0)), 2)
            e_cost = round(max(0.0, float(t.get("extra_cost", 0.0) or 0.0)), 2)
            tiers.append({"min_kg": min_k, "max_kg": max_k, "base_cost": b_cost, "extra_cost": e_cost})
        tiers.sort(key=lambda x: (x["min_kg"], x["max_kg"]))
    if not tiers:
        tiers = base["tiers"]

    sard_override = raw.get("sardinia_first_tier_override")
    if sard_override == "" or sard_override is None:
        sard_val = None
    else:
        sard_val = round(max(0.0, float(sard_override)), 2)

    return {
        "volumetric_kg_per_mc": round(vol, 2),
        "tiers": tiers,
        "over_max_per_kg": round(max(0.0, float(raw.get("over_max_per_kg", base["over_max_per_kg"]) or 0.0)), 4),
        "fuel_percent": round(max(0.0, float(raw.get("fuel_percent", base["fuel_percent"]) or 0.0)), 2),
        "cod_fixed": round(max(0.0, float(raw.get("cod_fixed", base["cod_fixed"]) or 0.0)), 2),
        "cod_percent": round(max(0.0, float(raw.get("cod_percent", base["cod_percent"]) or 0.0)), 2),
        "islands_surcharge": round(max(0.0, float(raw.get("islands_surcharge", base["islands_surcharge"]) or 0.0)), 2),
        "sardinia_first_tier_override": sard_val,
        "remote_area_fixed": round(max(0.0, float(raw.get("remote_area_fixed", 0.0) or 0.0)), 2),
        "remote_area_caps": _normalize_caps_list(raw.get("remote_area_caps")),
        "oversize_fixed": round(max(0.0, float(raw.get("oversize_fixed", base["oversize_fixed"]) or 0.0)), 2),
        "insurance_min": round(max(0.0, float(raw.get("insurance_min", 0.0) or 0.0)), 2),
        "insurance_percent": round(max(0.0, float(raw.get("insurance_percent", 0.0) or 0.0)), 2),
        "residential_fixed": round(max(0.0, float(raw.get("residential_fixed", 0.0) or 0.0)), 2),
        "saturday_fixed": round(max(0.0, float(raw.get("saturday_fixed", 0.0) or 0.0)), 2),
        "neutral_fixed": round(max(0.0, float(raw.get("neutral_fixed", 0.0) or 0.0)), 2),
        "pickup_fixed": round(max(0.0, float(raw.get("pickup_fixed", 0.0) or 0.0)), 2),
        "limits": normalize_gls_limits(raw.get("limits")),
    }


def parse_gls_excel_rate_card(file_bytes: bytes) -> Dict[str, Any]:
    """Estrae automaticamente scaglioni peso e costi aggiuntivi da un file .xlsx GLS Italy."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb.active
    card = empty_gls_rate_card()
    parsed_tiers: List[Dict[str, float]] = []

    for row in ws.iter_rows(values_only=True):
        cells = [c for c in row if c is not None and str(c).strip() != ""]
        if not cells:
            continue

        m_tier = re.search(r"(\d+(?:[.,]\d+)?)\s*[-–]\s*(\d+(?:[.,]\d+)?)", str(cells[0]))
        if m_tier and len(cells) >= 2:
            try:
                min_k = float(m_tier.group(1).replace(",", "."))
                max_k = float(m_tier.group(2).replace(",", "."))
                cost_val = float(str(cells[1]).replace("€", "").replace(",", ".").strip())
                addiz_val = 0.0
                if len(cells) >= 3:
                    try:
                        addiz_val = float(str(cells[2]).replace("€", "").replace(",", ".").strip())
                    except Exception:
                        addiz_val = 0.0
                parsed_tiers.append({
                    "min_kg": round(min_k, 2),
                    "max_kg": round(max_k, 2),
                    "base_cost": round(cost_val, 2),
                    "extra_cost": round(addiz_val, 2),
                })
            except Exception:
                pass

        for idx, c in enumerate(cells):
            s_low = str(c).lower().strip()
            next_val = cells[idx + 1] if idx + 1 < len(cells) else None

            if "contrassegno" in s_low and next_val is not None:
                try:
                    card["cod_fixed"] = round(float(str(next_val).replace("€", "").replace(",", ".").strip()), 2)
                except Exception:
                    pass
            elif "eccedenza" in s_low and next_val is not None:
                m_over = re.search(r"(\d+(?:[.,]\d+)?)", str(next_val))
                if m_over:
                    card["over_max_per_kg"] = round(float(m_over.group(1).replace(",", ".")), 4)
            elif "add. isole" in s_low or "addizionale isole" in s_low:
                if next_val is not None:
                    try:
                        card["islands_surcharge"] = round(float(str(next_val).replace("€", "").replace(",", ".").strip()), 2)
                    except Exception:
                        pass
            elif ("disagiat" in s_low or "remota" in s_low or "remote" in s_low) and next_val is not None:
                try:
                    card["remote_area_fixed"] = round(float(str(next_val).replace("€", "").replace(",", ".").strip()), 2)
                except Exception:
                    pass
            elif ("fuori misura" in s_low or "voluminos" in s_low or "oversize" in s_low) and next_val is not None:
                try:
                    card["oversize_fixed"] = round(float(str(next_val).replace("€", "").replace(",", ".").strip()), 2)
                except Exception:
                    pass
            elif ("ritiro" in s_low or "presa" in s_low or "pickup" in s_low) and next_val is not None:
                try:
                    card["pickup_fixed"] = round(float(str(next_val).replace("€", "").replace(",", ".").strip()), 2)
                except Exception:
                    pass
            elif "carburante" in s_low or "fuel" in s_low:
                if next_val is not None:
                    try:
                        fv = float(str(next_val).replace("%", "").replace(",", ".").strip())
                        card["fuel_percent"] = round(fv * 100.0 if fv < 1.0 else fv, 2)
                    except Exception:
                        pass
            elif "sardegna" in s_low and ("0 - 5" in s_low or "0-5" in s_low):
                if next_val is not None:
                    try:
                        card["sardinia_first_tier_override"] = round(float(str(next_val).replace("€", "").replace(",", ".").strip()), 2)
                    except Exception:
                        pass

    if parsed_tiers:
        parsed_tiers.sort(key=lambda x: (x["min_kg"], x["max_kg"]))
        card["tiers"] = parsed_tiers

    return normalize_gls_rate_card(card, use_empty_fallback=True)


def _detect_italian_island_zone(postal_code: str, province: str) -> Tuple[str, str]:
    cap = re.sub(r"\D", "", str(postal_code or ""))[:5].zfill(5) if postal_code else ""
    prov = (province or "").strip().upper()[:2]

    if cap and any(cap.startswith(pref) for pref in MINOR_ISLANDS_PREFIXES):
        if cap.startswith("07024"):
            return "SARDEGNA", "Sardegna / La Maddalena"
        return "SICILIA_ISOLE", "Isole Minori / Laguna"

    if prov in SARDEGNA_PROVINCES or (cap and cap[:2] in ("07", "08", "09")):
        return "SARDEGNA", "Sardegna"

    if prov in SICILIA_PROVINCES or (cap and cap[:2] in ("90", "91", "92", "93", "94", "95", "96", "97", "98")):
        return "SICILIA_ISOLE", "Sicilia"

    return "TERRAFERMA", "Italia Terraferma"


def check_gls_technical_feasibility(parcels: List[Dict[str, Any]], limits: Dict[str, Any]) -> bool:
    lim = normalize_gls_limits(limits)
    if not lim["allow_multicollo"] and len(parcels) > 1:
        return False
    tot_w = sum(max(0.1, float(p.get("weight", 0.1))) for p in parcels)
    if tot_w > lim["max_shipment_weight_kg"]:
        return False
    for p in parcels:
        w = float(p.get("weight", 0))
        l_s = float(p.get("length", 0))
        w_s = float(p.get("width", 0))
        h_s = float(p.get("height", 0))
        if w > lim["max_parcel_weight_kg"]:
            return False
        if max(l_s, w_s, h_s) > lim["max_side_cm"]:
            return False
        if (l_s + w_s + h_s) > lim["max_sum_sides_cm"]:
            return False
    return True


def _build_gls_surcharge_notes(
    insured_value: float,
    cod_amount: float,
    saturday_delivery: bool,
    neutral_delivery: bool,
) -> List[Dict[str, str]]:
    notes: List[Dict[str, str]] = []
    if insured_value > 0:
        notes.append({
            "title": "Assicurazione All-Risk GLS Italy",
            "description": (
                "Copertura assicurativa sul valore documentato della merce (fattura o documento fiscale). "
                "Eventuali riserve devono essere apposte al momento della firma alla consegna."
            ),
        })
    if cod_amount > 0:
        notes.append({
            "title": "Contrassegno GLS Italy (COD)",
            "description": (
                "Incasso alla consegna in contanti entro i limiti di legge (€ 4.999,99) oppure tramite "
                "assegno bancario/circolare intestato al mittente."
            ),
        })
    if saturday_delivery:
        notes.append({
            "title": "Servizio Sabato GLS (Sprinter 16)",
            "description": "Consegna nella giornata di sabato presso le località servite dalle sedi GLS abilitate.",
        })
    if neutral_delivery:
        notes.append({
            "title": "Consegna Neutra GLS",
            "description": "Spedizione in porto franco senza indicazione dei riferimenti commerciali sul documento di trasporto.",
        })
    return notes


def calculate_gls_cost_from_rate_card(
    rate_card: Optional[Dict[str, Any]],
    recipient: Dict[str, Any],
    parcels: List[Dict[str, Any]],
    insured_value: float = 0.0,
    saturday_delivery: bool = False,
    residential_delivery: bool = False,
    cod_amount: float = 0.0,
    neutral_delivery: bool = False,
    pickup_requested: bool = False,
) -> Dict[str, Any]:
    if not rate_card or not isinstance(rate_card, dict):
        return {"carrier_cost": 0.0}

    card = normalize_gls_rate_card(rate_card, use_empty_fallback=True)
    if not check_gls_technical_feasibility(parcels, card["limits"]):
        return {"carrier_cost": 0.0}
    if not any(float(t.get("base_cost") or 0) > 0 for t in card["tiers"]):
        return {"carrier_cost": 0.0}

    kg_per_mc = card["volumetric_kg_per_mc"]
    divisor = 1_000_000.0 / kg_per_mc

    actual_weight = sum(max(0.1, float(p.get("weight", 0.1))) for p in parcels)
    vol_weight = sum(
        (max(1.0, float(p.get("length", 1))) * max(1.0, float(p.get("width", 1))) * max(1.0, float(p.get("height", 1)))) / divisor
        for p in parcels
    )
    billed_weight = round(max(actual_weight, vol_weight), 2)

    tiers = card["tiers"]
    chosen_tier = None
    for idx, t in enumerate(tiers):
        if billed_weight <= t["max_kg"]:
            chosen_tier = (idx, t)
            break

    if chosen_tier is not None:
        tier_idx, tier_obj = chosen_tier
        base_freight = round(tier_obj["base_cost"] + tier_obj.get("extra_cost", 0.0), 2)
    else:
        tier_idx = len(tiers) - 1
        tier_obj = tiers[-1]
        excess_kg = max(0.0, billed_weight - tier_obj["max_kg"])
        over_weight_cost = round(excess_kg * card["over_max_per_kg"], 2)
        base_freight = round(tier_obj["base_cost"] + tier_obj.get("extra_cost", 0.0) + over_weight_cost, 2)

    rec_cap = re.sub(r"\D", "", str(recipient.get("postal_code") or ""))[:5].zfill(5) if recipient.get("postal_code") else ""
    island_zone, zone_label = _detect_italian_island_zone(
        rec_cap,
        recipient.get("province", ""),
    )

    surcharge_items: List[Dict[str, Any]] = []

    if island_zone == "SARDEGNA":
        if tier_idx == 0 and card.get("sardinia_first_tier_override") is not None:
            base_freight = round(float(card["sardinia_first_tier_override"]), 2)
        elif card["islands_surcharge"] > 0:
            surcharge_items.append({
                "type": "ISLANDS",
                "label": f"Addizionale Isole ({zone_label})",
                "amount": round(card["islands_surcharge"], 2),
            })
    elif island_zone == "SICILIA_ISOLE" and card["islands_surcharge"] > 0:
        surcharge_items.append({
            "type": "ISLANDS",
            "label": f"Addizionale Isole ({zone_label})",
            "amount": round(card["islands_surcharge"], 2),
        })

    remote_caps_set = set(card.get("remote_area_caps") or DEFAULT_REMOTE_AREA_CAPS)
    is_remote_cap = bool(rec_cap and rec_cap in remote_caps_set)
    if card["remote_area_fixed"] > 0 and (is_remote_cap or island_zone != "TERRAFERMA"):
        surcharge_items.append({
            "type": "REMOTE_AREA",
            "label": f"Supplemento Località Disagiata ({rec_cap})" if is_remote_cap else "Supplemento Località Disagiata",
            "amount": round(card["remote_area_fixed"], 2),
        })

    is_oversize = any(
        float(p.get("weight", 0)) > 35.0
        or max(float(p.get("length", 0)), float(p.get("width", 0)), float(p.get("height", 0))) > 120.0
        for p in parcels
    )
    if is_oversize and card["oversize_fixed"] > 0:
        surcharge_items.append({
            "type": "OVERSIZE",
            "label": "Supplemento Fuori Misura / Non Sovrapponibile",
            "amount": round(card["oversize_fixed"], 2),
        })

    if card["fuel_percent"] > 0:
        fuel_amt = round(base_freight * (card["fuel_percent"] / 100.0), 2)
        if fuel_amt > 0:
            surcharge_items.append({
                "type": "FUEL",
                "label": f"Supplemento Carburante ({card['fuel_percent']:.1f}%)",
                "amount": fuel_amt,
            })

    if cod_amount > 0:
        cod_amt = round(card["cod_fixed"] + (cod_amount * (card["cod_percent"] / 100.0)), 2)
        if cod_amt > 0:
            surcharge_items.append({
                "type": "COD",
                "label": "Supplemento Contrassegno (COD)",
                "amount": cod_amt,
            })

    if insured_value > 0 and (card["insurance_min"] > 0 or card["insurance_percent"] > 0):
        ins_amt = round(max(card["insurance_min"], insured_value * (card["insurance_percent"] / 100.0)), 2)
        if ins_amt > 0:
            surcharge_items.append({
                "type": "INSURANCE",
                "label": "Assicurazione GLS",
                "amount": ins_amt,
            })

    if residential_delivery and card["residential_fixed"] > 0:
        surcharge_items.append({
            "type": "RESIDENTIAL",
            "label": "Consegna Indirizzo Privato",
            "amount": round(card["residential_fixed"], 2),
        })

    if saturday_delivery and card["saturday_fixed"] > 0:
        surcharge_items.append({
            "type": "SATURDAY",
            "label": "Consegna al Sabato",
            "amount": round(card["saturday_fixed"], 2),
        })

    if neutral_delivery and card["neutral_fixed"] > 0:
        surcharge_items.append({
            "type": "NEUTRAL",
            "label": "Consegna Neutra",
            "amount": round(card["neutral_fixed"], 2),
        })

    if pickup_requested and card["pickup_fixed"] > 0:
        surcharge_items.append({
            "type": "PICKUP",
            "label": "Ritiro a Domicilio GLS",
            "amount": round(card["pickup_fixed"], 2),
        })

    surcharges_total = round(sum(x["amount"] for x in surcharge_items), 2)
    total_cost = round(base_freight + surcharges_total, 2)

    return {
        "billed_weight": billed_weight,
        "base_charge": base_freight,
        "surcharges": surcharges_total,
        "surcharge_list": surcharge_items,
        "surcharge_notes": _build_gls_surcharge_notes(insured_value, cod_amount, saturday_delivery, neutral_delivery),
        "carrier_cost": total_cost,
        "zone_label": zone_label,
        "transit_days": 2 if (island_zone != "TERRAFERMA" or is_remote_cap) else 1,
    }


def _xml_escape(val: Any) -> str:
    s = str(val or "")
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _fmt_gls_decimal(val: float, decimals: int = 1) -> str:
    """Manuale MU.162: GLS Italy accetta la virgola come separatore decimale."""
    return f"{float(val):.{decimals}f}".replace(".", ",")


def _select_primary_pdf_base64(pdf_b64_list: List[str]) -> str:
    clean = [b.strip() for b in pdf_b64_list if b and b.strip()]
    if not clean:
        return ""
    return clean[0]


def _extract_soap_inner_xml(soap_text: str, result_tag_suffix: str) -> Optional[ET.Element]:
    root = ET.fromstring(soap_text)
    for elem in root.iter():
        if elem.tag.endswith(result_tag_suffix):
            if len(elem) > 0:
                return elem
            txt = (elem.text or "").strip()
            if txt:
                if txt.startswith("<"):
                    return ET.fromstring(txt)
                return ET.fromstring(f"<Root>{_xml_escape(txt)}</Root>")
    return None


def _normalize_gls_date(data_str: str) -> str:
    raw = (data_str or "").strip()
    if not raw:
        return ""
    m_iso = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", raw)
    if m_iso:
        y, mo, da = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if 2000 <= y <= 2100 and 1 <= mo <= 12 and 1 <= da <= 31:
            return f"{y:04d}-{mo:02d}-{da:02d}"
    m4 = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", raw)
    if m4:
        da, mo, y = int(m4.group(1)), int(m4.group(2)), int(m4.group(3))
        if 2000 <= y <= 2100 and 1 <= mo <= 12 and 1 <= da <= 31:
            return f"{y:04d}-{mo:02d}-{da:02d}"
    m2 = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2})(?!\d)", raw)
    if m2:
        da, mo, y = int(m2.group(1)), int(m2.group(2)), 2000 + int(m2.group(3))
        if 1 <= mo <= 12 and 1 <= da <= 31:
            return f"{y:04d}-{mo:02d}-{da:02d}"
    return ""


def _normalize_gls_time(ora_str: str) -> str:
    t = (ora_str or "").strip().replace(".", ":")
    m = re.match(r"^(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?$", t)
    if m:
        return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
    return t[:5]


def _normalize_gls_ts(data_str: str, ora_str: str) -> str:
    d_iso = _normalize_gls_date(data_str) or (data_str or "").strip()[:10]
    t_iso = _normalize_gls_time(ora_str)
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


def _extract_gls_eta_from_events_text(events: List[Dict[str, Any]]) -> Optional[str]:
    for ev in (events or []):
        lbl = ev.get("label") or ""
        if re.search(r"consegna\s+(?:prevista|stimata|programmata)", lbl, flags=re.IGNORECASE):
            norm = _normalize_gls_date(lbl)
            if norm:
                return norm
    return None


def _estimate_gls_fallback_delivery(events: List[Dict[str, Any]], status: str) -> Optional[str]:
    """Calcola una stima lavorativa se GLS non espone la data prevista e il collo è già in carico al vettore."""
    if not events or status in ("created", "delivered", "cancelled"):
        return None

    created_markers = ("creata dal mittente", "dati trasmessi", "attendiamo che ci venga affidata")
    transit_events: List[Dict[str, Any]] = []
    for ev in events:
        low = (ev.get("label") or "").lower()
        if any(m in low for m in created_markers):
            continue
        if _normalize_gls_date(ev.get("ts") or ""):
            transit_events.append(ev)

    if not transit_events:
        return None

    # Se è già arrivata nella sede locale di destino o è in consegna, la data attesa è il giorno lavorativo di quell'evento
    for ev in transit_events:
        low = (ev.get("label") or "").lower()
        if any(k in low for k in ("in consegna", "arrivata nella sede gls locale", "sede gls locale")):
            d_iso = _normalize_gls_date(ev.get("ts") or "")
            if d_iso:
                try:
                    d_obj = date.fromisoformat(d_iso)
                    return _next_or_same_it_business_day(d_obj).isoformat()
                except Exception:
                    pass

    earliest = sorted(transit_events, key=lambda x: x.get("ts") or "")[0]
    d_iso = _normalize_gls_date(earliest.get("ts") or "")
    if not d_iso:
        return None
    try:
        base_d = date.fromisoformat(d_iso)
    except Exception:
        return None

    locs_joined = " ".join((ev.get("location") or "").lower() for ev in transit_events)
    days_to_add = 2 if any(h in locs_joined for h in _GLS_ISLAND_HINTS) else 1
    return _add_it_business_days(base_d, days_to_add).isoformat()


def _extract_gls_return_tracking(events: List[Dict[str, Any]], original_tn: str = "") -> Optional[str]:
    orig_clean = re.sub(r"\s+", "", (original_tn or "").strip().upper())
    for ev in events:
        lbl = ev.get("label") or ""
        low = lbl.lower()
        if not any(k in low for k in ("reso", "restituit", "rientro")):
            continue
        m1 = re.search(r"(?:codice|reso)\s*[:#]?\s*([A-Z][A-Z0-9])\s*(\d{7,11})", lbl, flags=re.IGNORECASE)
        if m1:
            cand = f"{m1.group(1).upper()}{m1.group(2)}"
            if cand != orig_clean:
                return cand
        m2 = re.search(r"\b([A-Z][A-Z0-9])\s*(\d{8,11})\b", lbl)
        if m2:
            cand = f"{m2.group(1).upper()}{m2.group(2)}"
            if cand != orig_clean:
                return cand
    return None


def _classify_gls_status(events: List[Dict[str, Any]]) -> str:
    if not events:
        return "in_transit"

    latest = (events[0].get("label") or "").lower()

    # 1) Reso al mittente
    if any(k in latest for k in ("restituit", "reso al mittente", "rientro al mittente", "traccia il reso")):
        return "return_to_sender"

    # 2) Consegnata al ParcelShop / Locker / Fermo Deposito ma non ancora ritirata dal cliente
    pickup_point_hints = (
        "parcelshop", "parcel shop", "locker", "punto di ritiro", "punto ritiro",
        "fermo deposito", "disponibile per il ritiro", "pronta per il ritiro",
        "pronto per il ritiro", "in attesa di ritiro", "consegnata al punto", "consegnato al punto",
    )
    collected_hints = (
        "ritirata dal destinatario", "ritirato dal destinatario",
        "ritiro effettuato", "consegnata al destinatario", "consegnato al destinatario",
    )
    if any(k in latest for k in pickup_point_hints) and not any(c in latest for c in collected_hints):
        return "ready_for_pickup"

    # 3) Anomalie / Errori / Giacenze / Rifiuti
    if any(k in latest for k in _GLS_EXCEPTION_KEYWORDS):
        return "exception"
    if any(k in latest for k in ("dogana", "customs")):
        return "in_customs"
    if "in consegna" in latest or "out for delivery" in latest:
        return "out_for_delivery"

    for ev in events:
        low = (ev.get("label") or "").lower()
        if any(k in low for k in ("parcelshop", "parcel shop", "locker", "fermo deposito", "punto di ritiro", "punto ritiro")):
            continue
        if ("consegnat" in low or "delivered" in low) and not any(
            neg in low for neg in ("mancata consegna", "non consegnat", "tentativo", "in consegna", "restituit")
        ):
            return "delivered"

    if any(k in latest for k in ("creata dal mittente", "dati trasmessi", "attendiamo che ci venga affidata")) and len(events) == 1:
        return "created"
    return "in_transit"


def _strip_html(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    txt = html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def _parse_gls_public_html(page_html: str) -> Tuple[List[Dict[str, Any]], Optional[str], Optional[str]]:
    events: List[Dict[str, Any]] = []
    est_deliv: Optional[str] = None
    signed_by: Optional[str] = None

    m_est = re.search(
        r"(?:consegna\s+(?:prevista|stimata)|data\s+prevista|arriver[àa]\s+il)[^0-9]{0,30}(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2})",
        page_html,
        flags=re.IGNORECASE,
    )
    if m_est:
        est_deliv = _normalize_gls_date(m_est.group(1)) or None

    m_sig = re.search(
        r"(?:firmato\s+da|ritirato\s+da)\s*:?\s*</?(?:strong|b|span|td)[^>]*>\s*([^<\n]{2,50})",
        page_html,
        flags=re.IGNORECASE,
    )
    if m_sig:
        signed_by = _strip_html(m_sig.group(1))

    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, flags=re.IGNORECASE | re.DOTALL):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.IGNORECASE | re.DOTALL)
        if len(tds) < 3:
            continue
        cells = [_strip_html(td) for td in tds]
        m_dt = re.search(r"(\d{2}/\d{2}/\d{2,4})(?:\s+(\d{1,2}[:.]\d{2}))?", cells[0])
        if not m_dt:
            continue
        d_str = m_dt.group(1)
        t_str = m_dt.group(2) or ""
        if not t_str and len(cells) >= 4 and re.match(r"^\d{1,2}[:.]\d{2}$", cells[1]):
            t_str = cells[1]
            luogo = cells[2]
            stato = cells[3]
            note = cells[4] if len(cells) >= 5 else ""
        else:
            luogo = cells[1]
            stato = cells[2]
            note = cells[3] if len(cells) >= 4 else ""

        if not stato or len(stato) < 3:
            continue
        label = f"{stato} · {note}" if note and note.lower() not in stato.lower() else stato
        events.append({
            "ts": _normalize_gls_ts(d_str, t_str),
            "code": "gls_web",
            "label": label,
            "location": luogo,
        })

    return events, est_deliv, signed_by


def is_gls_configured() -> bool:
    return True


async def _try_gls_api_quotation(
    creds: Dict[str, Any],
    recipient: Dict[str, Any],
    parcels: List[Dict[str, Any]],
    insured_value: float = 0.0,
    cod_amount: float = 0.0,
    saturday_delivery: bool = False,
) -> Optional[Dict[str, Any]]:
    sede = (creds.get("sede") or "").strip().upper()
    codice_cliente = (creds.get("customer_code") or "").strip()
    password = (creds.get("password") or "").strip()
    codice_contratto = (creds.get("contract_code") or "").strip()
    if not (sede and codice_cliente and password and codice_contratto):
        return None

    total_w = sum(max(0.1, float(p.get("weight", 0.5))) for p in parcels)
    misure_parts = []
    for p in parcels:
        misure_parts.extend([
            str(max(1, int(round(float(p.get("length", 20)))))),
            str(max(1, int(round(float(p.get("width", 20)))))),
            str(max(1, int(round(float(p.get("height", 15)))))),
        ])
    misure_str = ",".join(misure_parts)

    sprinter = "16" if saturday_delivery else ""
    cod_tag = f"<ImportoContrassegno>{_fmt_gls_decimal(cod_amount, 2)}</ImportoContrassegno>" if cod_amount > 0 else ""
    ins_tag = f"<Assicurazione>{_fmt_gls_decimal(insured_value, 2)}</Assicurazione>" if insured_value > 0 else ""
    spr_tag = f"<ServiziAccessori>{sprinter}</ServiziAccessori>" if sprinter else ""

    info_xml = (
        f"<Info>"
        f"<SedeGls>{_xml_escape(sede)}</SedeGls>"
        f"<CodiceClienteGls>{_xml_escape(codice_cliente)}</CodiceClienteGls>"
        f"<PasswordClienteGls>{_xml_escape(password)}</PasswordClienteGls>"
        f"<Quotation>"
        f"<CodiceContrattoGls>{_xml_escape(codice_contratto)}</CodiceContrattoGls>"
        f"<RagioneSociale>{_xml_escape((recipient.get('company_name') or 'DESTINATARIO')[:35])}</RagioneSociale>"
        f"<Indirizzo>{_xml_escape((recipient.get('address') or '')[:35])}</Indirizzo>"
        f"<Localita>{_xml_escape((recipient.get('city') or '')[:30])}</Localita>"
        f"<Zipcode>{_xml_escape((recipient.get('postal_code') or '')[:5])}</Zipcode>"
        f"<Provincia>{_xml_escape((recipient.get('province') or '')[:2].upper())}</Provincia>"
        f"<Colli>{len(parcels)}</Colli>"
        f"<PesoReale>{_fmt_gls_decimal(total_w, 1)}</PesoReale>"
        f"<MisureColli>{misure_str}</MisureColli>"
        f"{cod_tag}"
        f"<TipoPorto>F</TipoPorto>"
        f"{ins_tag}"
        f"<TipoCollo>0</TipoCollo>"
        f"{spr_tag}"
        f"<Consenso>1</Consenso>"
        f"</Quotation>"
        f"</Info>"
    )

    req_soap = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <RequestQuotation xmlns="https://labelservice.gls-italy.com/">
      <XMLInfoQuotation>{_xml_escape(info_xml)}</XMLInfoQuotation>
    </RequestQuotation>
  </soap:Body>
</soap:Envelope>"""

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            r1 = await client.post(
                GLS_WS_BASE_URL,
                content=req_soap.encode("utf-8"),
                headers={
                    "Content-Type": "text/xml; charset=utf-8",
                    "SOAPAction": '"https://labelservice.gls-italy.com/RequestQuotation"',
                },
            )
            if r1.status_code != 200:
                return None
            res1 = _extract_soap_inner_xml(r1.text, "RequestQuotationResult")
            if res1 is None:
                return None
            token_val = ""
            for el in res1.iter():
                if el.tag.endswith("Token") and el.text:
                    token_val = el.text.strip()
                    break
            if not token_val:
                return None

            get_info = (
                f"<Info>"
                f"<SedeGls>{_xml_escape(sede)}</SedeGls>"
                f"<CodiceClienteGls>{_xml_escape(codice_cliente)}</CodiceClienteGls>"
                f"<PasswordClienteGls>{_xml_escape(password)}</PasswordClienteGls>"
                f"</Info>"
                f"<Request>"
                f"<CodiceRichiesta>{_xml_escape(token_val)}</CodiceRichiesta>"
                f"</Request>"
            )

            get_soap = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <GetQuotation xmlns="https://labelservice.gls-italy.com/">
      <XMLGetQuotation>{_xml_escape(get_info)}</XMLGetQuotation>
    </GetQuotation>
  </soap:Body>
</soap:Envelope>"""

            for _ in range(3):
                await asyncio.sleep(0.9)
                r2 = await client.post(
                    GLS_WS_BASE_URL,
                    content=get_soap.encode("utf-8"),
                    headers={
                        "Content-Type": "text/xml; charset=utf-8",
                        "SOAPAction": '"https://labelservice.gls-italy.com/GetQuotation"',
                    },
                )
                if r2.status_code != 200:
                    continue
                res2 = _extract_soap_inner_xml(r2.text, "GetQuotationResult")
                if res2 is None:
                    continue
                nolo = 0.0
                imponibile = 0.0
                assic = 0.0
                assegno = 0.0
                diritto_fisso = 0.0
                sprinters = 0.0
                for el in res2.iter():
                    tag = el.tag.split("}")[-1]
                    txt = (el.text or "").replace(",", ".").strip()
                    if not txt:
                        continue
                    try:
                        val = float(txt)
                    except Exception:
                        continue
                    if tag == "CostiNolo":
                        nolo = val
                    elif tag == "CostiImponibile":
                        imponibile = val
                    elif tag == "CostiAssic":
                        assic = val
                    elif tag == "CostiDirittoAssegno":
                        assegno = val
                    elif tag == "CostiDirittoFisso":
                        diritto_fisso = val
                    elif tag.startswith("CostiSprinter"):
                        sprinters += val

                if imponibile > 0:
                    surcharges = []
                    if diritto_fisso > 0:
                        surcharges.append({"type": "FIXED_FEE", "label": "Diritto Fisso GLS", "amount": round(diritto_fisso, 2)})
                    if assic > 0:
                        surcharges.append({"type": "INSURANCE", "label": "Assicurazione GLS", "amount": round(assic, 2)})
                    if assegno > 0:
                        surcharges.append({"type": "COD", "label": "Contrassegno GLS", "amount": round(assegno, 2)})
                    if sprinters > 0:
                        surcharges.append({"type": "SPRINTER", "label": "Servizi Accessori GLS", "amount": round(sprinters, 2)})
                    diff = round(imponibile - nolo - sum(x["amount"] for x in surcharges), 2)
                    if diff > 0.01:
                        surcharges.append({"type": "FUEL_OTHER", "label": "Carburante / Altri Oneri GLS", "amount": diff})
                    surch_tot = round(sum(x["amount"] for x in surcharges), 2)
                    return {
                        "carrier_cost": round(imponibile, 2),
                        "base_charge": round(nolo if nolo > 0 else imponibile - surch_tot, 2),
                        "surcharges": surch_tot,
                        "surcharge_list": surcharges,
                        "rate_source": "api",
                    }
    except Exception as e:
        logger.info("GLS API Quotation fallback al listino: %s", e)
    return None


class GLSProvider(CarrierProvider):
    """Connettore GLS Italy (MU.162): preventivo ibrido API/Listino + WebService spedizioni, etichette, check address, locator Fermo Deposito, chiusura manifest e tracking."""

    carrier_id = "gls"
    carrier_name = "GLS Italy"

    def is_configured(self) -> bool:
        return True

    async def get_rates(
        self,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        parcel_type: str = "pacco",
        customs_required: bool = False,
        incoterms: str = "DAP",
        customs_value: float = 0.0,
        customs_currency: str = "EUR",
        hs_code: str = "",
        goods_description: str = "",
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
        s_cc = (sender.get("country") or "IT").upper().strip()
        r_cc = (recipient.get("country") or "IT").upper().strip()
        if s_cc != "IT" or r_cc != "IT":
            return []

        norm_rc = normalize_gls_rate_card(rate_card, use_empty_fallback=True)
        if not check_gls_technical_feasibility(parcels, norm_rc["limits"]):
            return []

        island_zone, zone_label = _detect_italian_island_zone(
            recipient.get("postal_code", ""),
            recipient.get("province", ""),
        )
        transit_days = 2 if island_zone != "TERRAFERMA" else 1
        hint = (
            f"Consegna standard 24/48h ({zone_label})"
            if transit_days == 1
            else f"Consegna isole 48/72h ({zone_label})"
        )
        surcharge_notes = _build_gls_surcharge_notes(insured_value, cod_amount, saturday_delivery, neutral_delivery)

        if carrier_values:
            api_quote = await _try_gls_api_quotation(
                creds=carrier_values,
                recipient=recipient,
                parcels=parcels,
                insured_value=insured_value,
                cod_amount=cod_amount,
                saturday_delivery=saturday_delivery,
            )
            if api_quote and api_quote.get("carrier_cost", 0) > 0:
                return [
                    {
                        "service_type": "GLS_EXPRESS_IT",
                        "service_name": "GLS Italy Express",
                        "carrier_cost": api_quote["carrier_cost"],
                        "base_charge": api_quote["base_charge"],
                        "surcharges": api_quote["surcharges"],
                        "surcharge_list": api_quote["surcharge_list"],
                        "surcharge_notes": surcharge_notes,
                        "currency": "EUR",
                        "transit_days": transit_days,
                        "commit_hint": hint,
                        "rate_source": "api",
                    }
                ]

        calc = calculate_gls_cost_from_rate_card(
            rate_card=rate_card,
            recipient=recipient,
            parcels=parcels,
            insured_value=insured_value,
            saturday_delivery=saturday_delivery,
            residential_delivery=residential_delivery,
            cod_amount=cod_amount,
            neutral_delivery=neutral_delivery,
            pickup_requested=pickup_requested,
        )
        if calc["carrier_cost"] <= 0:
            return []

        return [
            {
                "service_type": "GLS_EXPRESS_IT",
                "service_name": "GLS Italy Express",
                "carrier_cost": calc["carrier_cost"],
                "base_charge": calc["base_charge"],
                "surcharges": calc["surcharges"],
                "surcharge_list": calc["surcharge_list"],
                "surcharge_notes": calc.get("surcharge_notes", surcharge_notes),
                "currency": "EUR",
                "transit_days": calc["transit_days"],
                "commit_hint": hint,
                "rate_source": "rate_card",
            }
        ]

    async def create_shipment(
        self,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        service_type: str = "GLS_EXPRESS_IT",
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
        s_cc = (sender.get("country") or "IT").upper().strip()
        r_cc = (recipient.get("country") or "IT").upper().strip()
        if s_cc != "IT" or r_cc != "IT":
            raise RuntimeError("GLS Italy supporta esclusivamente spedizioni nazionali (Italia → Italia)")

        creds = carrier_values or {}
        sede = (creds.get("sede") or "").strip().upper()
        codice_cliente = (creds.get("customer_code") or account_number or "").strip()
        password = (creds.get("password") or "").strip()
        codice_contratto = (creds.get("contract_code") or "").strip()

        if not (sede and codice_cliente and password and codice_contratto):
            raise RuntimeError("Credenziali WebService GLS incomplete (Sede, Codice Cliente, Password, Codice Contratto)")

        bda_ref = uuid.uuid4().hex[:10].upper()
        base_prog = int(datetime.now(timezone.utc).strftime("%H%M%S")) * 100

        fermo_deposito_tags = ""
        if pickup_point and pickup_point.get("carrier_id") == "gls":
            depot_code = (pickup_point.get("id") or "").strip().upper()
            if depot_code:
                fermo_deposito_tags = (
                    f"<FermoDeposito>s</FermoDeposito>"
                    f"<SiglaSedeFermoDeposito>{_xml_escape(depot_code[:4])}</SiglaSedeFermoDeposito>"
                )
            else:
                fermo_deposito_tags = "<FermoDeposito>s</FermoDeposito>"

        parcel_xml_blocks = []
        for idx, p in enumerate(parcels, start=1):
            w_kg = max(0.1, float(p.get("weight", 0.5)))
            vol_w = (
                max(1.0, float(p.get("length", 20)))
                * max(1.0, float(p.get("width", 20)))
                * max(1.0, float(p.get("height", 15)))
            ) / 4000.0
            cod_tag = (
                f"<ImportoContrassegno>{_fmt_gls_decimal(cod_amount, 2)}</ImportoContrassegno>"
                f"<ModalitaIncasso>CONT</ModalitaIncasso>"
                if cod_amount > 0
                else ""
            )
            ins_tag = f"<Assicurazione>{_fmt_gls_decimal(insured_value, 2)}</Assicurazione>" if insured_value > 0 else ""
            sprinter_tag = "<ServiziAccessori>16</ServiziAccessori>" if saturday_delivery else ""
            note_str = (goods_description or "")[:40]
            prog_num = base_prog + idx

            parcel_xml_blocks.append(
                f"<Parcel>"
                f"<CodiceContrattoGls>{_xml_escape(codice_contratto)}</CodiceContrattoGls>"
                f"<RagioneSociale>{_xml_escape((recipient.get('company_name') or '')[:35])}</RagioneSociale>"
                f"<Indirizzo>{_xml_escape((recipient.get('address') or '')[:35])}</Indirizzo>"
                f"<Localita>{_xml_escape((recipient.get('city') or '')[:30])}</Localita>"
                f"<Zipcode>{_xml_escape((recipient.get('postal_code') or '')[:5])}</Zipcode>"
                f"<Provincia>{_xml_escape((recipient.get('province') or '')[:2].upper())}</Provincia>"
                f"<Bda>{_xml_escape(bda_ref)}</Bda>"
                f"<Colli>1</Colli>"
                f"<Incoterm>0</Incoterm>"
                f"<PesoReale>{_fmt_gls_decimal(w_kg, 1)}</PesoReale>"
                f"{cod_tag}"
                f"<NoteSpedizione>{_xml_escape(note_str)}</NoteSpedizione>"
                f"<TipoPorto>F</TipoPorto>"
                f"{ins_tag}"
                f"<PesoVolume>{_fmt_gls_decimal(vol_w, 1)}</PesoVolume>"
                f"<RiferimentoCliente>{_xml_escape(bda_ref)}</RiferimentoCliente>"
                f"<TipoCollo>0</TipoCollo>"
                f"<Email>{_xml_escape((recipient.get('email') or '')[:70])}</Email>"
                f"<Cellulare1>{_xml_escape((recipient.get('phone') or '')[:20])}</Cellulare1>"
                f"{sprinter_tag}"
                f"<GeneraPdf>4</GeneraPdf>"
                f"<FormatoPdf>A6</FormatoPdf>"
                f"<ContatoreProgressivo>{prog_num}</ContatoreProgressivo>"
                f"<TipoSpedizione>N</TipoSpedizione>"
                f"<PersonaRiferimento>{_xml_escape((recipient.get('reference') or '')[:50])}</PersonaRiferimento>"
                f"<TelefonoDestinatario>{_xml_escape((recipient.get('phone') or '')[:16])}</TelefonoDestinatario>"
                f"<TelefonoMittente>{_xml_escape((sender.get('phone') or '')[:16])}</TelefonoMittente>"
                f"{fermo_deposito_tags}"
                f"</Parcel>"
            )

        info_xml = (
            f"<Info>"
            f"<SedeGls>{_xml_escape(sede)}</SedeGls>"
            f"<CodiceClienteGls>{_xml_escape(codice_cliente)}</CodiceClienteGls>"
            f"<PasswordClienteGls>{_xml_escape(password)}</PasswordClienteGls>"
            f"{''.join(parcel_xml_blocks)}"
            f"</Info>"
        )

        soap_envelope = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <AddParcel xmlns="https://labelservice.gls-italy.com/">
      <XMLInfoParcel>{_xml_escape(info_xml)}</XMLInfoParcel>
    </AddParcel>
  </soap:Body>
</soap:Envelope>"""

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                GLS_WS_BASE_URL,
                content=soap_envelope.encode("utf-8"),
                headers={
                    "Content-Type": "text/xml; charset=utf-8",
                    "SOAPAction": '"https://labelservice.gls-italy.com/AddParcel"',
                },
            )
            if resp.status_code != 200:
                logger.error("GLS AddParcel HTTP %s: %s", resp.status_code, resp.text[:700])
                raise RuntimeError(f"GLS WebService error (HTTP {resp.status_code})")

            res_root = _extract_soap_inner_xml(resp.text, "AddParcelResult")
            if res_root is None:
                raise RuntimeError(f"Risposta GLS AddParcel non riconosciuta: {resp.text[:300]}")

            for err_node in res_root.iter():
                if err_node.tag.endswith("DescrizioneErrore") and err_node.text:
                    err_txt = err_node.text.strip()
                    if err_txt and err_txt.upper() not in ("OK", "NESSUN ERRORE"):
                        raise RuntimeError(f"GLS: {err_txt}")

            num_sped = ""
            sigla_mitt = sede
            pdf_b64_list: List[str] = []
            for parcel_node in res_root.iter():
                if not parcel_node.tag.endswith("Parcel"):
                    continue
                ns = ""
                sm = ""
                pl = ""
                note_err = ""
                for child in parcel_node:
                    ctag = child.tag.split("}")[-1]
                    cval = (child.text or "").strip()
                    if ctag == "NumeroSpedizione":
                        ns = cval
                    elif ctag == "SiglaMittente":
                        sm = cval.upper()
                    elif ctag == "PdfLabel":
                        pl = cval
                    elif ctag == "NoteSpedizione":
                        note_err = cval

                if not ns and note_err:
                    raise RuntimeError(f"GLS: {note_err}")
                if ns and not num_sped:
                    num_sped = ns
                if sm:
                    sigla_mitt = sm
                if pl:
                    pdf_b64_list.append(pl)

            if not num_sped:
                raise RuntimeError("GLS non ha restituito il numero spedizione. Verifica credenziali e codice contratto.")

            primary_pdf = _select_primary_pdf_base64(pdf_b64_list)
            tracking_full = f"{sigla_mitt}{num_sped}" if not num_sped.startswith(sigla_mitt) else num_sped

            return {
                "tracking_number": tracking_full,
                "service_type": service_type,
                "service_name": "GLS Italy Express",
                "label_pdf_base64": primary_pdf,
                "paperless_ok": False,
                "fallback_paper": False,
            }

    async def close_work_day(
        self,
        tracking_numbers: List[str],
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        creds = carrier_values or {}
        sede = (creds.get("sede") or "").strip().upper()
        codice_cliente = (creds.get("customer_code") or "").strip()
        password = (creds.get("password") or "").strip()
        if not (sede and codice_cliente and password and tracking_numbers):
            return {"closed": [], "errors": ["Credenziali GLS mancanti"]}

        parcel_tags = []
        for trk in tracking_numbers:
            clean_num = re.sub(r"^[A-Z][A-Z0-9]", "", str(trk or "").strip().upper())
            if clean_num:
                parcel_tags.append(f"<Parcel><NumeroDiSpedizioneGLSDaConfermare>{_xml_escape(clean_num)}</NumeroDiSpedizioneGLSDaConfermare></Parcel>")

        if not parcel_tags:
            return {"closed": [], "errors": []}

        info_xml = (
            f"<Info>"
            f"<SedeGls>{_xml_escape(sede)}</SedeGls>"
            f"<CodiceClienteGls>{_xml_escape(codice_cliente)}</CodiceClienteGls>"
            f"<PasswordClienteGls>{_xml_escape(password)}</PasswordClienteGls>"
            f"{''.join(parcel_tags)}"
            f"</Info>"
        )

        soap_envelope = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <CloseWorkDayByShipmentNumber xmlns="https://labelservice.gls-italy.com/">
      <XMLCloseWorkDay>{_xml_escape(info_xml)}</XMLCloseWorkDay>
    </CloseWorkDayByShipmentNumber>
  </soap:Body>
</soap:Envelope>"""

        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                GLS_WS_BASE_URL,
                content=soap_envelope.encode("utf-8"),
                headers={
                    "Content-Type": "text/xml; charset=utf-8",
                    "SOAPAction": '"https://labelservice.gls-italy.com/CloseWorkDayByShipmentNumber"',
                },
            )
            if resp.status_code != 200:
                raise RuntimeError(f"GLS CloseWorkDay HTTP {resp.status_code}")

        return {"closed": tracking_numbers, "errors": []}

    async def cancel_shipment(
        self,
        account_number: str,
        tracking_number: str,
        sender_country_code: str = "IT",
        carrier_values: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        creds = carrier_values or {}
        sede = (creds.get("sede") or "").strip().upper()
        codice_cliente = (creds.get("customer_code") or account_number or "").strip()
        password = (creds.get("password") or "").strip()

        clean_num = re.sub(r"^[A-Z][A-Z0-9]", "", str(tracking_number or "").strip().upper())

        if not (sede and codice_cliente and password and clean_num):
            raise RuntimeError("Dati insufficienti per annullare la spedizione GLS")

        soap_envelope = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <DeleteSped xmlns="https://labelservice.gls-italy.com/">
      <SedeGls>{_xml_escape(sede)}</SedeGls>
      <CodiceClienteGls>{_xml_escape(codice_cliente)}</CodiceClienteGls>
      <PasswordClienteGls>{_xml_escape(password)}</PasswordClienteGls>
      <NumSpedizione>{_xml_escape(clean_num)}</NumSpedizione>
    </DeleteSped>
  </soap:Body>
</soap:Envelope>"""

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                GLS_WS_BASE_URL,
                content=soap_envelope.encode("utf-8"),
                headers={
                    "Content-Type": "text/xml; charset=utf-8",
                    "SOAPAction": '"https://labelservice.gls-italy.com/DeleteSped"',
                },
            )
            if resp.status_code != 200:
                raise RuntimeError(f"GLS DeleteSped HTTP {resp.status_code}")

        return {"cancelled": True, "message": "Spedizione GLS annullata"}

    async def _track_via_public_rest(self, client: httpx.AsyncClient, candidates: List[str], raw_tn: str) -> Optional[Dict[str, Any]]:
        for code in candidates:
            if not code:
                continue
            try:
                resp = await client.get(
                    GLS_PUBLIC_REST_URL,
                    params={"match": code},
                    headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 (SpedPortal)"},
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                tu_list = data.get("tuStatus") or []
                if not tu_list:
                    continue
                tu = tu_list[0]
                history = tu.get("history") or []
                events: List[Dict[str, Any]] = []
                for h in history:
                    d_str = (h.get("date") or "").strip()
                    t_str = (h.get("time") or "").strip()
                    desc = (h.get("evtDscr") or "").strip()
                    addr = h.get("address") or {}
                    city = (addr.get("city") or "").strip()
                    cc = (addr.get("countryName") or addr.get("countryCode") or "").strip()
                    loc = f"{city} ({cc})".strip() if (city and cc and cc.upper() != "IT" and cc.lower() != "italia") else city
                    if not desc:
                        continue
                    events.append({
                        "ts": _normalize_gls_ts(d_str, t_str),
                        "code": "gls_rest",
                        "label": desc,
                        "location": loc,
                    })
                if not events:
                    continue
                events.sort(key=lambda x: x.get("ts") or "", reverse=True)

                est_deliv: Optional[str] = None
                signed_by: Optional[str] = None

                # 1) arrivalTime (campo standard GLS Group REST per data stimata consegna)
                arr_time = tu.get("arrivalTime")
                if isinstance(arr_time, dict):
                    val = str(arr_time.get("value") or arr_time.get("date") or "").strip()
                    est_deliv = _normalize_gls_date(val) or None
                elif isinstance(arr_time, str):
                    est_deliv = _normalize_gls_date(arr_time) or None

                # 2) Campi diretti di root
                if not est_deliv:
                    for key_eta in ("estimatedDeliveryDate", "expectedDeliveryDate", "deliveryDate", "plannedDeliveryDate"):
                        if tu.get(key_eta):
                            est_deliv = _normalize_gls_date(str(tu[key_eta])) or None
                            if est_deliv:
                                break

                # 3) Array infos (controlla sia type che name)
                for info in (tu.get("infos") or []):
                    itype = (info.get("type") or "").upper()
                    iname = (info.get("name") or "").upper()
                    ival = (info.get("value") or "").strip()
                    if not ival:
                        continue
                    if not est_deliv and (
                        ("DELIVERY" in itype and "DATE" in itype)
                        or any(k in itype for k in ("ARRIVAL", "EXPECTED", "ESTIMATED", "ETA"))
                        or any(k in iname for k in ("PREVIST", "STIMAT", "DELIVERY", "ARRIV"))
                    ):
                        est_deliv = _normalize_gls_date(ival) or None
                    elif ("SIGN" in itype or "FIRM" in iname) and not signed_by:
                        signed_by = ival

                if not signed_by and (tu.get("signature") or {}).get("name"):
                    signed_by = str(tu["signature"]["name"]).strip()

                status = _classify_gls_status(events)
                if not est_deliv:
                    est_deliv = _extract_gls_eta_from_events_text(events) or _estimate_gls_fallback_delivery(events, status)

                actual_deliv = events[0]["ts"] if status == "delivered" else None
                return_trk = _extract_gls_return_tracking(events, raw_tn)
                return {
                    "status": status,
                    "events": events,
                    "estimated_delivery": est_deliv or None,
                    "actual_delivery": actual_deliv,
                    "signed_by": signed_by or None,
                    "return_tracking_number": return_trk or None,
                }
            except Exception:
                continue
        return None

    async def _track_via_public_web(self, client: httpx.AsyncClient, raw_tn: str) -> Optional[Dict[str, Any]]:
        try:
            resp = await client.get(
                f"{GLS_PUBLIC_WEB_URL}/",
                params={
                    "option": "com_gls",
                    "view": "track_e_trace",
                    "mode": "search",
                    "numero_spedizione": raw_tn,
                    "tipo_codice": "nazionale",
                },
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36",
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "it-IT,it;q=0.9",
                },
                follow_redirects=True,
            )
            if resp.status_code != 200 or not resp.text:
                return None
            events, est_deliv, signed_by = _parse_gls_public_html(resp.text)
            if not events:
                return None
            events.sort(key=lambda x: x.get("ts") or "", reverse=True)
            status = _classify_gls_status(events)
            if not est_deliv:
                est_deliv = _extract_gls_eta_from_events_text(events) or _estimate_gls_fallback_delivery(events, status)
            actual_deliv = events[0]["ts"] if status == "delivered" else None
            return_trk = _extract_gls_return_tracking(events, raw_tn)
            return {
                "status": status,
                "events": events,
                "estimated_delivery": est_deliv or None,
                "actual_delivery": actual_deliv,
                "signed_by": signed_by or None,
                "return_tracking_number": return_trk or None,
            }
        except Exception as e:
            logger.info("GLS public web fallback warning (%s): %s", raw_tn, e)
            return None

    async def track_shipment(
        self,
        tracking_number: str,
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        raw_tn = re.sub(r"\s+", "", str(tracking_number or "").strip().upper())
        if not raw_tn:
            return None

        creds = carrier_values or {}
        cfg_sede = (creds.get("sede") or "").strip().upper()
        codice_cliente = (creds.get("customer_code") or "").strip()
        password = (creds.get("password") or "").strip()

        # Supporta sedi GLS sia a 2 lettere (BS, NN, MI) sia alfanumeriche (M5, R2)
        m = re.match(r"^([A-Z][A-Z0-9])(\d{7,12})$", raw_tn)
        if m:
            detected_sede, clean_num = m.group(1), m.group(2)
        else:
            detected_sede, clean_num = "", re.sub(r"[^0-9A-Z]", "", raw_tn)

        if not clean_num:
            return None

        attempts: List[Dict[str, str]] = []
        primary_sede = detected_sede or cfg_sede
        if primary_sede:
            if codice_cliente and password:
                attempts.append({
                    "locpartenza": primary_sede,
                    "NumSped": clean_num,
                    "CodCli": codice_cliente,
                    "Password": password,
                })
            attempts.append({
                "locpartenza": primary_sede,
                "NumSped": clean_num,
            })
        if cfg_sede and cfg_sede != primary_sede:
            if codice_cliente and password:
                attempts.append({
                    "locpartenza": cfg_sede,
                    "NumSped": clean_num,
                    "CodCli": codice_cliente,
                    "Password": password,
                })
            attempts.append({
                "locpartenza": cfg_sede,
                "NumSped": clean_num,
            })

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                # 1) Endpoint XML ufficiale GLS Italy (infoweb.gls-italy.com/XML/get_xml_track.php)
                for params in attempts:
                    try:
                        resp = await client.get(GLS_TRACKING_URL, params=params)
                        body = (resp.text or "").strip()
                        if resp.status_code != 200 or not body.startswith("<"):
                            continue
                        root = ET.fromstring(body)
                    except Exception:
                        continue

                    events: List[Dict[str, Any]] = []
                    est_deliv: Optional[str] = None
                    signed_by: Optional[str] = None
                    for node in root.iter():
                        tname = node.tag.split("}")[-1].lower()
                        txt = (node.text or "").strip()
                        if tname in (
                            "dataprevistaconsegna",
                            "dataconsegnaprevista",
                            "datateoricaconsegna",
                            "datastimaconsegna",
                            "consegnaprevista",
                            "expecteddeliverydate",
                            "estimateddeliverydate",
                        ) and txt and not est_deliv:
                            est_deliv = _normalize_gls_date(txt) or None
                        elif tname in ("firmatario", "firma") and txt and not signed_by:
                            signed_by = txt

                    for ev in root.iter():
                        if ev.tag.split("}")[-1].upper() != "TRACKING":
                            continue
                        children = {c.tag.split("}")[-1].lower(): (c.text or "").strip() for c in ev}
                        data_str = children.get("data") or children.get("dataevento") or ""
                        ora_str = children.get("ora") or children.get("oraevento") or ""
                        luogo = children.get("luogo") or children.get("luogoevento") or ""
                        stato = children.get("stato") or children.get("descrizione") or children.get("descrizioneevento") or ""
                        note = children.get("note") or ""
                        if not stato:
                            continue
                        label = f"{stato} · {note}" if note and note.lower() not in stato.lower() else stato
                        events.append({
                            "ts": _normalize_gls_ts(data_str, ora_str),
                            "code": "gls_xml",
                            "label": label,
                            "location": luogo,
                        })

                    if events:
                        events.sort(key=lambda x: x.get("ts") or "", reverse=True)
                        status = _classify_gls_status(events)
                        if not est_deliv:
                            est_deliv = _extract_gls_eta_from_events_text(events) or _estimate_gls_fallback_delivery(events, status)
                        actual_deliv = events[0]["ts"] if status == "delivered" else None
                        return_trk = _extract_gls_return_tracking(events, raw_tn)
                        return {
                            "status": status,
                            "events": events,
                            "estimated_delivery": est_deliv or None,
                            "actual_delivery": actual_deliv,
                            "signed_by": signed_by or None,
                            "return_tracking_number": return_trk or None,
                        }

                # 2) Fallback pubblico REST JSON (gls-group.com)
                rest_res = await self._track_via_public_rest(client, [raw_tn, clean_num], raw_tn)
                if rest_res:
                    return rest_res

                # 3) Fallback pubblico pagina web GLS Italy (utile per pacchi importati di terzi)
                web_res = await self._track_via_public_web(client, raw_tn)
                if web_res:
                    return web_res
        except Exception as e:
            logger.warning("GLS Tracking warning (%s): %s", raw_tn, e)
            return None
        return None

    async def validate_address(
        self,
        address: Dict[str, Any],
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        cc = (address.get("country") or "IT").strip().upper()
        if cc != "IT":
            return {"supported": False}

        creds = carrier_values or {}
        sede = (creds.get("sede") or "").strip().upper()
        codice_cliente = (creds.get("customer_code") or "").strip()
        password = (creds.get("password") or "").strip()
        if not (sede and codice_cliente and password):
            return {"supported": False}

        soap_envelope = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <CheckAddress xmlns="https://checkaddress.gls-italy.com/">
      <SedeGls>{_xml_escape(sede)}</SedeGls>
      <CodiceClienteGls>{_xml_escape(codice_cliente)}</CodiceClienteGls>
      <PasswordClienteGls>{_xml_escape(password)}</PasswordClienteGls>
      <Indirizzo>{_xml_escape((address.get("address") or "")[:35])}</Indirizzo>
      <Localita>{_xml_escape((address.get("city") or "")[:30])}</Localita>
      <ZipCode>{_xml_escape((address.get("postal_code") or "")[:5])}</ZipCode>
      <Provincia>{_xml_escape((address.get("province") or "")[:2].upper())}</Provincia>
    </CheckAddress>
  </soap:Body>
</soap:Envelope>"""

        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    GLS_CHECK_ADDRESS_URL,
                    content=soap_envelope.encode("utf-8"),
                    headers={
                        "Content-Type": "text/xml; charset=utf-8",
                        "SOAPAction": '"https://checkaddress.gls-italy.com/CheckAddress"',
                    },
                )
                if resp.status_code != 200:
                    return {"supported": False}
                inner = _extract_soap_inner_xml(resp.text, "CheckAddressResult")
                if inner is None:
                    return {"supported": False}
                full_txt = " ".join((el.text or "").strip() for el in inner.iter() if el.text).strip()
                low = full_txt.lower()
                if not full_txt or "non abilitat" in low or "login non avvenuto" in low:
                    return {"supported": False}
                has_error = any(k in low for k in ("non conforme", "non trov", "scart", "errore", "inesistente"))
                is_ok = not has_error
                msgs = []
                if not is_ok:
                    msgs.append("L'indirizzo non coincide pienamente con lo stradario GLS: l'etichetta verrà emessa come GLS CHECK per verifica in sede.")
                return {
                    "supported": True,
                    "resolved": is_ok,
                    "classification": "UNKNOWN",
                    "is_residential": False,
                    "messages": msgs,
                }
        except Exception as e:
            logger.warning("GLS CheckAddress warning: %s", e)
            return {"supported": False}

    async def search_locations(
        self,
        address: Dict[str, Any],
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Manuale MU.162 par. 4.13: cerca le sedi GLS Fermo Deposito / Parcel Shop tramite CheckDepotPickup."""
        cc = (address.get("country") or "IT").strip().upper()
        if cc != "IT":
            return []

        creds = carrier_values or {}
        sede = (creds.get("sede") or "").strip().upper()
        codice_cliente = (creds.get("customer_code") or "").strip()
        password = (creds.get("password") or "").strip()
        if not (sede and codice_cliente and password):
            return []

        soap_envelope = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <CheckDepotPickup xmlns="https://checkaddress.gls-italy.com/">
      <SedeGls>{_xml_escape(sede)}</SedeGls>
      <CodiceClienteGls>{_xml_escape(codice_cliente)}</CodiceClienteGls>
      <PasswordClienteGls>{_xml_escape(password)}</PasswordClienteGls>
      <Indirizzo>{_xml_escape((address.get("address") or "")[:35])}</Indirizzo>
      <Localita>{_xml_escape((address.get("city") or "")[:30])}</Localita>
      <ZipCode>{_xml_escape((address.get("postal_code") or "")[:5])}</ZipCode>
      <Provincia>{_xml_escape((address.get("province") or "")[:2].upper())}</Provincia>
    </CheckDepotPickup>
  </soap:Body>
</soap:Envelope>"""

        results: List[Dict[str, Any]] = []
        try:
            async with httpx.AsyncClient(timeout=14.0) as client:
                resp = await client.post(
                    GLS_CHECK_ADDRESS_URL,
                    content=soap_envelope.encode("utf-8"),
                    headers={
                        "Content-Type": "text/xml; charset=utf-8",
                        "SOAPAction": '"https://checkaddress.gls-italy.com/CheckDepotPickup"',
                    },
                )
                if resp.status_code != 200:
                    return []
                inner = _extract_soap_inner_xml(resp.text, "CheckDepotPickupResult")
                if inner is None:
                    return []

                seen_codes = set()
                for node in inner.iter():
                    tag_clean = node.tag.split("}")[-1].lower()
                    if tag_clean in ("depot", "sede", "pickup", "parcel", "table", "row"):
                        children_map = {c.tag.split("}")[-1].lower(): (c.text or "").strip() for c in node}
                        sigla = (
                            children_map.get("siglasede")
                            or children_map.get("sigla")
                            or children_map.get("codice")
                            or ""
                        ).upper()
                        nome = (
                            children_map.get("descrizionesede")
                            or children_map.get("denominazione")
                            or children_map.get("descrizione")
                            or (f"Sede GLS {sigla}" if sigla else "")
                        )
                        addr = children_map.get("indirizzo") or ""
                        city = children_map.get("localita") or children_map.get("citta") or address.get("city", "")
                        cap = children_map.get("zipcode") or children_map.get("cap") or address.get("postal_code", "")
                        prov = (children_map.get("provincia") or address.get("province", "")).upper()
                        tel = children_map.get("telefono") or ""
                        orari = children_map.get("orari") or "Lun-Ven 08:30-18:30"

                        if (sigla or addr) and sigla not in seen_codes:
                            seen_codes.add(sigla or addr)
                            results.append({
                                "id": sigla or f"GLS-{len(results)+1}",
                                "carrier_id": "gls",
                                "carrier_name": "GLS Italy",
                                "type": "Fermo Deposito GLS",
                                "name": f"GLS Fermo Deposito - {nome}" if nome else f"Sede GLS {sigla}",
                                "address": addr or f"Sede GLS {city}",
                                "postal_code": cap,
                                "city": city,
                                "province": prov,
                                "country": "IT",
                                "distance_km": None,
                                "hours": f"{orari}{f' · Tel. {tel}' if tel else ''}",
                                "lat": None,
                                "lng": None,
                            })
        except Exception as e:
            logger.warning("GLS CheckDepotPickup warning: %s", e)
        return results

    async def schedule_pickup(self, **kwargs) -> Dict[str, Any]:
        return {
            "confirmation_code": f"GLSPK{datetime.now(timezone.utc).strftime('%H%M%S')}",
            "location": "",
        }

    async def cancel_pickup(self, **kwargs) -> Dict[str, Any]:
        return {"cancelled": True, "message": "Ritiro GLS annullato"}


gls_provider = register_provider(GLSProvider())
