import os
import re
import time
import logging
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
import httpx

from carriers.base import CarrierProvider, register_provider

logger = logging.getLogger("spedportal.fedex")

FEDEX_BASE_URL = os.environ.get("FEDEX_BASE_URL", "https://apis-sandbox.fedex.com").rstrip("/")
FEDEX_CLIENT_ID = os.environ.get("FEDEX_CLIENT_ID", "").strip()
FEDEX_CLIENT_SECRET = os.environ.get("FEDEX_CLIENT_SECRET", "").strip()

_token_cache: Dict[str, Any] = {
    "access_token": None,
    "expires_at": 0.0,
}

FEDEX_SERVICE_NAMES = {
    "INTERNATIONAL_PRIORITY": "FedEx International Priority",
    "INTERNATIONAL_ECONOMY": "FedEx International Economy",
    "INTERNATIONAL_FIRST": "FedEx International First",
    "FEDEX_INTERNATIONAL_PRIORITY": "FedEx International Priority",
    "FEDEX_INTERNATIONAL_PRIORITY_EXPRESS": "FedEx International Priority Express",
    "FEDEX_INTERNATIONAL_CONNECT_PLUS": "FedEx International Connect Plus",
    "EUROPE_FIRST_INTERNATIONAL_PRIORITY": "FedEx Europe First",
    "FEDEX_REGIONAL_ECONOMY": "FedEx Regional Economy",
    "FEDEX_REGIONAL_ECONOMY_FREIGHT": "FedEx Regional Economy Freight",
    "PRIORITY_OVERNIGHT": "FedEx Priority Overnight",
    "STANDARD_OVERNIGHT": "FedEx Standard Overnight",
    "FEDEX_EXPRESS_SAVER": "FedEx Express Saver",
    "FEDEX_2_DAY": "FedEx 2Day",
    "FEDEX_GROUND": "FedEx Ground",
    "GROUND_HOME_DELIVERY": "FedEx Home Delivery",
    "FEDEX_FIRST_OVERNIGHT": "FedEx First Overnight",
    "DOMESTIC_EXPRESS": "FedEx Domestic Express",
}

FEDEX_TRANSIT_DAYS = {
    "FIRST_OVERNIGHT": 1,
    "FEDEX_FIRST_OVERNIGHT": 1,
    "PRIORITY_OVERNIGHT": 1,
    "STANDARD_OVERNIGHT": 1,
    "INTERNATIONAL_FIRST": 1,
    "EUROPE_FIRST_INTERNATIONAL_PRIORITY": 1,
    "FEDEX_INTERNATIONAL_PRIORITY_EXPRESS": 1,
    "INTERNATIONAL_PRIORITY": 2,
    "FEDEX_INTERNATIONAL_PRIORITY": 2,
    "FEDEX_2_DAY": 2,
    "FEDEX_EXPRESS_SAVER": 3,
    "FEDEX_INTERNATIONAL_CONNECT_PLUS": 3,
    "INTERNATIONAL_ECONOMY": 4,
    "FEDEX_REGIONAL_ECONOMY": 3,
    "FEDEX_GROUND": 4,
    "GROUND_HOME_DELIVERY": 4,
    "DOMESTIC_EXPRESS": 1,
}

FEDEX_PACKAGING_MAP = {
    "busta_documenti": "FEDEX_ENVELOPE",
    "documenti": "FEDEX_ENVELOPE",
    "busta_imbottita": "FEDEX_PAK",
    "pacco": "YOUR_PACKAGING",
}

FEDEX_DOC_TYPE_MAP = {
    "PRO_FORMA_INVOICE": "PRO_FORMA_INVOICE",
    "COMMERCIAL_INVOICE": "COMMERCIAL_INVOICE",
    "CERTIFICATE_OF_ORIGIN": "CERTIFICATE_OF_ORIGIN",
    "OTHER": "OTHER",
}

STATE_REQUIRED_COUNTRIES = {"US", "CA", "AU", "IN", "BR", "MX", "AE"}


def is_fedex_configured() -> bool:
    return bool(FEDEX_CLIENT_ID and FEDEX_CLIENT_SECRET)


