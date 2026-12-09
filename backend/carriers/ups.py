import os
import re
import time
import uuid
import logging
from typing import Dict, Any, List, Optional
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
    "65": "UPS Saver",
    "70": "UPS Access Point Economy",
}

UPS_TRANSIT_DAYS = {
    "14": 1,
    "01": 1,
    "13": 1,
    "54": 1,
    "07": 2,
    "65": 2,
    "02": 2,
    "12": 3,
    "08": 3,
    "11": 4,
    "03": 4,
    "70": 4,
}

UPS_PACKAGING_MAP = {
    "busta_documenti": "01",
    "documenti": "01",
    "busta_imbottita": "04",
    "pacco": "02",
}

STATE_REQUIRED_COUNTRIES = {"US", "CA", "AU"}


def is_ups_configured() -> bool:
    return bool(UPS_CLIENT_ID and UPS_CLIENT_SECRET)


async def get_ups_token() -> str:
    if not is_ups_configured():
        raise RuntimeError("Credenziali API UPS (UPS_CLIENT_ID / UPS_CLIENT_SECRET) non configurate su Render")

    now = time.time()
    if _ups_token_cache["access_token"] and now < (_ups_token_cache["expires_at"] - 60):
        return _ups_token_cache["access_token"]

    url = f"{UPS_BASE_URL}/security/v1/oauth/token"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            url,
            auth=(UPS_CLIENT_ID, UPS_CLIENT_SECRET),
            data={"grant_type": "client_credentials"},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "x-merchant-id": UPS_CLIENT_ID[:20],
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


def _ups_headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "transId": uuid.uuid4().hex[:24],
        "transactionSrc": "SpedPortal",
    }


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
        digits = re.sub(r"\D", "", raw)
        return digits[:5] if len(digits) >= 5 else raw
    return raw


def _ups_address(addr: Dict[str, Any], residential: bool = False) -> Dict[str, Any]:
    cc = (addr.get("country") or "IT").strip().upper()
    if cc == "UK":
        cc = "GB"
    out: Dict[str, Any] = {
        "AddressLine": [(addr.get("address") or "Via Roma 1")[:35]],
        "City": (addr.get("city") or "Milano")[:30],
        "PostalCode": _normalize_postal_code(addr.get("postal_code", ""), cc),
        "CountryCode": cc,
    }
    prov = re.sub(r"[^A-Z0-9]", "", (addr.get("province") or "").strip().upper())
    if cc in STATE_REQUIRED_COUNTRIES and len(prov) in (2, 3):
        out["StateProvinceCode"] = prov
    if residential:
        out["ResidentialAddressIndicator"] = "Y"
    return out


def _ups_party(addr: Dict[str, Any], account_number: Optional[str] = None, residential: bool = False) -> Dict[str, Any]:
    company = (addr.get("company_name") or "Cliente").strip()[:35]
    person = (addr.get("reference") or company).strip()[:35]
    party: Dict[str, Any] = {
        "Name": company,
        "AttentionName": person,
        "Phone": {"Number": _clean_phone(addr.get("phone", ""))},
        "Address": _ups_address(addr, residential=residential),
    }
    if account_number:
        party["ShipperNumber"] = account_number.strip()
    if addr.get("email"):
        party["EMailAddress"] = addr["email"].strip()[:50]
    return party


