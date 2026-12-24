from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional, Dict, Any, List, Tuple
import os, io, csv, json, uuid, re
from datetime import datetime, timezone
from motor.motor_asyncio import AsyncIOMotorClient
import openpyxl
from openpyxl.styles import Font, PatternFill

from server import get_current_user, require_admin

mongo_url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get("DB_NAME", "spedportal")]

imports_router = APIRouter(prefix="/api/imports", tags=["imports"])

CARRIER_ALIASES: Dict[str, Tuple[str, str]] = {
    "brt": ("brt", "BRT / DPD"),
    "bartolini": ("brt", "BRT / DPD"),
    "dpd": ("brt", "BRT / DPD"),
    "gls": ("gls", "GLS"),
    "dhl": ("dhl", "DHL Express"),
    "ups": ("ups", "UPS"),
    "fedex": ("tnt", "FedEx"),
    "fdx": ("tnt", "FedEx"),
    "tnt": ("tnt", "FedEx"),
    "poste": ("poste", "Poste Italiane"),
    "poste italiane": ("poste", "Poste Italiane"),
    "sda": ("poste", "Poste Italiane"),
    "crono": ("poste", "Poste Italiane"),
}

TARGET_FIELDS = [
    {"key": "tracking_number", "label": "Tracking Number / AWB", "required": True},
    {"key": "carrier", "label": "Corriere (BRT, GLS, Poste, DHL, UPS, FedEx)", "required": True},
    {"key": "shipment_date", "label": "Data Spedizione (YYYY-MM-DD)", "required": False},
    {"key": "reference", "label": "Riferimento Ordine / DDT", "required": False},
    {"key": "recipient_name", "label": "Destinatario (Nome / Ragione Sociale)", "required": True},
    {"key": "recipient_address", "label": "Indirizzo Destinazione", "required": False},
    {"key": "recipient_postal_code", "label": "CAP Destinazione", "required": True},
    {"key": "recipient_city", "label": "Città Destinazione", "required": True},
    {"key": "recipient_province", "label": "Provincia (es. MI)", "required": False},
    {"key": "recipient_country", "label": "Nazione ISO2 (es. IT)", "required": False},
    {"key": "recipient_email", "label": "Email Destinatario (per alert)", "required": False},
    {"key": "recipient_phone", "label": "Telefono / Cellulare Destinatario", "required": False},
    {"key": "parcels_count", "label": "Numero Colli", "required": False},
    {"key": "weight_kg", "label": "Peso Dichiarato (kg)", "required": False},
    {"key": "est_base_freight", "label": "Costo Nolo Base Stimato (€)", "required": False},
    {"key": "est_fuel_surcharge", "label": "Costo Carburante Stimato (€)", "required": False},
    {"key": "est_remote_area", "label": "Costo Aree Remote / Disagiate (€)", "required": False},
    {"key": "est_other_surcharges", "label": "Altri Supplementi Stimati (€)", "required": False},
    {"key": "est_total_cost", "label": "Costo Totale Stimato (€)", "required": False},
]