async def get_fedex_token() -> str:
    if not is_fedex_configured():
        raise RuntimeError("Credenziali API FedEx (FEDEX_CLIENT_ID / FEDEX_CLIENT_SECRET) non configurate su Render")

    now = time.time()
    if _token_cache["access_token"] and now < (_token_cache["expires_at"] - 60):
        return _token_cache["access_token"]

    url = f"{FEDEX_BASE_URL}/oauth/token"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            url,
            data={
                "grant_type": "client_credentials",
                "client_id": FEDEX_CLIENT_ID,
                "client_secret": FEDEX_CLIENT_SECRET,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if resp.status_code != 200:
            logger.error("FedEx OAuth failed (%s): %s", resp.status_code, resp.text)
            raise RuntimeError(f"Errore autenticazione FedEx ({resp.status_code})")
        data = resp.json()
        token = data.get("access_token")
        expires_in = int(data.get("expires_in", 3600))
        if not token:
            raise RuntimeError("Token OAuth FedEx mancante nella risposta")
        _token_cache["access_token"] = token
        _token_cache["expires_at"] = now + expires_in
        return token


def _clean_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 6:
        return "390200000000"
    return digits[:15]


def _normalize_postal_code(postal_code: str, country_code: str) -> str:
    raw = (postal_code or "").strip().upper()
    cc = (country_code or "IT").strip().upper()
    if cc == "IT":
        digits = re.sub(r"\D", "", raw)
        return digits.zfill(5)[:5] if digits else "20121"
    if cc == "US":
        m = re.match(r"^(\d{5})(?:[-\s]?(\d{4}))?$", raw)
        if m:
            return f"{m.group(1)}-{m.group(2)}" if m.group(2) else m.group(1)
        digits = re.sub(r"\D", "", raw)
        return digits[:5] if len(digits) >= 5 else raw
    return raw


async def validate_fedex_postal(country_code: str, postal_code: str, default_province: str = "") -> Optional[Dict[str, Any]]:
    """Valida CAP/località tramite FedEx Country/Postal API (usata da extras.py in /api/geo/lookup)."""
    if not is_fedex_configured():
        return None
    cc = (country_code or "IT").strip().upper()
    if cc == "UK":
        cc = "GB"
    cap = _normalize_postal_code(postal_code, cc)
    if not cap:
        return None
    try:
        token = await get_fedex_token()
    except Exception:
        return None

    url = f"{FEDEX_BASE_URL}/country/v1/postal/validate"
    payload = {
        "carrierCode": "FDXE",
        "countryCode": cc,
        "postalCode": cap,
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "X-locale": "it_IT",
                },
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
    except Exception:
        return None

    out = data.get("output") or {}
    loc_list = out.get("locationDescriptions") or []
    if not loc_list:
        return {"valid": False, "cap": cap, "cities": [], "city": "", "province": default_province}

    cities: List[str] = []
    province = default_province
    for item in loc_list:
        c_name = (item.get("city") or "").strip().title()
        if c_name and c_name not in cities:
            cities.append(c_name)
        if not province and item.get("stateOrProvinceCode"):
            province = str(item["stateOrProvinceCode"]).strip().upper()

    return {
        "valid": True,
        "cap": out.get("cleanedPostalCode") or cap,
        "cities": cities,
        "city": cities[0] if cities else "",
        "province": province,
    }


def _format_address(addr: Dict[str, Any], allow_empty_street: bool = False) -> Dict[str, Any]:
    cc = (addr.get("country") or "IT").strip().upper()
    if cc == "UK":
        cc = "GB"
    raw_street = (addr.get("address") or "").strip()
    out: Dict[str, Any] = {
        "city": (addr.get("city") or "").strip()[:35],
        "postalCode": _normalize_postal_code(addr.get("postal_code", ""), cc),
        "countryCode": cc,
    }
    if raw_street:
        out["streetLines"] = [raw_street[:35]]
    elif not allow_empty_street:
        out["streetLines"] = ["Via Roma 1"]
    prov = re.sub(r"[^A-Z0-9]", "", (addr.get("province") or "").strip().upper())
    if cc in STATE_REQUIRED_COUNTRIES and len(prov) in (2, 3):
        out["stateOrProvinceCode"] = prov
    return out


def _format_contact(addr: Dict[str, Any]) -> Dict[str, Any]:
    company = (addr.get("company_name") or "Cliente").strip()[:35]
    person = (addr.get("reference") or company).strip()[:35]
    contact: Dict[str, Any] = {
        "personName": person,
        "companyName": company,
        "phoneNumber": _clean_phone(addr.get("phone", "")),
    }
    if addr.get("email"):
        contact["emailAddress"] = addr["email"].strip()[:80]
    return contact


def _build_line_items(parcels: List[Dict[str, Any]], parcel_type: str = "pacco", insured_value: float = 0.0) -> List[Dict[str, Any]]:
    items = []
    per_pkg_insured = round(insured_value / max(1, len(parcels)), 2) if insured_value > 0 else 0.0
    for idx, p in enumerate(parcels, start=1):
        weight_val = max(0.1, round(float(p.get("weight", 1.0)), 2))
        entry: Dict[str, Any] = {
            "sequenceNumber": idx,
            "weight": {
                "units": "KG",
                "value": weight_val,
            },
        }
        if parcel_type not in ("busta_documenti", "documenti"):
            entry["dimensions"] = {
                "length": max(1, int(round(float(p.get("length", 30))))),
                "width": max(1, int(round(float(p.get("width", 20))))),
                "height": max(1, int(round(float(p.get("height", 15))))),
                "units": "CM",
            }
        if per_pkg_insured > 0:
            entry["declaredValue"] = {
                "amount": per_pkg_insured,
                "currency": "EUR",
            }
        items.append(entry)
    return items


def _build_customs_clearance_detail(
    *,
    acct: str,
    sender_country: str,
    parcels: List[Dict[str, Any]],
    parcel_type: str,
    incoterms: str,
    customs_value: float,
    customs_currency: str,
    hs_code: str,
    goods_description: str,
) -> Dict[str, Any]:
    total_w = max(0.1, round(sum(float(p.get("weight", 1.0)) for p in parcels), 2))
    is_docs = parcel_type in ("busta_documenti", "documenti")
    decl_val = round(float(customs_value or (1.0 if is_docs else 50.0)), 2)
    curr = (customs_currency or "EUR").upper()
    duties_payor = (
        {
            "paymentType": "SENDER",
            "payor": {"responsibleParty": {"accountNumber": {"value": acct}}},
        }
        if (incoterms or "DAP").upper() == "DDP"
        else {"paymentType": "RECIPIENT"}
    )
    commodity: Dict[str, Any] = {
        "description": (goods_description or ("Business Documents" if is_docs else "Commercial Goods"))[:450],
        "countryOfManufacture": (sender_country or "IT").upper(),
        "quantity": 1,
        "quantityUnits": "PCS",
        "unitPrice": {"amount": decl_val, "currency": curr},
        "customsValue": {"amount": decl_val, "currency": curr},
        "weight": {"units": "KG", "value": total_w},
    }
    if hs_code:
        commodity["harmonizedCode"] = re.sub(r"[^0-9A-Za-z.]", "", hs_code)[:14]

    return {
        "dutiesPayment": duties_payor,
        "isDocumentOnly": is_docs,
        "commodities": [commodity],
    }


def _build_shipment_special_services(
    saturday_delivery: bool = False,
    cod_amount: float = 0.0,
    etd_document_ids: Optional[List[str]] = None,
    pickup_point: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    types: List[str] = []
    detail: Dict[str, Any] = {}

    if saturday_delivery:
        types.append("SATURDAY_DELIVERY")

    if cod_amount and cod_amount > 0:
        types.append("COD")
        detail["shipmentCODDetail"] = {
            "codCollectionType": "ANY",
            "codCollectionAmount": {
                "amount": round(float(cod_amount), 2),
                "currency": "EUR",
            },
        }

    if pickup_point and pickup_point.get("carrier_id") == "tnt" and pickup_point.get("id"):
        loc_id = str(pickup_point["id"]).strip()
        if not loc_id.startswith("FDX-SBX"):
            types.append("HOLD_AT_LOCATION")
            detail["holdAtLocationDetail"] = {
                "locationId": loc_id,
            }

    if etd_document_ids:
        types.append("ELECTRONIC_TRADE_DOCUMENTS")
        detail["etdDetail"] = {
            "attachedDocuments": [
                {
                    "documentType": "PRO_FORMA_INVOICE",
                    "documentId": doc_id,
                }
                for doc_id in etd_document_ids
            ]
        }

    if not types:
        return None
    detail["specialServiceTypes"] = types
    return detail


def _extract_error_message(resp_json: Any, fallback: str) -> str:
    if isinstance(resp_json, dict):
        errors = resp_json.get("errors") or []
        if errors and isinstance(errors, list):
            msgs = [f"{e.get('code', '')}: {e.get('message', '')}".strip(": ") for e in errors if isinstance(e, dict)]
            if msgs:
                return " · ".join(msgs)
    return fallback


async def _geocode_fedex_fallback(address: Dict[str, Any]) -> Tuple[float, float]:
    cc = (address.get("country") or "IT").strip().upper()
    cap = (address.get("postal_code") or "").strip()
    city = (address.get("city") or "").strip()
    try:
        async with httpx.AsyncClient(timeout=4.0, headers={"User-Agent": "SpedPortal-FedExGeo/1.0"}) as client:
            r = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"postalcode": cap, "city": city, "countrycodes": cc.lower(), "format": "json", "limit": 1},
            )
            if r.status_code == 200 and r.json():
                hit = r.json()[0]
                return float(hit["lat"]), float(hit["lon"])
    except Exception:
        pass
    return (45.4642, 9.1900) if cc == "IT" else (40.4168, -3.7038)


