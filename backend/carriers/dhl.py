import os
import re
import math
import base64
import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple
import httpx

from carriers.base import CarrierProvider, register_provider

logger = logging.getLogger("spedportal.dhl")

DHL_API_KEY = os.environ.get("DHL_API_KEY", "").strip()
DHL_API_SECRET = os.environ.get("DHL_API_SECRET", "").strip()
DHL_BASE_URL = os.environ.get(
    "DHL_BASE_URL",
    "https://express.api.dhl.com/mydhlapi/test",
).rstrip("/")

# Codici prodotto commerciali standard DHL Express (esclude Medical Express, Jetline, SameDay speciali)
ALLOWED_DHL_PRODUCT_CODES = {
    "P",  # Express Worldwide (Merce Extra-UE)
    "U",  # Express Worldwide (Merce UE)
    "D",  # Express Worldwide (Documenti)
    "N",  # Domestic Express (Nazionale)
    "K",  # Express 9:00
    "T",  # Express 12:00
    "Y",  # Express 12:00 (Nazionale/UE)
    "1",  # Domestic Express 12:00
    "W",  # Economy Select (UE)
    "H",  # Economy Select (Extra-UE)
}


def is_dhl_configured() -> bool:
    return bool(DHL_API_KEY and DHL_API_SECRET)