HEADER_SYNONYMS: Dict[str, List[str]] = {
    "tracking_number": [
        "tracking", "tracking number", "tracking_number", "awb", "ldv", "lettera di vettura",
        "segnacollo", "numero spedizione", "codice tracking", "shipment number", "waybill",
    ],
    "carrier": [
        "corriere", "carrier", "vettore", "tracking company", "carrier_name", "spedizioniere",
    ],
    "shipment_date": [
        "data", "data spedizione", "shipment_date", "created at", "fulfilled at", "data partenza",
    ],
    "reference": [
        "riferimento", "ordine", "order", "name", "ddt", "reference", "riferimento mittente", "rif",
    ],
    "recipient_name": [
        "destinatario", "recipient", "shipping name", "ragione sociale", "ragione sociale destinatario",
        "cliente", "nome destinatario", "company_name", "consignee",
    ],
    "recipient_address": [
        "indirizzo", "via", "shipping street", "shipping address1", "address", "indirizzo destinatario",
    ],
    "recipient_postal_code": [
        "cap", "zip", "postal code", "postal_code", "shipping zip", "cap destinatario",
    ],
    "recipient_city": [
        "citta", "città", "localita", "località", "city", "shipping city", "comune",
    ],
    "recipient_province": [
        "provincia", "prov", "province", "shipping province", "shipping province code",
    ],
    "recipient_country": [
        "nazione", "paese", "country", "shipping country", "shipping country code", "iso",
    ],
    "recipient_email": [
        "email", "e-mail", "mail", "email destinatario", "recipient_email",
    ],
    "recipient_phone": [
        "telefono", "cellulare", "phone", "shipping phone", "tel", "mobile",
    ],
    "parcels_count": [
        "colli", "numero colli", "parcels", "packages", "pezzi", "qty",
    ],
    "weight_kg": [
        "peso", "peso kg", "weight", "peso dichiarato", "kg", "total weight",
    ],
    "est_base_freight": [
        "nolo", "costo nolo", "nolo base", "costo nolo stimato", "base freight", "tariffa base",
    ],
    "est_fuel_surcharge": [
        "carburante", "fuel", "supplemento carburante", "fuel surcharge", "costo carburante stimato",
    ],
    "est_remote_area": [
        "aree remote", "disagiate", "localita disagiate", "remote area", "isole",
    ],
    "est_other_surcharges": [
        "altri supplementi", "supplementi", "extra", "surcharges", "accessori",
    ],
    "est_total_cost": [
        "costo totale", "totale stimato", "costo", "cost", "total cost", "importo",
    ],
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def _norm_header(h: Any) -> str:
    s = str(h or "").strip().lower()
    s = re.sub(r"[€()%*]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _normalize_carrier(raw_val: Any, fallback_cid: str = "brt") -> Tuple[str, str]:
    txt = str(raw_val or "").strip().lower()
    if not txt:
        return CARRIER_ALIASES.get(fallback_cid, ("brt", "BRT / DPD"))
    for k, pair in CARRIER_ALIASES.items():
        if k in txt:
            return pair
    return (fallback_cid, txt.upper()[:25])


def _parse_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace("€", "").replace(" ", "")
    if not s:
        return default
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


def _parse_int(val: Any, default: int = 1) -> int:
    f = _parse_float(val, float(default))
    return max(1, int(round(f)))


def _parse_date_iso(val: Any) -> str:
    if isinstance(val, datetime):
        return val.replace(tzinfo=timezone.utc).isoformat() if val.tzinfo is None else val.isoformat()
    s = str(val or "").strip()
    if not s:
        return now_iso()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M"):
        try:
            dt = datetime.strptime(s[:19], fmt).replace(tzinfo=timezone.utc)
            return dt.isoformat()
        except Exception:
            continue
    return now_iso()


def _read_tabular_file(filename: str, content: bytes) -> Tuple[List[str], List[Dict[str, Any]]]:
    fname = (filename or "").lower()
    if fname.endswith(".xlsx") or fname.endswith(".xlsm"):
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        ws = wb.active
        rows_iter = list(ws.iter_rows(values_only=True))
        if not rows_iter:
            return [], []
        headers = [str(c).strip() if c is not None else f"Col_{idx+1}" for idx, c in enumerate(rows_iter[0])]
        records: List[Dict[str, Any]] = []
        for r in rows_iter[1:]:
            if not r or all(v is None or str(v).strip() == "" for v in r):
                continue
            row_dict = {headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))}
            records.append(row_dict)
        return headers, records

    # CSV (auto-detect delimitatore ; o , o \t)
    text = None
    for enc in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
        try:
            text = content.decode(enc)
            break
        except Exception:
            continue
    if text is None:
        raise ValueError("Codifica file CSV non riconosciuta")

    sample = text[:4096]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    if "\t" in sample and sample.count("\t") > max(sample.count(";"), sample.count(",")):
        delimiter = "\t"

    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    headers = [str(h).strip() for h in (reader.fieldnames or []) if h is not None]
    records = []
    for row in reader:
        if not row or all(v is None or str(v).strip() == "" for v in row.values()):
            continue
        records.append({h: row.get(h, "") for h in headers})
    return headers, records


def _detect_template_and_mapping(headers: List[str]) -> Tuple[str, Dict[str, str]]:
    norm_map = {_norm_header(h): h for h in headers}
    norm_keys = set(norm_map.keys())

    # Riconoscimento formato
    if "shipping name" in norm_keys and ("shipping zip" in norm_keys or "fulfillment status" in norm_keys):
        detected_format = "Shopify Orders Export"
    elif "segnacollo" in norm_keys or "numero spedizione" in norm_keys:
        detected_format = "Borderò Corriere (BRT / GLS / Poste)"
    elif "costo nolo stimato" in norm_keys or "tracking number / awb" in norm_keys:
        detected_format = "Template Standard SpedPortal"
    else:
        detected_format = "Tracciato Personalizzato (Auto-Mappato)"

    mapping: Dict[str, str] = {}
    for target_key, synonyms in HEADER_SYNONYMS.items():
        for syn in synonyms:
            if syn in norm_map:
                mapping[target_key] = norm_map[syn]
                break
        if target_key not in mapping:
            for nh, orig_h in norm_map.items():
                if any(syn in nh for syn in synonyms if len(syn) >= 4):
                    mapping[target_key] = orig_h
                    break
    return detected_format, mapping


