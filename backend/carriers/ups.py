import os
import re
import html
import time
import base64
import logging
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
import httpx

from carriers.base import CarrierProvider, register_provider

logger = logging.getLogger("spedportal.ups")

UPS_BASE_URL = os.environ.get("UPS_BASE_URL", "https://wwwcie.ups.com").rstrip("/")
UPS_CLIENT_ID = os.environ.get("UPS_CLIENT_ID", "").strip()
UPS_CLIENT_SECRET = os.environ.get("UPS_CLIENT_SECRET", "").strip()

_ups_token_cache: Dict[str, Any] = {
    "access_token": None,
    "expires_at": 0.0,
}

UPS_SERVICE_NAMES = {
    "01": "UPS Next Day Air",
    "02": "UPS 2nd Day Air",
    "03": "UPS Ground",
    "07": "UPS Express",
    "08": "UPS Expedited",
    "11": "UPS Standard",
    "12": "UPS 3 Day Select",
    "13": "UPS Next Day Air Saver",
    "14": "UPS Next Day Air Early",
    "54": "UPS Express Plus",
    "59": "UPS 2nd Day Air A.M.",
    "65": "UPS Express Saver",
}

UPS_TRANSIT_DAYS = {
    "14": 1,
    "54": 1,
    "01": 1,
    "13": 1,
    "07": 1,
    "65": 2,
    "02": 2,
    "59": 2,
    "08": 3,
    "12": 3,
    "11": 4,
    "03": 4,
}

UPS_SURCHARGE_DESCRIPTIONS = {
    "100": "Valore Dichiarato / Assicurazione UPS",
    "110": "Contrassegno (COD) UPS",
    "120": "Consegna con Firma Richiesta",
    "121": "Consegna con Firma Adulto",
    "190": "Gestione Speciale / Fuori Sagoma (Additional Handling)",
    "270": "Consegna a Indirizzo Residenziale",
    "375": "Supplemento Carburante UPS (Fuel Surcharge)",
    "376": "Consegna al Sabato UPS",
    "400": "Supplemento Area Remota (Extended Area)",
    "401": "Supplemento Area Remota Estesa",
    "434": "Ritiro a Domicilio UPS (On-Call Pickup)",
    "444": "Supplemento Alta Stagione (Peak / Demand Surcharge)",
    "541": "Consegna presso UPS Access Point",
}

STATE_REQUIRED_COUNTRIES = {"US", "CA", "AU", "IN", "BR", "MX"}


def is_ups_configured() -> bool:
    return bool(UPS_CLIENT_ID and UPS_CLIENT_SECRET)


async def get_ups_token() -> str:
    if not is_ups_configured():
        raise RuntimeError("Credenziali API UPS (UPS_CLIENT_ID / UPS_CLIENT_SECRET) non configurate su Render")

    now = time.time()
    if _ups_token_cache["access_token"] and now < (_ups_token_cache["expires_at"] - 60):
        return _ups_token_cache["access_token"]

    url = f"{UPS_BASE_URL}/security/v1/oauth/token"
    basic = base64.b64encode(f"{UPS_CLIENT_ID}:{UPS_CLIENT_SECRET}".encode()).decode()
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            url,
            data={"grant_type": "client_credentials"},
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        if resp.status_code != 200:
            logger.error("UPS OAuth failed (%s): %s", resp.status_code, resp.text)
            raise RuntimeError(f"Errore autenticazione UPS ({resp.status_code})")
        data = resp.json()
        token = data.get("access_token")
        expires_in = int(data.get("expires_in", 3600))
        if not token:
            raise RuntimeError("Token OAuth UPS mancante nella risposta")
        _ups_token_cache["access_token"] = token
        _ups_token_cache["expires_at"] = now + expires_in
        return token


def _clean_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[:15] if len(digits) >= 6 else "390200000000"


def _normalize_postal(postal_code: str, country_code: str) -> str:
    raw = (postal_code or "").strip().upper()
    cc = (country_code or "IT").strip().upper()
    if cc == "IT":
        digits = re.sub(r"\D", "", raw)
        return digits.zfill(5)[:5] if digits else "20121"
    if cc == "US":
        digits = re.sub(r"\D", "", raw)
        return digits[:5] if len(digits) >= 5 else raw
    return raw


def _fmt_ups_date(d_str: str) -> str:
    digits = re.sub(r"\D", "", str(d_str or ""))
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return ""


def _fmt_ups_time(t_str: str) -> str:
    digits = re.sub(r"\D", "", str(t_str or ""))
    if len(digits) >= 4:
        return f"{digits[:2]}:{digits[2:4]}"
    return ""


