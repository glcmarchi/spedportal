from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr, Field
from typing import Optional, Dict, Any, List, Tuple
from datetime import datetime, date, timezone, timedelta
from html import escape
import os, io, re, uuid, random, secrets, base64, logging, inspect, asyncio, unicodedata
import bcrypt
import jwt as pyjwt
from motor.motor_asyncio import AsyncIOMotorClient

try:
    from zoneinfo import ZoneInfo
    ROME_TZ = ZoneInfo("Europe/Rome")
except Exception:
    ROME_TZ = timezone(timedelta(hours=1))

try:
    import holidays as _holidays_lib
except Exception:
    _holidays_lib = None

from carriers.base import get_provider
from mail import send_email, get_reseller_notification_email, FRONTEND_URL
from pod_generator import generate_pod_pdf_base64

logger = logging.getLogger("spedportal.control_tower")

control_tower_router = APIRouter(prefix="/api/control-tower", tags=["Control Tower"])

mongo_url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
_client = AsyncIOMotorClient(mongo_url)
db = _client[os.environ.get("DB_NAME", "spedportal")]

EXCEPTION_STATUSES = {
    "exception", "giacenza", "in_storage", "in_customs",
    "failed_attempt", "address_error", "return_to_sender",
}
ALERT_STATUSES = EXCEPTION_STATUSES | {"ready_for_pickup"}
TERMINAL_STATUSES = {"delivered", "cancelled", "failed", "dispatch_failed", "awaiting_payment"}
ACTIVE_TRANSIT_STATUSES = {"created", "in_transit", "out_for_delivery"}

# Soglie predefinite di stallo in ore lavorative + tolleranza ritiro prenotato (personalizzabili per Reseller)
DEFAULT_STALL_THRESHOLDS: Dict[str, int] = {
    "IT": 24,
    "EU": 48,
    "WORLD": 72,
    "created": 36,
    "out_for_delivery": 24,
    "pickup_grace_hours": 3,
}

EVENT_EXCEPTION_KEYWORDS = (
    "errore",
    "trasferimento dei dati",
    "disguido",
    "giacenza",
    "mancata consegna",
    "non consegnat",
    "tentativo di consegna non riuscito",
    "impossibile consegnare",
    "non è stato possibile",
    "non e' stato possibile",
    "indirizzo errato",
    "indirizzo incompleto",
    "indirizzo sconosciuto",
    "indirizzo insufficiente",
    "assente",
    "irreperibile",
    "rifiutat",
    "destinatario chiuso",
    "chiuso per ferie",
    "danneggi",
    "smarrit",
    "sospes",
    "blocc",
    "anomalia",
    "avviso lasciato",
    "ferma in sede",
    "ferma in filiale",
)

OFFICIAL_POD_CARRIERS = {"dhl", "tnt", "ups"}
POD_CARRIER_SHORT = {
    "dhl": "DHL",
    "tnt": "FedEx",
    "ups": "UPS",
    "brt": "BRT",
    "gls": "GLS",
    "poste": "Poste",
}

EUROPE_COUNTRIES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE", "GB", "UK", "CH", "NO", "IS", "LI", "AL", "RS",
    "BA", "ME", "MK", "MD", "UA", "TR",
}

DEFAULT_NOTIFICATION_RULES = {
    "exception": "both",           # reseller_only | recipient_only | both | none
    "pickup_missed": "reseller_only",
    "in_customs": "reseller_only",
    "ready_for_pickup": "reseller_only",
    "delay": "reseller_only",
    "in_transit": "none",
    "delivered": "none",
}

DEFAULT_CARRIER_SUPPORT_EMAILS = {
    "brt": "",
    "gls": "",
    "poste": "",
    "dhl": "",
    "ups": "",
    "tnt": "",
}

STATUS_LABELS_IT = {
    "created": "Etichetta creata / In attesa di ritiro",
    "pickup_missed": "Ritiro mancato / Non effettuato",
    "in_transit": "In transito",
    "out_for_delivery": "In consegna oggi",
    "ready_for_pickup": "Pronta al Locker / Punto Ritiro",
    "in_customs": "In dogana / Verifica doganale",
    "delay": "In ritardo / Ferma oltre soglia lavorativa",
    "exception": "Anomalia di consegna / Giacenza",
    "giacenza": "In giacenza presso la filiale",
    "in_storage": "In giacenza presso la filiale",
    "failed_attempt": "Tentativo di consegna non riuscito",
    "address_error": "Indirizzo incompleto o errato",
    "return_to_sender": "Reso al mittente",
    "delivered": "Consegnata",
    "cancelled": "Annullata",
}

# Principali Santi Patroni italiani per comune (mese, giorno, nome)
ITALIAN_PATRON_SAINTS: Dict[str, Tuple[int, int, str]] = {
    "milano": (12, 7, "Sant'Ambrogio"),
    "roma": (6, 29, "SS. Pietro e Paolo"),
    "torino": (6, 24, "San Giovanni Battista"),
    "firenze": (6, 24, "San Giovanni Battista"),
    "genova": (6, 24, "San Giovanni Battista"),
    "monza": (6, 24, "San Giovanni Battista"),
    "napoli": (9, 19, "San Gennaro"),
    "bologna": (10, 4, "San Petronio"),
    "venezia": (4, 25, "San Marco"),
    "palermo": (7, 15, "Santa Rosalia"),
    "bari": (12, 6, "San Nicola"),
    "verona": (5, 21, "San Zeno"),
    "padova": (6, 13, "Sant'Antonio"),
    "trieste": (11, 3, "San Giusto"),
    "cagliari": (10, 30, "San Saturnino"),
    "catania": (2, 5, "Sant'Agata"),
    "messina": (6, 3, "Madonna della Lettera"),
    "brescia": (2, 15, "SS. Faustino e Giovita"),
    "bergamo": (8, 26, "Sant'Alessandro"),
    "parma": (1, 13, "Sant'Ilario"),
    "modena": (1, 31, "San Geminiano"),
    "reggio emilia": (11, 24, "San Prospero"),
    "reggio nell emilia": (11, 24, "San Prospero"),
    "piacenza": (7, 4, "Sant'Antonino"),
    "ferrara": (4, 23, "San Giorgio"),
    "ravenna": (7, 23, "Sant'Apollinare"),
    "rimini": (10, 14, "San Gaudenzo"),
    "forli": (2, 4, "Madonna del Fuoco"),
    "cesena": (6, 24, "San Giovanni Battista"),
    "vicenza": (9, 8, "Madonna di Monte Berico"),
    "treviso": (4, 27, "San Liberale"),
    "udine": (7, 12, "SS. Ermacora e Fortunato"),
    "pordenone": (4, 25, "San Marco"),
    "trento": (6, 26, "San Vigilio"),
    "bolzano": (8, 15, "Assunzione"),
    "como": (8, 31, "Sant'Abbondio"),
    "varese": (5, 8, "San Vittore"),
    "pavia": (12, 9, "San Siro"),
    "cremona": (11, 13, "Sant'Omobono"),
    "mantova": (3, 18, "Sant'Anselmo"),
    "lodi": (1, 19, "San Bassiano"),
    "lecco": (12, 6, "San Nicola"),
    "novara": (1, 22, "San Gaudenzio"),
    "alessandria": (11, 10, "San Baudolino"),
    "cuneo": (9, 29, "San Michele Arcangelo"),
    "aosta": (9, 7, "San Grato"),
    "savona": (3, 18, "Nostra Signora di Misericordia"),
    "la spezia": (3, 19, "San Giuseppe"),
    "prato": (12, 26, "Santo Stefano"),
    "livorno": (5, 22, "Santa Giulia"),
    "pisa": (6, 17, "San Ranieri"),
    "lucca": (7, 12, "San Paolino"),
    "siena": (12, 1, "Sant'Ansano"),
    "arezzo": (8, 7, "San Donato"),
    "perugia": (1, 29, "San Costanzo"),
    "terni": (2, 14, "San Valentino"),
    "ancona": (5, 4, "San Ciriaco"),
    "pesaro": (9, 24, "San Terenzio"),
    "pescara": (10, 10, "San Cetteo"),
    "l aquila": (6, 10, "San Massimo"),
    "salerno": (9, 21, "San Matteo"),
    "caserta": (1, 20, "San Sebastiano"),
    "lecce": (8, 26, "Sant'Oronzo"),
    "taranto": (5, 10, "San Cataldo"),
    "foggia": (3, 22, "Madonna dei Sette Veli"),
    "brindisi": (9, 3, "San Teodoro"),
    "potenza": (5, 30, "San Gerardo"),
    "catanzaro": (7, 16, "San Vitaliano"),
    "reggio calabria": (4, 23, "San Giorgio"),
    "cosenza": (2, 12, "Madonna del Pilerio"),
    "siracusa": (12, 13, "Santa Lucia"),
    "sassari": (12, 6, "San Nicola"),
}