async def _ensure_import_access(user: dict) -> str:
    role = user.get("role")
    if role not in ("reseller_admin", "super_admin", "admin"):
        raise HTTPException(403, "Accesso riservato agli amministratori / reseller")
    rid = user.get("reseller_id")
    if role == "super_admin" and not rid:
        res = await db.resellers.find_one({}, {"_id": 0, "id": 1})
        rid = res["id"] if res else "default"
    if not rid:
        raise HTTPException(400, "Reseller non associato")
    if role == "super_admin":
        return rid

    # Legge direttamente dal DB i pacchetti e le feature del Reseller
    res_doc = await db.resellers.find_one({"id": rid}, {"_id": 0, "packages": 1, "features": 1}) or {}
    pkgs = res_doc.get("packages") or user.get("packages") or {}
    feats = res_doc.get("features") or user.get("features") or {}
    allowed = (
        bool(pkgs.get("track_alert"))
        or bool(pkgs.get("audit_invoices"))
        or bool(feats.get("tracking_control"))
        or bool(feats.get("invoice_reconciliation"))
    )
    if not allowed:
        raise HTTPException(403, "Attiva il pacchetto 'Track & Alert' o 'Audit & Fatture' per importare spedizioni")
    return rid


class MappingProfileInput(BaseModel):
    name: str
    mapping: Dict[str, str]
    default_carrier: Optional[str] = "brt"