async def get_fedex_transit_times(
    sender: Dict[str, Any],
    recipient: Dict[str, Any],
    parcels: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    if not is_fedex_configured():
        return []
    try:
        token = await get_fedex_token()
    except Exception:
        return []

    total_weight = max(0.1, round(sum(float(p.get("weight", 1.0)) for p in parcels), 2))
    payload = {
        "carrierCodes": ["FDXE", "FDXG"],
        "requestedShipment": {
            "shipper": {"address": _format_address(sender)},
            "recipient": {"address": _format_address(recipient)},
            "shipDatestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "pickupType": "USE_SCHEDULED_PICKUP",
            "requestedPackageLineItems": [
                {
                    "weight": {"units": "KG", "value": total_weight},
                }
            ],
        },
    }

    url = f"{FEDEX_BASE_URL}/availability/v1/transitTimes"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "X-locale": "it_IT",
                },
            )
            if resp.status_code != 200:
                return []
            data = resp.json()
    except Exception:
        return []

    out = []
    details = ((data.get("output") or {}).get("transitTimes") or [{}])[0].get("transitTimeDetails") or []
    for d in details:
        svc = d.get("serviceType", "")
        commit = d.get("commit") or {}
        date_detail = commit.get("dateDetail") or {}
        out.append({
            "service_type": svc,
            "service_name": d.get("serviceName") or FEDEX_SERVICE_NAMES.get(svc, svc),
            "delivery_date": date_detail.get("dayFormat") or commit.get("commitTimestamp") or "",
            "transit_time": (commit.get("transitTime") or "").replace("_", " "),
        })
    return out


