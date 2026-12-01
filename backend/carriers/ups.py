import os
import io
import time
import uuid
import base64
import logging
from typing import Dict, List, Any, Optional
import httpx
from reportlab.lib.pagesizes import A6
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader

from carriers.base import CarrierProvider, register_provider

logger = logging.getLogger("spedportal.ups")

_TOKEN_CACHE: Dict[str, Any] = {"token": "", "expires_at": 0.0}

EU_COUNTRIES = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "SI", "ES", "SE",
}

UPS_SERVICE_NAMES = {
    "01": "UPS Next Day Air",
    "02": "UPS 2nd Day Air",
    "03": "UPS Ground",
    "07": "UPS Worldwide Express",
    "08": "UPS Worldwide Expedited",
    "11": "UPS Standard",
    "12": "UPS 3 Day Select",
    "13": "UPS Next Day Air Saver",
    "14": "UPS Next Day Air Early",
    "54": "UPS Worldwide Express Plus",
    "59": "UPS 2nd Day Air A.M.",
    "65": "UPS Express Saver",
    "96": "UPS Worldwide Express Freight",
}

UPS_SURCHARGE_LABELS = {
    "100": "Supplemento Gestione Speciale",
    "110": "Supplemento Contrassegno (COD)",
    "120": "Consegna al Sabato",
    "190": "Area Remota / Estesa",
    "199": "Area Remota / Estesa",
    "270": "Consegna Indirizzo Privato / Residenziale",
    "300": "Assicurazione / Valore Dichiarato",
    "374": "Supplemento Carburante (Fuel)",
    "375": "Supplemento Carburante (Fuel)",
    "376": "Supplemento Carburante (Fuel)",
    "400": "Supplemento Carburante (Fuel)",
    "401": "Supplemento Sicurezza / Trasporto",
    "402": "Supplemento Alta Stagione / Demand",
    "403": "Supplemento Alta Stagione / Demand",
    "404": "Supplemento Alta Stagione / Demand",
    "405": "Supplemento Alta Stagione / Demand",
    "406": "Supplemento Alta Stagione / Demand",
    "407": "Supplemento Alta Stagione / Demand",
    "410": "Supplemento Area Estesa",
    "430": "Supplemento Zona Metropolitana",
    "431": "Supplemento Zona Estesa",
    "432": "Supplemento Località Remota",
    "433": "Supplemento Gestione Doganale",
    "434": "Supplemento Operativo / Sicurezza UPS",
    "440": "Supplemento Spedizione Non Impilabile",
    "500": "Supplemento Fuori Misura / Large Package",
    "510": "Supplemento Limite Massimo",
    "540": "Supplemento Resa DDP",
}


def _ups_base_url() -> str:
    return os.environ.get("UPS_BASE_URL", "https://wwwcie.ups.com").rstrip("/")


def _is_ups_sandbox() -> bool:
    return "wwwcie.ups.com" in _ups_base_url()


def is_ups_configured() -> bool:
    cid = os.environ.get("UPS_CLIENT_ID", "").strip()
    sec = os.environ.get("UPS_CLIENT_SECRET", "").strip()
    return bool(cid and sec)


async def _get_ups_token() -> str:
    now = time.time()
    if _TOKEN_CACHE["token"] and _TOKEN_CACHE["expires_at"] > now + 60:
        return _TOKEN_CACHE["token"]

    client_id = os.environ.get("UPS_CLIENT_ID", "").strip()
    client_secret = os.environ.get("UPS_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise RuntimeError("Credenziali UPS_CLIENT_ID / UPS_CLIENT_SECRET non configurate su Render.")

    url = f"{_ups_base_url()}/security/v1/oauth/token"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            url,
            auth=(client_id, client_secret),
            headers={"Content-Type": "application/x-www-form-urlencoded", "x-merchant-id": client_id},
            data={"grant_type": "client_credentials"},
        )
        if resp.status_code != 200:
            logger.error("UPS OAuth error (%s): %s", resp.status_code, resp.text)
            raise RuntimeError(f"Autenticazione UPS fallita ({resp.status_code})")
        data = resp.json()
        token = data.get("access_token", "")
        expires_in = int(data.get("expires_in", 3500))
        _TOKEN_CACHE["token"] = token
        _TOKEN_CACHE["expires_at"] = now + max(120, expires_in)
        return token