def _ups_packages(
    parcels: List[Dict[str, Any]],
    parcel_type: str = "pacco",
    insured_value: float = 0.0,
    for_rating: bool = True,
) -> List[Dict[str, Any]]:
    pkg_code = UPS_PACKAGING_MAP.get(parcel_type, "02")
    if pkg_code == "01" and sum(float(p.get("weight", 0)) for p in parcels) > 0.5:
        pkg_code = "04"

    per_pkg_ins = round(insured_value / max(1, len(parcels)), 2) if insured_value > 0 else 0.0
    out = []
    for p in parcels:
        weight_val = max(0.1, round(float(p.get("weight", 1.0)), 2))
        pkg_key = "PackagingType" if for_rating else "Packaging"
        entry: Dict[str, Any] = {
            pkg_key: {"Code": pkg_code, "Description": "Package"},
            "PackageWeight": {
                "UnitOfMeasurement": {"Code": "KGS", "Description": "Kilograms"},
                "Weight": str(weight_val),
            },
        }
        if pkg_code not in ("01",):
            entry["Dimensions"] = {
                "UnitOfMeasurement": {"Code": "CM", "Description": "Centimeters"},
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
        out.append(entry)
    return out


def _extract_ups_error(data: Any, fallback: str) -> str:
    if isinstance(data, dict):
        resp_err = ((data.get("response") or {}).get("errors") or [])
        if resp_err and isinstance(resp_err, list):
            msgs = [f"{e.get('code', '')}: {e.get('message', '')}".strip(": ") for e in resp_err if isinstance(e, dict)]
            if msgs:
                return " · ".join(msgs)
        fault = data.get("Fault") or {}
        if fault:
            err_detail = (((fault.get("detail") or {}).get("Errors") or {}).get("ErrorDetail") or {})
            primary = err_detail.get("PrimaryErrorCode") or {}
            if primary.get("Description"):
                return f"{primary.get('Code', '')}: {primary['Description']}".strip(": ")
    return fallback


class UPSProvider(CarrierProvider):
    """Connettore ufficiale UPS REST API (OAuth2, Rating, Shipping, Label, Cancel, Tracking, Locations, Pickup)."""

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
        acct = (account_number or "").strip()
        if not acct:
            raise RuntimeError("Codice cliente UPS (6 caratteri) non configurato")

        pkgs = _ups_packages(parcels, parcel_type=parcel_type, insured_value=insured_value, for_rating=True)
        shipment_obj: Dict[str, Any] = {
            "Shipper": _ups_party(sender, account_number=acct),
            "ShipTo": _ups_party(recipient, residential=residential_delivery),
            "ShipFrom": _ups_party(sender),
            "PaymentDetails": {
                "ShipmentCharge": [
                    {
                        "Type": "01",
                        "BillShipper": {"AccountNumber": acct},
                    }
                ]
            },
            "ShipmentRatingOptions": {
                "NegotiatedRatesIndicator": "Y",
            },
            "Package": pkgs if len(pkgs) > 1 else pkgs[0],
        }

        svc_opts: Dict[str, Any] = {}
        if saturday_delivery:
            svc_opts["SaturdayDeliveryIndicator"] = "Y"
        if cod_amount and cod_amount > 0:
            svc_opts["COD"] = {
                "CODFundsCode": "0",
                "CODAmount": {
                    "CurrencyCode": "EUR",
                    "MonetaryValue": f"{float(cod_amount):.2f}",
                },
            }
        if svc_opts:
            shipment_obj["ShipmentServiceOptions"] = svc_opts

        payload = {
            "RateRequest": {
                "Request": {
                    "RequestOption": "Shop",
                    "TransactionReference": {"CustomerContext": "SpedPortal Rate"},
                },
                "PickupType": {"Code": "03" if pickup_requested else "01"},
                "Shipment": shipment_obj,
            }
        }

        url = f"{UPS_BASE_URL}/api/rating/v2403/Shop"
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, json=payload, headers=_ups_headers(token))
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_ups_error(data, f"Errore tariffe UPS ({resp.status_code})")
                logger.warning("UPS Rating error (%s): %s", resp.status_code, msg)
                raise RuntimeError(msg)

        rated_list = ((data.get("RateResponse") or {}).get("RatedShipment") or [])
        if isinstance(rated_list, dict):
            rated_list = [rated_list]

        results: List[Dict[str, Any]] = []
        for item in rated_list:
            svc_obj = item.get("Service") or {}
            svc_code = str(svc_obj.get("Code") or "11")
            svc_name = UPS_SERVICE_NAMES.get(svc_code, f"UPS Service {svc_code}")

            neg = ((item.get("NegotiatedRateCharges") or {}).get("TotalCharge") or {})
            tot = item.get("TotalCharges") or {}
            charge_obj = neg if neg.get("MonetaryValue") else tot

            try:
                amount = float(charge_obj.get("MonetaryValue", 0))
            except Exception:
                amount = 0.0
            currency = charge_obj.get("CurrencyCode", "EUR")
            if amount <= 0:
                continue

            base_obj = item.get("TransportationCharges") or {}
            try:
                base_charge = float(base_obj.get("MonetaryValue", 0))
            except Exception:
                base_charge = 0.0
            if base_charge <= 0 or base_charge > amount:
                base_charge = amount

            surcharges_list = []
            for sc in (item.get("ItemizedCharges") or []):
                try:
                    sc_amt = float(sc.get("MonetaryValue", 0) or 0)
                except Exception:
                    sc_amt = 0.0
                if sc_amt > 0:
                    surcharges_list.append({
                        "type": str(sc.get("Code", "SURCHARGE")),
                        "label": sc.get("Description") or f"Supplemento UPS ({sc.get('Code', '')})",
                        "amount": round(sc_amt, 2),
                    })
            surcharges_total = round(sum(x["amount"] for x in surcharges_list), 2)
            if abs((base_charge + surcharges_total) - amount) > 0.05:
                if surcharges_total == 0 and amount > base_charge:
                    diff = round(amount - base_charge, 2)
                    surcharges_list.append({"type": "FUEL", "label": "Fuel & Accessori UPS", "amount": diff})
                    surcharges_total = diff
                else:
                    base_charge = round(max(0.0, amount - surcharges_total), 2)

            transit_days = UPS_TRANSIT_DAYS.get(svc_code, 3)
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
        acct = (account_number or "").strip()
        if not acct:
            raise RuntimeError("Codice cliente UPS non configurato")

        pkgs = _ups_packages(parcels, parcel_type=parcel_type, insured_value=insured_value, for_rating=False)
        svc_code = (service_type or "11").strip()

        shipment_obj: Dict[str, Any] = {
            "Description": (goods_description or "Merce commerciale")[:50],
            "Shipper": _ups_party(sender, account_number=acct),
            "ShipTo": _ups_party(recipient, residential=residential_delivery),
            "ShipFrom": _ups_party(sender),
            "PaymentInformation": {
                "ShipmentCharge": [
                    {
                        "Type": "01",
                        "BillShipper": {"AccountNumber": acct},
                    }
                ]
            },
            "Service": {
                "Code": svc_code,
                "Description": UPS_SERVICE_NAMES.get(svc_code, "UPS"),
            },
            "Package": pkgs if len(pkgs) > 1 else pkgs[0],
        }

        if pickup_point and pickup_point.get("carrier_id") == "ups" and pickup_point.get("id"):
            shipment_obj["ShipmentIndicationType"] = [{"Code": "01", "Description": "Hold for Pickup at UPS Access Point"}]
            shipment_obj["AlternateDeliveryAddress"] = {
                "Name": (pickup_point.get("name") or "UPS Access Point")[:35],
                "AttentionName": (recipient.get("company_name") or "Cliente")[:35],
                "UPSAccessPointID": str(pickup_point["id"]).strip()[:15],
                "Address": _ups_address(pickup_point),
            }

        svc_opts: Dict[str, Any] = {}
        if saturday_delivery:
            svc_opts["SaturdayDeliveryIndicator"] = "Y"
        if cod_amount and cod_amount > 0:
            svc_opts["COD"] = {
                "CODFundsCode": "0",
                "CODAmount": {
                    "CurrencyCode": "EUR",
                    "MonetaryValue": f"{float(cod_amount):.2f}",
                },
            }

        paperless_ok = False
        if customs_required:
            decl_val = round(float(customs_value or 50.0), 2)
            curr = (customs_currency or "EUR").upper()
            total_w = max(0.1, round(sum(float(p.get("weight", 1.0)) for p in parcels), 2))
            product_entry: Dict[str, Any] = {
                "Description": [(goods_description or "Commercial Goods")[:35]],
                "Unit": {
                    "Number": "1",
                    "UnitOfMeasurement": {"Code": "PCS", "Description": "Pieces"},
                    "Value": f"{decl_val:.2f}",
                },
                "OriginCountryCode": (sender.get("country") or "IT").upper(),
                "ProductWeight": {
                    "UnitOfMeasurement": {"Code": "KGS", "Description": "Kilograms"},
                    "Weight": str(total_w),
                },
            }
            if hs_code:
                product_entry["CommodityCode"] = re.sub(r"[^0-9A-Za-z.]", "", hs_code)[:15]

            svc_opts["InternationalForms"] = {
                "FormType": "01",
                "InvoiceNumber": uuid.uuid4().hex[:10].upper(),
                "InvoiceDate": time.strftime("%Y%m%d", time.gmtime()),
                "ReasonForExport": "SALE",
                "TermsOfShipment": (incoterms or "DAP").upper(),
                "CurrencyCode": curr,
                "Contacts": {
                    "SoldTo": _ups_party(recipient),
                },
                "Product": [product_entry],
            }
            paperless_ok = True

        if svc_opts:
            shipment_obj["ShipmentServiceOptions"] = svc_opts

        payload = {
            "ShipmentRequest": {
                "Request": {
                    "RequestOption": "nonvalidate",
                    "TransactionReference": {"CustomerContext": "SpedPortal Ship"},
                },
                "Shipment": shipment_obj,
                "LabelSpecification": {
                    "LabelImageFormat": {"Code": "GIF", "Description": "GIF"},
                    "HTTPUserAgent": "Mozilla/4.5",
                },
            }
        }

        url = f"{UPS_BASE_URL}/api/shipments/v2403/ship"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=payload, headers=_ups_headers(token))
            data = resp.json() if resp.content else {}
            if resp.status_code not in (200, 201):
                msg = _extract_ups_error(data, f"Errore creazione spedizione UPS ({resp.status_code})")
                logger.error("UPS Ship error (%s): %s", resp.status_code, msg)
                raise RuntimeError(msg)

        ship_res = ((data.get("ShipmentResponse") or {}).get("ShipmentResults") or {})
        tracking_num = ship_res.get("ShipmentIdentificationNumber") or ""
        pkg_res = ship_res.get("PackageResults") or []
        if isinstance(pkg_res, dict):
            pkg_res = [pkg_res]
        if not tracking_num and pkg_res:
            tracking_num = pkg_res[0].get("TrackingNumber") or ""

        label_b64 = ""
        if pkg_res:
            ship_label = pkg_res[0].get("ShippingLabel") or {}
            raw_img = ship_label.get("GraphicImage") or ""
            fmt_code = ((ship_label.get("ImageFormat") or {}).get("Code") or "GIF").upper()
            if raw_img and fmt_code == "PDF":
                label_b64 = raw_img
            elif raw_img:
                label_b64 = self._convert_ups_gif_to_pdf_base64(raw_img, tracking_num)

        return {
            "tracking_number": tracking_num,
            "service_type": svc_code,
            "service_name": UPS_SERVICE_NAMES.get(svc_code, f"UPS {svc_code}"),
            "label_pdf_base64": label_b64,
            "paperless_ok": paperless_ok,
            "fallback_paper": bool(customs_required and not paperless_ok),
        }

    def _convert_ups_gif_to_pdf_base64(self, gif_b64: str, tracking_num: str) -> str:
        try:
            import io
            import base64
            from PIL import Image
            img_bytes = base64.b64decode(gif_b64)
            im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
            im = im.rotate(90, expand=True) if im.width > im.height else im
            pdf_buf = io.BytesIO()
            im.save(pdf_buf, format="PDF", resolution=200.0)
            return base64.b64encode(pdf_buf.getvalue()).decode()
        except Exception as e:
            logger.warning("Conversione etichetta UPS GIF->PDF fallback (%s): %s", tracking_num, e)
            return ""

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
            resp = await client.delete(url, headers=_ups_headers(token))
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
                    headers=_ups_headers(token),
                )
                if resp.status_code != 200:
                    return None
                data = resp.json()
        except Exception:
            return None

        shipments = (((data.get("trackResponse") or {}).get("shipment") or []))
        if not shipments:
            return None
        pkgs = shipments[0].get("package") or []
        if not pkgs:
            return None
        pkg = pkgs[0]
        activities = pkg.get("activity") or []
        if not activities:
            return None

        latest = activities[0]
        st_obj = latest.get("status") or {}
        st_type = (st_obj.get("type") or "").upper()
        st_desc = st_obj.get("description") or ""

        if st_type == "D":
            status = "delivered"
        elif st_type == "O":
            status = "out_for_delivery"
        elif st_type == "X":
            status = "exception"
        elif "CUSTOMS" in st_desc.upper() or "DOGAN" in st_desc.upper():
            status = "in_customs"
        elif st_type == "M" and len(activities) <= 1:
            status = "created"
        else:
            status = "in_transit"

        events = []
        for act in activities:
            act_st = act.get("status") or {}
            loc_addr = ((act.get("location") or {}).get("address") or {})
            city = loc_addr.get("city") or ""
            cc = loc_addr.get("countryCode") or ""
            d_str = act.get("date") or ""
            t_str = act.get("time") or ""
            ts_fmt = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}T{t_str[:2]}:{t_str[2:4]}:{t_str[4:6]}" if len(d_str) == 8 and len(t_str) >= 4 else d_str
            events.append({
                "ts": ts_fmt,
                "code": (act_st.get("type") or "").lower(),
                "label": act_st.get("description") or "Aggiornamento UPS",
                "location": f"{city} {cc}".strip(),
            })

        return {
            "status": status,
            "events": events,
            "estimated_delivery": "",
            "actual_delivery": events[0]["ts"] if status == "delivered" and events else "",
            "signed_by": "",
        }

    async def validate_address(self, address: Dict[str, Any]) -> Dict[str, Any]:
        if not is_ups_configured():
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
                    "PostcodePrimaryLow": (address.get("postal_code") or "")[:10],
                    "CountryCode": (address.get("country") or "IT").upper(),
                },
            }
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=payload, headers=_ups_headers(token))
                if resp.status_code != 200:
                    return {"supported": False}
                data = resp.json()
        except Exception:
            return {"supported": False}

        xav = data.get("XAVResponse") or {}
        if xav.get("NoCandidatesIndicator") is not None:
            return {
                "supported": True,
                "resolved": False,
                "classification": "UNKNOWN",
                "is_residential": False,
                "messages": ["Indirizzo non trovato nello stradario UPS."],
            }
        candidates = xav.get("Candidate") or []
        if isinstance(candidates, dict):
            candidates = [candidates]
        if not candidates:
            return {"supported": False}

        cls_code = ((candidates[0].get("AddressClassification") or {}).get("Code") or "0")
        classification = "RESIDENTIAL" if cls_code == "2" else ("BUSINESS" if cls_code == "1" else "UNKNOWN")
        return {
            "supported": True,
            "resolved": True,
            "classification": classification,
            "is_residential": classification == "RESIDENTIAL",
            "messages": [],
        }

    async def search_locations(
        self,
        address: Dict[str, Any],
        radius_km: int = 15,
    ) -> List[Dict[str, Any]]:
        """Cerca punti UPS Access Point vicini all'indirizzo destinatario."""
        if not is_ups_configured():
            return []
        try:
            token = await get_ups_token()
        except Exception:
            return []

        cc = (address.get("country") or "IT").strip().upper()
        if cc == "UK":
            cc = "GB"
        cap = _normalize_postal_code(address.get("postal_code", ""), cc)
        city = (address.get("city") or "").strip()
        street = (address.get("address") or "").strip()

        url = f"{UPS_BASE_URL}/api/locations/v1/search/availabilities/1"
        payload = {
            "LocatorRequest": {
                "Request": {
                    "RequestAction": "Locator",
                    "RequestOption": "1",
                },
                "OriginAddress": {
                    "AddressKeyFormat": {
                        "AddressLine": street[:35] if street else city,
                        "PoliticalDivision2": city[:30],
                        "PostcodePrimaryLow": cap,
                        "CountryCode": cc,
                    }
                },
                "Translate": {
                    "Locale": "it_IT",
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
                    "SearchRadius": str(max(1, min(50, int(radius_km)))),
                },
            }
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=payload, headers=_ups_headers(token))
                if resp.status_code != 200:
                    logger.info("UPS Locations API (%s): %s", resp.status_code, resp.text[:250])
                    return []
                data = resp.json()
        except Exception as e:
            logger.warning("UPS Locations exception: %s", e)
            return []

        drop_locs = (((data.get("LocatorResponse") or {}).get("SearchResults") or {}).get("DropLocation") or [])
        if isinstance(drop_locs, dict):
            drop_locs = [drop_locs]

        out: List[Dict[str, Any]] = []
        for idx, loc in enumerate(drop_locs):
            ap_info = loc.get("AccessPointInformation") or {}
            ap_id = (ap_info.get("PublicAccessPointID") or loc.get("LocationID") or "").strip()
            addr_fmt = loc.get("AddressKeyFormat") or {}
            dist_obj = loc.get("Distance") or {}
            dist_val = dist_obj.get("Value")
            geo = loc.get("Geocode") or {}
            name = (addr_fmt.get("ConsigneeName") or f"UPS Access Point {ap_id or idx + 1}").strip()
            hours = (loc.get("StandardHoursOfOperation") or "Verifica orari UPS Access Point").strip()
            lat_v = None
            lng_v = None
            try:
                if geo.get("Latitude") is not None:
                    lat_v = float(geo["Latitude"])
                if geo.get("Longitude") is not None:
                    lng_v = float(geo["Longitude"])
            except Exception:
                pass

            out.append({
                "id": ap_id or f"UPS-{idx+1}",
                "carrier_id": "ups",
                "carrier_name": "UPS",
                "type": "UPS Access Point",
                "name": name,
                "address": (addr_fmt.get("AddressLine") or "").strip(),
                "postal_code": (addr_fmt.get("PostcodePrimaryLow") or cap).strip(),
                "city": (addr_fmt.get("PoliticalDivision2") or city).strip(),
                "province": (addr_fmt.get("PoliticalDivision1") or address.get("province", "")).strip(),
                "country": (addr_fmt.get("CountryCode") or cc).strip(),
                "distance_km": round(float(dist_val), 2) if dist_val is not None else None,
                "hours": hours,
                "lat": lat_v,
                "lng": lng_v,
            })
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
        acct = (account_number or "").strip()
        if not acct:
            raise RuntimeError("Account UPS mancante per prenotazione ritiro")

        p_date = pickup_date.replace("-", "")
        r_time = ready_time.replace(":", "")[:4]
        c_time = close_time.replace(":", "")[:4]
        s_cc = (sender.get("country") or "IT").upper()
        r_cc = (recipient_country or "IT").upper()

        payload = {
            "PickupCreationRequest": {
                "RatePickupIndicator": "N",
                "Shipper": {
                    "Account": {
                        "AccountNumber": acct,
                        "AccountCountryCode": s_cc,
                    }
                },
                "PickupDateInfo": {
                    "CloseTime": c_time,
                    "ReadyTime": r_time,
                    "PickupDate": p_date,
                },
                "PickupAddress": {
                    "CompanyName": (sender.get("company_name") or "Mittente")[:27],
                    "ContactName": (sender.get("reference") or sender.get("company_name") or "Referente")[:22],
                    "AddressLine": (sender.get("address") or "Via Roma 1")[:35],
                    "City": (sender.get("city") or "Milano")[:30],
                    "PostalCode": _normalize_postal_code(sender.get("postal_code", ""), s_cc),
                    "CountryCode": s_cc,
                    "ResidentialIndicator": "N",
                    "Phone": {"Number": _clean_phone(sender.get("phone", ""))},
                },
                "AlternateAddressIndicator": "N",
                "PickupPiece": [
                    {
                        "ServiceCode": "011",
                        "Quantity": str(max(1, int(package_count))),
                        "DestinationCountryCode": r_cc,
                        "ContainerCode": "01",
                    }
                ],
                "TotalWeight": {
                    "Weight": str(max(1, int(round(float(total_weight))))),
                    "UnitOfMeasurement": "KGS",
                },
                "OverweightIndicator": "N",
                "PaymentMethod": "01",
                "SpecialInstruction": (remarks or "")[:57],
            }
        }

        url = f"{UPS_BASE_URL}/api/pickupcreation/v2403/pickup"
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, json=payload, headers=_ups_headers(token))
            data = resp.json() if resp.content else {}
            if resp.status_code not in (200, 201):
                msg = _extract_ups_error(data, f"Errore prenotazione ritiro UPS ({resp.status_code})")
                raise RuntimeError(msg)

        prn = ((data.get("PickupCreationResponse") or {}).get("PRN") or "")
        if not prn:
            raise RuntimeError("Codice conferma ritiro (PRN) non restituito da UPS")
        return {
            "confirmation_code": str(prn),
            "location": "",
        }

    async def cancel_pickup(
        self,
        account_number: str,
        confirmation_code: str,
        scheduled_date: str = "",
        location: str = "",
    ) -> Dict[str, Any]:
        token = await get_ups_token()
        prn = (confirmation_code or "").strip()
        url = f"{UPS_BASE_URL}/api/shipments/v2403/pickup/02"
        headers = _ups_headers(token)
        headers["Prn"] = prn
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.delete(url, headers=headers)
            data = resp.json() if resp.content else {}
            if resp.status_code != 200:
                msg = _extract_ups_error(data, f"Errore annullamento ritiro UPS ({resp.status_code})")
                raise RuntimeError(msg)
        return {"cancelled": True, "message": "Ritiro UPS annullato"}


ups_provider = register_provider(UPSProvider())
