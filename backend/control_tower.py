from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr, Field
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone, timedelta
from html import escape
import os, io, re, uuid, secrets, base64, logging, inspect, asyncio
import bcrypt
import jwt as pyjwt
from motor.motor_asyncio import AsyncIOMotorClient

from carriers.base import get_provider
from mail import send_email, get_reseller_notification_email, FRONTEND_URL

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
STALL_HOURS_THRESHOLD = 48

EUROPE_COUNTRIES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE", "GB", "UK", "CH", "NO", "IS", "LI", "AL", "RS",
    "BA", "ME", "MK", "MD", "UA", "TR",
}

DEFAULT_NOTIFICATION_RULES = {
    "exception": "both",           # reseller_only | recipient_only | both | none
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
    "in_transit": "In transito",
    "out_for_delivery": "In consegna oggi",
    "ready_for_pickup": "Pronta al Locker / Punto Ritiro",
    "in_customs": "In dogana / Verifica doganale",
    "delay": "In ritardo / Ferma da oltre 48h",
    "exception": "Anomalia di consegna / Giacenza",
    "giacenza": "In giacenza presso la filiale",
    "in_storage": "In giacenza presso la filiale",
    "failed_attempt": "Tentativo di consegna non riuscito",
    "address_error": "Indirizzo incompleto o errato",
    "return_to_sender": "Reso al mittente",
    "delivered": "Consegnata",
    "cancelled": "Annullata",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


def _hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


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


def _extract_return_tracking_from_events(events: List[Dict[str, Any]], original_tn: str = "") -> Optional[str]:
    orig_clean = re.sub(r"\s+", "", (original_tn or "").strip().upper())
    for ev in (events or []):
        lbl = ev.get("label") or ""
        low = lbl.lower()
        if not any(k in low for k in ("reso", "restituit", "restituzione", "rientro", "return")):
            continue
        # GLS formato "codice: NN260501682" oppure "· M5 260531890"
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
        # UPS 1Z...
        m_ups = re.search(r"\b(1Z[A-Z0-9]{16})\b", lbl.upper())
        if m_ups and m_ups.group(1) != orig_clean:
            return m_ups.group(1)
        # BRT numerico 12-18 cifre
        m_brt = re.search(r"(?:spediz(?:ione)?|collo|rif\.?)\s*[:#]?\s*(\d{12,18})", lbl, flags=re.IGNORECASE)
        if m_brt and m_brt.group(1) != orig_clean:
            return m_brt.group(1)
    return None


def _is_shipment_stalled(
    status: str,
    events: List[Dict[str, Any]],
    created_at: Optional[str],
    estimated_delivery: Optional[str],
) -> bool:
    if status not in ACTIVE_TRANSIT_STATUSES:
        return False
    now = datetime.now(timezone.utc)

    # 1) Superata la data stimata di consegna
    if estimated_delivery:
        est_dt = _parse_ts_utc(str(estimated_delivery)[:10])
        if est_dt and now > (est_dt + timedelta(hours=24)):
            return True

    # 2) Nessun nuovo evento reale da oltre 48 ore
    ref_dt = None
    for ev in (events or []):
        if ev.get("code") == "imported":
            continue
        parsed = _parse_ts_utc(ev.get("ts"))
        if parsed and (ref_dt is None or parsed > ref_dt):
            ref_dt = parsed
    if ref_dt is None:
        ref_dt = _parse_ts_utc(created_at)
    if ref_dt and (now - ref_dt) > timedelta(hours=STALL_HOURS_THRESHOLD):
        return True
    return False


def _has_track_alert(user: dict) -> bool:
    if user.get("role") == "super_admin":
        return True
    pkgs = user.get("packages") or {}
    feats = user.get("features") or {}
    return bool(pkgs.get("track_alert") or feats.get("tracking_control"))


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
        raise HTTPException(
            403,
            "Il pacchetto 'Track & Alert · Control Tower' non è attivo su questo account.",
        )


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
    """
    Risolve le credenziali da usare per il tracking/POD:
    - Se il Reseller ha ship_core attivo, usa policy reseller_only/hybrid e ha credenziali proprie salvate -> usa le sue.
    - Altrimenti (es. Reseller con solo track_alert, policy admin_only, o senza credenziali proprie) -> usa Master Admin.
    """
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
        }
    res = await db.resellers.find_one({"id": reseller_id}, {"_id": 0, "control_tower_prefs": 1, "company_name": 1})
    saved = (res or {}).get("control_tower_prefs") or {}
    rules = {**DEFAULT_NOTIFICATION_RULES, **(saved.get("rules") or {})}
    carrier_emails = {**DEFAULT_CARRIER_SUPPORT_EMAILS, **(saved.get("carrier_support_emails") or {})}
    return {
        "rules": rules,
        "custom_sender_name": saved.get("custom_sender_name") or (res or {}).get("company_name") or "Servizio Spedizioni",
        "carrier_support_emails": carrier_emails,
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
        f"<b>Nuove istruzioni ricevute dal destinatario:</b><br/>{escape(instructions_text)}</div>"
        if instructions_text
        else "<p>Accedi alla <b>Control Tower</b> per gestire l&apos;anomalia o inviare istruzioni al corriere.</p>"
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


class AlertUpdateInput(BaseModel):
    ticket_status: Optional[str] = None   # open | in_progress | waiting_recipient | instructions_received | resolved
    internal_note: Optional[str] = None


class SendCarrierInstructionsInput(BaseModel):
    to_email: EmailStr
    subject: Optional[str] = ""
    text: str
    cc_reseller: bool = True


class RecipientInstructionsInput(BaseModel):
    corrected_address: Optional[str] = ""
    corrected_postal_code: Optional[str] = ""
    corrected_city: Optional[str] = ""
    phone: Optional[str] = ""
    intercom_name: Optional[str] = ""
    preferred_date: Optional[str] = ""
    delivery_choice: str = "redeliver"    # redeliver | pickup_point | update_address | return_to_sender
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
        user["packages"] = {"ship_core": True, "track_alert": True, "customs_tools": True, "agency_b2b": True}
    elif rid:
        res = await db.resellers.find_one({"id": rid}, {"_id": 0, "packages": 1, "features": 1})
        if res:
            user["packages"] = res.get("packages") or {}
            user["features"] = res.get("features") or {}
    return user


async def _reconcile_alerts_with_shipments(user: dict, ships: List[Dict[str, Any]]) -> None:
    """
    Allinea in background ct_alerts con lo stato reale di shipments:
    - Chiude eventuali ticket aperti su spedizioni ora delivered o cancelled.
    - Crea automaticamente un ticket 'open' per spedizioni in stato anomalia/dogana/locker/reso
      che non hanno ancora un ticket (es. aggiornate singolarmente da ShipmentDetail),
      senza riaprire ticket già marcati manualmente 'resolved' per lo stesso stato.
    """
    if not ships:
        return

    terminal_ids = [s["id"] for s in ships if s.get("status") in ("delivered", "cancelled")]
    if terminal_ids:
        await db.ct_alerts.update_many(
            {"shipment_id": {"$in": terminal_ids}, "ticket_status": {"$ne": "resolved"}},
            {"$set": {"ticket_status": "resolved", "resolved_reason": "terminal_auto", "updated_at": _now_iso()}},
        )

    alert_ships = [s for s in ships if (s.get("status") or "").lower() in ALERT_STATUSES]
    if not alert_ships:
        return

    alert_ids = [s["id"] for s in alert_ships]
    existing_all = await db.ct_alerts.find(
        {"shipment_id": {"$in": alert_ids}},
        {"_id": 0, "id": 1, "shipment_id": 1, "status": 1, "ticket_status": 1, "return_tracking_number": 1},
    ).to_list(2000)

    by_sid: Dict[str, List[Dict[str, Any]]] = {}
    for a in existing_all:
        by_sid.setdefault(a["shipment_id"], []).append(a)

    to_insert: List[Dict[str, Any]] = []
    for s in alert_ships:
        sid = s["id"]
        st = (s.get("status") or "exception").lower()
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
            if open_alert.get("status") != st:
                patch["status"] = st
                patch["status_label"] = STATUS_LABELS_IT.get(st, st)
            if ret_trk and open_alert.get("return_tracking_number") != ret_trk:
                patch["return_tracking_number"] = ret_trk
            if patch:
                patch["updated_at"] = _now_iso()
                await db.ct_alerts.update_one({"id": open_alert["id"]}, {"$set": patch})
            continue

        already_resolved_same = any(
            a.get("ticket_status") == "resolved" and a.get("status") == st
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
            "status": st,
            "status_label": STATUS_LABELS_IT.get(st, st),
            "ticket_status": "open",
            "internal_note": "",
            "public_track_token": token,
            "return_tracking_number": ret_trk or None,
            "return_shipment_id": s.get("return_shipment_id") or None,
            "created_at": now_ts,
            "updated_at": now_ts,
        })

    if to_insert:
        await db.ct_alerts.insert_many(to_insert)