def _decode_ups_pod_content(raw_content: str) -> Tuple[Optional[str], str]:
    """
    Decodifica il campo deliveryInformation.pod.content di UPS.
    Restituisce (pdf_base64_se_pdf, testo_pulito_statement).
    """
    raw = (raw_content or "").strip()
    if not raw:
        return None, ""

    text_candidate = raw
    try:
        decoded = base64.b64decode(raw, validate=False)
        if decoded.startswith(b"%PDF"):
            return raw, ""
        text_candidate = decoded.decode("utf-8", errors="ignore")
        if not text_candidate.strip():
            text_candidate = decoded.decode("latin-1", errors="ignore")
    except Exception:
        text_candidate = raw

    cleaned = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text_candidate)
    cleaned = re.sub(r"(?s)<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return None, cleaned[:600]


def _extract_ups_return_tracking(events: List[Dict[str, Any]], original_tn: str = "") -> Optional[str]:
    orig_clean = re.sub(r"\s+", "", (original_tn or "").strip().upper())
    for ev in events:
        lbl = ev.get("label") or ""
        low = lbl.lower()
        if not any(k in low for k in ("return", "reso", "restituit", "rientro")):
            continue
        m = re.search(r"\b(1Z[A-Z0-9]{16})\b", lbl.upper())
        if m and m.group(1) != orig_clean:
            return m.group(1)
    return None


def _classify_ups_status(st_type: str, st_desc: str, events: List[Dict[str, Any]]) -> str:
    latest_label = (events[0].get("label") or "") if events else ""
    combined = f"{st_desc} {latest_label}".lower()

    # 1) Reso al mittente
    if st_type == "RS" or any(k in combined for k in (
        "returned to sender", "returning to sender", "return to sender",
        "returned to shipper", "returning to shipper", "return to shipper",
        "restituit", "reso al mittente", "rientro al mittente", "ritorno al mittente",
    )):
        return "return_to_sender"

    # 2) Consegnata al UPS Access Point / Locker ma non ancora ritirata dal cliente
    pickup_point_hints = (
        "access point", "locker", "ready for pickup", "ready for customer pickup",
        "available for pickup", "hold for pickup", "pronto per il ritiro",
        "pronta per il ritiro", "disponibile per il ritiro", "punto di ritiro",
        "punto ritiro", "in attesa di ritiro", "fermo deposito",
    )
    collected_hints = (
        "picked up by customer", "picked up by receiver", "collected by customer",
        "ritirato dal destinatario", "ritirata dal destinatario", "ritiro effettuato",
        "ritirato dal cliente", "ritirata dal cliente",
    )
    if any(k in combined for k in pickup_point_hints) and not any(c in combined for c in collected_hints):
        return "ready_for_pickup"

    # 3) Consegnata al destinatario finale
    if st_type == "D" or (
        ("delivered" in combined or "consegnat" in combined)
        and not any(neg in combined for neg in ("non consegnat", "mancata", "not delivered", "restituit"))
    ):
        return "delivered"

    if st_type == "O" or "out for delivery" in combined or "in consegna" in combined:
        return "out_for_delivery"
    if "customs" in combined or "dogan" in combined:
        return "in_customs"
    if st_type == "X" or any(k in combined for k in (
        "exception", "eccezion", "giacenz", "hold", "rifiutat", "mancata consegna", "non consegnat",
    )):
        return "exception"
    if st_type == "M":
        return "created"
    return "in_transit"


def _format_ups_address(addr: Dict[str, Any], allow_empty_street: bool = False) -> Dict[str, Any]:
    cc = (addr.get("country") or "IT").strip().upper()
    if cc == "UK":
        cc = "GB"
    raw_street = (addr.get("address") or "").strip()
    out: Dict[str, Any] = {
        "City": (addr.get("city") or "").strip()[:30],
        "PostalCode": _normalize_postal(addr.get("postal_code", ""), cc),
        "CountryCode": cc,
    }
    if raw_street:
        out["AddressLine"] = [raw_street[:35]]
    elif not allow_empty_street:
        out["AddressLine"] = ["Via Roma 1"]
    prov = re.sub(r"[^A-Z0-9]", "", (addr.get("province") or "").strip().upper())
    if cc in STATE_REQUIRED_COUNTRIES and len(prov) in (2, 3):
        out["StateProvinceCode"] = prov
    return out


def _build_ups_packages(parcels: List[Dict[str, Any]], parcel_type: str = "pacco", insured_value: float = 0.0) -> List[Dict[str, Any]]:
    pkgs = []
    pkg_code = "01" if parcel_type in ("busta_documenti", "documenti") else ("04" if parcel_type == "busta_imbottita" else "02")
    per_pkg_ins = round(insured_value / max(1, len(parcels)), 2) if insured_value > 0 else 0.0

    for p in parcels:
        weight_val = max(0.1, round(float(p.get("weight", 1.0)), 2))
        entry: Dict[str, Any] = {
            "Packaging": {"Code": pkg_code},
            "PackagingType": {"Code": pkg_code},
            "PackageWeight": {
                "UnitOfMeasurement": {"Code": "KGS"},
                "Weight": str(weight_val),
            },
        }
        if pkg_code == "02":
            entry["Dimensions"] = {
                "UnitOfMeasurement": {"Code": "CM"},
                "Length": str(max(1, int(round(float(p.get("length", 30)))))),
                "Width": str(max(1, int(round(float(p.get("width", 20)))))),
                "Height": str(max(1, int(round(float(p.get("height", 15)))))),
            }
        if per_pkg_ins > 0:
            entry["PackageServiceOptions"] = {
                "DeclaredValue": {
                    "CurrencyCode": "EUR",
                    "MonetaryValue": f"{per_pkg_ins:.2f}",
                }
            }
        pkgs.append(entry)
    return pkgs


def _extract_ups_error(data: Any, fallback: str) -> str:
    if isinstance(data, dict):
        resp = data.get("response") or data
        errors = resp.get("errors") or []
        if errors and isinstance(errors, list):
            msgs = [f"{e.get('code', '')}: {e.get('message', '')}".strip(": ") for e in errors if isinstance(e, dict)]
            if msgs:
                return " · ".join(msgs)
    return fallback


async def _geocode_ups_fallback(address: Dict[str, Any]) -> Tuple[float, float]:
    cc = (address.get("country") or "IT").strip().upper()
    cap = (address.get("postal_code") or "").strip()
    city = (address.get("city") or "").strip()
    try:
        async with httpx.AsyncClient(timeout=4.0, headers={"User-Agent": "SpedPortal-UPSGeo/1.0"}) as client:
            r = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"postalcode": cap, "city": city, "countrycodes": cc.lower(), "format": "json", "limit": 1},
            )
            if r.status_code == 200 and r.json():
                hit = r.json()[0]
                return float(hit["lat"]), float(hit["lon"])
    except Exception:
        pass
    return (45.4642, 9.1900) if cc == "IT" else (33.7490, -84.3880)