@imports_router.get("/template")
async def download_import_template(_=Depends(require_admin)):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Spedizioni_Import"
    headers = [
        "Tracking Number",
        "Corriere",
        "Data Spedizione",
        "Riferimento Ordine",
        "Destinatario",
        "Indirizzo",
        "CAP",
        "Citta",
        "Provincia",
        "Nazione",
        "Email Destinatario",
        "Telefono Destinatario",
        "Colli",
        "Peso (kg)",
        "Costo Nolo Stimato",
        "Carburante Stimato",
        "Aree Remote Stimato",
        "Altri Supplementi Stimati",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F172A")

    ws.append([
        "1Z999AA10123456784",
        "UPS",
        datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "ORD-1042",
        "Rossi Srl",
        "Via Milano 25",
        "20121",
        "Milano",
        "MI",
        "IT",
        "logistica@rossisrl.it",
        "+393331234567",
        1,
        4.5,
        6.80,
        0.55,
        0.00,
        0.00,
    ])
    for i, _ in enumerate(ws.columns, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 22

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=template-import-spedizioni-spedportal.xlsx"},
    )


@imports_router.get("/profiles")
async def list_mapping_profiles(user=Depends(get_current_user)):
    rid = await _ensure_import_access(user)
    profiles = await db.import_profiles.find({"reseller_id": rid}, {"_id": 0}).sort("created_at", -1).to_list(100)
    return {"profiles": profiles, "target_fields": TARGET_FIELDS}


@imports_router.post("/profiles")
async def save_mapping_profile(inp: MappingProfileInput, user=Depends(get_current_user)):
    rid = await _ensure_import_access(user)
    name = (inp.name or "").strip()
    if not name:
        raise HTTPException(400, "Inserisci un nome per il profilo di mappatura")
    doc = {
        "id": new_id(),
        "reseller_id": rid,
        "name": name,
        "mapping": inp.mapping or {},
        "default_carrier": (inp.default_carrier or "brt").strip().lower(),
        "created_at": now_iso(),
    }
    await db.import_profiles.insert_one(doc)
    doc.pop("_id", None)
    return doc


@imports_router.delete("/profiles/{pid}")
async def delete_mapping_profile(pid: str, user=Depends(get_current_user)):
    rid = await _ensure_import_access(user)
    await db.import_profiles.delete_one({"id": pid, "reseller_id": rid})
    return {"ok": True}


@imports_router.post("/preview")
async def preview_import_file(file: UploadFile = File(...), user=Depends(get_current_user)):
    await _ensure_import_access(user)
    content = await file.read()
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(400, "File troppo grande (massimo 8 MB)")
    try:
        headers, records = _read_tabular_file(file.filename or "import.csv", content)
    except Exception as e:
        raise HTTPException(400, f"Errore lettura file: {e}")

    if not headers or not records:
        raise HTTPException(400, "Il file caricato è vuoto o non contiene intestazioni valide")

    detected_format, suggested_mapping = _detect_template_and_mapping(headers)
    sample_rows = []
    for r in records[:10]:
        sample_rows.append({k: ("" if v is None else str(v)) for k, v in r.items()})

    return {
        "filename": file.filename,
        "detected_format": detected_format,
        "total_rows": len(records),
        "headers": headers,
        "suggested_mapping": suggested_mapping,
        "target_fields": TARGET_FIELDS,
        "sample_rows": sample_rows,
    }


@imports_router.post("/execute")
async def execute_import_file(
    file: UploadFile = File(...),
    mapping_json: str = Form("{}"),
    default_carrier: str = Form("brt"),
    default_country: str = Form("IT"),
    user=Depends(get_current_user),
):
    rid = await _ensure_import_access(user)
    content = await file.read()
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(400, "File troppo grande (massimo 8 MB)")

    try:
        user_mapping: Dict[str, str] = json.loads(mapping_json or "{}")
    except Exception:
        user_mapping = {}

    try:
        headers, records = _read_tabular_file(file.filename or "import.csv", content)
    except Exception as e:
        raise HTTPException(400, f"Errore lettura file: {e}")

    if not records:
        raise HTTPException(400, "Nessuna riga valida trovata nel file")

    _, auto_map = _detect_template_and_mapping(headers)
    eff_map = {**auto_map, **{k: v for k, v in user_mapping.items() if v}}

    reseller_doc = await db.resellers.find_one({"id": rid}, {"_id": 0}) or {}
    sender_default = {
        "company_name": reseller_doc.get("company_name") or user.get("company_name") or "Mittente Esterno",
        "address": reseller_doc.get("address") or "",
        "postal_code": reseller_doc.get("postal_code") or "",
        "city": reseller_doc.get("city") or "",
        "province": reseller_doc.get("province") or "",
        "country": reseller_doc.get("country") or "IT",
        "email": reseller_doc.get("admin_email") or user.get("email") or "",
        "phone": reseller_doc.get("phone") or "",
    }

    existing_docs = await db.shipments.find(
        {"reseller_id": rid},
        {"_id": 0, "tracking_number": 1},
    ).to_list(50000)
    existing_trackings = {str(d.get("tracking_number") or "").strip().upper() for d in existing_docs if d.get("tracking_number")}

    batch_id = new_id()
    imported_count = 0
    skipped_duplicates = 0
    errors: List[str] = []
    to_insert: List[Dict[str, Any]] = []

    def _cell(row: Dict[str, Any], field_key: str) -> Any:
        col = eff_map.get(field_key)
        return row.get(col) if col else None

    for idx, row in enumerate(records, start=2):
        trk_raw = str(_cell(row, "tracking_number") or "").strip()
        if not trk_raw:
            errors.append(f"Riga {idx}: Tracking Number mancante")
            continue
        trk_upper = trk_raw.upper()
        if trk_upper in existing_trackings:
            skipped_duplicates += 1
            continue

        cid, cname = _normalize_carrier(_cell(row, "carrier"), fallback_cid=default_carrier)
        dest_name = str(_cell(row, "recipient_name") or "").strip() or "Destinatario"
        dest_addr = str(_cell(row, "recipient_address") or "").strip()
        dest_cap = str(_cell(row, "recipient_postal_code") or "").strip()
        dest_city = str(_cell(row, "recipient_city") or "").strip()
        dest_prov = str(_cell(row, "recipient_province") or "").strip().upper()[:2]
        dest_cc = (str(_cell(row, "recipient_country") or "").strip().upper() or default_country or "IT")[:2]
        dest_email = str(_cell(row, "recipient_email") or "").strip().lower()
        dest_phone = str(_cell(row, "recipient_phone") or "").strip()
        ref_val = str(_cell(row, "reference") or "").strip()

        if not dest_cap and not dest_city:
            errors.append(f"Riga {idx} ({trk_raw}): CAP o Città destinazione mancante")
            continue

        ship_dt = _parse_date_iso(_cell(row, "shipment_date"))
        pkg_cnt = _parse_int(_cell(row, "parcels_count"), 1)
        weight_kg = max(0.1, round(_parse_float(_cell(row, "weight_kg"), 1.0), 2))

        base_f = round(max(0.0, _parse_float(_cell(row, "est_base_freight"), 0.0)), 2)
        fuel_f = round(max(0.0, _parse_float(_cell(row, "est_fuel_surcharge"), 0.0)), 2)
        remote_f = round(max(0.0, _parse_float(_cell(row, "est_remote_area"), 0.0)), 2)
        other_f = round(max(0.0, _parse_float(_cell(row, "est_other_surcharges"), 0.0)), 2)
        tot_raw = round(max(0.0, _parse_float(_cell(row, "est_total_cost"), 0.0)), 2)

        split_sum = round(base_f + fuel_f + remote_f + other_f, 2)
        if split_sum > 0:
            est_total = split_sum
        elif tot_raw > 0:
            base_f = tot_raw
            est_total = tot_raw
        else:
            est_total = 0.0

        zone_macro = "NAZ" if dest_cc == "IT" else "INT"

        ship_doc = {
            "id": new_id(),
            "source_channel": "imported",
            "import_batch_id": batch_id,
            "import_filename": file.filename or "import.csv",
            "external_reference": ref_val,
            "user_id": user["id"],
            "user_company_name": user.get("company_name", ""),
            "created_by_role": user.get("role", "reseller_admin"),
            "reseller_id": rid,
            "on_master_codes": True,
            "contract_owner": "external",
            "carrier_code_used": "EXTERNAL",
            "applied_fee": 0.0,
            "is_live": True,
            "requires_manifest_close": False,
            "tracking_number": trk_raw,
            "carrier_id": cid,
            "carrier_name": cname,
            "service_type": "IMPORTED",
            "sender": sender_default,
            "recipient": {
                "company_name": dest_name,
                "address": dest_addr,
                "postal_code": dest_cap,
                "city": dest_city,
                "province": dest_prov,
                "country": dest_cc,
                "reference": ref_val,
                "email": dest_email,
                "phone": dest_phone,
            },
            "shipment_category": "goods",
            "parcel_type": "pacco",
            "parcels": [{"length": 30, "width": 20, "height": 15, "weight": round(weight_kg / pkg_cnt, 2)} for _ in range(pkg_cnt)],
            "goods_description": ref_val or "Spedizione importata",
            "billed_weight": weight_kg,
            "zone": zone_macro,
            "carrier_cost": est_total,
            "reseller_base_freight": base_f,
            "reseller_surcharges_total": round(fuel_f + remote_f + other_f, 2),
            "reseller_transport_cost": est_total,
            "platform_fee": 0.0,
            "reseller_cost": est_total,
            "cost": est_total,
            "price": 0.0,
            "estimated_costs": {
                "base_freight": base_f,
                "fuel_surcharge": fuel_f,
                "remote_area": remote_f,
                "other_surcharges": other_f,
                "total": est_total,
            },
            "status": "in_transit",
            "tracking_events": [
                {
                    "ts": ship_dt,
                    "code": "imported",
                    "label": f"Spedizione importata da file ({file.filename or 'CSV/Excel'})" + (f" · Rif. {ref_val}" if ref_val else ""),
                    "location": sender_default.get("city", ""),
                }
            ],
            "created_at": ship_dt,
            "imported_at": now_iso(),
        }
        to_insert.append(ship_doc)
        existing_trackings.add(trk_upper)
        imported_count += 1

    if to_insert:
        await db.shipments.insert_many(to_insert)
        await db.import_batches.insert_one({
            "id": batch_id,
            "reseller_id": rid,
            "user_id": user["id"],
            "filename": file.filename or "import.csv",
            "imported_count": imported_count,
            "skipped_duplicates": skipped_duplicates,
            "errors_count": len(errors),
            "created_at": now_iso(),
        })

    month_prefix = datetime.now(timezone.utc).strftime("%Y-%m")
    imported_month = await db.shipments.count_documents({
        "reseller_id": rid,
        "source_channel": "imported",
        "created_at": {"$regex": f"^{month_prefix}"},
    })
    inc_limit = int(reseller_doc.get("included_imports_limit") or 500)
    extra_fee = float(reseller_doc.get("extra_import_fee") or 0.03)
    overage_cnt = max(0, imported_month - inc_limit)

    return {
        "ok": True,
        "batch_id": batch_id,
        "imported_count": imported_count,
        "skipped_duplicates": skipped_duplicates,
        "errors_count": len(errors),
        "errors": errors[:30],
        "usage": {
            "imported_this_month": imported_month,
            "included_imports_limit": inc_limit,
            "extra_import_fee": extra_fee,
            "overage_count": overage_cnt,
        },
    }


@imports_router.get("/history")
async def list_import_history(user=Depends(get_current_user)):
    rid = await _ensure_import_access(user)
    batches = await db.import_batches.find({"reseller_id": rid}, {"_id": 0}).sort("created_at", -1).limit(30).to_list(30)
    return batches