def _dhl_auth(carrier_values: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    vals = carrier_values or {}
    key = (vals.get("site_id") or vals.get("api_key") or DHL_API_KEY).strip()
    secret = (vals.get("password") or vals.get("api_secret") or DHL_API_SECRET).strip()
    return key, secret


def _next_business_date(days_ahead: int = 1) -> str:
    dt = datetime.now(timezone.utc) + timedelta(days=days_ahead)
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt.strftime("%Y-%m-%d")


def _planned_shipping_timestamp(pickup_date: Optional[str] = None, ready_time: str = "10:00") -> str:
    d_str = (pickup_date or "").strip() or _next_business_date(1)
    t_str = (ready_time or "10:00").strip()
    if len(t_str) == 5:
        t_str = f"{t_str}:00"
    return f"{d_str}T{t_str} GMT+01:00"


def _clean_phone(phone: Optional[str]) -> str:
    digits = re.sub(r"[^\d+]", "", str(phone or ""))
    return digits if len(digits) >= 6 else "+39020000000"


def _dhl_error_detail(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        detail = data.get("detail") or data.get("message") or data.get("title") or ""
        reasons = data.get("reasons") or data.get("additionalDetails") or []
        if isinstance(reasons, list) and reasons:
            extra = "; ".join(
                str(r.get("msg") or r.get("message") or r)
                for r in reasons[:3]
            )
            if extra and extra not in detail:
                detail = f"{detail} ({extra})" if detail else extra
        if detail:
            return str(detail)[:280]
    except Exception:
        pass
    return f"Errore API DHL Express (HTTP {resp.status_code})"


async def _geocode_address(country: str, postal_code: str, city: str) -> Optional[Tuple[float, float]]:
    q_parts = [p for p in (postal_code, city, country) if p]
    if not q_parts:
        return None
    try:
        async with httpx.AsyncClient(timeout=4.0, headers={"User-Agent": "SpedPortal-DHLLocator/1.0"}) as client:
            r = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": ", ".join(q_parts), "format": "json", "limit": 1},
            )
            if r.status_code == 200:
                arr = r.json()
                if arr:
                    return float(arr[0]["lat"]), float(arr[0]["lon"])
    except Exception:
        pass
    return None


class DHLProvider(CarrierProvider):
    """Connettore ufficiale DHL Express (MyDHL REST API v2)."""

    carrier_id = "dhl"
    carrier_name = "DHL Express"

    def is_configured(self) -> bool:
        return is_dhl_configured()

    def _build_packages(self, parcels: List[Dict[str, Any]], parcel_type: str = "pacco") -> List[Dict[str, Any]]:
        pkgs = []
        is_doc_env = parcel_type in ("busta_documenti", "documenti")
        for p in parcels:
            w = max(0.1, round(float(p.get("weight", 0.5)), 2))
            l = max(1, int(round(float(p.get("length", 30 if is_doc_env else 20)))))
            wi = max(1, int(round(float(p.get("width", 22 if is_doc_env else 20)))))
            h = max(1, int(round(float(p.get("height", 2 if is_doc_env else 15)))))
            pkgs.append({
                "weight": w,
                "dimensions": {
                    "length": l,
                    "width": wi,
                    "height": h,
                },
            })
        return pkgs

    def _build_vas(
        self,
        *,
        customs_required: bool = False,
        incoterms: str = "DAP",
        insured_value: float = 0.0,
        saturday_delivery: bool = False,
        residential_delivery: bool = False,
        neutral_delivery: bool = False,
        paperless: bool = False,
    ) -> List[Dict[str, Any]]:
        vas: List[Dict[str, Any]] = []
        if paperless and customs_required:
            vas.append({"serviceCode": "WY"})
        if insured_value > 0:
            vas.append({
                "serviceCode": "II",
                "value": round(float(insured_value), 2),
                "currency": "EUR",
            })
        if saturday_delivery:
            vas.append({"serviceCode": "AA"})
        if residential_delivery:
            vas.append({"serviceCode": "TK"})
        if neutral_delivery:
            vas.append({"serviceCode": "NN"})
        if customs_required and (incoterms or "DAP").upper() == "DDP":
            vas.append({"serviceCode": "DD"})
        return vas

    async def get_rates(
        self,
        *,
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
        **kwargs,
    ) -> List[Dict[str, Any]]:
        api_key, api_secret = _dhl_auth(carrier_values)
        acct = (account_number or "").strip()
        if not (api_key and api_secret and acct):
            return []

        if cod_amount and cod_amount > 0:
            return []

        s_cc = (sender.get("country") or "IT").strip().upper()
        r_cc = (recipient.get("country") or "IT").strip().upper()
        is_docs = parcel_type in ("documenti", "busta_documenti") and not customs_required

        vas = self._build_vas(
            customs_required=customs_required,
            incoterms=incoterms,
            insured_value=insured_value,
            saturday_delivery=saturday_delivery,
            residential_delivery=residential_delivery,
            neutral_delivery=neutral_delivery,
            paperless=customs_required,
        )

        payload: Dict[str, Any] = {
            "customerDetails": {
                "shipperDetails": {
                    "postalCode": (sender.get("postal_code") or "").strip(),
                    "cityName": (sender.get("city") or "").strip(),
                    "countryCode": s_cc,
                    "addressLine1": (sender.get("address") or "Via Roma 1")[:45],
                },
                "receiverDetails": {
                    "postalCode": (recipient.get("postal_code") or "").strip(),
                    "cityName": (recipient.get("city") or "").strip(),
                    "countryCode": r_cc,
                    "addressLine1": (recipient.get("address") or "Via Roma 1")[:45],
                },
            },
            "accounts": [{"typeCode": "shipper", "number": acct}],
            "plannedShippingDateAndTime": _planned_shipping_timestamp(),
            "unitOfMeasurement": "metric",
            "isCustomsDeclarable": bool(customs_required and not is_docs),
            "packages": self._build_packages(parcels, parcel_type),
        }

        if vas:
            payload["valueAddedServices"] = vas

        if customs_required and not is_docs:
            val_eur = max(1.0, round(float(customs_value or 10.0), 2))
            payload["monetaryAmount"] = [
                {"typeCode": "declaredValue", "value": val_eur, "currency": (customs_currency or "EUR").upper()}
            ]

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{DHL_BASE_URL}/rates",
                auth=(api_key, api_secret),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json=payload,
            )
            if resp.status_code != 200:
                err_txt = _dhl_error_detail(resp)
                logger.warning("DHL /rates HTTP %s: %s", resp.status_code, err_txt)
                raise RuntimeError(err_txt)

            data = resp.json()
            products = data.get("products") or []
            out: List[Dict[str, Any]] = []

            for prod in products:
                prod_code = (prod.get("productCode") or "").strip().upper()
                raw_prod_name = (prod.get("productName") or f"Express {prod_code}").strip()
                if not prod_code or prod_code not in ALLOWED_DHL_PRODUCT_CODES:
                    continue
                if "medical" in raw_prod_name.lower() or "jetline" in raw_prod_name.lower() or "sprintline" in raw_prod_name.lower():
                    continue

                if is_docs and prod_code not in ("D", "K", "T", "N", "1", "Y"):
                    continue
                if not is_docs and prod_code == "D":
                    continue

                total_price = 0.0
                currency = "EUR"
                for tp in prod.get("totalPrice") or []:
                    if tp.get("currencyType") == "BILLC" or not total_price:
                        total_price = round(float(tp.get("price") or 0.0), 2)
                        currency = tp.get("priceCurrency") or "EUR"

                if total_price <= 0:
                    continue

                base_freight = 0.0
                surcharge_list: List[Dict[str, Any]] = []
                for det in prod.get("detailedPriceBreakdown") or []:
                    if det.get("currencyType") not in (None, "BILLC"):
                        continue
                    for item in det.get("breakdown") or []:
                        iname = (item.get("name") or "Supplemento DHL").strip()
                        iamt = round(float(item.get("price") or 0.0), 2)
                        icode = (item.get("serviceCode") or "").strip()
                        if iamt <= 0:
                            continue
                        if not icode and ("base" in iname.lower() or "express" in iname.lower() or "freight" in iname.lower() or "weight" in iname.lower()):
                            base_freight = round(base_freight + iamt, 2)
                        else:
                            surcharge_list.append({
                                "type": icode or "DHL_SURCHARGE",
                                "label": iname,
                                "amount": iamt,
                            })

                if base_freight <= 0:
                    surch_sum = round(sum(x["amount"] for x in surcharge_list), 2)
                    base_freight = round(max(0.0, total_price - surch_sum), 2)

                surcharges_total = round(sum(x["amount"] for x in surcharge_list), 2)
                if round(base_freight + surcharges_total, 2) != total_price:
                    diff = round(total_price - (base_freight + surcharges_total), 2)
                    if abs(diff) > 0.01:
                        base_freight = round(max(0.0, base_freight + diff), 2)

                deliv_caps = prod.get("deliveryCapabilities") or {}
                transit_days = int(deliv_caps.get("totalTransitDays") or (1 if s_cc == r_cc else 2))
                est_arrival = (deliv_caps.get("estimatedDeliveryDateAndTime") or "")[:10]
                hint = f"Consegna stimata entro il {est_arrival}" if est_arrival else f"DHL Express ({transit_days} gg lavorativi)"

                clean_service_name = raw_prod_name.title() if raw_prod_name.isupper() else raw_prod_name
                if not clean_service_name.lower().startswith("dhl"):
                    clean_service_name = f"DHL {clean_service_name}"

                out.append({
                    "service_type": prod_code,
                    "service_name": clean_service_name,
                    "carrier_cost": total_price,
                    "base_charge": base_freight,
                    "surcharges": surcharges_total,
                    "surcharge_list": surcharge_list,
                    "currency": currency,
                    "transit_days": transit_days,
                    "commit_hint": hint,
                    "rate_source": "api",
                })

            return out

    async def create_shipment(
        self,
        *,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        service_type: str = "P",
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
        api_key, api_secret = _dhl_auth(carrier_values)
        acct = (account_number or "").strip()
        if not (api_key and api_secret and acct):
            raise RuntimeError("Credenziali DHL Express non configurate")

        s_cc = (sender.get("country") or "IT").strip().upper()
        r_cc = (recipient.get("country") or "IT").strip().upper()
        is_docs = parcel_type in ("documenti", "busta_documenti") and not customs_required
        prod_code = (service_type or ("N" if s_cc == r_cc else ("D" if is_docs else "P"))).strip()

        has_etd = bool(customs_required and not is_docs and etd_docs)
        vas = self._build_vas(
            customs_required=customs_required and not is_docs,
            incoterms=incoterms,
            insured_value=insured_value,
            saturday_delivery=saturday_delivery,
            residential_delivery=False if pickup_point else residential_delivery,
            paperless=has_etd,
        )

        receiver_postal = {
            "postalCode": (pickup_point.get("postal_code") if pickup_point else recipient.get("postal_code") or "").strip(),
            "cityName": (pickup_point.get("city") if pickup_point else recipient.get("city") or "").strip(),
            "countryCode": (pickup_point.get("country") if pickup_point else r_cc).strip().upper(),
            "addressLine1": (pickup_point.get("address") if pickup_point else recipient.get("address") or "")[:45],
        }
        if pickup_point and pickup_point.get("id"):
            receiver_postal["addressLine2"] = f"DHL ServicePoint ID: {pickup_point['id']}"[:45]

        payload: Dict[str, Any] = {
            "plannedShippingDateAndTime": _planned_shipping_timestamp(),
            "pickup": {"isRequested": False},
            "productCode": prod_code,
            "accounts": [{"typeCode": "shipper", "number": acct}],
            "customerDetails": {
                "shipperDetails": {
                    "postalAddress": {
                        "postalCode": (sender.get("postal_code") or "").strip(),
                        "cityName": (sender.get("city") or "").strip(),
                        "countryCode": s_cc,
                        "addressLine1": (sender.get("address") or "")[:45],
                    },
                    "contactInformation": {
                        "email": (sender.get("email") or "noreply@spedportal.it").strip(),
                        "phone": _clean_phone(sender.get("phone")),
                        "companyName": (sender.get("company_name") or "Mittente")[:45],
                        "fullName": (sender.get("reference") or sender.get("company_name") or "Mittente")[:45],
                    },
                },
                "receiverDetails": {
                    "postalAddress": receiver_postal,
                    "contactInformation": {
                        "email": (recipient.get("email") or "destinatario@spedportal.it").strip(),
                        "phone": _clean_phone(recipient.get("phone")),
                        "companyName": (recipient.get("company_name") or "Destinatario")[:45],
                        "fullName": (recipient.get("reference") or recipient.get("company_name") or "Destinatario")[:45],
                    },
                },
            },
            "content": {
                "packages": self._build_packages(parcels, parcel_type),
                "isCustomsDeclarable": bool(customs_required and not is_docs),
                "description": (goods_description or ("Documenti" if is_docs else "Merce commerciale"))[:70],
                "incoterm": (incoterms or "DAP").upper(),
                "unitOfMeasurement": "metric",
            },
            "outputImageProperties": {
                "printerDPI": 300,
                "encodingFormat": "pdf",
                "imageOptions": [
                    {
                        "typeCode": "label",
                        "templateName": "ECOM26_84_001",
                        "isRequested": True,
                    },
                    {
                        "typeCode": "waybillDoc",
                        "templateName": "ARCH_8X4",
                        "isRequested": False,
                    },
                ],
            },
        }

        if vas:
            payload["valueAddedServices"] = vas

        paperless_ok = False
        fallback_paper = bool(customs_required and not is_docs)

        if customs_required and not is_docs:
            total_w = sum(max(0.1, float(p.get("weight", 0.5))) for p in parcels)
            decl_val = max(1.0, round(float(customs_value or 10.0), 2))
            curr = (customs_currency or "EUR").upper()
            clean_hs = re.sub(r"\D", "", str(hs_code or ""))[:10] or "999999"

            line_item: Dict[str, Any] = {
                "number": 1,
                "description": (goods_description or "Merce commerciale")[:70],
                "price": decl_val,
                "priceCurrency": curr,
                "quantity": {"value": 1, "unitOfMeasurement": "PCS"},
                "commodityCodes": [{"typeCode": "outbound", "value": clean_hs}],
                "exportReasonType": "permanent",
                "manufacturerCountry": s_cc,
                "weight": {
                    "netValue": round(total_w * 0.9, 2),
                    "grossValue": round(total_w, 2),
                },
            }

            payload["content"]["declaredValue"] = decl_val
            payload["content"]["declaredValueCurrency"] = curr
            payload["content"]["exportDeclaration"] = {
                "lineItems": [line_item],
                "invoice": {
                    "number": f"INV-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M')}",
                    "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                },
                "exportReason": "Commercial Sale",
                "exportReasonType": "permanent",
            }

            if etd_docs:
                doc_images = []
                for doc in etd_docs:
                    b64 = (doc.get("base64") or "").strip()
                    if not b64:
                        continue
                    dtype = "INV" if doc.get("doc_type") == "PRO_FORMA_INVOICE" else "CIN"
                    doc_images.append({
                        "typeCode": dtype,
                        "imageFormat": "PDF",
                        "content": b64,
                    })
                if doc_images:
                    payload["documentImages"] = doc_images
                    paperless_ok = True
                    fallback_paper = False

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{DHL_BASE_URL}/shipments",
                auth=(api_key, api_secret),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json=payload,
            )
            if resp.status_code not in (200, 201):
                err_txt = _dhl_error_detail(resp)
                logger.error("DHL /shipments HTTP %s: %s", resp.status_code, err_txt)
                raise RuntimeError(err_txt)

            data = resp.json()
            tracking_num = (data.get("shipmentTrackingNumber") or "").strip()
            if not tracking_num:
                raise RuntimeError("DHL Express non ha restituito il numero di tracking")

            label_b64 = ""
            for doc in data.get("documents") or []:
                if doc.get("typeCode") == "label" and doc.get("content"):
                    label_b64 = doc["content"]
                    break
            if not label_b64 and (data.get("documents") or []):
                label_b64 = (data["documents"][0].get("content") or "")

            return {
                "tracking_number": tracking_num,
                "service_type": prod_code,
                "service_name": f"DHL Express ({prod_code})",
                "label_pdf_base64": label_b64,
                "paperless_ok": paperless_ok,
                "fallback_paper": fallback_paper,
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
        api_key, api_secret = _dhl_auth(carrier_values)
        if not (api_key and api_secret and tracking_number):
            raise RuntimeError("Dati insufficienti per annullare la spedizione DHL Express")

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.delete(
                f"{DHL_BASE_URL}/shipments/{tracking_number.strip()}",
                auth=(api_key, api_secret),
                headers={"Accept": "application/json"},
            )
            if resp.status_code not in (200, 204):
                if "test" in DHL_BASE_URL and resp.status_code in (400, 404, 405):
                    return {"cancelled": True, "message": "Spedizione DHL annullata (Sandbox)"}
                raise RuntimeError(_dhl_error_detail(resp))

        return {"cancelled": True, "message": "Spedizione DHL Express annullata"}

    async def track_shipment(
        self,
        tracking_number: str,
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        api_key, api_secret = _dhl_auth(carrier_values)
        if not (api_key and api_secret and tracking_number):
            return None

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{DHL_BASE_URL}/shipments/{tracking_number.strip()}/tracking",
                    auth=(api_key, api_secret),
                    params={"trackingView": "all-checkpoints", "levelOfDetail": "all"},
                    headers={"Accept": "application/json"},
                )
                if resp.status_code != 200:
                    return None
                data = resp.json()
                shipments = data.get("shipments") or []
                if not shipments:
                    return None

                sh = shipments[0]
                mapped_status = "created"
                actual_delivery = None
                signed_by = None

                events = []
                for ev in sh.get("events") or []:
                    ev_date = (ev.get("date") or "").strip()
                    ev_time = (ev.get("time") or "").strip()
                    ev_code = (ev.get("typeCode") or "DHL").strip().upper()
                    ev_desc = (ev.get("description") or "").strip()
                    sa_list = ev.get("serviceArea") or []
                    loc = (sa_list[0].get("description") if sa_list else "") or ""

                    if ev_code == "OK":
                        mapped_status = "delivered"
                        actual_delivery = f"{ev_date} {ev_time}".strip() or actual_delivery
                        if ev.get("signedBy"):
                            signed_by = str(ev["signedBy"]).strip()
                    elif ev_code == "WC":
                        mapped_status = "out_for_delivery"
                    elif ev_code in ("CR", "CD"):
                        mapped_status = "in_customs"
                    elif ev_code in ("NH", "BA", "CA", "OH", "RD"):
                        mapped_status = "exception"
                    elif ev_code in ("PU", "PL", "DF", "AF", "AR") and mapped_status == "created":
                        mapped_status = "in_transit"

                    events.append({
                        "ts": f"{ev_date} {ev_time}".strip(),
                        "code": ev_code,
                        "label": ev_desc or ev_code,
                        "location": loc,
                    })

                est_deliv = (sh.get("estimatedTimeOfDelivery") or "")[:10]
                return {
                    "status": mapped_status,
                    "events": events,
                    "estimated_delivery": est_deliv or None,
                    "actual_delivery": actual_delivery,
                    "signed_by": signed_by,
                }
        except Exception as e:
            logger.warning("DHL tracking warning: %s", e)
            return None

    async def get_pod(
        self,
        tracking_number: str,
        account_number: str = "",
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Scarica il PDF ufficiale ePOD DHL Express tramite MyDHL API v2."""
        api_key, api_secret = _dhl_auth(carrier_values)
        trk = (tracking_number or "").strip()
        if not (api_key and api_secret and trk):
            return None

        acct_digits = re.sub(r"\D", "", str(account_number or ""))
        param_attempts: List[Dict[str, str]] = []
        if len(acct_digits) >= 6:
            param_attempts.append({"shipperAccountNumber": acct_digits, "content": "epod-detail"})
        param_attempts.append({"content": "epod-detail"})
        param_attempts.append({"content": "epod-summary"})

        async with httpx.AsyncClient(timeout=20.0) as client:
            for params in param_attempts:
                try:
                    resp = await client.get(
                        f"{DHL_BASE_URL}/shipments/{trk}/proof-of-delivery",
                        auth=(api_key, api_secret),
                        params=params,
                        headers={"Accept": "application/json"},
                    )
                    if resp.status_code != 200:
                        logger.info("DHL ePOD attempt (%s) HTTP %s", params, resp.status_code)
                        continue
                    data = resp.json()
                    docs = data.get("documents") or []
                    for doc in docs:
                        content_b64 = (doc.get("content") or "").strip()
                        if content_b64:
                            return {
                                "official": True,
                                "pdf_base64": content_b64,
                                "source": "dhl_api",
                            }
                except Exception as e:
                    logger.warning("DHL ePOD exception (%s): %s", trk, e)

        return None

    async def _query_servicepoints(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        api_secret: str,
        params: Dict[str, Any],
        fallback_cc: str,
        fallback_cap: str,
        fallback_city: str,
    ) -> List[Dict[str, Any]]:
        resp = await client.get(
            f"{DHL_BASE_URL}/servicepoints",
            auth=(api_key, api_secret),
            params=params,
            headers={"Accept": "application/json"},
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        sps = data.get("servicePoints") or []
        out: List[Dict[str, Any]] = []
        for sp in sps:
            sp_id = str(sp.get("id") or sp.get("facilityId") or "").strip()
            sp_name = (sp.get("localName") or sp.get("name") or f"DHL ServicePoint {sp_id}").strip()
            sp_type = (sp.get("servicePointType") or "SERVICEPOINT").upper()
            addr_obj = sp.get("address") or {}
            geo_obj = sp.get("geoLocation") or {}
            dist_m = sp.get("distance")
            dist_km = round(float(dist_m) / 1000.0, 2) if dist_m is not None else None

            hours_str = "Orari negozio"
            oh_list = sp.get("openingHours") or []
            if oh_list and isinstance(oh_list, list):
                first_h = oh_list[0]
                if isinstance(first_h, dict):
                    hours_str = f"{first_h.get('openingTime', '08:30')}-{first_h.get('closingTime', '19:30')}"

            out.append({
                "id": sp_id,
                "carrier_id": "dhl",
                "carrier_name": "DHL Express",
                "type": "DHL Locker" if "LOCKER" in sp_type else "DHL ServicePoint",
                "name": sp_name,
                "address": (addr_obj.get("addressLine1") or "").strip(),
                "postal_code": (addr_obj.get("zipCode") or addr_obj.get("postalCode") or fallback_cap).strip(),
                "city": (addr_obj.get("city") or fallback_city).strip(),
                "province": (addr_obj.get("state") or "").strip()[:2].upper(),
                "country": (addr_obj.get("country") or fallback_cc).strip().upper(),
                "distance_km": dist_km,
                "hours": "24/7 Self-Service Locker" if "LOCKER" in sp_type else hours_str,
                "lat": geo_obj.get("latitude"),
                "lng": geo_obj.get("longitude"),
            })
        return out

    async def search_locations(
        self,
        address: Dict[str, Any],
        radius_km: int = 15,
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        api_key, api_secret = _dhl_auth(carrier_values)
        if not (api_key and api_secret):
            return []

        cc = (address.get("country") or "IT").strip().upper()
        cap = (address.get("postal_code") or "").strip()
        city = (address.get("city") or "").strip()
        rad = max(5, min(50, int(radius_km or 25)))

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                p1: Dict[str, Any] = {"countryCode": cc, "radius": rad, "limit": 15}
                if cap:
                    p1["postalCode"] = cap
                if city:
                    p1["addressLocality"] = city
                res = await self._query_servicepoints(client, api_key, api_secret, p1, cc, cap, city)
                if res:
                    return res

                coords = await _geocode_address(cc, cap, city)
                if coords:
                    p2 = {
                        "latitude": round(coords[0], 5),
                        "longitude": round(coords[1], 5),
                        "countryCode": cc,
                        "radius": rad,
                        "limit": 15,
                    }
                    res2 = await self._query_servicepoints(client, api_key, api_secret, p2, cc, cap, city)
                    if res2:
                        return res2

                if "test" in DHL_BASE_URL:
                    p_test = {"countryCode": "DE", "postalCode": "53113", "radius": 15, "limit": 8}
                    res_test = await self._query_servicepoints(client, api_key, api_secret, p_test, "DE", "53113", "Bonn")
                    for item in res_test:
                        item["type"] = f"{item['type']} (Sandbox Test)"
                    return res_test

                return []
        except Exception as e:
            logger.warning("DHL ServicePoints warning: %s", e)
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
        api_key, api_secret = _dhl_auth(carrier_values)
        acct = (account_number or "").strip()
        if not (api_key and api_secret and acct):
            raise RuntimeError("Credenziali DHL Express non configurate per il ritiro")

        s_cc = (sender.get("country") or "IT").strip().upper()
        r_cc = (recipient_country or "IT").strip().upper()
        prod_code = "N" if s_cc == r_cc else "P"

        payload = {
            "plannedPickupDateAndTime": _planned_shipping_timestamp(pickup_date, ready_time),
            "closeTime": (close_time or "18:00").strip()[:5],
            "location": "reception",
            "locationType": "business",
            "accounts": [{"typeCode": "shipper", "number": acct}],
            "specialInstructions": [{"value": (remarks or f"Ritiro spedizione {tracking_number}")[:75]}],
            "remark": (remarks or f"AWB {tracking_number}")[:75],
            "customerDetails": {
                "shipperDetails": {
                    "postalAddress": {
                        "postalCode": (sender.get("postal_code") or "").strip(),
                        "cityName": (sender.get("city") or "").strip(),
                        "countryCode": s_cc,
                        "addressLine1": (sender.get("address") or "")[:45],
                    },
                    "contactInformation": {
                        "email": (sender.get("email") or "noreply@spedportal.it").strip(),
                        "phone": _clean_phone(sender.get("phone")),
                        "companyName": (sender.get("company_name") or "Mittente")[:45],
                        "fullName": (sender.get("reference") or sender.get("company_name") or "Mittente")[:45],
                    },
                },
            },
            "shipmentDetails": [
                {
                    "productCode": prod_code,
                    "isCustomsDeclarable": False,
                    "unitOfMeasurement": "metric",
                    "packages": [
                        {
                            "weight": max(0.5, round(float(total_weight or 1.0), 2)),
                            "dimensions": {"length": 30, "width": 20, "height": 20},
                        }
                    ],
                }
            ],
        }

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{DHL_BASE_URL}/pickups",
                auth=(api_key, api_secret),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json=payload,
            )
            if resp.status_code not in (200, 201):
                raise RuntimeError(_dhl_error_detail(resp))

            data = resp.json()
            conf_nums = data.get("dispatchConfirmationNumbers") or []
            conf_code = conf_nums[0] if conf_nums else f"DHLPK{datetime.now(timezone.utc).strftime('%H%M%S')}"
            return {
                "confirmation_code": str(conf_code),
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
        api_key, api_secret = _dhl_auth(carrier_values)
        if not (api_key and api_secret and confirmation_code):
            raise RuntimeError("Dati insufficienti per annullare il ritiro DHL Express")

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.delete(
                f"{DHL_BASE_URL}/pickups/{confirmation_code.strip()}",
                auth=(api_key, api_secret),
                params={
                    "requestorName": "SpedPortal",
                    "reason": "Cliente ha annullato il ritiro",
                },
                headers={"Accept": "application/json"},
            )
            if resp.status_code not in (200, 204):
                if "test" in DHL_BASE_URL and resp.status_code in (400, 404, 405):
                    return {"cancelled": True, "message": "Ritiro DHL annullato (Sandbox)"}
                raise RuntimeError(_dhl_error_detail(resp))

        return {"cancelled": True, "message": "Ritiro DHL Express annullato"}


dhl_provider = register_provider(DHLProvider())