class FedExProvider(CarrierProvider):
    """Connettore ufficiale FedEx REST API v1 (OAuth2, Rate, Ship, Label, Cancel, Track, POD, Validate, Locations, Pickup)."""

    carrier_id = "tnt"
    carrier_name = "FedEx"

    def is_configured(self) -> bool:
        return is_fedex_configured()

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
        pickup_requested: bool = False,
        **kwargs,
    ) -> List[Dict[str, Any]]:
        token = await get_fedex_token()
        acct = (account_number or "").strip()
        if not acct:
            raise RuntimeError("Numero conto FedEx (9 cifre) non configurato")

        s_cc = (sender.get("country") or "IT").strip().upper()
        r_cc = (recipient.get("country") or "IT").strip().upper()
        is_cross_border = s_cc != r_cc

        rec_addr = _format_address(recipient)
        if residential_delivery:
            rec_addr["residential"] = True

        packaging = FEDEX_PACKAGING_MAP.get(parcel_type, "YOUR_PACKAGING")
        if packaging == "FEDEX_ENVELOPE" and sum(float(p.get("weight", 0)) for p in parcels) > 0.5:
            packaging = "FEDEX_PAK"

        req_ship: Dict[str, Any] = {
            "shipper": {"address": _format_address(sender)},
            "recipient": {"address": rec_addr},
            "pickupType": "CONTACT_FEDEX_TO_SCHEDULE" if pickup_requested else "USE_SCHEDULED_PICKUP",
            "packagingType": packaging,
            "rateRequestType": ["ACCOUNT"],
            "requestedPackageLineItems": _build_line_items(parcels, parcel_type=parcel_type, insured_value=insured_value),
        }

        special_svcs = _build_shipment_special_services(
            saturday_delivery=saturday_delivery,
            cod_amount=cod_amount,
        )
        if special_svcs:
            req_ship["shipmentSpecialServices"] = special_svcs

        # FedEx Rate API richiede customsClearanceDetail per qualsiasi tratta internazionale (anche Intra-UE)
        if customs_required or is_cross_border:
            req_ship["customsClearanceDetail"] = _build_customs_clearance_detail(
                acct=acct,
                sender_country=s_cc,
                parcels=parcels,
                parcel_type=parcel_type,
                incoterms=incoterms,
                customs_value=customs_value,
                customs_currency=customs_currency,
                hs_code=hs_code,
                goods_description=goods_description,
            )

        payload = {
            "accountNumber": {"value": acct},
            "rateRequestControlParameters": {
                "returnTransitTimes": True,
            },
            "requestedShipment": req_ship,
        }

        url = f"{FEDEX_BASE_URL}/rate/v1/rates/quotes"
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "X-locale": "it_IT",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_error_message(data, f"Errore tariffe FedEx ({resp.status_code})")
                logger.warning("FedEx Rate API error (%s): %s", resp.status_code, msg)
                raise RuntimeError(msg)

        rate_details = (data.get("output") or {}).get("rateReplyDetails") or []
        results: List[Dict[str, Any]] = []

        for item in rate_details:
            svc_type = item.get("serviceType", "INTERNATIONAL_PRIORITY")
            svc_name = item.get("serviceName") or FEDEX_SERVICE_NAMES.get(svc_type, f"FedEx {svc_type.replace('_', ' ').title()}")
            rated_list = item.get("ratedShipmentDetails") or []
            chosen = None
            for r in rated_list:
                if r.get("rateType") == "ACCOUNT":
                    chosen = r
                    break
            if not chosen and rated_list:
                chosen = rated_list[0]
            if not chosen:
                continue

            total_net = chosen.get("totalNetCharge")
            if isinstance(total_net, dict):
                amount = float(total_net.get("amount", 0))
                currency = total_net.get("currency", "EUR")
            else:
                amount = float(total_net or 0)
                currency = chosen.get("currency", "EUR")

            if amount <= 0:
                continue

            ship_rate_detail = chosen.get("shipmentRateDetail") or {}
            raw_base = ship_rate_detail.get("totalBaseCharge")
            base_charge = float(raw_base.get("amount", 0) if isinstance(raw_base, dict) else (raw_base or 0))
            if base_charge <= 0:
                base_charge = amount

            surcharges_list = []
            for sc in (ship_rate_detail.get("surCharges") or []):
                sc_amt = float(sc.get("amount", 0) or 0)
                if sc_amt > 0:
                    surcharges_list.append({
                        "type": sc.get("surchargeType", "SURCHARGE"),
                        "label": sc.get("description") or sc.get("surchargeType", "Supplemento"),
                        "amount": round(sc_amt, 2),
                    })
            surcharges_total = round(sum(x["amount"] for x in surcharges_list), 2)
            if abs((base_charge + surcharges_total) - amount) > 0.05:
                base_charge = round(max(0.0, amount - surcharges_total), 2)

            transit_days = FEDEX_TRANSIT_DAYS.get(svc_type, 2)
            commit_hint = ""
            commit = item.get("commit") or {}
            date_detail = commit.get("dateDetail") or {}
            if date_detail.get("dayFormat"):
                commit_hint = f"Consegna stimata {date_detail['dayFormat']}"
            elif commit.get("transitDays"):
                td_str = str(commit["transitDays"])
                m_days = re.search(r"(\d+)", td_str)
                if m_days:
                    transit_days = int(m_days.group(1))
                elif "ONE" in td_str:
                    transit_days = 1
                elif "TWO" in td_str:
                    transit_days = 2
                elif "THREE" in td_str:
                    transit_days = 3

            results.append({
                "service_type": svc_type,
                "service_name": svc_name,
                "carrier_cost": round(amount, 2),
                "base_charge": round(base_charge, 2),
                "surcharges": surcharges_total,
                "surcharge_list": surcharges_list,
                "currency": currency,
                "transit_days": transit_days,
                "commit_hint": commit_hint,
            })

        return results

    async def upload_etd_document(
        self,
        token: str,
        doc_type: str,
        file_name: str,
        file_base64: str,
        origin_country: str,
        dest_country: str,
    ) -> Optional[str]:
        clean_b64 = file_base64.split(",", 1)[1] if "," in file_base64 else file_base64
        fedex_doc_type = FEDEX_DOC_TYPE_MAP.get(doc_type, "PRO_FORMA_INVOICE")
        url = f"{FEDEX_BASE_URL}/documents/v1/etds/upload"
        payload = {
            "document": {
                "workflowName": "ETDPreshipment",
                "carrierCode": "FDXE",
                "name": file_name or "invoice.pdf",
                "contentType": "application/pdf",
                "meta": {
                    "shipDocumentType": fedex_doc_type,
                    "originCountryCode": origin_country,
                    "destinationCountryCode": dest_country,
                },
            }
        }
        try:
            import base64
            file_bytes = base64.b64decode(clean_b64)
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {token}"},
                    data={"document": __import__("json").dumps(payload["document"])},
                    files={"attachment": (file_name or "invoice.pdf", file_bytes, "application/pdf")},
                )
                if resp.status_code in (200, 201):
                    data = resp.json()
                    doc_id = (data.get("output") or {}).get("meta", {}).get("documentId") or (data.get("output") or {}).get("documentId")
                    if doc_id:
                        return str(doc_id)
                logger.warning("FedEx ETD upload non riuscito (%s): %s", resp.status_code, resp.text[:300])
        except Exception as e:
            logger.warning("FedEx ETD upload exception: %s", e)
        return None

    async def create_shipment(
        self,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        service_type: str = "INTERNATIONAL_PRIORITY",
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
        **kwargs,
    ) -> Dict[str, Any]:
        token = await get_fedex_token()
        acct = (account_number or "").strip()
        if not acct:
            raise RuntimeError("Numero conto FedEx non configurato")

        s_cc = (sender.get("country") or "IT").strip().upper()
        r_cc = (recipient.get("country") or "IT").strip().upper()
        is_cross_border = s_cc != r_cc

        uploaded_doc_ids: List[str] = []
        paperless_ok = False
        if customs_required and etd_docs:
            for doc in etd_docs:
                if doc.get("base64"):
                    doc_id = await self.upload_etd_document(
                        token=token,
                        doc_type=doc.get("doc_type", "PRO_FORMA_INVOICE"),
                        file_name=doc.get("file_name", "document.pdf"),
                        file_base64=doc["base64"],
                        origin_country=s_cc,
                        dest_country=r_cc,
                    )
                    if doc_id:
                        uploaded_doc_ids.append(doc_id)
            paperless_ok = len(uploaded_doc_ids) > 0

        rec_addr = _format_address(recipient)
        if residential_delivery:
            rec_addr["residential"] = True

        packaging = FEDEX_PACKAGING_MAP.get(parcel_type, "YOUR_PACKAGING")
        if packaging == "FEDEX_ENVELOPE" and sum(float(p.get("weight", 0)) for p in parcels) > 0.5:
            packaging = "FEDEX_PAK"

        ship_payload: Dict[str, Any] = {
            "shipper": {
                "contact": _format_contact(sender),
                "address": _format_address(sender),
            },
            "recipients": [
                {
                    "contact": _format_contact(recipient),
                    "address": rec_addr,
                }
            ],
            "shipDatestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "serviceType": service_type or "INTERNATIONAL_PRIORITY",
            "packagingType": packaging,
            "pickupType": "USE_SCHEDULED_PICKUP",
            "blockInsightVisibility": False,
            "shippingChargesPayment": {
                "paymentType": "SENDER",
                "payor": {
                    "responsibleParty": {
                        "accountNumber": {"value": acct},
                    }
                },
            },
            "labelSpecification": {
                "imageType": "PDF",
                "labelStockType": "PAPER_4X6",
            },
            "requestedPackageLineItems": _build_line_items(parcels, parcel_type=parcel_type, insured_value=insured_value),
        }

        special_svcs = _build_shipment_special_services(
            saturday_delivery=saturday_delivery,
            cod_amount=cod_amount,
            etd_document_ids=uploaded_doc_ids if paperless_ok else None,
            pickup_point=pickup_point,
        )
        if special_svcs:
            ship_payload["shipmentSpecialServices"] = special_svcs

        if customs_required or is_cross_border:
            ship_payload["customsClearanceDetail"] = _build_customs_clearance_detail(
                acct=acct,
                sender_country=s_cc,
                parcels=parcels,
                parcel_type=parcel_type,
                incoterms=incoterms,
                customs_value=customs_value,
                customs_currency=customs_currency,
                hs_code=hs_code,
                goods_description=goods_description,
            )

        payload = {
            "labelResponseOptions": "LABEL",
            "accountNumber": {"value": acct},
            "requestedShipment": ship_payload,
        }

        url = f"{FEDEX_BASE_URL}/ship/v1/shipments"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "X-locale": "it_IT",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code not in (200, 201):
                msg = _extract_error_message(data, f"Errore creazione spedizione FedEx ({resp.status_code})")
                logger.error("FedEx Ship API error (%s): %s", resp.status_code, msg)
                raise RuntimeError(msg)

        tx_shipments = (data.get("output") or {}).get("transactionShipments") or []
        if not tx_shipments:
            raise RuntimeError("Nessuna spedizione restituita da FedEx")

        tx = tx_shipments[0]
        master_tracking = tx.get("masterTrackingNumber") or ""
        piece_responses = tx.get("pieceResponses") or []
        if not master_tracking and piece_responses:
            master_tracking = piece_responses[0].get("trackingNumber") or ""

        label_b64 = ""
        for doc in (tx.get("shipmentDocuments") or []):
            if doc.get("encodedLabel"):
                label_b64 = doc["encodedLabel"]
                break
        if not label_b64 and piece_responses:
            for doc in (piece_responses[0].get("packageDocuments") or []):
                if doc.get("encodedLabel"):
                    label_b64 = doc["encodedLabel"]
                    break

        return {
            "tracking_number": master_tracking,
            "service_type": service_type,
            "service_name": FEDEX_SERVICE_NAMES.get(service_type, f"FedEx {service_type}"),
            "label_pdf_base64": label_b64,
            "paperless_ok": paperless_ok,
            "fallback_paper": bool(customs_required and not paperless_ok),
        }

    async def cancel_shipment(
        self,
        account_number: str,
        tracking_number: str,
        sender_country_code: str = "IT",
        **kwargs,
    ) -> Dict[str, Any]:
        token = await get_fedex_token()
        acct = (account_number or "").strip()
        trk = (tracking_number or "").strip()
        if not acct or not trk:
            raise RuntimeError("Account o tracking mancante per cancellazione FedEx")

        payload = {
            "accountNumber": {"value": acct},
            "trackingNumber": trk,
            "senderCountryCode": (sender_country_code or "IT").upper(),
            "deletionControl": "DELETE_ALL_PACKAGES",
        }
        url = f"{FEDEX_BASE_URL}/ship/v1/shipments/cancel"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.put(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "X-locale": "it_IT",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_error_message(data, f"Errore annullamento FedEx ({resp.status_code})")
                raise RuntimeError(msg)
        return {"cancelled": True, "message": "Spedizione FedEx annullata"}

    async def track_shipment(self, tracking_number: str) -> Optional[Dict[str, Any]]:
        trk = (tracking_number or "").strip()
        if not trk or not is_fedex_configured():
            return None
        try:
            token = await get_fedex_token()
        except Exception:
            return None

        url = f"{FEDEX_BASE_URL}/track/v1/trackingnumbers"
        payload = {
            "includeDetailedScans": True,
            "trackingInfo": [{"trackingNumberInfo": {"trackingNumber": trk}}],
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                        "X-locale": "it_IT",
                    },
                )
                if resp.status_code != 200:
                    return None
                data = resp.json()
        except Exception:
            return None

        complete = (data.get("output") or {}).get("completeTrackResults") or []
        if not complete:
            return None
        track_results = complete[0].get("trackResults") or []
        if not track_results:
            return None
        tr = track_results[0]
        if tr.get("error"):
            return None

        latest = tr.get("latestStatusDetail") or {}
        code = (latest.get("code") or "").upper()
        derived = (latest.get("derivedCode") or "").upper()
        desc = latest.get("description") or ""

        if code == "DL" or derived == "DL":
            status = "delivered"
        elif code in ("OD", "OFD") or derived in ("OD", "OFD"):
            status = "out_for_delivery"
        elif code in ("CD", "CC") or "CUSTOMS" in desc.upper():
            status = "in_customs"
        elif code in ("DE", "SE", "CA") or derived in ("DE", "EX"):
            status = "exception"
        elif code in ("OC", "PX", "PU") and not tr.get("scanEvents"):
            status = "created"
        else:
            status = "in_transit"

        events = []
        for ev in (tr.get("scanEvents") or []):
            scan_loc = ev.get("scanLocation") or {}
            city = scan_loc.get("city") or ""
            cc = scan_loc.get("countryCode") or ""
            loc_str = f"{city} {cc}".strip()
            events.append({
                "ts": ev.get("date") or "",
                "code": (ev.get("eventType") or "").lower(),
                "label": ev.get("eventDescription") or ev.get("derivedStatus") or "Aggiornamento FedEx",
                "location": loc_str,
            })

        est_del = ""
        actual_del = ""
        for dt_item in (tr.get("dateAndTimes") or []):
            dt_type = dt_item.get("type", "")
            if dt_type == "ACTUAL_DELIVERY":
                actual_del = dt_item.get("dateTime") or ""
            elif dt_type in ("ESTIMATED_DELIVERY", "APPOINTMENT_DELIVERY") and not est_del:
                est_del = dt_item.get("dateTime") or ""

        signed_by = ((tr.get("deliveryDetails") or {}).get("receivedByName") or "").strip()

        return {
            "status": status,
            "events": events,
            "estimated_delivery": est_del,
            "actual_delivery": actual_del,
            "signed_by": signed_by,
        }

    async def get_pod(
        self,
        tracking_number: str,
        account_number: str = "",
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Scarica il PDF ufficiale SPOD (Signature Proof of Delivery) tramite FedEx Track Document API v1."""
        trk = (tracking_number or "").strip()
        if not trk or not is_fedex_configured():
            return None
        try:
            token = await get_fedex_token()
        except Exception:
            return None

        acct_digits = re.sub(r"\D", "", str(account_number or ""))
        spec_attempts: List[Dict[str, Any]] = []
        if len(acct_digits) >= 8:
            spec_attempts.append({
                "trackingNumberInfo": {"trackingNumber": trk},
                "accountNumber": acct_digits,
            })
        spec_attempts.append({
            "trackingNumberInfo": {"trackingNumber": trk},
        })

        url = f"{FEDEX_BASE_URL}/track/v1/trackingdocuments"
        async with httpx.AsyncClient(timeout=20.0) as client:
            for spec in spec_attempts:
                payload = {
                    "trackDocumentDetail": {
                        "documentType": "SIGNATURE_PROOF_OF_DELIVERY",
                        "documentFormat": "PDF",
                    },
                    "trackDocumentSpecification": [spec],
                }
                try:
                    resp = await client.post(
                        url,
                        json=payload,
                        headers={
                            "Authorization": f"Bearer {token}",
                            "Content-Type": "application/json",
                            "X-locale": "it_IT",
                        },
                    )
                    if resp.status_code != 200:
                        logger.info(
                            "FedEx SPOD attempt (with_acct=%s) HTTP %s: %s",
                            bool(spec.get("accountNumber")),
                            resp.status_code,
                            resp.text[:200],
                        )
                        continue
                    data = resp.json()
                    out = data.get("output") or {}
                    docs = out.get("documents") or []
                    for doc in docs:
                        if isinstance(doc, str) and doc.strip():
                            return {
                                "official": True,
                                "pdf_base64": doc.strip(),
                                "source": "fedex_api",
                            }
                        if isinstance(doc, dict):
                            b64 = (
                                doc.get("encodedDocument")
                                or doc.get("content")
                                or doc.get("document")
                                or ""
                            ).strip()
                            if b64:
                                return {
                                    "official": True,
                                    "pdf_base64": b64,
                                    "source": "fedex_api",
                                }
                except Exception as e:
                    logger.warning("FedEx SPOD exception (%s): %s", trk, e)

        return None

    async def validate_address(self, address: Dict[str, Any]) -> Dict[str, Any]:
        if not is_fedex_configured():
            return {"supported": False}
        try:
            token = await get_fedex_token()
        except Exception:
            return {"supported": False}

        url = f"{FEDEX_BASE_URL}/address/v1/addresses/resolve"
        payload = {
            "addressesToValidate": [
                {
                    "address": _format_address(address),
                }
            ]
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                        "X-locale": "it_IT",
                    },
                )
                if resp.status_code != 200:
                    return {"supported": False}
                data = resp.json()
        except Exception:
            return {"supported": False}

        resolved_list = (data.get("output") or {}).get("resolvedAddresses") or []
        if not resolved_list:
            return {"supported": False}
        item = resolved_list[0]
        classification = (item.get("classification") or "UNKNOWN").upper()
        attrs = item.get("attributes") or {}
        resolved_flag = str(attrs.get("Resolved", "true")).lower() == "true"
        msgs = [m.get("message", "") for m in (item.get("customerMessages") or []) if m.get("message")]
        return {
            "supported": True,
            "resolved": resolved_flag,
            "classification": classification,
            "is_residential": classification == "RESIDENTIAL",
            "messages": msgs,
        }

    async def search_locations(
        self,
        address: Dict[str, Any],
        radius_km: int = 25,
    ) -> List[Dict[str, Any]]:
        """Cerca punti di ritiro FedEx Location / Locker vicini all'indirizzo o CAP destinatario."""
        if not is_fedex_configured():
            return []
        try:
            token = await get_fedex_token()
        except Exception:
            return []

        url = f"{FEDEX_BASE_URL}/location/v1/locations"
        has_street = bool((address.get("address") or "").strip())
        formatted_addr = _format_address(address, allow_empty_street=True)

        criteria_order = ["ADDRESS", "POSTAL_CODE"] if has_street else ["POSTAL_CODE", "ADDRESS"]
        details = []

        async with httpx.AsyncClient(timeout=15.0) as client:
            for criterion in criteria_order:
                addr_for_req = dict(formatted_addr)
                if criterion == "ADDRESS" and not addr_for_req.get("streetLines"):
                    addr_for_req["streetLines"] = ["Main St"]
                payload = {
                    "locationsSummaryRequestControlParameters": {
                        "distance": {"units": "KM", "value": max(1, min(50, int(radius_km)))},
                        "maxResults": 12,
                    },
                    "location": {
                        "address": addr_for_req,
                    },
                    "locationSearchCriterion": criterion,
                    "locationTypes": ["FEDEX_ONSITE", "FEDEX_OFFICE", "FEDEX_LOCKER", "FEDEX_AUTHORIZED_SHIP_CENTER"],
                    "multipleMatchesAction": "RETURN_ALL",
                    "sort": {"criteria": "DISTANCE", "order": "ASCENDING"},
                }
                try:
                    resp = await client.post(
                        url,
                        json=payload,
                        headers={
                            "Authorization": f"Bearer {token}",
                            "Content-Type": "application/json",
                            "X-locale": "en_US",
                        },
                    )
                    if resp.status_code != 200:
                        logger.info("FedEx Locations API (%s, %s): %s", criterion, resp.status_code, resp.text[:250])
                        continue
                    data = resp.json()
                    details = (data.get("output") or {}).get("locationDetailList") or []
                    if details:
                        break
                except Exception as e:
                    logger.warning("FedEx Locations exception (%s): %s", criterion, e)

        out: List[Dict[str, Any]] = []
        for idx, d in enumerate(details):
            loc_id = (d.get("locationId") or "").strip()
            contact_addr = d.get("contactAndAddress") or {}
            addr = contact_addr.get("address") or {}
            contact = contact_addr.get("contact") or {}
            geo = d.get("geoPositionalCoordinates") or {}
            dist_obj = d.get("distance") or {}
            dist_val = dist_obj.get("value")
            street_lines = addr.get("streetLines") or []
            street_str = ", ".join(s for s in street_lines if s)
            loc_type = (d.get("locationType") or "FEDEX_LOCATION").replace("_", " ").title()
            name = (
                contact.get("companyName")
                or d.get("locationName")
                or f"FedEx Point {loc_id or idx + 1}"
            )
            out.append({
                "id": loc_id or f"FDX-{idx+1}",
                "carrier_id": "tnt",
                "carrier_name": "FedEx",
                "type": loc_type,
                "name": name,
                "address": street_str,
                "postal_code": addr.get("postalCode") or address.get("postal_code", ""),
                "city": addr.get("city") or address.get("city", ""),
                "province": addr.get("stateOrProvinceCode") or address.get("province", ""),
                "country": addr.get("countryCode") or address.get("country", "IT"),
                "distance_km": round(float(dist_val), 2) if dist_val is not None else None,
                "hours": "Verifica orari punto FedEx",
                "lat": float(geo["latitude"]) if geo.get("latitude") is not None else None,
                "lng": float(geo["longitude"]) if geo.get("longitude") is not None else None,
            })

        if not out and "sandbox" in FEDEX_BASE_URL:
            cc = (address.get("country") or "IT").strip().upper()
            cap = (address.get("postal_code") or "20121").strip()
            city = (address.get("city") or "Milano").strip()
            prov = (address.get("province") or "").strip().upper()
            lat, lng = await _geocode_fedex_fallback(address)
            out = [
                {
                    "id": f"FDX-SBX-{cap}A",
                    "carrier_id": "tnt",
                    "carrier_name": "FedEx",
                    "type": "FedEx Locker / Point (Sandbox)",
                    "name": f"FedEx Self-Service Locker {city}",
                    "address": "Piazza Cavour 5" if cc == "IT" else "Calle Mayor 18",
                    "postal_code": cap,
                    "city": city,
                    "province": prov,
                    "country": cc,
                    "distance_km": 0.9,
                    "hours": "24/7 Self-Service Locker",
                    "lat": round(lat + 0.0028, 6),
                    "lng": round(lng - 0.0021, 6),
                },
                {
                    "id": f"FDX-SBX-{cap}B",
                    "carrier_id": "tnt",
                    "carrier_name": "FedEx",
                    "type": "FedEx Authorized ShipCenter (Sandbox)",
                    "name": f"FedEx Point - Mail & Copy {city}",
                    "address": "Via Solferino 22" if cc == "IT" else "Avenida de América 10",
                    "postal_code": cap,
                    "city": city,
                    "province": prov,
                    "country": cc,
                    "distance_km": 1.6,
                    "hours": "Lun-Ven 09:00-19:00 · Sab 09:30-13:00",
                    "lat": round(lat - 0.0024, 6),
                    "lng": round(lng + 0.0029, 6),
                },
            ]
        return out

    async def schedule_pickup(
        self,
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
    ) -> Dict[str, Any]:
        token = await get_fedex_token()
        acct = (account_number or "").strip()
        if not acct:
            raise RuntimeError("Account FedEx mancante per prenotazione ritiro")

        s_cc = (sender.get("country") or "IT").upper()
        r_cc = (recipient_country or "IT").upper()
        carrier_code = "FDXG" if (s_cc == r_cc == "US") else "FDXE"

        ready_ts = f"{pickup_date}T{ready_time[:5]}:00"
        close_str = f"{close_time[:5]}:00"

        payload = {
            "associatedAccountNumber": {"value": acct},
            "originDetail": {
                "pickupLocation": {
                    "contact": _format_contact(sender),
                    "address": _format_address(sender),
                },
                "readyDateTimestamp": ready_ts,
                "customerCloseTime": close_str,
            },
            "totalWeight": {
                "units": "KG",
                "value": max(0.5, round(float(total_weight), 2)),
            },
            "packageCount": max(1, int(package_count)),
            "carrierCode": carrier_code,
            "trackingNumber": (tracking_number or "").strip(),
        }
        if remarks:
            payload["remarks"] = remarks[:60]

        url = f"{FEDEX_BASE_URL}/pickup/v1/pickups"
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "X-locale": "it_IT",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code not in (200, 201):
                msg = _extract_error_message(data, f"Errore prenotazione ritiro FedEx ({resp.status_code})")
                raise RuntimeError(msg)

        out = data.get("output") or {}
        conf_code = out.get("pickupConfirmationCode") or ""
        loc = out.get("location") or ""
        if not conf_code:
            raise RuntimeError("Codice conferma ritiro non restituito da FedEx")
        return {
            "confirmation_code": str(conf_code),
            "location": str(loc),
        }

    async def cancel_pickup(
        self,
        account_number: str,
        confirmation_code: str,
        scheduled_date: str,
        location: str = "",
    ) -> Dict[str, Any]:
        token = await get_fedex_token()
        acct = (account_number or "").strip()
        payload: Dict[str, Any] = {
            "associatedAccountNumber": {"value": acct},
            "pickupConfirmationCode": confirmation_code,
            "scheduledDate": scheduled_date,
            "carrierCode": "FDXE",
        }
        if location:
            payload["location"] = location

        url = f"{FEDEX_BASE_URL}/pickup/v1/pickups/cancel"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.put(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "X-locale": "it_IT",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_error_message(data, f"Errore annullamento ritiro FedEx ({resp.status_code})")
                raise RuntimeError(msg)
        return {"cancelled": True, "message": "Ritiro FedEx annullato"}


fedex_provider = register_provider(FedExProvider())