_COUNTRY_HOLIDAYS_CACHE: Dict[Tuple[str, int], Dict[date, str]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


def _hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def _normalize_stall_thresholds(raw: Any) -> Dict[str, int]:
    src = raw if isinstance(raw, dict) else {}
    out: Dict[str, int] = {}
    for k, default_val in DEFAULT_STALL_THRESHOLDS.items():
        try:
            v = int(round(float(src.get(k, default_val))))
        except Exception:
            v = default_val
        if k == "pickup_grace_hours":
            out[k] = max(1, min(48, v))
        else:
            out[k] = max(6, min(240, v))
    return out


def _norm_city_name(raw: Optional[str]) -> str:
    s = (raw or "").strip().lower()
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def _easter_sunday(year: int) -> date:
    """Algoritmo di Meeus/Jones/Butcher per la domenica di Pasqua."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _builtin_country_holidays(cc: str, year: int) -> Dict[date, str]:
    easter = _easter_sunday(year)
    easter_mon = easter + timedelta(days=1)
    good_fri = easter - timedelta(days=2)
    ascension = easter + timedelta(days=39)
    whit_mon = easter + timedelta(days=50)

    if cc == "IT":
        return {
            date(year, 1, 1): "Capodanno",
            date(year, 1, 6): "Epifania",
            easter: "Pasqua",
            easter_mon: "Lunedì dell'Angelo (Pasquetta)",
            date(year, 4, 25): "Festa della Liberazione",
            date(year, 5, 1): "Festa dei Lavoratori",
            date(year, 6, 2): "Festa della Repubblica",
            date(year, 8, 15): "Ferragosto",
            date(year, 11, 1): "Tutti i Santi",
            date(year, 12, 8): "Immacolata Concezione",
            date(year, 12, 25): "Natale",
            date(year, 12, 26): "Santo Stefano",
        }
    if cc == "FR":
        return {
            date(year, 1, 1): "Jour de l'An",
            easter_mon: "Lundi de Pâques",
            date(year, 5, 1): "Fête du Travail",
            date(year, 5, 8): "Victoire 1945",
            ascension: "Ascension",
            whit_mon: "Lundi de Pentecôte",
            date(year, 7, 14): "Fête Nationale",
            date(year, 8, 15): "Assomption",
            date(year, 11, 1): "Toussaint",
            date(year, 11, 11): "Armistice",
            date(year, 12, 25): "Noël",
        }
    if cc == "DE":
        return {
            date(year, 1, 1): "Neujahr",
            good_fri: "Karfreitag",
            easter_mon: "Ostermontag",
            date(year, 5, 1): "Tag der Arbeit",
            ascension: "Christi Himmelfahrt",
            whit_mon: "Pfingstmontag",
            date(year, 10, 3): "Tag der Deutschen Einheit",
            date(year, 12, 25): "1. Weihnachtstag",
            date(year, 12, 26): "2. Weihnachtstag",
        }
    if cc == "ES":
        return {
            date(year, 1, 1): "Año Nuevo",
            date(year, 1, 6): "Epifanía del Señor",
            good_fri: "Viernes Santo",
            date(year, 5, 1): "Fiesta del Trabajo",
            date(year, 8, 15): "Asunción de la Virgen",
            date(year, 10, 12): "Fiesta Nacional de España",
            date(year, 11, 1): "Todos los Santos",
            date(year, 12, 6): "Día de la Constitución",
            date(year, 12, 8): "Inmaculada Concepción",
            date(year, 12, 25): "Navidad",
        }
    if cc in ("GB", "UK"):
        return {
            date(year, 1, 1): "New Year's Day",
            good_fri: "Good Friday",
            easter_mon: "Easter Monday",
            date(year, 12, 25): "Christmas Day",
            date(year, 12, 26): "Boxing Day",
        }
    if cc == "CH":
        return {
            date(year, 1, 1): "Neujahr / Capodanno",
            good_fri: "Karfreitag / Venerdì Santo",
            easter_mon: "Ostermontag / Pasquetta",
            ascension: "Ascensione",
            date(year, 8, 1): "Festa Nazionale Svizzera",
            date(year, 12, 25): "Natale",
            date(year, 12, 26): "Santo Stefano",
        }
    if cc == "US":
        return {
            date(year, 1, 1): "New Year's Day",
            date(year, 7, 4): "Independence Day",
            date(year, 12, 25): "Christmas Day",
        }
    return {
        date(year, 1, 1): "Capodanno",
        date(year, 12, 25): "Natale",
    }


def _get_country_holidays_map(country_code: str, year: int) -> Dict[date, str]:
    cc = (country_code or "IT").strip().upper()
    if cc == "UK":
        cc = "GB"
    key = (cc, year)
    if key in _COUNTRY_HOLIDAYS_CACHE:
        return _COUNTRY_HOLIDAYS_CACHE[key]

    result: Dict[date, str] = {}
    if _holidays_lib is not None:
        try:
            lang = "it" if cc == "IT" else None
            cal = _holidays_lib.country_holidays(cc, years=[year], language=lang) if lang else _holidays_lib.country_holidays(cc, years=[year])
            for dt_key, name_val in cal.items():
                if isinstance(dt_key, date):
                    result[dt_key] = str(name_val)
        except Exception:
            result = {}

    if not result:
        result = _builtin_country_holidays(cc, year)

    _COUNTRY_HOLIDAYS_CACHE[key] = result
    return result


def _get_location_holiday(
    d: date,
    country_code: str,
    city: str = "",
) -> Optional[Dict[str, Any]]:
    cc = (country_code or "IT").strip().upper()
    if cc == "UK":
        cc = "GB"

    nat_map = _get_country_holidays_map(cc, d.year)
    if d in nat_map:
        return {
            "date": d.isoformat(),
            "name": nat_map[d],
            "scope": cc,
            "is_local_patron": False,
        }

    if cc == "IT" and city:
        city_norm = _norm_city_name(city)
        patron = ITALIAN_PATRON_SAINTS.get(city_norm)
        if patron and patron[0] == d.month and patron[1] == d.day:
            city_disp = (city or "").strip().title()
            return {
                "date": d.isoformat(),
                "name": f"{patron[2]} (Patrono {city_disp})",
                "scope": f"IT · {city_disp}",
                "is_local_patron": True,
            }
    return None


def _is_business_day(
    d: date,
    dest_country: str,
    dest_city: str = "",
    sender_country: str = "IT",
    allow_saturday: bool = False,
) -> bool:
    wd = d.weekday()
    if wd == 6:
        return False
    if wd == 5 and not allow_saturday:
        return False
    if _get_location_holiday(d, dest_country, dest_city):
        return False
    sc = (sender_country or "IT").strip().upper()
    dc = (dest_country or "IT").strip().upper()
    if sc == "IT" and dc != "IT" and _get_location_holiday(d, "IT", ""):
        return False
    return True


def _compute_business_hours_elapsed(
    start_dt: datetime,
    end_dt: datetime,
    *,
    dest_country: str = "IT",
    dest_city: str = "",
    sender_country: str = "IT",
    allow_saturday: bool = False,
) -> float:
    if end_dt <= start_dt:
        return 0.0
    if (end_dt - start_dt).total_seconds() > 30 * 86400:
        return 999.0

    cur = start_dt.astimezone(ROME_TZ)
    stop = end_dt.astimezone(ROME_TZ)
    total_sec = 0.0

    while cur < stop:
        next_day = cur.date() + timedelta(days=1)
        next_midnight = datetime(next_day.year, next_day.month, next_day.day, tzinfo=ROME_TZ)
        seg_end = min(stop, next_midnight)
        if _is_business_day(
            cur.date(),
            dest_country=dest_country,
            dest_city=dest_city,
            sender_country=sender_country,
            allow_saturday=allow_saturday,
        ):
            total_sec += (seg_end - cur).total_seconds()
        cur = seg_end

    return total_sec / 3600.0


def _find_recent_holiday_for_ship(ship: dict, ref_date: date) -> Optional[Dict[str, Any]]:
    rec = ship.get("recipient") or {}
    dc = (rec.get("country") or "IT").strip().upper()
    dcity = rec.get("city") or ""
    for offset in (0, -1, -2):
        check_d = ref_date + timedelta(days=offset)
        h = _get_location_holiday(check_d, dc, dcity)
        if h:
            return h
    return None


def _build_holiday_notices_for_shipments(ships: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    today_rome = datetime.now(ROME_TZ).date()
    active_ships = [
        s for s in ships
        if (s.get("status") or "").lower() not in TERMINAL_STATUSES
    ]
    if not active_ships:
        return []

    buckets: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for offset in range(-1, 5):
        d = today_rome + timedelta(days=offset)
        for s in active_ships:
            rec = s.get("recipient") or {}
            dc = (rec.get("country") or "IT").strip().upper()
            dcity = rec.get("city") or ""
            h = _get_location_holiday(d, dc, dcity)
            if not h:
                continue
            bkey = (h["date"], h["name"], h["scope"])
            if bkey not in buckets:
                buckets[bkey] = {
                    "date": h["date"],
                    "name": h["name"],
                    "scope": h["scope"],
                    "is_local_patron": h["is_local_patron"],
                    "is_today": (offset == 0),
                    "is_past": (offset < 0),
                    "affected_shipments": 0,
                }
            buckets[bkey]["affected_shipments"] += 1

    notices = list(buckets.values())
    notices.sort(key=lambda x: (x["date"], not x["is_local_patron"], -x["affected_shipments"]))
    return notices[:12]


def _parse_ts_utc(raw: Optional[str]) -> Optional[datetime]:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        iso = s.replace("Z", "+00:00")
        if re.match(r"^\d{4}-\d{2}-\d{2}$", iso):
            return datetime.strptime(iso, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if re.match(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(:\d{2})?$", iso):
            fmt = "%Y-%m-%d %H:%M:%S" if len(iso) >= 19 else "%Y-%m-%d %H:%M"
            return datetime.strptime(iso[:19], fmt).replace(tzinfo=timezone.utc)
        dt = datetime.fromisoformat(iso)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except Exception:
        return None


def _compute_macro_area(ship: Optional[dict]) -> str:
    if not ship:
        return "IT"
    rec_cc = ((ship.get("recipient") or {}).get("country") or "").strip().upper()
    snd_cc = ((ship.get("sender") or {}).get("country") or "IT").strip().upper()
    if rec_cc == "IT" and snd_cc == "IT":
        return "IT"
    if not rec_cc and ship.get("zone") == "NAZ":
        return "IT"
    if rec_cc in EUROPE_COUNTRIES or ship.get("zone") in ("UE", "EUR-EXTRA"):
        return "EU"
    return "WORLD"


def _evaluate_pickup_state(
    ship: Dict[str, Any],
    now_utc: datetime,
    stall_thresholds: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """
    Valuta lo stato operativo del ritiro prenotato su una spedizione:
      - 'completed': spedizione presa in carico dal corriere (in_transit, delivered, ecc.)
      - 'missed':    spedizione ancora in 'created' oltre data + orario chiusura + tolleranza
      - 'today':     ritiro in programma oggi (o appena chiuso dentro la fascia di tolleranza)
      - 'upcoming':  ritiro programmato per una data futura
      - None:        nessun ritiro attivo prenotato oppure spedizione annullata/importata
    """
    if ship.get("source_channel") == "imported":
        return None
    pk = ship.get("pickup")
    if not isinstance(pk, dict) or pk.get("status") != "scheduled":
        return None

    st = (ship.get("status") or "created").lower()
    if st in ("cancelled", "failed", "dispatch_failed", "awaiting_payment"):
        return None

    if st != "created":
        return "completed"

    sched_date_str = (pk.get("scheduled_date") or "").strip()[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", sched_date_str):
        return None

    close_str = (pk.get("close_time") or "18:00").strip()
    m_t = re.match(r"^(\d{1,2}):(\d{2})$", close_str)
    close_h = min(23, int(m_t.group(1))) if m_t else 18
    close_m = min(59, int(m_t.group(2))) if m_t else 0

    try:
        sched_d = date.fromisoformat(sched_date_str)
    except Exception:
        return None

    th = _normalize_stall_thresholds(stall_thresholds)
    grace_hours = float(th.get("pickup_grace_hours", 3))

    close_local = datetime(sched_d.year, sched_d.month, sched_d.day, close_h, close_m, tzinfo=ROME_TZ)
    deadline_utc = (close_local + timedelta(hours=grace_hours)).astimezone(timezone.utc)

    if now_utc > deadline_utc:
        return "missed"

    today_rome = now_utc.astimezone(ROME_TZ).date()
    if sched_d > today_rome:
        return "upcoming"
    return "today"


def _extract_picked_up_ts(ship: Dict[str, Any]) -> Optional[str]:
    events = ship.get("tracking_events") or []
    skip_codes = {"created", "pickup_scheduled", "pickup_rescheduled", "pickup_cancelled", "pickup_warning", "imported"}
    skip_phrases = ("dati trasmessi", "dati spediz. trasmessi", "etichetta", "creata dal mittente", "ritiro prenotato", "ritiro riprogrammato")
    candidates: List[str] = []
    for ev in events:
        if (ev.get("code") or "").lower() in skip_codes:
            continue
        lbl = (ev.get("label") or "").lower()
        if any(p in lbl for p in skip_phrases):
            continue
        if ev.get("ts"):
            candidates.append(str(ev["ts"]))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0]


def _extract_return_tracking_from_events(events: List[Dict[str, Any]], original_tn: str = "") -> Optional[str]:
    orig_clean = re.sub(r"\s+", "", (original_tn or "").strip().upper())
    for ev in (events or []):
        lbl = ev.get("label") or ""
        low = lbl.lower()
        if not any(k in low for k in ("reso", "restituit", "restituzione", "rientro", "return")):
            continue
        m_gls1 = re.search(r"(?:codice|reso)\s*[:#]?\s*([A-Z][A-Z0-9])\s*(\d{7,11})", lbl, flags=re.IGNORECASE)
        if m_gls1:
            cand = f"{m_gls1.group(1).upper()}{m_gls1.group(2)}"
            if cand != orig_clean:
                return cand
        m_gls2 = re.search(r"\b([A-Z][A-Z0-9])\s*(\d{8,11})\b", lbl)
        if m_gls2:
            cand = f"{m_gls2.group(1).upper()}{m_gls2.group(2)}"
            if cand != orig_clean:
                return cand
        m_ups = re.search(r"\b(1Z[A-Z0-9]{16})\b", lbl.upper())
        if m_ups and m_ups.group(1) != orig_clean:
            return m_ups.group(1)
        m_brt = re.search(r"(?:spediz(?:ione)?|collo|rif\.?)\s*[:#]?\s*(\d{12,18})", lbl, flags=re.IGNORECASE)
        if m_brt and m_brt.group(1) != orig_clean:
            return m_brt.group(1)
    return None


def _norm_event_label(raw: Optional[str]) -> str:
    s = (raw or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s


def _infer_event_anomaly_status(status: str, events: List[Dict[str, Any]]) -> Optional[str]:
    """Rete di sicurezza multi-corriere: ispeziona l'ultimo evento reale per intercettare anomalie non mappate."""
    st = (status or "").lower()
    if st in TERMINAL_STATUSES or st in ALERT_STATUSES:
        return None

    real_events = [ev for ev in (events or []) if ev.get("code") != "imported" and (ev.get("label") or "").strip()]
    if not real_events:
        return None

    latest_lbl = _norm_event_label(real_events[0].get("label"))
    if not latest_lbl:
        return None

    if "nessun errore" in latest_lbl:
        return None

    if any(k in latest_lbl for k in ("reso al mittente", "rientro al mittente", "ritorno al mittente", "traccia il reso")):
        return "return_to_sender"
    if "restituit" in latest_lbl and "contrassegno" not in latest_lbl:
        return "return_to_sender"

    if any(k in latest_lbl for k in ("dogana", "customs", "sdoganamento")):
        return "in_customs"

    if any(k in latest_lbl for k in EVENT_EXCEPTION_KEYWORDS):
        return "exception"

    return None


def _is_shipment_stalled(
    status: str,
    events: List[Dict[str, Any]],
    created_at: Optional[str],
    estimated_delivery: Optional[str],
    *,
    sender: Optional[dict] = None,
    recipient: Optional[dict] = None,
    services: Optional[dict] = None,
    zone: Optional[str] = None,
    pickup: Optional[dict] = None,
    stall_thresholds: Optional[Dict[str, Any]] = None,
) -> bool:
    if status not in ACTIVE_TRANSIT_STATUSES:
        return False

    # Se la spedizione è ancora in attesa di un ritiro prenotato, è monitorata dalla finestra ritiro (pickup_missed)
    if status == "created" and isinstance(pickup, dict) and pickup.get("status") == "scheduled":
        return False

    now = datetime.now(timezone.utc)
    rec = recipient or {}
    snd = sender or {}
    dest_country = (rec.get("country") or "IT").strip().upper()
    dest_city = rec.get("city") or ""
    sender_country = (snd.get("country") or "IT").strip().upper()
    allow_sat = bool((services or {}).get("saturday_delivery", False))

    th = _normalize_stall_thresholds(stall_thresholds)
    macro_area = _compute_macro_area({"sender": snd, "recipient": rec, "zone": zone})
    area_threshold = float(th.get(macro_area, 48))

    if status == "created":
        stall_threshold = float(th.get("created", 36))
    elif status == "out_for_delivery":
        stall_threshold = min(area_threshold, float(th.get("out_for_delivery", 24)))
    else:
        stall_threshold = area_threshold

    if estimated_delivery:
        est_dt = _parse_ts_utc(str(estimated_delivery)[:10])
        if est_dt:
            est_end_local = datetime(est_dt.year, est_dt.month, est_dt.day, 23, 59, tzinfo=ROME_TZ).astimezone(timezone.utc)
            overdue_bh = _compute_business_hours_elapsed(
                est_end_local, now,
                dest_country=dest_country,
                dest_city=dest_city,
                sender_country=sender_country,
                allow_saturday=allow_sat,
            )
            if overdue_bh >= 24.0:
                return True

    parsed_events: List[Tuple[datetime, str]] = []
    for ev in (events or []):
        if ev.get("code") == "imported":
            continue
        parsed = _parse_ts_utc(ev.get("ts"))
        if parsed:
            parsed_events.append((parsed, _norm_event_label(ev.get("label"))))
    parsed_events.sort(key=lambda x: x[0], reverse=True)

    ref_dt: Optional[datetime] = None
    if parsed_events:
        latest_ts, latest_lbl = parsed_events[0]
        ref_dt = latest_ts
        if latest_lbl:
            for ev_ts, ev_lbl in parsed_events[1:]:
                if ev_lbl == latest_lbl:
                    ref_dt = ev_ts
                else:
                    break
    if ref_dt is None:
        ref_dt = _parse_ts_utc(created_at)

    if ref_dt:
        elapsed_bh = _compute_business_hours_elapsed(
            ref_dt, now,
            dest_country=dest_country,
            dest_city=dest_city,
            sender_country=sender_country,
            allow_saturday=allow_sat,
        )
        if elapsed_bh > stall_threshold:
            return True
    return False


def _has_track_alert(user: dict) -> bool:
    if user.get("role") == "super_admin":
        return True
    pkgs = user.get("packages") or {}
    feats = user.get("features") or {}
    reseller_has = bool(pkgs.get("track_alert") or feats.get("tracking_control"))
    if not reseller_has:
        return False
    if user.get("role") == "user":
        cmods = user.get("client_modules") or {}
        return bool(cmods.get("track_alert", False))
    return True


def _has_agency_b2b(res_doc: Optional[dict]) -> bool:
    if not res_doc:
        return False
    pkgs = res_doc.get("packages") or {}
    if isinstance(pkgs, dict):
        return bool(pkgs.get("agency_b2b", False))
    feats = res_doc.get("features") or {}
    return bool(feats.get("sub_clients") or feats.get("rate_tables"))


async def _require_control_tower_user(user: dict):
    if not _has_track_alert(user):
        if user.get("role") == "user":
            raise HTTPException(
                403,
                "Il modulo 'Control Tower' non è abilitato per questo sub-cliente. Richiedi l'attivazione alla tua agenzia.",
            )
        raise HTTPException(
            403,
            "Il pacchetto 'Track & Alert · Control Tower' non è attivo su questo account.",
        )


def _require_agency_role(user: dict):
    if user.get("role") not in ("reseller_admin", "super_admin", "admin"):
        raise HTTPException(403, "Operazione riservata all'agenzia")


def _sanitize_alert_for_role(alert: Dict[str, Any], role: str) -> Dict[str, Any]:
    if role == "user":
        out = dict(alert)
        out["internal_note"] = ""
        out.pop("carrier_notified_to", None)
        return out
    return alert


def _tenant_query(user: dict, extra: Optional[dict] = None) -> dict:
    q = dict(extra or {})
    role = user.get("role")
    if role == "super_admin":
        return q
    if role == "reseller_admin":
        q["reseller_id"] = user.get("reseller_id")
        return q
    q["user_id"] = user["id"]
    return q


def _extract_cred_values(entry: Optional[dict]) -> Dict[str, Any]:
    if not isinstance(entry, dict):
        return {}
    vals = dict(entry.get("values") or {})
    for k in (
        "customer_code", "password", "departure_depot",
        "sede", "contract_code",
        "client_id", "secret_key", "cdc",
        "site_id", "api_key", "api_secret",
        "account_number",
    ):
        if entry.get(k) and not vals.get(k):
            vals[k] = entry[k]
    if entry.get("primary_code") and not vals.get("customer_code"):
        vals["customer_code"] = entry["primary_code"]
    return vals


async def _resolve_tracking_carrier_values(
    reseller_id: Optional[str],
    carrier_id: str,
    master_carriers_cache: Optional[Dict[str, Any]] = None,
    reseller_cache: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    if reseller_id:
        if reseller_cache is not None and reseller_id in reseller_cache:
            res = reseller_cache[reseller_id]
        else:
            res = await db.resellers.find_one(
                {"id": reseller_id},
                {"_id": 0, "packages": 1, "features": 1, "carrier_policies": 1, "carrier_credentials": 1},
            ) or {}
            if reseller_cache is not None:
                reseller_cache[reseller_id] = res

        pkgs = res.get("packages") or {}
        feats = res.get("features") or {}
        has_ship_core = bool(pkgs.get("ship_core", False) or feats.get("shipment_creation", False))
        if has_ship_core:
            pol = (res.get("carrier_policies") or {}).get(carrier_id, "admin_only")
            own_entry = (res.get("carrier_credentials") or {}).get(carrier_id)
            if pol in ("reseller_only", "hybrid") and own_entry:
                own_vals = _extract_cred_values(own_entry)
                if own_vals:
                    return own_vals

    if master_carriers_cache is not None:
        master_carriers = master_carriers_cache
    else:
        master_doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0}) or {}
        master_carriers = master_doc.get("carriers") or {}

    return _extract_cred_values(master_carriers.get(carrier_id))