def _ups_headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "transId": uuid.uuid4().hex[:32],
        "transactionSrc": "SpedPortal",
    }


def _clean_account(account_number: str) -> str:
    return (account_number or os.environ.get("UPS_ACCOUNT_NUMBER", "")).strip().upper()


def _fmt_weight(w: Any) -> str:
    val = round(max(0.1, float(w or 1.0)), 2)
    return f"{val:g}"


def _format_ups_address(addr: Dict[str, Any]) -> Dict[str, Any]:
    cc = (addr.get("country") or "IT").strip().upper()[:2]
    out: Dict[str, Any] = {
        "AddressLine": [addr.get("address", "")[:35]],
        "City": (addr.get("city") or "")[:30],
        "PostalCode": (addr.get("postal_code") or "")[:15],
        "CountryCode": cc,
    }
    prov = (addr.get("province") or "").strip().upper()[:5]
    if prov and cc in ("US", "CA", "AU", "IE", "IT"):
        out["StateProvinceCode"] = prov
    return out


def _build_ups_packages(
    parcels: List[Dict[str, Any]],
    parcel_type: str,
    insured_value: float = 0.0,
    currency: str = "EUR",
) -> List[Dict[str, Any]]:
    is_letter = parcel_type in ("documenti", "busta_documenti")
    pkg_code = "01" if is_letter else ("04" if parcel_type == "busta_imbottita" else "02")
    pkgs = []
    per_pkg_ins = round(insured_value / max(1, len(parcels)), 2) if insured_value > 0 else 0.0

    for p in parcels:
        w_val = max(0.1, float(p.get("weight", 1.0)))
        effective_code = "04" if (is_letter and w_val > 0.5) else pkg_code
        pkg: Dict[str, Any] = {
            "Packaging": {"Code": effective_code, "Description": "Package"},
            "PackagingType": {"Code": effective_code, "Description": "Package"},
            "PackageWeight": {
                "UnitOfMeasurement": {"Code": "KGS", "Description": "Kilograms"},
                "Weight": _fmt_weight(w_val),
            },
        }
        if effective_code != "01":
            pkg["Dimensions"] = {
                "UnitOfMeasurement": {"Code": "CM", "Description": "Centimeters"},
                "Length": str(max(1, int(round(float(p.get("length", 30)))))),
                "Width": str(max(1, int(round(float(p.get("width", 20)))))),
                "Height": str(max(1, int(round(float(p.get("height", 15)))))),
            }
        if per_pkg_ins > 0:
            pkg["PackageServiceOptions"] = {
                "DeclaredValue": {
                    "CurrencyCode": currency,
                    "MonetaryValue": f"{per_pkg_ins:.2f}",
                }
            }
        pkgs.append(pkg)
    return pkgs


def _gif_base64_to_pdf_base64(gif_b64: str) -> str:
    """Converte la grafica GIF restituita da UPS in un PDF A6 pronto da scaricare/stampare."""
    raw = base64.b64decode(gif_b64)
    img = ImageReader(io.BytesIO(raw))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A6)
    w, h = A6
    c.drawImage(img, 4, 4, width=w - 8, height=h - 8, preserveAspectRatio=True, anchor="c")
    c.showPage()
    c.save()
    return base64.b64encode(buf.getvalue()).decode()


def _extract_ups_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        errs = data.get("response", {}).get("errors", [])
        if errs:
            return "; ".join(f"[{e.get('code', '')}] {e.get('message', '')}" for e in errs)
    except Exception:
        pass
    return f"Errore HTTP {resp.status_code} da UPS"


def _humanize_ups_surcharge(code: str, description: str) -> str:
    clean_code = str(code or "").strip()
    clean_desc = str(description or "").strip()
    if clean_desc and not clean_desc.isdigit():
        return clean_desc
    if clean_code in UPS_SURCHARGE_LABELS:
        return UPS_SURCHARGE_LABELS[clean_code]
    return "Supplemento operativo UPS"