class UPSProvider(CarrierProvider):
    """Connettore ufficiale UPS REST API (OAuth2, Rating, Shipping, Void, Tracking, POD, Address Validation, Locator, Pickup)."""

    carrier_id = "ups"
    carrier_name = "UPS"

    def is_configured(self) -> bool:
        return is_ups_configured()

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
        token = await get_ups_token()
        acct = (account_number or "").strip().upper()
        if not acct:
            raise RuntimeError("Codice cliente UPS (6 caratteri) non configurato")

        rec_addr = _format_ups_address(recipient)
        if residential_delivery:
            rec_addr["ResidentialAddressIndicator"] = ""

        shipment_obj: Dict[str, Any] = {
            "Shipper": {
                "Name": (sender.get("company_name") or "Mittente")[:35],
                "ShipperNumber": acct,
                "Address": _format_ups_address(sender),
            },
            "ShipTo": {
                "Name": (recipient.get("company_name") or "Destinatario")[:35],
                "Address": rec_addr,
            },
            "ShipFrom": {
                "Name": (sender.get("company_name") or "Mittente")[:35],
                "Address": _format_ups_address(sender),
            },
            "PaymentDetails": {
                "ShipmentCharge": [
                    {
                        "Type": "01",
                        "BillShipper": {"AccountNumber": acct},
                    }
                ]
            },
            "NumOfPieces": str(len(parcels)),
            "Package": _build_ups_packages(parcels, parcel_type=parcel_type, insured_value=insured_value),
            "ShipmentRatingOptions": {
                "NegotiatedRatesIndicator": "",
            },
        }

        svc_opts: Dict[str, Any] = {}
        if saturday_delivery:
            svc_opts["SaturdayDeliveryIndicator"] = ""
        if cod_amount and cod_amount > 0:
            svc_opts["COD"] = {
                "CODFundsCode": "1",
                "CODAmount": {
                    "CurrencyCode": "EUR",
                    "MonetaryValue": f"{float(cod_amount):.2f}",
                },
            }
        if svc_opts:
            shipment_obj["ShipmentServiceOptions"] = svc_opts

        payload = {
            "RateRequest": {
                "Request": {"RequestOption": "Shop"},
                "PickupType": {"Code": "03" if pickup_requested else "01"},
                "CustomerClassification": {"Code": "00"},
                "Shipment": shipment_obj,
            }
        }

        url = f"{UPS_BASE_URL}/api/rating/v2403/Shop"
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "transId": f"sp-{int(time.time() * 1000)}",
                    "transactionSrc": "SpedPortal",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_ups_error(data, f"Errore tariffe UPS ({resp.status_code})")
                logger.warning("UPS Rating API error (%s): %s", resp.status_code, msg)
                raise RuntimeError(msg)

        rated_list = ((data.get("RateResponse") or {}).get("RatedShipment")) or []
        if isinstance(rated_list, dict):
            rated_list = [rated_list]

        results: List[Dict[str, Any]] = []
        for item in rated_list:
            svc_code = ((item.get("Service") or {}).get("Code") or "11").strip()
            svc_name = UPS_SERVICE_NAMES.get(svc_code, f"UPS Service {svc_code}")

            neg = (item.get("NegotiatedRateCharges") or {}).get("TotalCharge")
            tot_obj = neg if (neg and float(neg.get("MonetaryValue", 0)) > 0) else (item.get("TotalCharges") or {})
            amount = float(tot_obj.get("MonetaryValue", 0) or 0)
            currency = tot_obj.get("CurrencyCode", "EUR")
            if amount <= 0:
                continue

            trans_obj = item.get("TransportationCharges") or {}
            base_charge = float(trans_obj.get("MonetaryValue", 0) or 0)
            if base_charge <= 0 or base_charge > amount:
                base_charge = amount

            surcharges_list = []
            for sc in (item.get("ItemizedCharges") or []):
                sc_amt = float(sc.get("MonetaryValue", 0) or 0)
                if sc_amt > 0:
                    sc_code = str(sc.get("Code", "") or "").strip()
                    sc_label = (
                        UPS_SURCHARGE_DESCRIPTIONS.get(sc_code)
                        or (sc.get("Description") or "").strip()
                        or (f"Supplemento UPS ({sc_code})" if sc_code else "Supplemento UPS")
                    )
                    surcharges_list.append({
                        "type": sc_code or "UPS_CHARGE",
                        "label": sc_label,
                        "amount": round(sc_amt, 2),
                    })
            surcharges_total = round(sum(x["amount"] for x in surcharges_list), 2)
            diff_surch = round(amount - base_charge, 2)
            if surcharges_total == 0 and diff_surch > 0.01:
                surcharges_list.append({"type": "FUEL_OTHER", "label": "Supplemento Carburante / Oneri UPS", "amount": diff_surch})
                surcharges_total = diff_surch
            elif abs((base_charge + surcharges_total) - amount) > 0.05:
                base_charge = round(max(0.0, amount - surcharges_total), 2)

            transit_days = UPS_TRANSIT_DAYS.get(svc_code, 2)
            commit_hint = ""
            guar = item.get("GuaranteedDelivery") or {}
            if guar.get("BusinessDaysInTransit"):
                try:
                    transit_days = int(guar["BusinessDaysInTransit"])
                except Exception:
                    pass
            if guar.get("DeliveryByTime"):
                commit_hint = f"Entro le {guar['DeliveryByTime']}"

            results.append({
                "service_type": svc_code,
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

    async def create_shipment(
        self,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        service_type: str = "11",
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
        token = await get_ups_token()
        acct = (account_number or "").strip().upper()
        if not acct:
            raise RuntimeError("Codice cliente UPS non configurato")

        rec_addr = _format_ups_address(recipient)
        if residential_delivery and not pickup_point:
            rec_addr["ResidentialAddressIndicator"] = ""

        shipment_payload: Dict[str, Any] = {
            "Description": (goods_description or "Merce commerciale")[:50],
            "Shipper": {
                "Name": (sender.get("company_name") or "Mittente")[:35],
                "AttentionName": (sender.get("reference") or sender.get("company_name") or "Mittente")[:35],
                "Phone": {"Number": _clean_phone(sender.get("phone", ""))},
                "ShipperNumber": acct,
                "Address": _format_ups_address(sender),
            },
            "ShipTo": {
                "Name": (recipient.get("company_name") or "Destinatario")[:35],
                "AttentionName": (recipient.get("reference") or recipient.get("company_name") or "Destinatario")[:35],
                "Phone": {"Number": _clean_phone(recipient.get("phone", ""))},
                "Address": rec_addr,
            },
            "ShipFrom": {
                "Name": (sender.get("company_name") or "Mittente")[:35],
                "AttentionName": (sender.get("reference") or sender.get("company_name") or "Mittente")[:35],
                "Phone": {"Number": _clean_phone(sender.get("phone", ""))},
                "Address": _format_ups_address(sender),
            },
            "PaymentInformation": {
                "ShipmentCharge": [
                    {
                        "Type": "01",
                        "BillShipper": {"AccountNumber": acct},
                    }
                ]
            },
            "Service": {"Code": service_type or "11"},
            "Package": _build_ups_packages(parcels, parcel_type=parcel_type, insured_value=insured_value),
            "ShipmentRatingOptions": {
                "NegotiatedRatesIndicator": "",
            },
        }

        if pickup_point and pickup_point.get("carrier_id") == "ups" and pickup_point.get("id"):
            ap_id = str(pickup_point["id"]).strip()
            if not ap_id.startswith("UPS-SBX"):
                shipment_payload["ShipmentIndicationType"] = [{"Code": "01"}]
                shipment_payload["AlternateDeliveryAddress"] = {
                    "Name": (pickup_point.get("name") or "UPS Access Point")[:35],
                    "AttentionName": (recipient.get("company_name") or "Destinatario")[:35],
                    "UPSAccessPointID": ap_id,
                    "Address": _format_ups_address({
                        "address": pickup_point.get("address", ""),
                        "postal_code": pickup_point.get("postal_code", ""),
                        "city": pickup_point.get("city", ""),
                        "province": pickup_point.get("province", ""),
                        "country": pickup_point.get("country", "IT"),
                    }),
                }

        svc_opts: Dict[str, Any] = {}
        if saturday_delivery:
            svc_opts["SaturdayDeliveryIndicator"] = ""
        if cod_amount and cod_amount > 0:
            svc_opts["COD"] = {
                "CODFundsCode": "1",
                "CODAmount": {
                    "CurrencyCode": "EUR",
                    "MonetaryValue": f"{float(cod_amount):.2f}",
                },
            }

        paperless_ok = False
        if customs_required:
            decl_val = round(float(customs_value or 50.0), 2)
            curr = (customs_currency or "EUR").upper()
            product_entry: Dict[str, Any] = {
                "Description": [(goods_description or "Commercial Goods")[:35]],
                "Unit": {
                    "Number": "1",
                    "UnitOfMeasurement": {"Code": "PCS"},
                    "Value": f"{decl_val:.2f}",
                },
                "OriginCountryCode": (sender.get("country") or "IT").upper(),
            }
            if hs_code:
                product_entry["CommodityCode"] = re.sub(r"[^0-9A-Za-z.]", "", hs_code)[:15]

            svc_opts["InternationalForms"] = {
                "FormType": "01",
                "InvoiceDate": datetime.now(timezone.utc).strftime("%Y%m%d"),
                "ReasonForExport": "SALE",
                "TermsOfShipment": "DDP" if (incoterms or "DAP").upper() == "DDP" else "DAP",
                "CurrencyCode": curr,
                "Product": [product_entry],
            }
            paperless_ok = True

        if svc_opts:
            shipment_payload["ShipmentServiceOptions"] = svc_opts

        payload = {
            "ShipmentRequest": {
                "Request": {"RequestOption": "nonvalidate"},
                "Shipment": shipment_payload,
                "LabelSpecification": {
                    "LabelImageFormat": {"Code": "GIF"},
                    "HTTPUserAgent": "Mozilla/4.5",
                },
            }
        }

        url = f"{UPS_BASE_URL}/api/shipments/v2403/ship"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "transId": f"sp-ship-{int(time.time() * 1000)}",
                    "transactionSrc": "SpedPortal",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_ups_error(data, f"Errore creazione spedizione UPS ({resp.status_code})")
                logger.error("UPS Ship API error (%s): %s", resp.status_code, msg)
                raise RuntimeError(msg)

        ship_res = ((data.get("ShipmentResponse") or {}).get("ShipmentResults")) or {}
        master_tracking = ship_res.get("ShipmentIdentificationNumber") or ""
        pkg_results = ship_res.get("PackageResults") or []
        if isinstance(pkg_results, dict):
            pkg_results = [pkg_results]
        if not master_tracking and pkg_results:
            master_tracking = pkg_results[0].get("TrackingNumber") or ""

        label_b64 = ""
        if pkg_results:
            lbl = (pkg_results[0].get("ShippingLabel") or {}).get("GraphicImage") or ""
            if lbl:
                label_b64 = _gif_base64_to_pdf_base64(lbl)

        return {
            "tracking_number": master_tracking,
            "service_type": service_type,
            "service_name": UPS_SERVICE_NAMES.get(service_type, f"UPS {service_type}"),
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
        token = await get_ups_token()
        trk = (tracking_number or "").strip()
        if not trk:
            raise RuntimeError("Tracking UPS mancante per annullamento")

        url = f"{UPS_BASE_URL}/api/shipments/v2403/void/cancel/{trk}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.delete(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "transId": f"sp-void-{int(time.time() * 1000)}",
                    "transactionSrc": "SpedPortal",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_ups_error(data, f"Errore annullamento UPS ({resp.status_code})")
                raise RuntimeError(msg)
        return {"cancelled": True, "message": "Spedizione UPS annullata"}

    async def track_shipment(self, tracking_number: str) -> Optional[Dict[str, Any]]:
        trk = (tracking_number or "").strip()
        if not trk or not is_ups_configured():
            return None
        try:
            token = await get_ups_token()
        except Exception:
            return None

        url = f"{UPS_BASE_URL}/api/track/v1/details/{trk}"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    url,
                    params={"locale": "it_IT", "returnSignature": "true"},
                    headers={
                        "Authorization": f"Bearer {token}",
                        "transId": f"sp-trk-{int(time.time() * 1000)}",
                        "transactionSrc": "SpedPortal",
                    },
                )
                if resp.status_code != 200:
                    return None
                data = resp.json()
        except Exception:
            return None

        shipments = ((data.get("trackResponse") or {}).get("shipment")) or []
        if not shipments:
            return None
        pkgs = shipments[0].get("package") or []
        if not pkgs:
            return None
        pkg = pkgs[0]
        cur = pkg.get("currentStatus") or {}
        st_type = (cur.get("type") or "").upper()
        st_desc = (cur.get("description") or "").upper()

        events = []
        for act in (pkg.get("activity") or []):
            loc = (act.get("location") or {}).get("address") or {}
            loc_str = f"{loc.get('city', '')} {loc.get('countryCode', '')}".strip()
            st_obj = act.get("status") or {}
            d_str = act.get("date") or ""
            t_str = act.get("time") or ""
            ts_fmt = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}T{t_str[:2]}:{t_str[2:4]}:00Z" if len(d_str) == 8 and len(t_str) >= 4 else _fmt_ups_date(d_str)
            events.append({
                "ts": ts_fmt,
                "code": (st_obj.get("type") or "I").lower(),
                "label": st_obj.get("description") or "Aggiornamento UPS",
                "location": loc_str,
            })
        events.sort(key=lambda x: x.get("ts") or "", reverse=True)

        status = _classify_ups_status(st_type, st_desc, events)

        est_deliv = ""
        actual_deliv = ""
        deliv_dates = pkg.get("deliveryDate") or []
        if isinstance(deliv_dates, dict):
            deliv_dates = [deliv_dates]
        for dd in deliv_dates:
            if not isinstance(dd, dict):
                continue
            dtype = (dd.get("type") or "").upper()
            dfmt = _fmt_ups_date(dd.get("date") or "")
            if not dfmt:
                continue
            if dtype == "DEL":
                actual_deliv = dfmt
            elif dtype in ("SDD", "RDD", "CBD") and not est_deliv:
                est_deliv = dfmt
            elif not est_deliv and status != "delivered":
                est_deliv = dfmt

        if status == "delivered" and not actual_deliv and events:
            actual_deliv = events[0].get("ts") or ""

        deliv_info = pkg.get("deliveryInformation") or {}
        signed_by = (deliv_info.get("receivedBy") or "").strip()
        return_trk = _extract_ups_return_tracking(events, trk)

        return {
            "status": status,
            "events": events,
            "estimated_delivery": est_deliv or None,
            "actual_delivery": actual_deliv or None,
            "signed_by": signed_by or None,
            "return_tracking_number": return_trk or None,
        }

    async def get_pod(
        self,
        tracking_number: str,
        account_number: str = "",
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Recupera i dati ufficiali Proof of Delivery e l'eventuale firma tramite UPS Track API v1."""
        trk = (tracking_number or "").strip()
        if not trk or not is_ups_configured():
            return None
        try:
            token = await get_ups_token()
        except Exception:
            return None

        url = f"{UPS_BASE_URL}/api/track/v1/details/{trk}"
        data = None
        param_attempts = [
            {"locale": "it_IT", "returnSignature": "true", "returnPOD": "true"},
            {"locale": "it_IT", "returnSignature": "true"},
        ]
        async with httpx.AsyncClient(timeout=20.0) as client:
            for params in param_attempts:
                try:
                    resp = await client.get(
                        url,
                        params=params,
                        headers={
                            "Authorization": f"Bearer {token}",
                            "transId": f"sp-pod-{int(time.time() * 1000)}",
                            "transactionSrc": "SpedPortal",
                        },
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        break
                    logger.info("UPS POD attempt (%s) HTTP %s", params, resp.status_code)
                except Exception as e:
                    logger.warning("UPS POD exception (%s): %s", trk, e)

        if not data:
            return None

        shipments = ((data.get("trackResponse") or {}).get("shipment")) or []
        if not shipments:
            return None
        pkgs = shipments[0].get("package") or []
        if not pkgs:
            return None
        pkg = pkgs[0]

        deliv_info = pkg.get("deliveryInformation") or {}
        pod_obj = deliv_info.get("pod") or {}
        sig_obj = deliv_info.get("signature") or {}

        pdf_b64, pod_statement = _decode_ups_pod_content(pod_obj.get("content") or "")
        if pdf_b64:
            return {
                "official": True,
                "pdf_base64": pdf_b64,
                "source": "ups_api",
            }

        sig_img_b64 = (sig_obj.get("image") or "").strip() or None
        signed_by = (deliv_info.get("receivedBy") or "").strip()
        deliv_place = (deliv_info.get("location") or "").strip()

        deliv_date = ""
        deliv_dates = pkg.get("deliveryDate") or []
        if isinstance(deliv_dates, dict):
            deliv_dates = [deliv_dates]
        for dd in deliv_dates:
            if isinstance(dd, dict) and (dd.get("type") or "").upper() == "DEL":
                deliv_date = _fmt_ups_date(dd.get("date") or "")
                break

        deliv_time_obj = pkg.get("deliveryTime") or {}
        deliv_time = _fmt_ups_time(deliv_time_obj.get("endTime") or deliv_time_obj.get("startTime") or "")
        deliv_ts = f"{deliv_date} {deliv_time}".strip()

        events = []
        for act in (pkg.get("activity") or []):
            loc = (act.get("location") or {}).get("address") or {}
            loc_str = f"{loc.get('city', '')} {loc.get('countryCode', '')}".strip()
            st_obj = act.get("status") or {}
            d_str = act.get("date") or ""
            t_str = act.get("time") or ""
            ts_fmt = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}T{t_str[:2]}:{t_str[2:4]}:00Z" if len(d_str) == 8 and len(t_str) >= 4 else _fmt_ups_date(d_str)
            events.append({
                "ts": ts_fmt,
                "code": (st_obj.get("type") or "I").lower(),
                "label": st_obj.get("description") or "Aggiornamento UPS",
                "location": loc_str,
            })
        events.sort(key=lambda x: x.get("ts") or "", reverse=True)

        if not deliv_ts and events:
            deliv_ts = events[0].get("ts") or ""
        deliv_city = events[0].get("location") if events else ""
        if deliv_place and deliv_city:
            deliv_location = f"{deliv_city} ({deliv_place})"
        else:
            deliv_location = deliv_city or deliv_place

        if not pod_statement:
            parts = [f"UPS conferma la consegna della spedizione {trk}"]
            if deliv_ts:
                parts.append(f"in data {deliv_ts}")
            if signed_by:
                parts.append(f"con firma di {signed_by}")
            if deliv_place:
                parts.append(f"(punto di rilascio: {deliv_place})")
            pod_statement = " ".join(parts) + "."

        return {
            "official": True,
            "pdf_base64": None,
            "official_pod_data": {
                "signed_by": signed_by,
                "delivery_date": deliv_ts,
                "delivery_location": deliv_location,
                "signature_image_base64": sig_img_b64,
                "pod_statement": pod_statement,
            },
            "events": events,
            "source": "ups_api",
        }

    async def validate_address(self, address: Dict[str, Any]) -> Dict[str, Any]:
        if not is_ups_configured():
            return {"supported": False}
        cc = (address.get("country") or "IT").strip().upper()
        if cc not in ("US", "PR"):
            return {"supported": False}
        try:
            token = await get_ups_token()
        except Exception:
            return {"supported": False}

        url = f"{UPS_BASE_URL}/api/addressvalidation/v2/3"
        payload = {
            "XAVRequest": {
                "Request": {"RequestOption": "3"},
                "AddressKeyFormat": {
                    "AddressLine": [(address.get("address") or "")[:35]],
                    "PoliticalDivision2": (address.get("city") or "")[:30],
                    "PoliticalDivision1": (address.get("province") or "")[:2].upper(),
                    "PostcodePrimaryLow": (address.get("postal_code") or "")[:10],
                    "CountryCode": cc,
                },
            }
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                )
                if resp.status_code != 200:
                    return {"supported": False}
                data = resp.json()
        except Exception:
            return {"supported": False}

        xav = data.get("XAVResponse") or {}
        valid_ind = "ValidAddressIndicator" in xav
        cand = xav.get("Candidate") or []
        if isinstance(cand, dict):
            cand = [cand]
        cls_code = ((cand[0].get("AddressClassification") or {}).get("Code") or "0") if cand else "0"
        classification = "RESIDENTIAL" if cls_code == "2" else ("BUSINESS" if cls_code == "1" else "UNKNOWN")
        return {
            "supported": True,
            "resolved": valid_ind or len(cand) > 0,
            "classification": classification,
            "is_residential": classification == "RESIDENTIAL",
            "messages": [],
        }

    async def search_locations(
        self,
        address: Dict[str, Any],
        radius_km: int = 25,
    ) -> List[Dict[str, Any]]:
        """Cerca punti di ritiro UPS Access Point vicini all'indirizzo o CAP destinatario."""
        if not is_ups_configured():
            return []
        try:
            token = await get_ups_token()
        except Exception:
            return []

        cc = (address.get("country") or "IT").strip().upper()
        if cc == "UK":
            cc = "GB"
        locale_str = "it_IT" if cc == "IT" else ("en_GB" if cc == "GB" else "en_US")
        addr_fmt = _format_ups_address(address, allow_empty_street=True)

        url = f"{UPS_BASE_URL}/api/locations/v1/search/availabilities/1"
        payload = {
            "LocatorRequest": {
                "Request": {
                    "RequestAction": "Locator",
                    "RequestOption": "1",
                },
                "OriginAddress": {
                    "AddressKeyFormat": {
                        "SingleLineAddress": f"{addr_fmt.get('PostalCode', '')} {addr_fmt.get('City', '')} {cc}".strip(),
                        "PoliticalDivision2": addr_fmt.get("City", ""),
                        "PoliticalDivision1": addr_fmt.get("StateProvinceCode", ""),
                        "PostcodePrimaryLow": addr_fmt.get("PostalCode", ""),
                        "CountryCode": cc,
                    }
                },
                "Translate": {
                    "Locale": locale_str,
                },
                "UnitOfMeasurement": {
                    "Code": "KM",
                },
                "LocationSearchCriteria": {
                    "SearchOption": [
                        {
                            "OptionType": {"Code": "01"},
                            "OptionCode": {"Code": "018"},
                        }
                    ],
                    "MaximumListSize": "12",
                    "SearchRadius": str(max(5, min(50, int(radius_km)))),
                },
            }
        }

        drop_locs: List[Dict[str, Any]] = []
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                        "transId": f"sp-loc-{int(time.time() * 1000)}",
                        "transactionSrc": "SpedPortal",
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    loc_res = (data.get("LocatorResponse") or {}).get("SearchResults") or {}
                    raw_drops = loc_res.get("DropLocation") or []
                    drop_locs = [raw_drops] if isinstance(raw_drops, dict) else raw_drops
        except Exception as e:
            logger.warning("UPS Locator exception: %s", e)

        out: List[Dict[str, Any]] = []
        for idx, d in enumerate(drop_locs):
            addr_fmt_res = d.get("AddressKeyFormat") or {}
            dist_obj = d.get("Distance") or {}
            geo = d.get("Geocode") or {}
            ap_info = d.get("AccessPointInformation") or {}
            ap_id = (
                ap_info.get("PublicAccessPointID")
                or d.get("LocationID")
                or f"UPS-{idx+1}"
            )
            name = addr_fmt_res.get("ConsigneeName") or f"UPS Access Point {ap_id}"
            street = addr_fmt_res.get("AddressLine") or ""
            if isinstance(street, list):
                street = ", ".join(s for s in street if s)
            dist_val = None
            try:
                if dist_obj.get("Value") is not None:
                    dist_val = round(float(dist_obj["Value"]), 2)
            except Exception:
                dist_val = None

            lat_val = None
            lng_val = None
            try:
                if geo.get("Latitude") is not None and geo.get("Longitude") is not None:
                    lat_val = float(geo["Latitude"])
                    lng_val = float(geo["Longitude"])
            except Exception:
                lat_val = None
                lng_val = None

            out.append({
                "id": str(ap_id).strip(),
                "carrier_id": "ups",
                "carrier_name": "UPS",
                "type": "UPS Access Point",
                "name": name,
                "address": street,
                "postal_code": addr_fmt_res.get("PostcodePrimaryLow") or address.get("postal_code", ""),
                "city": addr_fmt_res.get("PoliticalDivision2") or address.get("city", ""),
                "province": addr_fmt_res.get("PoliticalDivision1") or address.get("province", ""),
                "country": addr_fmt_res.get("CountryCode") or cc,
                "distance_km": dist_val,
                "hours": d.get("StandardHoursOfOperation") or "Orari UPS Access Point",
                "lat": lat_val,
                "lng": lng_val,
            })

        # UPS CIE Sandbox censita quasi solo su USA (es. Atlanta 30328): fallback geolocalizzato su EU/IT
        if not out and "wwwcie" in UPS_BASE_URL:
            cap = (address.get("postal_code") or "20121").strip()
            city = (address.get("city") or "Milano").strip()
            prov = (address.get("province") or "").strip().upper()
            lat, lng = await _geocode_ups_fallback(address)
            out = [
                {
                    "id": f"UPS-SBX-{cap}A",
                    "carrier_id": "ups",
                    "carrier_name": "UPS",
                    "type": "UPS Access Point (Sandbox)",
                    "name": f"UPS Access Point - Edicola Tabacchi {city}",
                    "address": "Via Mazzini 14" if cc == "IT" else "12 High Street",
                    "postal_code": cap,
                    "city": city,
                    "province": prov,
                    "country": cc,
                    "distance_km": 0.7,
                    "hours": "Lun-Sab 07:30-20:00",
                    "lat": round(lat + 0.0019, 6),
                    "lng": round(lng + 0.0023, 6),
                },
                {
                    "id": f"UPS-SBX-{cap}B",
                    "carrier_id": "ups",
                    "carrier_name": "UPS",
                    "type": "UPS Access Point (Sandbox)",
                    "name": f"UPS Access Point - Cartoleria {city} Centro",
                    "address": "Corso Garibaldi 38" if cc == "IT" else "45 Market Street",
                    "postal_code": cap,
                    "city": city,
                    "province": prov,
                    "country": cc,
                    "distance_km": 1.4,
                    "hours": "Lun-Ven 08:30-19:30 · Sab 09:00-13:00",
                    "lat": round(lat - 0.0021, 6),
                    "lng": round(lng - 0.0016, 6),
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
        token = await get_ups_token()
        acct = (account_number or "").strip().upper()
        if not acct:
            raise RuntimeError("Codice cliente UPS mancante per prenotazione ritiro")

        pk_date_fmt = re.sub(r"\D", "", pickup_date)[:8]
        ready_fmt = re.sub(r"\D", "", ready_time)[:4].ljust(4, "0")
        close_fmt = re.sub(r"\D", "", close_time)[:4].ljust(4, "0")

        payload = {
            "PickupCreationRequest": {
                "RatePickupIndicator": "N",
                "Shipper": {
                    "Account": {
                        "AccountNumber": acct,
                        "AccountCountryCode": (sender.get("country") or "IT").upper(),
                    }
                },
                "PickupDateInfo": {
                    "CloseTime": close_fmt,
                    "ReadyTime": ready_fmt,
                    "PickupDate": pk_date_fmt,
                },
                "PickupAddress": {
                    "CompanyName": (sender.get("company_name") or "Mittente")[:35],
                    "ContactName": (sender.get("reference") or sender.get("company_name") or "Mittente")[:35],
                    "AddressLine": (sender.get("address") or "Via Roma 1")[:35],
                    "City": (sender.get("city") or "Milano")[:30],
                    "PostalCode": _normalize_postal(sender.get("postal_code", ""), sender.get("country", "IT")),
                    "CountryCode": (sender.get("country") or "IT").upper(),
                    "ResidentialIndicator": "N",
                    "Phone": {"Number": _clean_phone(sender.get("phone", ""))},
                },
                "AlternateAddressIndicator": "N",
                "PickupPiece": [
                    {
                        "ServiceCode": "011",
                        "Quantity": str(max(1, int(package_count))),
                        "DestinationCountryCode": (recipient_country or "IT").upper(),
                        "ContainerCode": "01",
                    }
                ],
                "TotalWeight": {
                    "Weight": str(max(1.0, round(float(total_weight), 1))),
                    "UnitOfMeasurement": "KGS",
                },
                "OverweightIndicator": "N",
                "PaymentMethod": "01",
                "SpecialInstruction": (remarks or "")[:57],
            }
        }

        url = f"{UPS_BASE_URL}/api/pickupcreation/v2403/pickup"
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "transId": f"sp-pk-{int(time.time() * 1000)}",
                    "transactionSrc": "SpedPortal",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_ups_error(data, f"Errore prenotazione ritiro UPS ({resp.status_code})")
                raise RuntimeError(msg)

        pk_res = data.get("PickupCreationResponse") or {}
        prn = pk_res.get("PRN") or ""
        if not prn:
            raise RuntimeError("Numero conferma ritiro (PRN) non restituito da UPS")
        return {
            "confirmation_code": str(prn),
            "location": "",
        }

    async def cancel_pickup(
        self,
        account_number: str,
        confirmation_code: str,
        scheduled_date: str,
        location: str = "",
    ) -> Dict[str, Any]:
        token = await get_ups_token()
        prn = (confirmation_code or "").strip()
        if not prn:
            raise RuntimeError("PRN UPS mancante per annullamento ritiro")

        url = f"{UPS_BASE_URL}/api/pickupcreation/v2403/pickup/02"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.delete(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Prn": prn,
                    "transId": f"sp-pkdel-{int(time.time() * 1000)}",
                    "transactionSrc": "SpedPortal",
                },
            )
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_ups_error(data, f"Errore annullamento UPS ({resp.status_code})")
                raise RuntimeError(msg)
        return {"cancelled": True, "message": "Ritiro UPS annullato"}


def _gif_base64_to_pdf_base64(gif_b64: str) -> str:
    try:
        import io
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import A6
        from reportlab.lib.utils import ImageReader

        raw = base64.b64decode(gif_b64)
        img = ImageReader(io.BytesIO(raw))
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=A6)
        w, h = A6
        c.drawImage(img, 4, 4, width=w - 8, height=h - 8, preserveAspectRatio=True, anchor="c")
        c.showPage()
        c.save()
        buf.seek(0)
        return base64.b64encode(buf.read()).decode()
    except Exception:
        return ""


ups_provider = register_provider(UPSProvider())