async def _ensure_public_track_token(shipment: dict) -> str:
    tok = (shipment.get("public_track_token") or "").strip()
    if tok:
        return tok
    tok = secrets.token_urlsafe(18)
    await db.shipments.update_one({"id": shipment["id"]}, {"$set": {"public_track_token": tok}})
    shipment["public_track_token"] = tok
    return tok


async def _get_reseller_ct_prefs(reseller_id: Optional[str]) -> Dict[str, Any]:
    if not reseller_id:
        return {
            "rules": dict(DEFAULT_NOTIFICATION_RULES),
            "custom_sender_name": "",
            "carrier_support_emails": dict(DEFAULT_CARRIER_SUPPORT_EMAILS),
            "stall_thresholds": dict(DEFAULT_STALL_THRESHOLDS),
        }
    res = await db.resellers.find_one({"id": reseller_id}, {"_id": 0, "control_tower_prefs": 1, "company_name": 1})
    saved = (res or {}).get("control_tower_prefs") or {}
    rules = {**DEFAULT_NOTIFICATION_RULES, **(saved.get("rules") or {})}
    carrier_emails = {**DEFAULT_CARRIER_SUPPORT_EMAILS, **(saved.get("carrier_support_emails") or {})}
    stall_thresholds = _normalize_stall_thresholds(saved.get("stall_thresholds"))
    return {
        "rules": rules,
        "custom_sender_name": saved.get("custom_sender_name") or (res or {}).get("company_name") or "Servizio Spedizioni",
        "carrier_support_emails": carrier_emails,
        "stall_thresholds": stall_thresholds,
    }


def _tpl_recipient_tracking_email(
    brand_name: str,
    tracking_number: str,
    carrier_name: str,
    status_label: str,
    track_url: str,
    is_exception: bool,
    recipient_name: str,
) -> str:
    accent = "#DC2626" if is_exception else "#EA580C"
    cta = "Risolvi Consegna →" if is_exception else "Segui la Spedizione →"
    intro = (
        f"Si è verificato un imprevisto con la consegna della tua spedizione (<b>{escape(status_label)}</b>). "
        f"Clicca sul pulsante qui sotto per confermare o aggiornare i dati di consegna."
        if is_exception
        else f"La tua spedizione ha raggiunto un nuovo stato: <b>{escape(status_label)}</b>."
    )
    return f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;border:1px solid #e2e8f0;border-radius:4px;overflow:hidden">
      <div style="background:#0F172A;color:#fff;padding:18px 22px;border-left:4px solid {accent}">
        <div style="font-size:11px;text-transform:uppercase;letter-spacing:1px;color:#cbd5e1">{escape(brand_name)}</div>
        <div style="font-size:18px;font-weight:800;margin-top:4px">Aggiornamento Spedizione {escape(tracking_number)}</div>
      </div>
      <div style="padding:22px;color:#1e293b;font-size:14px;line-height:1.55">
        <p style="margin-top:0">Ciao <b>{escape(recipient_name or 'Cliente')}</b>,</p>
        <p>{intro}</p>
        <div style="background:#f8fafc;border:1px solid #e2e8f0;padding:12px 14px;border-radius:4px;margin:16px 0;font-size:13px">
          <div><b>Corriere:</b> {escape(carrier_name)}</div>
          <div><b>Tracking:</b> <span style="font-family:monospace">{escape(tracking_number)}</span></div>
          <div><b>Stato attuale:</b> {escape(status_label)}</div>
        </div>
        <div style="margin:22px 0">
          <a href="{escape(track_url)}" style="display:inline-block;background:{accent};color:#fff;text-decoration:none;font-weight:700;padding:12px 20px;border-radius:4px">
            {cta}
          </a>
        </div>
        <p style="font-size:12px;color:#64748b;margin-bottom:0">
          Questa comunicazione è inviata da {escape(brand_name)}. Se hai bisogno di assistenza, rispondi a questa email.
        </p>
      </div>
    </div>
    """


def _tpl_recipient_pickup_reminder(
    brand_name: str,
    tracking_number: str,
    carrier_name: str,
    track_url: str,
    recipient_name: str,
    last_event_label: str = "",
) -> str:
    extra_ev = (
        f"<div><b>Dettaglio punto ritiro:</b> {escape(last_event_label)}</div>"
        if last_event_label
        else ""
    )
    return f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;border:1px solid #e2e8f0;border-radius:4px;overflow:hidden">
      <div style="background:#0F172A;color:#fff;padding:18px 22px;border-left:4px solid #0D9488">
        <div style="font-size:11px;text-transform:uppercase;letter-spacing:1px;color:#cbd5e1">{escape(brand_name)}</div>
        <div style="font-size:18px;font-weight:800;margin-top:4px">Il tuo pacco è pronto per il ritiro · {escape(tracking_number)}</div>
      </div>
      <div style="padding:22px;color:#1e293b;font-size:14px;line-height:1.55">
        <p style="margin-top:0">Ciao <b>{escape(recipient_name or 'Cliente')}</b>,</p>
        <p>Ti ricordiamo che la tua spedizione è arrivata presso il <b>Locker / Punto di Ritiro</b> ed è in attesa di essere ritirata.</p>
        <p>Ti invitiamo a ritirarla al più presto (con un documento d&apos;identità e l&apos;eventuale PIN ricevuto dal corriere) per evitare il rientro automatico al mittente.</p>
        <div style="background:#f0fdfa;border:1px solid #99f6e4;padding:12px 14px;border-radius:4px;margin:16px 0;font-size:13px">
          <div><b>Corriere:</b> {escape(carrier_name)}</div>
          <div><b>Tracking:</b> <span style="font-family:monospace">{escape(tracking_number)}</span></div>
          {extra_ev}
        </div>
        <div style="margin:22px 0">
          <a href="{escape(track_url)}" style="display:inline-block;background:#0D9488;color:#fff;text-decoration:none;font-weight:700;padding:12px 20px;border-radius:4px">
            Vedi Dettagli Tracking →
          </a>
        </div>
        <p style="font-size:12px;color:#64748b;margin-bottom:0">
          Questa comunicazione è inviata da {escape(brand_name)}.
        </p>
      </div>
    </div>
    """