class UPSProvider(CarrierProvider):
    carrier_id = "ups"
    carrier_name = "UPS"

    def is_configured(self) -> bool:
        return is_ups_configured()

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
    ) -> List[Dict[str, Any]]:
        token = await _get_ups_token()
        acc = _clean_account(account_number)
        if not acc:
            raise RuntimeError("Codice cliente UPS (Account Number) non configurato")

        ship_to_addr = _format_ups_address(recipient)
        if residential_delivery:
            ship_to_addr["ResidentialAddressIndicator"] = "Y"

        s_cc = (sender.get("country") or "IT").strip().upper()[:2]
        r_cc = (recipient.get("country") or "IT").strip().upper()[:2]
        is_intl = s_cc != r_cc
        is_extra_eu = r_cc not in EU_COUNTRIES

        total_weight = sum(max(0.1, float(p.get("weight", 1.0))) for p in parcels)
        is_docs = parcel_type in ("documenti", "busta_documenti")
        curr = (customs_currency or "EUR").strip().upper()[:3]

        shipment_payload: Dict[str, Any] = {
            "Shipper": {
                "Name": (sender.get("company_name") or "Mittente")[:35],
                "ShipperNumber": acc,
                "Address": _format_ups_address(sender),
            },
            "ShipTo": {
                "Name": (recipient.get("company_name") or "Destinatario")[:35],
                "Address": ship_to_addr,
            },
            "ShipFrom": {
                "Name": (sender.get("company_name") or "Mittente")[:35],
                "Address": _format_ups_address(sender),
            },
            "PaymentDetails": {
                "ShipmentCharge": [
                    {
                        "Type": "01",
                        "BillShipper": {"AccountNumber": acc},
                    }
                ]
            },
            "ShipmentTotalWeight": {
                "UnitOfMeasurement": {"Code": "KGS", "Description": "Kilograms"},
                "Weight": _fmt_weight(total_weight),
            },
            "Package": _build_ups_packages(parcels, parcel_type, insured_value, curr),
            "ShipmentRatingOptions": {"NegotiatedRatesIndicator": "Y"},
            "DeliveryTimeInformation": {
                "PackageBillType": "02" if (is_docs and is_extra_eu) else "03",
                "Pickup": {"Date": time.strftime("%Y%m%d")},
                "ShipmentTotalWeight": {
                    "UnitOfMeasurement": {"Code": "KGS", "Description": "Kilograms"},
                    "Weight": _fmt_weight(total_weight),
                },
            },
        }

        if is_intl or customs_required:
            declared_val = max(1.0, float(customs_value or insured_value or 10.0))
            shipment_payload["InvoiceLineTotal"] = {
                "CurrencyCode": curr,
                "MonetaryValue": f"{declared_val:.2f}",
            }

        service_opts: Dict[str, Any] = {}
        if saturday_delivery:
            service_opts["SaturdayDeliveryIndicator"] = "Y"
        if cod_amount > 0:
            service_opts["COD"] = {
                "CODFundsCode": "0",
                "CODAmount": {"CurrencyCode": "EUR", "MonetaryValue": f"{cod_amount:.2f}"},
            }
        if service_opts:
            shipment_payload["ShipmentServiceOptions"] = service_opts

        body = {
            "RateRequest": {
                "Request": {"RequestOption": "Shoptimeintransit", "SubVersion": "2403"},
                "Shipment": shipment_payload,
            }
        }

        url = f"{_ups_base_url()}/api/rating/v2403/Shoptimeintransit"
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, headers=_ups_headers(token), json=body)
            if resp.status_code != 200:
                err_msg = _extract_ups_error(resp)
                logger.warning("UPS Rate API error: %s", err_msg)
                raise RuntimeError(err_msg)
            data = resp.json()

        rated_list = data.get("RateResponse", {}).get("RatedShipment", [])
        if isinstance(rated_list, dict):
            rated_list = [rated_list]

        results: List[Dict[str, Any]] = []
        for item in rated_list:
            svc = item.get("Service") or {}
            svc_code = str(svc.get("Code", "")).strip()
            svc_label = UPS_SERVICE_NAMES.get(svc_code) or svc.get("Description") or f"UPS Service {svc_code}"

            neg = (item.get("NegotiatedRateCharges") or {}).get("TotalCharge")
            tot_obj = neg if neg and neg.get("MonetaryValue") else (item.get("TotalCharges") or {})
            total_cost = round(float(tot_obj.get("MonetaryValue") or 0.0), 2)
            if total_cost <= 0:
                continue

            base_obj = item.get("TransportationCharges") or {}
            base_charge = round(float(base_obj.get("MonetaryValue") or total_cost), 2)
            if base_charge > total_cost:
                base_charge = total_cost

            agg_surcharges: Dict[str, Dict[str, Any]] = {}
            itemized = item.get("ItemizedCharges") or []
            if isinstance(itemized, dict):
                itemized = [itemized]
            for ic in itemized:
                amt = round(float(ic.get("MonetaryValue") or 0.0), 2)
                if amt > 0:
                    sc_code = str(ic.get("Code", "SURCHARGE"))
                    label = _humanize_ups_surcharge(sc_code, ic.get("Description", ""))
                    if label in agg_surcharges:
                        agg_surcharges[label]["amount"] = round(agg_surcharges[label]["amount"] + amt, 2)
                    else:
                        agg_surcharges[label] = {
                            "type": sc_code,
                            "label": label,
                            "amount": amt,
                        }

            surcharge_list = list(agg_surcharges.values())

            if not surcharge_list and total_cost > base_charge:
                diff = round(total_cost - base_charge, 2)
                surcharge_list.append({
                    "type": "UPS_OPTIONS",
                    "label": "Supplementi & Carburante UPS",
                    "amount": diff,
                })

            tit = item.get("TimeInTransit") or {}
            svc_summary = (tit.get("ServiceSummary") or {}).get("EstimatedArrival") or {}
            transit_days = int(svc_summary.get("BusinessDaysInTransit") or (1 if r_cc == "IT" else 3))
            arr_date = svc_summary.get("Arrival", {}).get("Date", "")
            arr_time = svc_summary.get("Arrival", {}).get("Time", "")
            commit_hint = ""
            if arr_date and len(arr_date) == 8:
                commit_hint = f"Consegna stimata {arr_date[6:8]}/{arr_date[4:6]}/{arr_date[:4]}"
                if arr_time and len(arr_time) >= 4:
                    commit_hint += f" entro le {arr_time[:2]}:{arr_time[2:4]}"

            results.append({
                "service_type": svc_code,
                "service_name": svc_label,
                "carrier_cost": total_cost,
                "base_charge": base_charge,
                "surcharge_list": surcharge_list,
                "transit_days": transit_days,
                "commit_hint": commit_hint,
            })

        return results

    async def _upload_paperless_doc(self, token: str, acc: str, doc_b64: str, file_name: str, doc_type: str = "002") -> str:
        clean_b64 = doc_b64.split(",", 1)[1] if "," in doc_b64 else doc_b64
        url = f"{_ups_base_url()}/api/paperlessdocuments/v1/upload"
        payload = {
            "UploadRequest": {
                "Request": {"RequestOption": "1"},
                "UserCreatedForm": {
                    "UserCreatedFormFileName": file_name[:50],
                    "UserCreatedFormFile": clean_b64,
                    "UserCreatedFormFileFormat": "pdf",
                    "UserCreatedFormDocumentType": doc_type,
                },
            }
        }
        headers = _ups_headers(token)
        headers["ShipperNumber"] = acc
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code != 200:
                raise RuntimeError(_extract_ups_error(resp))
            return resp.json().get("UploadResponse", {}).get("FormsHistoryDocumentID", {}).get("DocumentID", "")

    async def create_shipment(
        self,
        *,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        service_type: str,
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
    ) -> Dict[str, Any]:
        token = await _get_ups_token()
        acc = _clean_account(account_number)
        if not acc:
            raise RuntimeError("Codice cliente UPS (Account Number) non configurato")

        svc_code = (service_type or "11").strip()
        ship_to_addr = _format_ups_address(recipient)
        if residential_delivery:
            ship_to_addr["ResidentialAddressIndicator"] = "Y"

        s_cc = (sender.get("country") or "IT").strip().upper()[:2]
        r_cc = (recipient.get("country") or "IT").strip().upper()[:2]
        is_intl = s_cc != r_cc
        curr = (customs_currency or "EUR").strip().upper()[:3]

        bill_charge: Dict[str, Any] = {
            "Type": "01",
            "BillShipper": {"AccountNumber": acc},
        }
        charges = [bill_charge]
        if customs_required and (incoterms or "DAP").upper() == "DDP":
            charges.append({"Type": "02", "BillShipper": {"AccountNumber": acc}})

        shipment_body: Dict[str, Any] = {
            "Description": (goods_description or "Commercial Goods")[:50],
            "Shipper": {
                "Name": (sender.get("company_name") or "Mittente")[:35],
                "AttentionName": (sender.get("reference") or sender.get("company_name") or "Reparto Spedizioni")[:35],
                "ShipperNumber": acc,
                "Phone": {"Number": (sender.get("phone") or "0000000000")[:15]},
                "Address": _format_ups_address(sender),
            },
            "ShipTo": {
                "Name": (recipient.get("company_name") or "Destinatario")[:35],
                "AttentionName": (recipient.get("reference") or recipient.get("company_name") or "Ricevimento")[:35],
                "Phone": {"Number": (recipient.get("phone") or "0000000000")[:15]},
                "Address": ship_to_addr,
            },
            "ShipFrom": {
                "Name": (sender.get("company_name") or "Mittente")[:35],
                "AttentionName": (sender.get("reference") or sender.get("company_name") or "Reparto Spedizioni")[:35],
                "Phone": {"Number": (sender.get("phone") or "0000000000")[:15]},
                "Address": _format_ups_address(sender),
            },
            "PaymentInformation": {"ShipmentCharge": charges},
            "Service": {"Code": svc_code, "Description": UPS_SERVICE_NAMES.get(svc_code, "UPS")},
            "Package": _build_ups_packages(parcels, parcel_type, insured_value, curr),
            "ShipmentRatingOptions": {"NegotiatedRatesIndicator": "Y"},
        }

        if is_intl or customs_required:
            declared_val = max(1.0, float(customs_value or insured_value or 10.0))
            shipment_body["InvoiceLineTotal"] = {
                "CurrencyCode": curr,
                "MonetaryValue": f"{declared_val:.2f}",
            }

        service_opts: Dict[str, Any] = {}
        if saturday_delivery:
            service_opts["SaturdayDeliveryIndicator"] = "Y"
        if cod_amount > 0:
            service_opts["COD"] = {
                "CODFundsCode": "0",
                "CODAmount": {"CurrencyCode": "EUR", "MonetaryValue": f"{cod_amount:.2f}"},
            }

        paperless_ok = False
        fallback_paper = customs_required
        if customs_required:
            val_tot = max(1.0, float(customs_value or 10.0))
            service_opts["InternationalForms"] = {
                "FormType": "01",
                "InvoiceDate": time.strftime("%Y%m%d"),
                "ReasonForExport": "SALE",
                "TermsOfShipment": (incoterms or "DAP").upper(),
                "CurrencyCode": curr,
                "Product": [
                    {
                        "Description": [(goods_description or "Merchandise")[:35]],
                        "Unit": {
                            "Number": "1",
                            "UnitOfMeasurement": {"Code": "PCS", "Description": "Pieces"},
                            "Value": f"{val_tot:.2f}",
                        },
                        "CommodityCode": (hs_code or "999999")[:15],
                        "OriginCountryCode": s_cc,
                    }
                ],
            }
            if etd_docs:
                doc_ids = []
                for idx, doc in enumerate(etd_docs):
                    try:
                        did = await self._upload_paperless_doc(
                            token,
                            acc,
                            doc.get("base64", ""),
                            f"customs_{idx + 1}.pdf",
                            "002" if doc.get("doc_type") == "PRO_FORMA_INVOICE" else "008",
                        )
                        if did:
                            doc_ids.append(did)
                    except Exception as e:
                        logger.warning("UPS Paperless upload warning: %s", e)
                if doc_ids:
                    service_opts["InternationalForms"]["DocumentID"] = doc_ids
                    paperless_ok = True
                    fallback_paper = False

        if service_opts:
            shipment_body["ShipmentServiceOptions"] = service_opts

        body = {
            "ShipmentRequest": {
                "Request": {"RequestOption": "nonvalidate", "SubVersion": "2403"},
                "Shipment": shipment_body,
                "LabelSpecification": {
                    "LabelImageFormat": {"Code": "GIF", "Description": "GIF"},
                    "HTTPUserAgent": "Mozilla/4.5",
                },
            }
        }

        url = f"{_ups_base_url()}/api/shipments/v2403/ship"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, headers=_ups_headers(token), json=body)
            if resp.status_code != 200:
                err_msg = _extract_ups_error(resp)
                logger.error("UPS Ship API error: %s", err_msg)
                raise RuntimeError(err_msg)
            data = resp.json()

        res_ship = data.get("ShipmentResponse", {}).get("ShipmentResults", {})
        tracking_num = res_ship.get("ShipmentIdentificationNumber", "")
        pkg_res = res_ship.get("PackageResults", [])
        if isinstance(pkg_res, dict):
            pkg_res = [pkg_res]

        label_pdf_b64 = ""
        if pkg_res:
            if not tracking_num:
                tracking_num = pkg_res[0].get("TrackingNumber", "")
            ship_label = pkg_res[0].get("ShippingLabel") or {}
            graphic_img = ship_label.get("GraphicImage", "")
            img_fmt = ((ship_label.get("ImageFormat") or {}).get("Code") or "GIF").upper()
            if graphic_img:
                if img_fmt == "PDF":
                    label_pdf_b64 = graphic_img
                else:
                    label_pdf_b64 = _gif_base64_to_pdf_base64(graphic_img)

        return {
            "tracking_number": tracking_num,
            "label_pdf_base64": label_pdf_b64,
            "paperless_ok": paperless_ok,
            "fallback_paper": fallback_paper,
        }

    async def cancel_shipment(
        self,
        *,
        account_number: str,
        tracking_number: str,
        sender_country_code: str = "IT",
    ) -> Dict[str, Any]:
        token = await _get_ups_token()
        url = f"{_ups_base_url()}/api/shipments/v2403/void/cancel/{tracking_number}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.delete(url, headers=_ups_headers(token))
            if resp.status_code not in (200, 204):
                err_msg = _extract_ups_error(resp)
                # In sandbox CIE i tracking generati da Ship non sono persistiti nel registro Void UPS (errore 190102):
                # consentiamo comunque l'annullamento di test in ambiente CIE.
                if _is_ups_sandbox() and "190102" in err_msg:
                    logger.info("UPS Sandbox Void bypass per tracking di test %s", tracking_number)
                    return {"cancelled": True, "sandbox_simulated": True}
                logger.warning("UPS Void error: %s", err_msg)
                raise RuntimeError(err_msg)
        return {"cancelled": True}

    async def track_shipment(self, tracking_number: str) -> Optional[Dict[str, Any]]:
        if not tracking_number:
            return None
        if _is_ups_sandbox():
            return None
        try:
            token = await _get_ups_token()
            url = f"{_ups_base_url()}/api/track/v1/details/{tracking_number}"
            headers = _ups_headers(token)
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(url, headers=headers, params={"locale": "it_IT", "returnSignature": "true"})
                if resp.status_code != 200:
                    return None
                data = resp.json()

            shipments = data.get("trackResponse", {}).get("shipment", [])
            if not shipments:
                return None
            pkgs = shipments[0].get("package", [])
            if not pkgs:
                return None
            pkg = pkgs[0]
            curr = pkg.get("currentStatus") or {}
            st_type = (curr.get("type") or "").upper()
            status_map = {
                "D": "delivered",
                "I": "in_transit",
                "O": "out_for_delivery",
                "M": "created",
                "P": "in_transit",
                "X": "in_customs",
                "RS": "cancelled",
            }
            mapped_status = status_map.get(st_type, "in_transit")

            events = []
            for act in pkg.get("activity", []):
                loc = (act.get("location") or {}).get("address") or {}
                city = loc.get("city", "")
                cc = loc.get("countryCode", "")
                loc_str = f"{city} ({cc})".strip(" ()")
                d_str = act.get("date", "")
                t_str = act.get("time", "")
                ts_iso = ""
                if len(d_str) == 8:
                    hh = t_str[:2] if len(t_str) >= 2 else "00"
                    mm = t_str[2:4] if len(t_str) >= 4 else "00"
                    ss = t_str[4:6] if len(t_str) >= 6 else "00"
                    ts_iso = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}T{hh}:{mm}:{ss}Z"
                st_obj = act.get("status") or {}
                events.append({
                    "ts": ts_iso,
                    "code": st_obj.get("code", ""),
                    "label": st_obj.get("description", "Aggiornamento UPS"),
                    "location": loc_str,
                })

            delivery_dates = pkg.get("deliveryDate") or []
            est_del = delivery_dates[0].get("date", "") if delivery_dates else ""
            if len(est_del) == 8:
                est_del = f"{est_del[:4]}-{est_del[4:6]}-{est_del[6:8]}"

            del_info = pkg.get("deliveryInformation") or {}
            signed_by = (del_info.get("receivedBy") or "")

            return {
                "status": mapped_status,
                "events": events,
                "estimated_delivery": est_del,
                "actual_delivery": est_del if mapped_status == "delivered" else "",
                "signed_by": signed_by,
            }
        except Exception as e:
            logger.warning("UPS Track error: %s", e)
            return None

    async def validate_address(self, address: Dict[str, Any]) -> Dict[str, Any]:
        cc = (address.get("country") or "IT").strip().upper()[:2]
        if cc not in ("US", "PR"):
            return {"supported": False}
        try:
            token = await _get_ups_token()
            url = f"{_ups_base_url()}/api/addressvalidation/v2/3"
            body = {
                "XAVRequest": {
                    "Request": {"RequestOption": "3"},
                    "AddressKeyFormat": {
                        "AddressLine": [address.get("address", "")],
                        "PoliticalDivision2": address.get("city", ""),
                        "PoliticalDivision1": (address.get("province") or "").upper(),
                        "PostcodePrimaryLow": address.get("postal_code", ""),
                        "CountryCode": cc,
                    },
                }
            }
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, headers=_ups_headers(token), json=body)
                if resp.status_code != 200:
                    return {"supported": False}
                xav = resp.json().get("XAVResponse", {})
            cands = xav.get("Candidate", [])
            if isinstance(cands, dict):
                cands = [cands]
            cls_code = (xav.get("AddressClassification") or {}).get("Code", "0")
            is_res = cls_code == "2"
            return {
                "supported": True,
                "resolved": len(cands) > 0,
                "classification": "RESIDENTIAL" if is_res else ("BUSINESS" if cls_code == "1" else "UNKNOWN"),
                "is_residential": is_res,
                "messages": [],
            }
        except Exception:
            return {"supported": False}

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
    ) -> Dict[str, Any]:
        token = await _get_ups_token()
        acc = _clean_account(account_number)
        clean_date = pickup_date.replace("-", "")
        clean_ready = ready_time.replace(":", "")[:4]
        clean_close = close_time.replace(":", "")[:4]
        cc = (sender.get("country") or "IT").strip().upper()[:2]

        body = {
            "PickupCreationRequest": {
                "RatePickupIndicator": "N",
                "Shipper": {
                    "Account": {"AccountNumber": acc, "AccountCountryCode": cc},
                },
                "PickupDateInfo": {
                    "CloseTime": clean_close,
                    "ReadyTime": clean_ready,
                    "PickupDate": clean_date,
                },
                "PickupAddress": {
                    "CompanyName": (sender.get("company_name") or "Mittente")[:27],
                    "ContactName": (sender.get("reference") or sender.get("company_name") or "Referente")[:22],
                    "AddressLine": (sender.get("address") or "")[:35],
                    "City": (sender.get("city") or "")[:30],
                    "PostalCode": (sender.get("postal_code") or "")[:15],
                    "CountryCode": cc,
                    "ResidentialIndicator": "N",
                    "Phone": {"Number": (sender.get("phone") or "0000000000")[:15]},
                },
                "AlternateAddressIndicator": "N",
                "PickupPiece": [
                    {
                        "ServiceCode": "011",
                        "Quantity": str(max(1, package_count)),
                        "DestinationCountryCode": (recipient_country or cc).upper()[:2],
                        "ContainerCode": "01",
                    }
                ],
                "TotalWeight": {
                    "Weight": _fmt_weight(total_weight),
                    "UnitOfMeasurement": "KGS",
                },
                "OverweightIndicator": "Y" if total_weight > 32 else "N",
                "PaymentMethod": "01",
                "SpecialInstruction": (remarks or "Ritiro SpedPortal")[:57],
            }
        }

        url = f"{_ups_base_url()}/api/pickupcreation/v2403/pickup"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(url, headers=_ups_headers(token), json=body)
            if resp.status_code != 200:
                err_msg = _extract_ups_error(resp)
                raise RuntimeError(err_msg)
            data = resp.json()

        prn = data.get("PickupCreationResponse", {}).get("PRN", "")
        return {"confirmation_code": prn, "location": ""}

    async def cancel_pickup(
        self,
        *,
        account_number: str,
        confirmation_code: str,
        scheduled_date: str,
        location: str = "",
    ) -> Dict[str, Any]:
        token = await _get_ups_token()
        url = f"{_ups_base_url()}/api/shipments/v2403/pickup/02"
        headers = _ups_headers(token)
        headers["Prn"] = confirmation_code
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.delete(url, headers=headers)
            if resp.status_code not in (200, 204):
                err_msg = _extract_ups_error(resp)
                raise RuntimeError(err_msg)
        return {"cancelled": True}


ups_provider = register_provider(UPSProvider())