# --- Endpoints Protetti (Reseller / Admin) ---

@control_tower_router.get("/preferences")
async def get_ct_preferences(user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    return await _get_reseller_ct_prefs(user.get("reseller_id"))


@control_tower_router.put("/preferences")
async def update_ct_preferences(inp: ControlTowerPrefsInput, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    if user.get("role") not in ("reseller_admin", "super_admin", "admin"):
        raise HTTPException(403, "Solo l'agenzia può modificare le regole di notifica")
    rid = user.get("reseller_id")
    if not rid:
        raise HTTPException(400, "Nessun reseller associato")
    allowed_vals = {"reseller_only", "recipient_only", "both", "none"}
    clean_rules = {
        k: (v if v in allowed_vals else "reseller_only")
        for k, v in {**DEFAULT_NOTIFICATION_RULES, **(inp.rules or {})}.items()
    }
    clean_emails = {
        cid: (str((inp.carrier_support_emails or {}).get(cid) or "").strip().lower())
        for cid in DEFAULT_CARRIER_SUPPORT_EMAILS
    }
    doc = {
        "rules": clean_rules,
        "custom_sender_name": (inp.custom_sender_name or "").strip(),
        "carrier_support_emails": clean_emails,
    }
    await db.resellers.update_one({"id": rid}, {"$set": {"control_tower_prefs": doc}})
    return {"ok": True, **doc}


@control_tower_router.get("/summary")
async def ct_summary(user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    q_ship = _tenant_query(user, {"status": {"$nin": ["awaiting_payment", "failed", "dispatch_failed"]}})
    ships = await db.shipments.find(
        q_ship,
        {
            "_id": 0, "id": 1, "reseller_id": 1, "user_id": 1,
            "tracking_number": 1, "carrier_id": 1, "carrier_name": 1,
            "carrier_shipment_id": 1, "return_tracking_number": 1, "return_shipment_id": 1,
            "sender": 1, "recipient": 1, "zone": 1,
            "status": 1, "public_track_token": 1,
            "tracking_last_sync": 1, "estimated_delivery": 1, "tracking_events": 1,
        },
    ).to_list(3000)

    await _reconcile_alerts_with_shipments(user, ships)

    active_monitored = sum(1 for s in ships if s.get("status") in ACTIVE_TRANSIT_STATUSES)
    ship_meta = {s["id"]: s for s in ships}
    ship_by_trk = {
        re.sub(r"\s+", "", (s.get("tracking_number") or "").strip().upper()): s["id"]
        for s in ships
        if s.get("tracking_number")
    }

    sync_times = [s.get("tracking_last_sync") for s in ships if s.get("tracking_last_sync")]
    last_sync_at = max(sync_times) if sync_times else None
    if user.get("reseller_id"):
        res_sync = await db.resellers.find_one(
            {"id": user["reseller_id"]}, {"_id": 0, "control_tower_last_sync_at": 1}
        )
        res_ts = (res_sync or {}).get("control_tower_last_sync_at")
        if res_ts and (not last_sync_at or res_ts > last_sync_at):
            last_sync_at = res_ts

    q_alert = _tenant_query(user, {"ticket_status": {"$ne": "resolved"}})
    alerts = await db.ct_alerts.find(q_alert, {"_id": 0}).sort("updated_at", -1).to_list(500)

    now_utc = datetime.now(timezone.utc)
    for a in alerts:
        sm = ship_meta.get(a.get("shipment_id"))
        if sm:
            a["estimated_delivery"] = sm.get("estimated_delivery")
            a["carrier_shipment_id"] = sm.get("carrier_shipment_id")
            a["macro_area"] = _compute_macro_area(sm)
            rec = sm.get("recipient") or {}
            a["recipient_country"] = (rec.get("country") or "IT").strip().upper()
            a["recipient_city"] = rec.get("city") or ""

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

    open_states = ("open", "in_progress")
    open_exceptions = sum(
        1 for a in alerts
        if a.get("ticket_status") in open_states and a.get("status") not in ("in_customs", "delay", "ready_for_pickup")
    )
    in_customs_count = sum(
        1 for a in alerts
        if a.get("ticket_status") in open_states and a.get("status") == "in_customs"
    )
    ready_pickup_count = sum(
        1 for a in alerts
        if a.get("status") == "ready_for_pickup"
    )
    delayed_count = sum(
        1 for a in alerts
        if a.get("ticket_status") in open_states and a.get("status") == "delay"
    )
    waiting_count = sum(1 for a in alerts if a.get("ticket_status") == "waiting_recipient")
    received_count = sum(1 for a in alerts if a.get("ticket_status") == "instructions_received")

    return {
        "last_sync_at": last_sync_at,
        "kpis": {
            "open_exceptions": open_exceptions,
            "in_customs": in_customs_count,
            "ready_for_pickup": ready_pickup_count,
            "delayed": delayed_count,
            "waiting_recipient": waiting_count,
            "instructions_received": received_count,
            "active_monitored": active_monitored,
            "badge_count": open_exceptions + in_customs_count + ready_pickup_count + delayed_count + received_count,
        },
        "alerts": alerts,
    }


@control_tower_router.get("/alerts")
async def list_ct_alerts(status: Optional[str] = None, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    extra: Dict[str, Any] = {}
    if status and status != "all":
        extra["ticket_status"] = status
    return await db.ct_alerts.find(_tenant_query(user, extra), {"_id": 0}).sort("updated_at", -1).to_list(500)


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
    if inp.internal_note is not None:
        updates["internal_note"] = inp.internal_note.strip()

    await db.ct_alerts.update_one({"id": aid}, {"$set": updates})
    return await db.ct_alerts.find_one({"id": aid}, {"_id": 0})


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
        # Nel reso il mittente originale diventa il destinatario del rientro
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

    # Primo sync immediato sul tracking del reso (best-effort)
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
    alert = await db.ct_alerts.find_one(_tenant_query(user, {"id": aid}), {"_id": 0})
    if not alert:
        raise HTTPException(404, "Anomalia non trovata")

    ship = await db.shipments.find_one({"id": alert["shipment_id"]}, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    rec = (ship or {}).get("recipient") or {}
    snd = (ship or {}).get("sender") or {}
    ins = alert.get("recipient_instructions") or {}

    tn = alert.get("tracking_number", "")
    cname = alert.get("carrier_name", "")
    cid = (alert.get("carrier_id") or "").lower()
    prefs = await _get_reseller_ct_prefs(alert.get("reseller_id"))
    support_email = (prefs.get("carrier_support_emails") or {}).get(cid, "")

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
                    f'<b>Copia email svincolo inviata al corriere</b> ({escape(to_norm)})</div>'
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
    existing = await db.ct_alerts.find_one({"shipment_id": ship["id"], "ticket_status": {"$ne": "resolved"}})
    if existing:
        patch: Dict[str, Any] = {}
        if existing.get("status") != alert_status:
            patch["status"] = alert_status
            patch["status_label"] = STATUS_LABELS_IT.get(alert_status, alert_status)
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

    if alert_status == "in_customs":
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
                await send_email(
                    to=res_to,
                    subject=f"⚠️ Control Tower · {alert_doc['status_label']} · {tn} ({cname})",
                    html=_tpl_reseller_exception_alert(
                        tn, cname, alert_doc["status_label"], alert_doc["recipient_name"]
                    ),
                )
        except Exception:
            pass
    if rule in ("recipient_only", "both") and alert_doc["recipient_email"]:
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

    q = _tenant_query(user, {"status": {"$nin": list(TERMINAL_STATUSES)}})
    ships = await db.shipments.find(q, {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0}).to_list(300)

    master_doc = await db.system_settings.find_one({"id": "master_carriers"}, {"_id": 0}) or {}
    master_carriers = master_doc.get("carriers") or {}
    reseller_cache: Dict[str, Dict[str, Any]] = {}
    prefs_cache: Dict[str, Dict[str, Any]] = {}
    sem = asyncio.Semaphore(10)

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

        new_status = (live.get("status") or s.get("status") or "in_transit").lower()
        new_events = live.get("events") or s.get("tracking_events") or []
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

        # Se consegnata, chiude in automatico eventuali alert aperti (incluso ready_for_pickup)
        if new_status == "delivered":
            await db.ct_alerts.update_many(
                {"shipment_id": s["id"], "ticket_status": {"$ne": "resolved"}},
                {"$set": {"ticket_status": "resolved", "resolved_reason": "delivered_auto", "updated_at": _now_iso()}},
            )
            return {"synced": 1, "new_alerts": 0}

        created_alert = 0
        if new_status in ALERT_STATUSES:
            created_alert = await _create_alert_and_notify(
                ship=s,
                alert_status=new_status,
                prefs_cache=prefs_cache,
                return_tracking_number=ret_trk,
            )
        elif _is_shipment_stalled(new_status, new_events, s.get("created_at"), new_est):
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
    if user.get("reseller_id"):
        await db.resellers.update_one(
            {"id": user["reseller_id"]},
            {"$set": {"control_tower_last_sync_at": sync_ts}},
        )

    return {"ok": True, "synced": synced, "new_alerts": new_alerts, "checked": len(ships), "last_sync_at": sync_ts}


@control_tower_router.get("/shipments/{sid}/pod")
async def download_shipment_pod(sid: str, user: dict = Depends(_get_user)):
    await _require_control_tower_user(user)
    s = await db.shipments.find_one(_tenant_query(user, {"id": sid}), {"_id": 0, "label_pdf_base64": 0, "customs_docs_files": 0})
    if not s:
        raise HTTPException(404, "Spedizione non trovata")
    if s.get("status") != "delivered":
        raise HTTPException(400, "La prova di consegna (POD) è disponibile solo per spedizioni consegnate")

    cid = s.get("carrier_id", "")
    provider = get_provider(cid)
    if not provider or not hasattr(provider, "get_pod"):
        raise HTTPException(501, f"Download POD automatico non ancora supportato per {s.get('carrier_name', 'questo corriere')}")

    cvals = await _resolve_tracking_carrier_values(s.get("reseller_id"), cid)
    sig = inspect.signature(provider.get_pod)
    if "carrier_values" in sig.parameters:
        pod_res = await provider.get_pod(s.get("tracking_number", ""), carrier_values=cvals)
    else:
        pod_res = await provider.get_pod(s.get("tracking_number", ""))

    if not pod_res or not pod_res.get("pdf_base64"):
        raise HTTPException(404, "POD non ancora disponibile dal corriere")

    pdf_bytes = base64.b64decode(pod_res["pdf_base64"])
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="POD-{s.get("tracking_number", sid[:8])}.pdf"'},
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
        "credit_balance": 0.0,
        "created_at": _now_iso(),
    }
    await db.users.insert_one(new_user)
    return {
        "ok": True,
        "message": f"Account attivato come cliente di {res_doc.get('company_name', 'Agenzia')}! Ora puoi accedere e spedire subito.",
        "email": email_norm,
    }