def _tpl_reseller_exception_alert(
    tracking_number: str,
    carrier_name: str,
    status_label: str,
    recipient_name: str,
    instructions_text: str = "",
) -> str:
    extra_block = (
        f"<div style='background:#eff6ff;border:1px solid #bfdbfe;padding:12px;margin:12px 0;font-size:13px'>"
        f"<b>Dettagli:</b><br/>{escape(instructions_text)}</div>"
        if instructions_text
        else "<p>Accedi alla <b>Control Tower</b> per gestire la segnalazione, riprogrammare il ritiro o contattare il corriere.</p>"
    )
    return f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;border:1px solid #e2e8f0;border-radius:4px;overflow:hidden">
      <div style="background:#0F172A;color:#fff;padding:16px 22px;border-left:4px solid #DC2626">
        <div style="font-size:16px;font-weight:800">Alert Control Tower · {escape(tracking_number)}</div>
      </div>
      <div style="padding:20px;color:#1e293b;font-size:14px;line-height:1.5">
        <p><b>Corriere:</b> {escape(carrier_name)}<br/>
        <b>Destinatario:</b> {escape(recipient_name)}<br/>
        <b>Stato:</b> {escape(status_label)}</p>
        {extra_block}
      </div>
    </div>
    """


# --- Pydantic Schemas ---

class ControlTowerPrefsInput(BaseModel):
    rules: Dict[str, str] = Field(default_factory=dict)
    custom_sender_name: Optional[str] = ""
    carrier_support_emails: Dict[str, str] = Field(default_factory=dict)
    stall_thresholds: Optional[Dict[str, float]] = None


class AlertUpdateInput(BaseModel):
    ticket_status: Optional[str] = None
    internal_note: Optional[str] = None


class SendCarrierInstructionsInput(BaseModel):
    to_email: EmailStr
    subject: Optional[str] = ""
    text: str
    cc_reseller: bool = True


class ReschedulePickupInput(BaseModel):
    pickup_date: str
    ready_time: str = "10:00"
    close_time: str = "18:00"
    remarks: Optional[str] = ""


class RecipientInstructionsInput(BaseModel):
    corrected_address: Optional[str] = ""
    corrected_postal_code: Optional[str] = ""
    corrected_city: Optional[str] = ""
    phone: Optional[str] = ""
    intercom_name: Optional[str] = ""
    preferred_date: Optional[str] = ""
    delivery_choice: str = "redeliver"
    notes: Optional[str] = ""


class OccasionalRegisterInput(BaseModel):
    password: str = Field(min_length=8, max_length=128)
    email: Optional[EmailStr] = None
    company_name: Optional[str] = ""
    phone: Optional[str] = ""


_sec = HTTPBearer(auto_error=False)


async def _get_user(creds: HTTPAuthorizationCredentials = Depends(_sec)) -> dict:
    if not creds:
        raise HTTPException(401, "Missing token")
    secret = os.environ.get("JWT_SECRET", "").strip()
    try:
        payload = pyjwt.decode(creds.credentials, secret, algorithms=["HS256"])
    except Exception:
        raise HTTPException(401, "Token non valido o scaduto")
    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0, "password": 0})
    if not user:
        raise HTTPException(401, "Utente non trovato")
    rid = user.get("reseller_id")
    if user.get("role") == "super_admin":
        user["packages"] = {"ship_core": True, "ecommerce_sync": True, "track_alert": True, "customs_tools": True, "agency_b2b": True}
    elif rid:
        res = await db.resellers.find_one({"id": rid}, {"_id": 0, "packages": 1, "features": 1})
        if res:
            user["packages"] = res.get("packages") or {}
            user["features"] = res.get("features") or {}
    return user


async def _reconcile_alerts_with_shipments(user: dict, ships: List[Dict[str, Any]]) -> None:
    if not ships:
        return

    ship_by_id = {s["id"]: s for s in ships}
    prefs_cache: Dict[Optional[str], Dict[str, Any]] = {}
    now_utc = datetime.now(timezone.utc)

    async def _get_thresholds(rid: Optional[str]) -> Dict[str, int]:
        if rid not in prefs_cache:
            prefs_cache[rid] = await _get_reseller_ct_prefs(rid)
        return prefs_cache[rid]["stall_thresholds"]

    # 1) Promozione semantica di sicurezza
    for s in ships:
        cur_st = (s.get("status") or "").lower()
        inferred = _infer_event_anomaly_status(cur_st, s.get("tracking_events") or [])
        if inferred:
            s["status"] = inferred
            await db.shipments.update_one({"id": s["id"]}, {"$set": {"status": inferred}})

    # 2) Chiude automaticamente gli alert di spedizioni consegnate o annullate
    terminal_ids = [s["id"] for s in ships if (s.get("status") or "").lower() in ("delivered", "cancelled")]
    if terminal_ids:
        await db.ct_alerts.update_many(
            {"shipment_id": {"$in": terminal_ids}, "ticket_status": {"$ne": "resolved"}},
            {"$set": {"ticket_status": "resolved", "resolved_reason": "terminal_auto", "updated_at": _now_iso()}},
        )

    # 3) Rivaluta gli alert di ritardo ('delay') e ritiro mancato ('pickup_missed') aperti
    open_timed_alerts = await db.ct_alerts.find(
        _tenant_query(user, {"status": {"$in": ["delay", "pickup_missed"]}, "ticket_status": {"$in": ["open", "in_progress"]}}),
        {"_id": 0, "id": 1, "shipment_id": 1, "status": 1},
    ).to_list(1000)

    timed_ids_to_clear: List[str] = []
    for ta in open_timed_alerts:
        sh = ship_by_id.get(ta.get("shipment_id"))
        if not sh:
            continue
        th = await _get_thresholds(sh.get("reseller_id"))
        if ta.get("status") == "pickup_missed":
            p_state = _evaluate_pickup_state(sh, now_utc, th)
            if p_state != "missed":
                timed_ids_to_clear.append(ta["id"])
        else:
            still_stalled = _is_shipment_stalled(
                (sh.get("status") or "").lower(),
                sh.get("tracking_events") or [],
                sh.get("created_at"),
                sh.get("estimated_delivery"),
                sender=sh.get("sender"),
                recipient=sh.get("recipient"),
                services=sh.get("services"),
                zone=sh.get("zone"),
                pickup=sh.get("pickup"),
                stall_thresholds=th,
            )
            if not still_stalled:
                timed_ids_to_clear.append(ta["id"])

    if timed_ids_to_clear:
        await db.ct_alerts.update_many(
            {"id": {"$in": timed_ids_to_clear}},
            {"$set": {"ticket_status": "resolved", "resolved_reason": "reconciled_auto", "updated_at": _now_iso()}},
        )

    # 4) Raccoglie tutte le spedizioni che meritano un alert: ALERT_STATUSES, pickup_missed oppure delay
    flagged: List[Tuple[Dict[str, Any], str]] = []
    for s in ships:
        st = (s.get("status") or "").lower()
        if st in ALERT_STATUSES:
            flagged.append((s, st))
            continue
        th = await _get_thresholds(s.get("reseller_id"))
        if _evaluate_pickup_state(s, now_utc, th) == "missed":
            flagged.append((s, "pickup_missed"))
            continue
        if _is_shipment_stalled(
            st,
            s.get("tracking_events") or [],
            s.get("created_at"),
            s.get("estimated_delivery"),
            sender=s.get("sender"),
            recipient=s.get("recipient"),
            services=s.get("services"),
            zone=s.get("zone"),
            pickup=s.get("pickup"),
            stall_thresholds=th,
        ):
            flagged.append((s, "delay"))

    if not flagged:
        return

    flagged_ids = [s["id"] for s, _ in flagged]
    existing_all = await db.ct_alerts.find(
        {"shipment_id": {"$in": flagged_ids}},
        {"_id": 0, "id": 1, "shipment_id": 1, "status": 1, "ticket_status": 1, "return_tracking_number": 1, "pickup_scheduled_date": 1},
    ).to_list(2000)

    by_sid: Dict[str, List[Dict[str, Any]]] = {}
    for a in existing_all:
        by_sid.setdefault(a["shipment_id"], []).append(a)

    to_insert: List[Dict[str, Any]] = []
    for s, alert_st in flagged:
        sid = s["id"]
        pk_date = ((s.get("pickup") or {}).get("scheduled_date") or "").strip() if alert_st == "pickup_missed" else None
        ret_trk = s.get("return_tracking_number") or _extract_return_tracking_from_events(
            s.get("tracking_events") or [], s.get("tracking_number", "")
        )
        if ret_trk and not s.get("return_tracking_number"):
            s["return_tracking_number"] = ret_trk
            await db.shipments.update_one({"id": sid}, {"$set": {"return_tracking_number": ret_trk}})

        alist = by_sid.get(sid) or []
        open_alert = next((a for a in alist if a.get("ticket_status") != "resolved"), None)
        if open_alert:
            patch: Dict[str, Any] = {}
            if open_alert.get("status") != alert_st:
                patch["status"] = alert_st
                patch["status_label"] = STATUS_LABELS_IT.get(alert_st, alert_st)
            if pk_date and open_alert.get("pickup_scheduled_date") != pk_date:
                patch["pickup_scheduled_date"] = pk_date
            if ret_trk and open_alert.get("return_tracking_number") != ret_trk:
                patch["return_tracking_number"] = ret_trk
            if patch:
                patch["updated_at"] = _now_iso()
                await db.ct_alerts.update_one({"id": open_alert["id"]}, {"$set": patch})
            continue

        if alert_st == "pickup_missed":
            already_resolved_same = any(
                a.get("ticket_status") == "resolved"
                and a.get("status") == "pickup_missed"
                and a.get("pickup_scheduled_date") == pk_date
                for a in alist
            )
        else:
            already_resolved_same = any(
                a.get("ticket_status") == "resolved" and a.get("status") == alert_st
                for a in alist
            )
        if already_resolved_same:
            continue

        token = await _ensure_public_track_token(s)
        rec = s.get("recipient") or {}
        now_ts = _now_iso()
        to_insert.append({
            "id": _new_id(),
            "shipment_id": sid,
            "reseller_id": s.get("reseller_id"),
            "user_id": s.get("user_id"),
            "tracking_number": (s.get("tracking_number") or "").strip(),
            "carrier_id": s.get("carrier_id", ""),
            "carrier_name": s.get("carrier_name", s.get("carrier_id", "")),
            "recipient_name": rec.get("company_name") or "",
            "recipient_email": rec.get("email") or "",
            "status": alert_st,
            "status_label": STATUS_LABELS_IT.get(alert_st, alert_st),
            "ticket_status": "open",
            "internal_note": "",
            "public_track_token": token,
            "pickup_scheduled_date": pk_date,
            "return_tracking_number": ret_trk or None,
            "return_shipment_id": s.get("return_shipment_id") or None,
            "created_at": now_ts,
            "updated_at": now_ts,
        })

    if to_insert:
        await db.ct_alerts.insert_many(to_insert)


# --- Endpoints Protetti (Reseller / Admin / Sub-Clienti abilitati) ---

@control_tower_router.get("/preferences")
async def get_ct_preferences(user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    prefs = await _get_reseller_ct_prefs(user.get("reseller_id"))
    if user.get("role") == "user":
        return {
            "rules": prefs["rules"],
            "custom_sender_name": prefs["custom_sender_name"],
            "carrier_support_emails": {},
            "stall_thresholds": prefs["stall_thresholds"],
        }
    return prefs


@control_tower_router.put("/preferences")
async def update_ct_preferences(inp: ControlTowerPrefsInput, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    _require_agency_role(user)
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Nessun reseller associato")
    existing = await _get_reseller_ct_prefs(rid)
    allowed_vals = {"reseller_only", "recipient_only", "both", "none"}
    clean_rules = {
        k: (v if v in allowed_vals else "reseller_only")
        for k, v in {**DEFAULT_NOTIFICATION_RULES, **(inp.rules or {})}.items()
    }
    # Il ritiro mancato riguarda il mittente/agenzia, non va mai notificato al destinatario
    if clean_rules.get("pickup_missed") not in ("reseller_only", "none"):
        clean_rules["pickup_missed"] = "reseller_only"
    clean_emails = {
        cid: (str((inp.carrier_support_emails or {}).get(cid) or "").strip().lower())
        for cid in DEFAULT_CARRIER_SUPPORT_EMAILS
    }
    clean_thresholds = (
        _normalize_stall_thresholds({**existing["stall_thresholds"], **inp.stall_thresholds})
        if isinstance(inp.stall_thresholds, dict)
        else existing["stall_thresholds"]
    )
    doc = {
        "rules": clean_rules,
        "custom_sender_name": (inp.custom_sender_name or "").strip(),
        "carrier_support_emails": clean_emails,
        "stall_thresholds": clean_thresholds,
    }
    await db.resellers.update_one({"id": rid}, {"$set": {"control_tower_prefs": doc}})
    return {"ok": True, **doc}


@control_tower_router.get("/summary")
async def ct_summary(user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    extra_ship: Dict[str, Any] = {"status": {"$nin": ["awaiting_payment", "failed", "dispatch_failed"]}}
    if user.get("role") == "user":
        extra_ship["source_channel"] = {"$ne": "imported"}
    q_ship = _tenant_query(user, extra_ship)
    ships = await db.shipments.find(
        q_ship,
        {
            "_id": 0, "id": 1, "reseller_id": 1, "user_id": 1,
            "user_company_name": 1, "created_by_role": 1, "source_channel": 1,
            "tracking_number": 1, "carrier_id": 1, "carrier_name": 1,
            "carrier_shipment_id": 1, "return_tracking_number": 1, "return_shipment_id": 1,
            "sender": 1, "recipient": 1, "services": 1, "zone": 1, "pickup": 1,
            "status": 1, "public_track_token": 1, "created_at": 1,
            "tracking_last_sync": 1, "estimated_delivery": 1, "tracking_events": 1,
        },
    ).to_list(3000)

    await _reconcile_alerts_with_shipments(user, ships)

    ship_meta = {s["id"]: s for s in ships}
    ship_by_trk = {
        re.sub(r"\s+", "", (s.get("tracking_number") or "").strip().upper()): s["id"]
        for s in ships
        if s.get("tracking_number")
    }

    sync_times = [s.get("tracking_last_sync") for s in ships if s.get("tracking_last_sync")]
    last_sync_at = max(sync_times) if sync_times else None
    if user.get("reseller_id") and user.get("role") != "user":
        res_sync = await db.resellers.find_one(
            {"id": user["reseller_id"]}, {"_id": 0, "control_tower_last_sync_at": 1}
        )
        res_ts = (res_sync or {}).get("control_tower_last_sync_at")
        if res_ts and (not last_sync_at or res_ts > last_sync_at):
            last_sync_at = res_ts

    q_alert = _tenant_query(user, {"ticket_status": {"$ne": "resolved"}})
    alerts = await db.ct_alerts.find(q_alert, {"_id": 0}).sort("updated_at", -1).to_list(500)

    now_utc = datetime.now(timezone.utc)
    today_rome = now_utc.astimezone(ROME_TZ).date()
    today_iso = today_rome.isoformat()

    role = user.get("role", "user")
    visible_alerts: List[Dict[str, Any]] = []
    for a in alerts:
        sm = ship_meta.get(a.get("shipment_id"))
        if role == "user" and not sm:
            continue
        if sm:
            a["estimated_delivery"] = sm.get("estimated_delivery")
            a["carrier_shipment_id"] = sm.get("carrier_shipment_id")
            a["macro_area"] = _compute_macro_area(sm)
            rec = sm.get("recipient") or {}
            snd = sm.get("sender") or {}
            a["recipient_country"] = (rec.get("country") or "IT").strip().upper()
            a["recipient_city"] = rec.get("city") or ""
            a["sender_name"] = snd.get("company_name") or ""
            a["sender_address"] = snd.get("address") or ""
            a["sender_city"] = snd.get("city") or ""
            a["sender_postal_code"] = snd.get("postal_code") or ""
            a["recent_holiday"] = _find_recent_holiday_for_ship(sm, today_rome)

            pk = sm.get("pickup") or {}
            if isinstance(pk, dict) and pk.get("scheduled_date"):
                a["pickup_scheduled_date"] = pk.get("scheduled_date")
                a["pickup_ready_time"] = pk.get("ready_time", "10:00")
                a["pickup_close_time"] = pk.get("close_time", "18:00")
                a["pickup_confirmation_code"] = pk.get("confirmation_code", "")
                a["pickup_remarks"] = pk.get("remarks", "")

            evs = sm.get("tracking_events") or []
            if evs:
                a["last_event_label"] = evs[0].get("label", "")
                a["last_event_ts"] = evs[0].get("ts", "")

            ret_trk = (
                a.get("return_tracking_number")
                or sm.get("return_tracking_number")
                or _extract_return_tracking_from_events(evs, sm.get("tracking_number", ""))
            )
            if ret_trk:
                a["return_tracking_number"] = ret_trk
                norm_ret = re.sub(r"\s+", "", ret_trk.strip().upper())
                a["return_shipment_id"] = a.get("return_shipment_id") or sm.get("return_shipment_id") or ship_by_trk.get(norm_ret)
            else:
                a["return_tracking_number"] = None
                a["return_shipment_id"] = sm.get("return_shipment_id") or None

            if a.get("status") == "ready_for_pickup":
                ref_ts = _parse_ts_utc(a.get("last_event_ts") or a.get("created_at"))
                if ref_ts:
                    a["days_waiting_pickup"] = max(0, (now_utc - ref_ts).days)
        else:
            a["macro_area"] = "IT"
            a["recent_holiday"] = None

        visible_alerts.append(_sanitize_alert_for_role(a, role))

    open_states = ("open", "in_progress")
    open_exceptions = sum(
        1 for a in visible_alerts
        if a.get("ticket_status") in open_states
        and a.get("status") not in ("in_customs", "delay", "ready_for_pickup", "pickup_missed")
    )
    pickup_missed_count = sum(
        1 for a in visible_alerts
        if a.get("ticket_status") in open_states and a.get("status") == "pickup_missed"
    )
    in_customs_count = sum(
        1 for a in visible_alerts
        if a.get("ticket_status") in open_states and a.get("status") == "in_customs"
    )
    ready_pickup_count = sum(
        1 for a in visible_alerts
        if a.get("status") == "ready_for_pickup"
    )
    delayed_count = sum(
        1 for a in visible_alerts
        if a.get("ticket_status") in open_states and a.get("status") == "delay"
    )
    waiting_count = sum(1 for a in visible_alerts if a.get("ticket_status") == "waiting_recipient")
    received_count = sum(1 for a in visible_alerts if a.get("ticket_status") == "instructions_received")

    # Costruzione Monitor Ritiri (stato ritiri mancati, oggi, effettuati, futuri)
    prefs_cache_p: Dict[Optional[str], Dict[str, Any]] = {}
    pickups_list: List[Dict[str, Any]] = []
    cutoff_completed = (today_rome - timedelta(days=14)).isoformat()

    for s in ships:
        rid_s = s.get("reseller_id")
        if rid_s not in prefs_cache_p:
            prefs_cache_p[rid_s] = await _get_reseller_ct_prefs(rid_s)
        p_state = _evaluate_pickup_state(s, now_utc, prefs_cache_p[rid_s]["stall_thresholds"])
        if not p_state:
            continue
        pk = s.get("pickup") or {}
        sched_d = (pk.get("scheduled_date") or "").strip()[:10]
        if p_state == "completed" and sched_d and sched_d < cutoff_completed:
            continue
        snd = s.get("sender") or {}
        rec = s.get("recipient") or {}
        picked_ts = _extract_picked_up_ts(s) if p_state == "completed" else None
        pickups_list.append({
            "shipment_id": s["id"],
            "tracking_number": (s.get("tracking_number") or "").strip(),
            "carrier_id": s.get("carrier_id", ""),
            "carrier_name": s.get("carrier_name", s.get("carrier_id", "")),
            "carrier_shipment_id": s.get("carrier_shipment_id"),
            "shipment_status": (s.get("status") or "created").lower(),
            "pickup_state": p_state,  # missed | today | upcoming | completed
            "scheduled_date": sched_d,
            "ready_time": pk.get("ready_time", "10:00"),
            "close_time": pk.get("close_time", "18:00"),
            "confirmation_code": pk.get("confirmation_code", ""),
            "remarks": pk.get("remarks", ""),
            "reschedule_count": int(pk.get("reschedule_count") or 0),
            "previous_scheduled_date": pk.get("previous_scheduled_date") or "",
            "sender_name": snd.get("company_name") or "",
            "sender_address": snd.get("address") or "",
            "sender_postal_code": snd.get("postal_code") or "",
            "sender_city": snd.get("city") or "",
            "sender_phone": snd.get("phone") or "",
            "recipient_name": rec.get("company_name") or "",
            "recipient_city": rec.get("city") or "",
            "client_name": (s.get("user_company_name") or "") if (role != "user" and s.get("created_by_role") == "user") else "",
            "picked_up_at": picked_ts,
        })

    order_rank = {"missed": 0, "today": 1, "upcoming": 2, "completed": 3}
    pickups_list.sort(key=lambda x: (order_rank.get(x["pickup_state"], 9), x["scheduled_date"] or ""))

    pickups_summary = {
        "missed": sum(1 for p in pickups_list if p["pickup_state"] == "missed"),
        "today": sum(1 for p in pickups_list if p["pickup_state"] == "today"),
        "upcoming": sum(1 for p in pickups_list if p["pickup_state"] == "upcoming"),
        "completed": sum(1 for p in pickups_list if p["pickup_state"] == "completed"),
        "completed_today": sum(
            1 for p in pickups_list
            if p["pickup_state"] == "completed"
            and ((p.get("picked_up_at") or "").startswith(today_iso) or p.get("scheduled_date") == today_iso)
        ),
        "total": len(pickups_list),
    }

    holiday_notices = _build_holiday_notices_for_shipments(ships)

    return {
        "last_sync_at": last_sync_at,
        "holiday_notices": holiday_notices,
        "kpis": {
            "open_exceptions": open_exceptions,
            "pickup_missed": pickup_missed_count,
            "in_customs": in_customs_count,
            "ready_for_pickup": ready_pickup_count,
            "delayed": delayed_count,
            "waiting_recipient": waiting_count,
            "instructions_received": received_count,
            "badge_count": open_exceptions + pickup_missed_count + in_customs_count + ready_pickup_count + delayed_count + received_count,
        },
        "alerts": visible_alerts,
        "pickups_summary": pickups_summary,
        "pickups": pickups_list,
    }


@control_tower_router.post("/shipments/{sid}/reschedule-pickup")
async def reschedule_shipment_pickup(sid: str, inp: ReschedulePickupInput, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    s = await db.shipments.find_one(
        _tenant_query(user, {"id": sid}),
        {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0},
    )
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    if s.get("source_channel") == "imported":
        raise HTTPException(400, "Impossibile riprogrammare un ritiro per una spedizione importata da sistema esterno")
    if (s.get("status") or "").lower() != "created":
        raise HTTPException(400, "La spedizione risulta già ritirata o chiusa: non è possibile riprogrammare il ritiro")

    pk_date = (inp.pickup_date or "").strip()[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", pk_date):
        raise HTTPException(400, "Data di ritiro non valida (formato atteso YYYY-MM-DD)")

    ready_time = (inp.ready_time or "10:00").strip()
    close_time = (inp.close_time or "18:00").strip()
    remarks = (inp.remarks or "").strip()

    old_pk = s.get("pickup") if isinstance(s.get("pickup"), dict) else {}
    cid = (s.get("carrier_id") or "").lower()
    provider = get_provider(cid)
    demo_mode = os.environ.get("DEMO_MODE", "false").strip().lower() in ("1", "true", "yes")
    cvals = await _resolve_tracking_carrier_values(s.get("reseller_id"), cid)

    # 1) Prova ad annullare il vecchio ritiro se attivo (non bloccante se già scaduto lato corriere)
    if (
        not demo_mode
        and provider
        and s.get("is_live")
        and provider.is_configured()
        and old_pk.get("status") == "scheduled"
        and old_pk.get("confirmation_code")
    ):
        try:
            cp_kwargs: Dict[str, Any] = {
                "account_number": s.get("carrier_code_used", ""),
                "confirmation_code": old_pk.get("confirmation_code", ""),
                "scheduled_date": old_pk.get("scheduled_date", ""),
                "location": old_pk.get("location", ""),
            }
            if cid in ("dhl", "brt", "poste"):
                cp_kwargs["carrier_values"] = cvals
            await provider.cancel_pickup(**cp_kwargs)
        except Exception as e:
            logger.info("Cancel previous expired pickup skipped (%s): %s", s.get("tracking_number"), e)

    # 2) Prenota il nuovo ritiro presso il corriere
    total_weight = sum(float(p.get("weight", 1)) for p in (s.get("parcels") or []))
    pkg_count = len(s.get("parcels") or []) or 1

    if not demo_mode and provider and s.get("is_live") and provider.is_configured():
        try:
            pk_kwargs: Dict[str, Any] = {
                "account_number": s.get("carrier_code_used", ""),
                "sender": s.get("sender") or {},
                "recipient_country": (s.get("recipient") or {}).get("country", "IT"),
                "tracking_number": s.get("tracking_number", ""),
                "package_count": pkg_count,
                "total_weight": total_weight,
                "pickup_date": pk_date,
                "ready_time": ready_time,
                "close_time": close_time,
                "remarks": remarks,
            }
            if cid in ("dhl", "brt", "poste"):
                pk_kwargs["carrier_values"] = cvals
            pk_res = await provider.schedule_pickup(**pk_kwargs)
            conf_code = pk_res["confirmation_code"]
            pk_loc = pk_res.get("location", "")
        except Exception as e:
            raise HTTPException(502, str(e))
    else:
        conf_code = f"PK{random.randint(100000, 999999)}"
        pk_loc = ""

    now_ts = _now_iso()
    new_pickup_doc = {
        "status": "scheduled",
        "confirmation_code": conf_code,
        "location": pk_loc,
        "scheduled_date": pk_date,
        "ready_time": ready_time,
        "close_time": close_time,
        "remarks": remarks,
        "previous_scheduled_date": old_pk.get("scheduled_date") or "",
        "reschedule_count": int(old_pk.get("reschedule_count") or 0) + 1,
        "created_at": now_ts,
    }

    ev = {
        "ts": now_ts,
        "code": "pickup_rescheduled",
        "label": f"Ritiro riprogrammato per il {pk_date} ({ready_time}-{close_time}) · Cod. {conf_code}",
        "location": (s.get("sender") or {}).get("city", ""),
    }
    await db.shipments.update_one(
        {"id": sid},
        {"$set": {"pickup": new_pickup_doc}, "$push": {"tracking_events": ev}},
    )
    await db.ct_alerts.update_many(
        {"shipment_id": sid, "status": "pickup_missed", "ticket_status": {"$ne": "resolved"}},
        {"$set": {"ticket_status": "resolved", "resolved_reason": "pickup_rescheduled", "updated_at": now_ts}},
    )
    return {"ok": True, "pickup": new_pickup_doc}


@control_tower_router.get("/alerts")
async def list_ct_alerts(status: Optional[str] = None, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    extra: Dict[str, Any] = {}
    if status and status != "all":
        extra["ticket_status"] = status
    rows = await db.ct_alerts.find(_tenant_query(user, extra), {"_id": 0}).sort("updated_at", -1).to_list(500)
    role = user.get("role", "user")
    return [_sanitize_alert_for_role(a, role) for a in rows]


@control_tower_router.patch("/alerts/{aid}")
async def update_ct_alert(aid: str, inp: AlertUpdateInput, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    q = _tenant_query(user, {"id": aid})
    alert = await db.ct_alerts.find_one(q)
    if not alert:
        raise HTTPException(404, "Anomalia non trovata")

    updates: Dict[str, Any] = {"updated_at": _now_iso()}
    if inp.ticket_status:
        if inp.ticket_status not in ("open", "in_progress", "waiting_recipient", "instructions_received", "resolved"):
            raise HTTPException(400, "Stato ticket non valido")
        updates["ticket_status"] = inp.ticket_status
    if inp.internal_note is not None and user.get("role") != "user":
        updates["internal_note"] = inp.internal_note.strip()

    await db.ct_alerts.update_one({"id": aid}, {"$set": updates})
    doc = await db.ct_alerts.find_one({"id": aid}, {"_id": 0})
    return _sanitize_alert_for_role(doc, user.get("role", "user"))


@control_tower_router.post("/alerts/{aid}/notify-recipient")
async def notify_recipient_for_alert(aid: str, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    alert = await db.ct_alerts.find_one(_tenant_query(user, {"id": aid}))
    if not alert:
        raise HTTPException(404, "Anomalia non trovata")

    ship = await db.shipments.find_one({"id": alert["shipment_id"]}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    if not ship:
        raise HTTPException(404, "Spedizione associata non trovata")

    rec_email = ((ship.get("recipient") or {}).get("email") or "").strip()
    if not rec_email:
        raise HTTPException(400, "Email del destinatario non presente su questa spedizione")

    token = await _ensure_public_track_token(ship)
    prefs = await _get_reseller_ct_prefs(ship.get("reseller_id"))
    brand = prefs["custom_sender_name"]
    track_url = f"{FRONTEND_URL.rstrip('/')}/track/{token}"
    st_label = STATUS_LABELS_IT.get(alert.get("status", "exception"), alert.get("status", "Anomalia"))

    await send_email(
        to=rec_email,
        subject=f"{brand} · Azione richiesta per la consegna {ship.get('tracking_number', '')}",
        html=_tpl_recipient_tracking_email(
            brand_name=brand,
            tracking_number=ship.get("tracking_number", ""),
            carrier_name=ship.get("carrier_name", ""),
            status_label=st_label,
            track_url=track_url,
            is_exception=True,
            recipient_name=(ship.get("recipient") or {}).get("company_name", ""),
        ),
    )

    await db.ct_alerts.update_one(
        {"id": aid},
        {"$set": {"ticket_status": "waiting_recipient", "recipient_notified_at": _now_iso(), "updated_at": _now_iso()}},
    )
    return {"ok": True, "track_url": track_url, "sent_to": rec_email}


@control_tower_router.post("/alerts/{aid}/remind-pickup")
async def remind_recipient_pickup(aid: str, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    alert = await db.ct_alerts.find_one(_tenant_query(user, {"id": aid}))
    if not alert:
        raise HTTPException(404, "Segnalazione non trovata")

    ship = await db.shipments.find_one({"id": alert["shipment_id"]}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    if not ship:
        raise HTTPException(404, "Spedizione associata non trovata")

    rec_email = ((ship.get("recipient") or {}).get("email") or "").strip()
    if not rec_email:
        raise HTTPException(400, "Email del destinatario non presente su questa spedizione")

    token = await _ensure_public_track_token(ship)
    prefs = await _get_reseller_ct_prefs(ship.get("reseller_id"))
    brand = prefs["custom_sender_name"]
    track_url = f"{FRONTEND_URL.rstrip('/')}/track/{token}"
    evs = ship.get("tracking_events") or []
    last_lbl = evs[0].get("label", "") if evs else ""

    await send_email(
        to=rec_email,
        subject=f"{brand} · Promemoria ritiro pacco {ship.get('tracking_number', '')}",
        html=_tpl_recipient_pickup_reminder(
            brand_name=brand,
            tracking_number=ship.get("tracking_number", ""),
            carrier_name=ship.get("carrier_name", ""),
            track_url=track_url,
            recipient_name=(ship.get("recipient") or {}).get("company_name", ""),
            last_event_label=last_lbl,
        ),
    )

    now_ts = _now_iso()
    await db.ct_alerts.update_one(
        {"id": aid},
        {
            "$set": {"pickup_reminder_sent_at": now_ts, "updated_at": now_ts},
            "$inc": {"pickup_reminder_count": 1},
        },
    )
    return {"ok": True, "sent_to": rec_email, "track_url": track_url}


@control_tower_router.post("/alerts/{aid}/monitor-return")
async def monitor_return_shipment(aid: str, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    _require_agency_role(user)
    alert = await db.ct_alerts.find_one(_tenant_query(user, {"id": aid}))
    if not alert:
        raise HTTPException(404, "Anomalia non trovata")

    parent = await db.shipments.find_one({"id": alert["shipment_id"]}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    if not parent:
        raise HTTPException(404, "Spedizione originale non trovata")

    ret_trk = (
        alert.get("return_tracking_number")
        or parent.get("return_tracking_number")
        or _extract_return_tracking_from_events(parent.get("tracking_events") or [], parent.get("tracking_number", ""))
    )
    if not ret_trk:
        raise HTTPException(400, "Nessun codice di reso rilevato dal corriere per questa spedizione")

    clean_ret = re.sub(r"\s+", "", ret_trk.strip().upper())
    rid = parent.get("reseller_id")
    existing = await db.shipments.find_one(
        {"reseller_id": rid, "tracking_number": {"$regex": f"^{re.escape(clean_ret)}$", "$options": "i"}},
        {"_id": 0, "id": 1, "tracking_number": 1},
    )
    if existing:
        await db.shipments.update_one({"id": parent["id"]}, {"$set": {"return_shipment_id": existing["id"], "return_tracking_number": clean_ret}})
        await db.ct_alerts.update_one({"id": aid}, {"$set": {"return_shipment_id": existing["id"], "return_tracking_number": clean_ret, "updated_at": _now_iso()}})
        return {"ok": True, "return_shipment_id": existing["id"], "tracking_number": existing["tracking_number"], "already_existed": True}

    now_ts = _now_iso()
    new_sid = _new_id()
    orig_sender = parent.get("sender") or {}
    orig_recipient = parent.get("recipient") or {}

    return_ship = {
        "id": new_sid,
        "source_channel": "imported",
        "direction": "return",
        "parent_shipment_id": parent["id"],
        "parent_tracking_number": parent.get("tracking_number", ""),
        "external_reference": f"RESO {parent.get('tracking_number', '')}".strip(),
        "user_id": parent.get("user_id") or user["id"],
        "user_company_name": parent.get("user_company_name") or user.get("company_name", ""),
        "created_by_role": parent.get("created_by_role") or user.get("role", "reseller_admin"),
        "reseller_id": rid,
        "on_master_codes": True,
        "contract_owner": "external",
        "carrier_code_used": "RETURN_LINKED",
        "applied_fee": 0.0,
        "is_live": True,
        "requires_manifest_close": False,
        "tracking_number": clean_ret,
        "carrier_id": parent.get("carrier_id", ""),
        "carrier_name": parent.get("carrier_name", ""),
        "service_type": "RETURN",
        "sender": orig_recipient,
        "recipient": orig_sender,
        "shipment_category": "goods",
        "parcel_type": parent.get("parcel_type", "pacco"),
        "parcels": parent.get("parcels") or [{"length": 30, "width": 20, "height": 15, "weight": 1.0}],
        "goods_description": f"Reso al mittente (rif. {parent.get('tracking_number', '')})",
        "billed_weight": parent.get("billed_weight", 1.0),
        "zone": parent.get("zone", "NAZ"),
        "carrier_cost": 0.0,
        "reseller_cost": 0.0,
        "cost": 0.0,
        "price": 0.0,
        "status": "in_transit",
        "tracking_events": [
            {
                "ts": now_ts,
                "code": "return_linked",
                "label": f"Spedizione di reso collegata a {parent.get('tracking_number', '')}",
                "location": orig_recipient.get("city", ""),
            }
        ],
        "created_at": now_ts,
    }

    cid = return_ship["carrier_id"]
    provider = get_provider(cid)
    if provider and provider.is_configured():
        try:
            cvals = await _resolve_tracking_carrier_values(rid, cid)
            sig = inspect.signature(provider.track_shipment)
            live = (
                await provider.track_shipment(clean_ret, carrier_values=cvals)
                if "carrier_values" in sig.parameters
                else await provider.track_shipment(clean_ret)
            )
            if live:
                return_ship["status"] = (live.get("status") or "in_transit").lower()
                return_ship["tracking_last_sync"] = _now_iso()
                if live.get("events"):
                    return_ship["tracking_events"] = live["events"]
                if live.get("estimated_delivery"):
                    return_ship["estimated_delivery"] = live["estimated_delivery"]
                if live.get("actual_delivery"):
                    return_ship["actual_delivery"] = live["actual_delivery"]
                if live.get("signed_by"):
                    return_ship["signed_by"] = live["signed_by"]
                if live.get("carrier_shipment_id"):
                    return_ship["carrier_shipment_id"] = live["carrier_shipment_id"]
        except Exception as e:
            logger.info("Initial sync on return shipment %s skipped: %s", clean_ret, e)

    await db.shipments.insert_one(return_ship)
    await db.shipments.update_one(
        {"id": parent["id"]},
        {"$set": {"return_shipment_id": new_sid, "return_tracking_number": clean_ret}},
    )
    await db.ct_alerts.update_one(
        {"id": aid},
        {"$set": {"return_shipment_id": new_sid, "return_tracking_number": clean_ret, "updated_at": _now_iso()}},
    )
    return {
        "ok": True,
        "return_shipment_id": new_sid,
        "tracking_number": clean_ret,
        "status": return_ship["status"],
        "already_existed": False,
    }


@control_tower_router.get("/alerts/{aid}/carrier-instructions")
async def get_carrier_instructions_text(aid: str, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    _require_agency_role(user)
    alert = await db.ct_alerts.find_one(_tenant_query(user, {"id": aid}), {"_id": 0})
    if not alert:
        raise HTTPException(404, "Anomalia non trovata")

    ship = await db.shipments.find_one({"id": alert["shipment_id"]}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    rec = (ship or {}).get("recipient") or {}
    snd = (ship or {}).get("sender") or {}
    pk = (ship or {}).get("pickup") or {}
    ins = alert.get("recipient_instructions") or {}

    tn = alert.get("tracking_number", "")
    cname = alert.get("carrier_name", "")
    cid = (alert.get("carrier_id") or "").lower()
    prefs = await _get_reseller_ct_prefs(alert.get("reseller_id"))
    support_email = (prefs.get("carrier_support_emails") or {}).get(cid, "")

    if alert.get("status") == "pickup_missed":
        subject = f"Sollecito ritiro mancato — Tracking {tn} ({cname})"
        lines = [
            f"OGGETTO: {subject}",
            "",
            "Buongiorno,",
            f"con riferimento alla spedizione {tn} ({cname}), segnaliamo che il ritiro prenotato non risulta effettuato:",
            f"- Codice ritiro: {pk.get('confirmation_code') or 'N/D'}",
            f"- Data e fascia prenotata: {pk.get('scheduled_date') or 'N/D'} ({pk.get('ready_time', '10:00')} - {pk.get('close_time', '18:00')})",
            f"- Indirizzo di ritiro (Mittente): {snd.get('company_name', '')} — {snd.get('address', '')}, {snd.get('postal_code', '')} {snd.get('city', '')}",
        ]
        if snd.get("phone"):
            lines.append(f"- Telefono mittente: {snd['phone']}")
        if pk.get("remarks"):
            lines.append(f"- Note ritiro: {pk['remarks']}")
        lines.extend([
            "",
            "Vi preghiamo di confermare il recupero urgente del ritiro al primo passaggio utile.",
            "",
            f"Cordiali saluti,\n{prefs.get('custom_sender_name') or 'Servizio Spedizioni'}",
        ])
        return {
            "text": "\n".join(lines),
            "subject": subject,
            "carrier_support_email": support_email,
        }

    subject = f"Istruzioni svincolo / aggiornamento consegna — Tracking {tn} ({cname})"
    lines = [
        f"OGGETTO: {subject}",
        "",
        "Buongiorno,",
        f"con riferimento alla spedizione {tn} ({cname})",
        f"Mittente: {snd.get('company_name', '')} ({snd.get('city', '')})",
        f"Destinatario: {rec.get('company_name', '')} — {rec.get('address', '')}, {rec.get('postal_code', '')} {rec.get('city', '')}",
        "",
    ]
    if ins:
        lines.append("Si trasmettono le nuove istruzioni confermate dal destinatario:")
        if ins.get("delivery_choice"):
            lines.append(f"- Azione richiesta: {ins['delivery_choice']}")
        if ins.get("corrected_address"):
            lines.append(f"- Nuovo indirizzo: {ins['corrected_address']}, {ins.get('corrected_postal_code', '')} {ins.get('corrected_city', '')}")
        if ins.get("phone"):
            lines.append(f"- Telefono destinatario: {ins['phone']}")
        if ins.get("intercom_name"):
            lines.append(f"- Citofono / Presso: {ins['intercom_name']}")
        if ins.get("preferred_date"):
            lines.append(f"- Data riconsegna preferita: {ins['preferred_date']}")
        if ins.get("notes"):
            lines.append(f"- Note aggiuntive: {ins['notes']}")
    else:
        lines.append("Si prega di procedere con un nuovo tentativo di consegna / verifica giacenza.")
    lines.append("")
    lines.append(f"Cordiali saluti,\n{prefs.get('custom_sender_name') or 'Servizio Spedizioni'}")

    return {
        "text": "\n".join(lines),
        "subject": subject,
        "carrier_support_email": support_email,
    }


@control_tower_router.post("/alerts/{aid}/send-carrier-instructions")
async def send_carrier_instructions_email(aid: str, inp: SendCarrierInstructionsInput, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    _require_agency_role(user)
    alert = await db.ct_alerts.find_one(_tenant_query(user, {"id": aid}))
    if not alert:
        raise HTTPException(404, "Anomalia non trovata")

    body_text = (inp.text or "").strip()
    if not body_text:
        raise HTTPException(400, "Il testo della comunicazione non può essere vuoto")

    tn = alert.get("tracking_number", "")
    cname = alert.get("carrier_name", "")
    subj = (inp.subject or "").strip() or f"Istruzioni svincolo / verifica spedizione {tn} ({cname})"
    html_body = (
        '<div style="font-family:Inter,Arial,sans-serif;max-width:600px;margin:0 auto;color:#1e293b;font-size:14px;line-height:1.55">'
        f'<div style="white-space:pre-line">{escape(body_text)}</div>'
        '</div>'
    )

    to_norm = str(inp.to_email).strip().lower()
    await send_email(to=to_norm, subject=subj, html=html_body)

    if inp.cc_reseller and alert.get("reseller_id"):
        try:
            res_email = (await get_reseller_notification_email(alert["reseller_id"]) or "").strip().lower()
            if res_email and res_email != to_norm:
                copy_html = (
                    f'<div style="font-family:Inter,Arial,sans-serif;max-width:600px;margin:0 auto;color:#1e293b;font-size:13px">'
                    f'<div style="background:#f1f5f9;border:1px solid #cbd5e1;padding:10px 12px;margin-bottom:14px">'
                    f'<b>Copia email inviata al corriere</b> ({escape(to_norm)})</div>'
                    f'<div style="white-space:pre-line">{escape(body_text)}</div></div>'
                )
                await send_email(to=res_email, subject=f"[Copia] {subj}", html=copy_html)
        except Exception:
            pass

    now_ts = _now_iso()
    updates: Dict[str, Any] = {
        "carrier_notified_at": now_ts,
        "carrier_notified_to": to_norm,
        "updated_at": now_ts,
    }
    if alert.get("ticket_status") in ("open", "instructions_received"):
        updates["ticket_status"] = "in_progress"
    await db.ct_alerts.update_one({"id": aid}, {"$set": updates})
    return {"ok": True, "sent_to": to_norm}


async def _create_alert_and_notify(
    *,
    ship: dict,
    alert_status: str,
    prefs_cache: Dict[str, Dict[str, Any]],
    return_tracking_number: Optional[str] = None,
) -> int:
    pk_date = ((ship.get("pickup") or {}).get("scheduled_date") or "").strip() if alert_status == "pickup_missed" else None
    existing = await db.ct_alerts.find_one({"shipment_id": ship["id"], "ticket_status": {"$ne": "resolved"}})
    if existing:
        patch: Dict[str, Any] = {}
        if existing.get("status") != alert_status:
            patch["status"] = alert_status
            patch["status_label"] = STATUS_LABELS_IT.get(alert_status, alert_status)
        if pk_date and existing.get("pickup_scheduled_date") != pk_date:
            patch["pickup_scheduled_date"] = pk_date
        if return_tracking_number and existing.get("return_tracking_number") != return_tracking_number:
            patch["return_tracking_number"] = return_tracking_number
        if patch:
            patch["updated_at"] = _now_iso()
            await db.ct_alerts.update_one({"id": existing["id"]}, {"$set": patch})
        return 0

    token = await _ensure_public_track_token(ship)
    tn = ship.get("tracking_number", "")
    cid = ship.get("carrier_id", "")
    cname = ship.get("carrier_name", cid)
    rec = ship.get("recipient") or {}
    snd = ship.get("sender") or {}
    pk = ship.get("pickup") or {}

    alert_doc = {
        "id": _new_id(),
        "shipment_id": ship["id"],
        "reseller_id": ship.get("reseller_id"),
        "user_id": ship.get("user_id"),
        "tracking_number": tn,
        "carrier_id": cid,
        "carrier_name": cname,
        "recipient_name": rec.get("company_name") or "",
        "recipient_email": rec.get("email") or "",
        "status": alert_status,
        "status_label": STATUS_LABELS_IT.get(alert_status, alert_status),
        "ticket_status": "open",
        "internal_note": "",
        "public_track_token": token,
        "pickup_scheduled_date": pk_date,
        "return_tracking_number": return_tracking_number or ship.get("return_tracking_number") or None,
        "return_shipment_id": ship.get("return_shipment_id") or None,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }
    await db.ct_alerts.insert_one(alert_doc)

    rid = ship.get("reseller_id")
    if rid not in prefs_cache:
        prefs_cache[rid] = await _get_reseller_ct_prefs(rid)
    prefs = prefs_cache[rid]

    if alert_status == "pickup_missed":
        rule_key = "pickup_missed"
    elif alert_status == "in_customs":
        rule_key = "in_customs"
    elif alert_status == "ready_for_pickup":
        rule_key = "ready_for_pickup"
    elif alert_status == "delay":
        rule_key = "delay"
    else:
        rule_key = "exception"
    rule = prefs["rules"].get(rule_key, "reseller_only")

    if rule in ("reseller_only", "both") and rid:
        try:
            res_to = await get_reseller_notification_email(rid)
            if res_to:
                extra_txt = ""
                if alert_status == "pickup_missed":
                    extra_txt = (
                        f"Ritiro previsto: {pk.get('scheduled_date', '')} ({pk.get('ready_time', '10:00')}-{pk.get('close_time', '18:00')}) · "
                        f"Mittente: {snd.get('company_name', '')} ({snd.get('city', '')}) · Cod. {pk.get('confirmation_code', 'N/D')}"
                    )
                await send_email(
                    to=res_to,
                    subject=f"⚠️ Control Tower · {alert_doc['status_label']} · {tn} ({cname})",
                    html=_tpl_reseller_exception_alert(
                        tn, cname, alert_doc["status_label"], alert_doc["recipient_name"],
                        instructions_text=extra_txt,
                    ),
                )
        except Exception:
            pass
    if alert_status != "pickup_missed" and rule in ("recipient_only", "both") and alert_doc["recipient_email"]:
        try:
            track_url = f"{FRONTEND_URL.rstrip('/')}/track/{token}"
            if alert_status == "ready_for_pickup":
                await send_email(
                    to=alert_doc["recipient_email"],
                    subject=f"{prefs['custom_sender_name']} · Pacco pronto per il ritiro {tn}",
                    html=_tpl_recipient_pickup_reminder(
                        prefs["custom_sender_name"], tn, cname, track_url, alert_doc["recipient_name"]
                    ),
                )
            else:
                await send_email(
                    to=alert_doc["recipient_email"],
                    subject=f"{prefs['custom_sender_name']} · Aggiornamento consegna {tn}",
                    html=_tpl_recipient_tracking_email(
                        prefs["custom_sender_name"], tn, cname,
                        alert_doc["status_label"], track_url, alert_status not in ("delay", "return_to_sender"),
                        alert_doc["recipient_name"],
                    ),
                )
        except Exception:
            pass
    return 1


@control_tower_router.post("/sync")
async def sync_active_shipments(user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    demo_mode = os.environ.get("DEMO_MODE", "false").strip().lower() in ("1", "true", "yes")
    if demo_mode:
        return {"ok": True, "synced": 0, "new_alerts": 0, "last_sync_at": _now_iso(), "note": "DEMO_MODE attivo"}

    extra_q: Dict[str, Any] = {"status": {"$nin": list(TERMINAL_STATUSES)}}
    if user.get("role") == "user":
        extra_q["source_channel"] = {"$ne": "imported"}
    q = _tenant_query(user, extra_q)
    ships = await db.shipments.find(q, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0}).to_list(300)

    master_doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0}) or {}
    master_carriers = master_doc.get("carriers") or {}
    reseller_cache: Dict[str, Dict[str, Any]] = {}
    prefs_cache: Dict[str, Dict[str, Any]] = {}
    sem = asyncio.Semaphore(10)
    now_utc = datetime.now(timezone.utc)

    async def _sync_one(s: dict) -> Dict[str, int]:
        cid = s.get("carrier_id", "")
        tn = (s.get("tracking_number") or "").strip()
        if not cid or not tn:
            return {"synced": 0, "new_alerts": 0}
        provider = get_provider(cid)
        if not provider or not provider.is_configured():
            return {"synced": 0, "new_alerts": 0}

        cvals = await _resolve_tracking_carrier_values(
            s.get("reseller_id"), cid, master_carriers, reseller_cache
        )
        sig = inspect.signature(provider.track_shipment)

        async with sem:
            try:
                if "carrier_values" in sig.parameters:
                    live = await provider.track_shipment(tn, carrier_values=cvals)
                else:
                    live = await provider.track_shipment(tn)
            except Exception as e:
                logger.warning("Control tower sync error (%s/%s): %s", cid, tn, e)
                return {"synced": 0, "new_alerts": 0}

        if not live:
            return {"synced": 0, "new_alerts": 0}

        new_events = live.get("events") or s.get("tracking_events") or []
        new_status = (live.get("status") or s.get("status") or "in_transit").lower()
        inferred_anomaly = _infer_event_anomaly_status(new_status, new_events)
        if inferred_anomaly:
            new_status = inferred_anomaly

        new_est = live.get("estimated_delivery") or s.get("estimated_delivery")
        ret_trk = live.get("return_tracking_number") or _extract_return_tracking_from_events(new_events, tn)

        updates: Dict[str, Any] = {"status": new_status, "tracking_last_sync": _now_iso()}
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
        if ret_trk:
            updates["return_tracking_number"] = ret_trk
        await db.shipments.update_one({"id": s["id"]}, {"$set": updates})
        s["status"] = new_status

        if new_status == "delivered":
            await db.ct_alerts.update_many(
                {"shipment_id": s["id"], "ticket_status": {"$ne": "resolved"}},
                {"$set": {"ticket_status": "resolved", "resolved_reason": "delivered_auto", "updated_at": _now_iso()}},
            )
            return {"synced": 1, "new_alerts": 0}

        rid = s.get("reseller_id")
        if rid not in prefs_cache:
            prefs_cache[rid] = await _get_reseller_ct_prefs(rid)
        stall_th = prefs_cache[rid].get("stall_thresholds")

        # Se la spedizione è partita, chiude eventuale alert pickup_missed precedente
        if new_status != "created":
            await db.ct_alerts.update_many(
                {"shipment_id": s["id"], "status": "pickup_missed", "ticket_status": {"$ne": "resolved"}},
                {"$set": {"ticket_status": "resolved", "resolved_reason": "pickup_completed", "updated_at": _now_iso()}},
            )

        created_alert = 0
        if new_status in ALERT_STATUSES:
            created_alert = await _create_alert_and_notify(
                ship=s,
                alert_status=new_status,
                prefs_cache=prefs_cache,
                return_tracking_number=ret_trk,
            )
        elif _evaluate_pickup_state(s, now_utc, stall_th) == "missed":
            created_alert = await _create_alert_and_notify(
                ship=s,
                alert_status="pickup_missed",
                prefs_cache=prefs_cache,
            )
        elif _is_shipment_stalled(
            new_status, new_events, s.get("created_at"), new_est,
            sender=s.get("sender"),
            recipient=s.get("recipient"),
            services=s.get("services"),
            zone=s.get("zone"),
            pickup=s.get("pickup"),
            stall_thresholds=stall_th,
        ):
            created_alert = await _create_alert_and_notify(
                ship=s, alert_status="delay", prefs_cache=prefs_cache
            )
        else:
            await db.ct_alerts.update_many(
                {"shipment_id": s["id"], "status": "delay", "ticket_status": {"$ne": "resolved"}},
                {"$set": {"ticket_status": "resolved", "resolved_reason": "movement_resumed", "updated_at": _now_iso()}},
            )

        return {"synced": 1, "new_alerts": created_alert}

    results = await asyncio.gather(*(_sync_one(s) for s in ships))
    synced = sum(r["synced"] for r in results)
    new_alerts = sum(r["new_alerts"] for r in results)

    sync_ts = _now_iso()
    if user.get("reseller_id") and user.get("role") != "user":
        await db.resellers.update_one(
            {"id": user["reseller_id"]},
            {"$set": {"control_tower_last_sync_at": sync_ts}},
        )

    return {"ok": True, "synced": synced, "new_alerts": new_alerts, "checked": len(ships), "last_sync_at": sync_ts}


@control_tower_router.get("/shipments/{sid}/pod")
async def download_shipment_pod(sid: str, force: bool = False, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    if user.get("role") == "user":
        pkgs = user.get("packages") or {}
        feats = user.get("features") or {}
        has_ship = pkgs.get("ship_core") is not False and feats.get("shipment_creation") is not False
        has_b2b = bool(pkgs.get("agency_b2b") or feats.get("sub_clients"))
        if not (has_ship and has_b2b):
            raise HTTPException(
                403,
                "Il download POD per i sub-clienti richiede Ship Core, Agency B2B2B e Control Tower attivi sull'agenzia.",
            )

    s = await db.shipments.find_one(
        _tenant_query(user, {"id": sid}),
        {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0},
    )
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    if s.get("status") != "delivered":
        raise HTTPException(400, "La prova di consegna (POD) è disponibile solo per spedizioni consegnate")

    cid = (s.get("carrier_id") or "").lower()
    tn = (s.get("tracking_number") or sid[:8]).strip()
    is_official_carrier = cid in OFFICIAL_POD_CARRIERS
    short_name = POD_CARRIER_SHORT.get(cid, (s.get("carrier_name") or cid or "Corriere").strip())
    filename = (
        f"POD-ufficiale-{short_name}-{tn}.pdf"
        if is_official_carrier
        else f"Attestazione-POD-{short_name}-{tn}.pdf"
    )

    if not force:
        cached = await db.shipment_pods.find_one({"shipment_id": sid}, {"_id": 0})
        if cached and cached.get("pdf_base64"):
            pdf_bytes = base64.b64decode(re.sub(r"\s+", "", cached["pdf_base64"]))
            return StreamingResponse(
                io.BytesIO(pdf_bytes),
                media_type="application/pdf",
                headers={
                    "Content-Disposition": f'attachment; filename="{filename}"',
                    "X-POD-Type": "official" if cached.get("is_official") else "attestation",
                },
            )

    prefs = await _get_reseller_ct_prefs(s.get("reseller_id"))
    brand_name = prefs.get("custom_sender_name") or "SpedPortal"
    demo_mode = os.environ.get("DEMO_MODE", "false").strip().lower() in ("1", "true", "yes")

    pdf_b64: Optional[str] = None
    pod_source = "attestation_pdf"

    if is_official_carrier:
        if demo_mode:
            pdf_b64 = generate_pod_pdf_base64(
                s,
                brand_name=brand_name,
                is_official=True,
                official_pod_data={
                    "signed_by": s.get("signed_by") or "Ricevente (Demo)",
                    "delivery_date": s.get("actual_delivery") or _now_iso(),
                    "pod_statement": f"Prova di consegna simulata in ambiente DEMO per {short_name} ({tn}).",
                },
            )
            pod_source = "demo_official"
        else:
            provider = get_provider(cid)
            if not provider or not provider.is_configured() or not hasattr(provider, "get_pod"):
                raise HTTPException(
                    501,
                    f"Connettore API POD ufficiale non configurato per {short_name}.",
                )

            cvals = await _resolve_tracking_carrier_values(s.get("reseller_id"), cid)
            acct = (
                s.get("carrier_code_used")
                or cvals.get("account_number")
                or cvals.get("customer_code")
                or ""
            ).strip()
            if acct in ("IMPORTED", "RETURN_LINKED"):
                acct = (cvals.get("account_number") or cvals.get("customer_code") or "").strip()

            sig = inspect.signature(provider.get_pod)
            pod_kwargs: Dict[str, Any] = {}
            if "account_number" in sig.parameters:
                pod_kwargs["account_number"] = acct
            if "carrier_values" in sig.parameters:
                pod_kwargs["carrier_values"] = cvals

            pod_res = await provider.get_pod(tn, **pod_kwargs)
            if not pod_res:
                raise HTTPException(
                    404,
                    f"POD ufficiale {short_name} non ancora disponibile dal corriere. Riprova più tardi o verifica sul sito {short_name}.",
                )

            pod_source = pod_res.get("source") or f"{cid}_api"
            if pod_res.get("pdf_base64"):
                pdf_b64 = pod_res["pdf_base64"]
            elif pod_res.get("official_pod_data"):
                ship_for_pdf = dict(s)
                if pod_res.get("events") and not ship_for_pdf.get("tracking_events"):
                    ship_for_pdf["tracking_events"] = pod_res["events"]
                pdf_b64 = generate_pod_pdf_base64(
                    ship_for_pdf,
                    brand_name=brand_name,
                    is_official=True,
                    official_pod_data=pod_res["official_pod_data"],
                )
            else:
                raise HTTPException(
                    404,
                    f"POD ufficiale {short_name} non disponibile per questa spedizione.",
                )
    else:
        pdf_b64 = generate_pod_pdf_base64(
            s,
            brand_name=brand_name,
            is_official=False,
        )
        pod_source = "attestation_pdf"

    clean_b64 = re.sub(r"\s+", "", pdf_b64 or "")
    try:
        pdf_bytes = base64.b64decode(clean_b64)
    except Exception:
        raise HTTPException(502, "Documento POD restituito dal corriere in formato non valido")

    now_ts = _now_iso()
    await db.shipment_pods.update_one(
        {"shipment_id": sid},
        {
            "$set": {
                "shipment_id": sid,
                "reseller_id": s.get("reseller_id"),
                "tracking_number": tn,
                "carrier_id": cid,
                "is_official": is_official_carrier,
                "source": pod_source,
                "pdf_base64": clean_b64,
                "updated_at": now_ts,
            },
            "$setOnInsert": {"created_at": now_ts},
        },
        upsert=True,
    )
    await db.shipments.update_one(
        {"id": sid},
        {"$set": {"pod_cached": True, "pod_is_official": is_official_carrier, "pod_cached_at": now_ts}},
    )

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-POD-Type": "official" if is_official_carrier else "attestation",
        },
    )


# --- Endpoint PUBBLICI (Destinatario senza login via token) ---

@control_tower_router.get("/public/track/{token}")
async def public_track_view(token: str):
    ship = await db.shipments.find_one(
        {"public_track_token": token},
        {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0, "cost": 0, "price": 0, "carrier_cost": 0, "reseller_cost": 0},
    )
    if not ship:
        raise HTTPException(404, "Link di tracking non valido o scaduto")

    res_doc = await db.resellers.find_one({"id": ship.get("reseller_id")}, {"_id": 0, "company_name": 1, "packages": 1, "features": 1, "control_tower_prefs": 1}) if ship.get("reseller_id") else None
    brand_name = ((res_doc or {}).get("control_tower_prefs") or {}).get("custom_sender_name") or (res_doc or {}).get("company_name") or "Servizio Spedizioni"
    can_register = _has_agency_b2b(res_doc)

    alert = await db.ct_alerts.find_one({"shipment_id": ship["id"], "ticket_status": {"$ne": "resolved"}}, {"_id": 0})
    st = (ship.get("status") or "in_transit").lower()

    rec = ship.get("recipient") or {}
    snd = ship.get("sender") or {}
    return {
        "brand_name": brand_name,
        "tracking_number": ship.get("tracking_number", ""),
        "carrier_name": ship.get("carrier_name", ""),
        "status": st,
        "status_label": STATUS_LABELS_IT.get(st, st),
        "estimated_delivery": ship.get("estimated_delivery"),
        "actual_delivery": ship.get("actual_delivery"),
        "signed_by": ship.get("signed_by"),
        "sender_city": snd.get("city", ""),
        "recipient_city": rec.get("city", ""),
        "recipient_prefill": {
            "company_name": rec.get("company_name", ""),
            "email": rec.get("email", ""),
            "phone": rec.get("phone", ""),
            "address": rec.get("address", ""),
            "postal_code": rec.get("postal_code", ""),
            "city": rec.get("city", ""),
            "province": rec.get("province", ""),
            "country": rec.get("country", "IT"),
        },
        "events": ship.get("tracking_events") or [],
        "needs_action": bool((alert and st in EXCEPTION_STATUSES and st != "return_to_sender") or (st in EXCEPTION_STATUSES and st != "return_to_sender")),
        "can_register_as_subclient": can_register,
        "instructions_already_sent": bool(alert and alert.get("ticket_status") == "instructions_received"),
    }


@control_tower_router.post("/public/track/{token}/instructions")
async def public_submit_instructions(token: str, inp: RecipientInstructionsInput):
    ship = await db.shipments.find_one({"public_track_token": token}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    if not ship:
        raise HTTPException(404, "Link di tracking non valido o scaduto")

    ins_dict = inp.model_dump()
    ins_dict["submitted_at"] = _now_iso()

    alert = await db.ct_alerts.find_one({"shipment_id": ship["id"], "ticket_status": {"$ne": "resolved"}})
    if alert:
        await db.ct_alerts.update_one(
            {"id": alert["id"]},
            {"$set": {"ticket_status": "instructions_received", "recipient_instructions": ins_dict, "updated_at": _now_iso()}},
        )
    else:
        await db.ct_alerts.insert_one({
            "id": _new_id(),
            "shipment_id": ship["id"],
            "reseller_id": ship.get("reseller_id"),
            "user_id": ship.get("user_id"),
            "tracking_number": ship.get("tracking_number", ""),
            "carrier_id": ship.get("carrier_id", ""),
            "carrier_name": ship.get("carrier_name", ""),
            "recipient_name": ((ship.get("recipient") or {}).get("company_name") or ""),
            "recipient_email": ((ship.get("recipient") or {}).get("email") or ""),
            "status": ship.get("status", "exception"),
            "status_label": STATUS_LABELS_IT.get(ship.get("status", "exception"), "Istruzioni ricevute"),
            "ticket_status": "instructions_received",
            "recipient_instructions": ins_dict,
            "internal_note": "",
            "public_track_token": token,
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        })

    if ship.get("reseller_id"):
        try:
            res_to = await get_reseller_notification_email(ship["reseller_id"])
            if res_to:
                summary = f"Scelta: {inp.delivery_choice}"
                if inp.corrected_address:
                    summary += f" · Indirizzo: {inp.corrected_address}, {inp.corrected_postal_code} {inp.corrected_city}"
                if inp.phone:
                    summary += f" · Tel: {inp.phone}"
                if inp.notes:
                    summary += f" · Note: {inp.notes}"
                await send_email(
                    to=res_to,
                    subject=f"📥 Istruzioni destinatario ricevute · {ship.get('tracking_number', '')}",
                    html=_tpl_reseller_exception_alert(
                        ship.get("tracking_number", ""), ship.get("carrier_name", ""),
                        "Istruzioni ricevute dal destinatario",
                        ((ship.get("recipient") or {}).get("company_name") or ""),
                        instructions_text=summary,
                    ),
                )
        except Exception:
            pass

    return {"ok": True, "message": "Istruzioni inviate! L'agenzia provvederà a inoltrarle al corriere."}


@control_tower_router.post("/public/track/{token}/register")
async def public_register_occasional_subclient(token: str, inp: OccasionalRegisterInput):
    ship = await db.shipments.find_one({"public_track_token": token}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    if not ship:
        raise HTTPException(404, "Link di tracking non valido")

    rid = ship.get("reseller_id")
    res_doc = await db.resellers.find_one({"id": rid}, {"_id": 0}) if rid else None
    if not _has_agency_b2b(res_doc):
        raise HTTPException(403, "La registrazione clienti non è attiva per questa agenzia.")

    rec = ship.get("recipient") or {}
    email_norm = (inp.email or rec.get("email") or "").lower().strip()
    if not email_norm:
        raise HTTPException(400, "Email obbligatoria per la registrazione")

    if await db.users.find_one({"email": email_norm}):
        raise HTTPException(400, "Questa email risulta già registrata. Effettua il login.")

    std_rt = await db.rate_tables.find_one({"reseller_id": rid}, {"_id": 0})
    policies = (res_doc or {}).get("carrier_policies") or {}
    enabled_carriers = [c for c in ("brt", "gls", "dhl", "ups", "tnt", "poste") if policies.get(c, "admin_only") != "disabled"]

    new_user = {
        "id": _new_id(),
        "email": email_norm,
        "password": _hash_pw(inp.password),
        "company_name": (inp.company_name or rec.get("company_name") or email_norm).strip(),
        "phone": (inp.phone or rec.get("phone") or "").strip(),
        "address": rec.get("address", ""),
        "postal_code": rec.get("postal_code", ""),
        "city": rec.get("city", ""),
        "province": (rec.get("province") or "").strip().upper()[:2],
        "country": (rec.get("country") or "IT").strip().upper()[:2],
        "role": "user",
        "client_tier": "occasional",
        "reseller_id": rid,
        "status": "approved",
        "billing_type": "instant",
        "rate_table_id": std_rt["id"] if std_rt else None,
        "allowed_carriers": enabled_carriers,
        "client_modules": {"ecommerce_sync": False, "customs_tools": False, "track_alert": False},
        "credit_balance": 0.0,
        "created_at": _now_iso(),
    }
    await db.users.insert_one(new_user)
    return {
        "ok": True,
        "message": f"Account attivato come cliente di {res_doc.get('company_name', 'Agenzia')}! Ora puoi accedere e spedire subito.",
        "email": email_norm,
    }
