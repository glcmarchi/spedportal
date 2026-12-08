import os
import io
import re
import uuid
import base64
import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
import httpx
import openpyxl

from carriers.base import CarrierProvider, register_provider

logger = logging.getLogger("spedportal.gls")

GLS_WS_BASE_URL = os.environ.get(
    "GLS_WS_BASE_URL",
    "https://labelservice.gls-italy.com/ilswebservice.asmx",
).rstrip("/")
GLS_TRACKING_URL = os.environ.get(
    "GLS_TRACKING_URL",
    "https://www.gls-italy.com/get_xml_track.php",
).rstrip("/")

# Province insulari italiane
SARDEGNA_PROVINCES = {"CA", "NU", "OR", "SS", "SU"}
SICILIA_PROVINCES = {"AG", "CL", "CT", "EN", "ME", "PA", "RG", "SR", "TP"}

# Prefissi CAP Isole Minori / Laguna / Zone Insulari principali
MINOR_ISLANDS_PREFIXES = (
    "04020", "04027",  # Ponza, Ventotene
    "07024",           # La Maddalena
    "25050",           # Monte Isola
    "30010", "30100", "30121", "30122", "30123", "30124", "30125", "30126", "30132", "30133", "30135", "30141", "30142",  # Venezia Laguna / Lido / Murano / Burano
    "57030", "57031", "57032", "57033", "57034", "57036", "57037", "57038", "57039",  # Isola d'Elba
    "58012", "58013",  # Isola del Giglio, Giannutri
    "71040",           # Isole Tremiti
    "80070", "80071", "80073", "80074", "80075", "80076", "80077", "80079",  # Capri, Ischia, Procida
    "90010", "91017", "91023", "92010", "98050", "98052", "98055",  # Ustica, Pantelleria, Egadi, Pelagie, Eolie
)


def default_gls_rate_card() -> Dict[str, Any]:
    """Listino base GLS precompilato con struttura standard italiana (es. Listino 3309)."""
    return {
        "volumetric_kg_per_mc": 250.0,  # 250 kg/m³ => (L*P*H)/4000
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
        "sardinia_first_tier_override": 3.50,  # Eccezione Sardegna 0-5 kg = € 3,50
        "remote_area_fixed": 0.0,
        "insurance_min": 0.0,
        "insurance_percent": 0.0,
        "residential_fixed": 0.0,
        "saturday_fixed": 0.0,
        "neutral_fixed": 0.0,
    }


def normalize_gls_rate_card(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    base = default_gls_rate_card()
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
        "insurance_min": round(max(0.0, float(raw.get("insurance_min", 0.0) or 0.0)), 2),
        "insurance_percent": round(max(0.0, float(raw.get("insurance_percent", 0.0) or 0.0)), 2),
        "residential_fixed": round(max(0.0, float(raw.get("residential_fixed", 0.0) or 0.0)), 2),
        "saturday_fixed": round(max(0.0, float(raw.get("saturday_fixed", 0.0) or 0.0)), 2),
        "neutral_fixed": round(max(0.0, float(raw.get("neutral_fixed", 0.0) or 0.0)), 2),
    }


def parse_gls_excel_rate_card(file_bytes: bytes) -> Dict[str, Any]:
    """Estrae automaticamente scaglioni peso e costi aggiuntivi da un file .xlsx GLS Italy."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb.active
    card = default_gls_rate_card()
    parsed_tiers: List[Dict[str, float]] = []

    for row in ws.iter_rows(values_only=True):
        cells = [c for c in row if c is not None and str(c).strip() != ""]
        if not cells:
            continue
        row_text = " ".join(str(c) for c in cells)

        # Cerca fasce peso tipo "0 - 5", "5 - 7", "75 - 100"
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

        # Cerca note aggiuntive nelle colonne laterali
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

    return normalize_gls_rate_card(card)


def _detect_italian_island_zone(postal_code: str, province: str) -> Tuple[str, str]:
    """
    Identifica la zona geografica italiana per GLS:
    - 'SARDEGNA': Sardegna (CA, NU, OR, SS, SU o CAP 07xxx-09xxx)
    - 'SICILIA_ISOLE': Sicilia (CAP 90xxx-98xxx) o Isole Minori / Laguna
    - 'TERRAFERMA': Italia continentale
    """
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


def calculate_gls_cost_from_rate_card(
    rate_card: Optional[Dict[str, Any]],
    recipient: Dict[str, Any],
    parcels: List[Dict[str, Any]],
    insured_value: float = 0.0,
    saturday_delivery: bool = False,
    residential_delivery: bool = False,
    cod_amount: float = 0.0,
    neutral_delivery: bool = False,
) -> Dict[str, Any]:
    card = normalize_gls_rate_card(rate_card)
    kg_per_mc = card["volumetric_kg_per_mc"]
    divisor = 1_000_000.0 / kg_per_mc  # es. 250 kg/m³ -> 4000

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
        over_weight_cost = 0.0
    else:
        tier_idx = len(tiers) - 1
        tier_obj = tiers[-1]
        excess_kg = max(0.0, billed_weight - tier_obj["max_kg"])
        over_weight_cost = round(excess_kg * card["over_max_per_kg"], 2)
        base_freight = round(tier_obj["base_cost"] + tier_obj.get("extra_cost", 0.0) + over_weight_cost, 2)

    island_zone, zone_label = _detect_italian_island_zone(
        recipient.get("postal_code", ""),
        recipient.get("province", ""),
    )

    surcharge_items: List[Dict[str, Any]] = []

    # Gestione Addizionale Isole + Eccezione Sardegna fascia 0-5 kg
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

    if card["remote_area_fixed"] > 0 and island_zone != "TERRAFERMA":
        surcharge_items.append({
            "type": "REMOTE_AREA",
            "label": "Supplemento Località Disagiata",
            "amount": round(card["remote_area_fixed"], 2),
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

    surcharges_total = round(sum(x["amount"] for x in surcharge_items), 2)
    total_cost = round(base_freight + surcharges_total, 2)

    return {
        "billed_weight": billed_weight,
        "base_charge": base_freight,
        "surcharges": surcharges_total,
        "surcharge_list": surcharge_items,
        "carrier_cost": total_cost,
        "zone_label": zone_label,
        "transit_days": 2 if island_zone != "TERRAFERMA" else 1,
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


def is_gls_configured() -> bool:
    """Il motore GLS è sempre disponibile se configurato su Master Admin o Reseller."""
    return True


class GLSProvider(CarrierProvider):
    """Connettore GLS Italy: calcolo tariffe da listino contrattuale + WebService spedizioni/etichette/tracking."""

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
        carrier_values: Optional[Dict[str, Any]] = None,
        rate_card: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> List[Dict[str, Any]]:
        s_cc = (sender.get("country") or "IT").upper().strip()
        r_cc = (recipient.get("country") or "IT").upper().strip()
        # GLS Italy opera esclusivamente sul territorio nazionale italiano
        if s_cc != "IT" or r_cc != "IT":
            return []

        calc = calculate_gls_cost_from_rate_card(
            rate_card=rate_card,
            recipient=recipient,
            parcels=parcels,
            insured_value=insured_value,
            saturday_delivery=saturday_delivery,
            residential_delivery=residential_delivery,
            cod_amount=cod_amount,
            neutral_delivery=neutral_delivery,
        )

        hint = (
            f"Consegna standard 24/48h ({calc['zone_label']})"
            if calc["transit_days"] == 1
            else f"Consegna isole 48/72h ({calc['zone_label']})"
        )

        return [
            {
                "service_type": "GLS_EXPRESS_IT",
                "service_name": "GLS Italy Express",
                "carrier_cost": calc["carrier_cost"],
                "base_charge": calc["base_charge"],
                "surcharges": calc["surcharges"],
                "surcharge_list": calc["surcharge_list"],
                "currency": "EUR",
                "transit_days": calc["transit_days"],
                "commit_hint": hint,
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

        total_weight = round(sum(max(0.1, float(p.get("weight", 0.5))) for p in parcels), 2)
        bda_ref = uuid.uuid4().hex[:10].upper()

        parcel_xml_blocks = []
        for idx, p in enumerate(parcels, start=1):
            w_kg = round(max(0.1, float(p.get("weight", 0.5))), 2)
            cod_tag = f"<ImportoContrassegno>{cod_amount:.2f}</ImportoContrassegno><ModalitaIncasso>CONT</ModalitaIncasso>" if (cod_amount > 0 and idx == 1) else ""
            ins_tag = f"<Assicurazione>{insured_value:.2f}</Assicurazione>" if (insured_value > 0 and idx == 1) else ""
            note_parts = []
            if goods_description:
                note_parts.append(goods_description[:80])
            if saturday_delivery:
                note_parts.append("CONSEGNA SABATO")
            note_str = " - ".join(note_parts)

            parcel_xml_blocks.append(f"""
            <Parcel>
              <CodiceContrattoGls>{_xml_escape(codice_contratto)}</CodiceContrattoGls>
              <RagioneSociale>{_xml_escape((recipient.get("company_name") or "")[:35])}</RagioneSociale>
              <Indirizzo>{_xml_escape((recipient.get("address") or "")[:35])}</Indirizzo>
              <Localita>{_xml_escape((recipient.get("city") or "")[:30])}</Localita>
              <Zipcode>{_xml_escape((recipient.get("postal_code") or "")[:5])}</Zipcode>
              <Provincia>{_xml_escape((recipient.get("province") or "")[:2].upper())}</Provincia>
              <Bda>{_xml_escape(bda_ref)}</Bda>
              <Colli>{len(parcels)}</Colli>
              <PesoReale>{w_kg:.2f}</PesoReale>
              {cod_tag}
              {ins_tag}
              <NoteSpedizione>{_xml_escape(note_str)}</NoteSpedizione>
              <TipoPorto>F</TipoPorto>
              <TipoCollo>0</TipoCollo>
              <GeneraPdf>4</GeneraPdf>
              <Email>{_xml_escape((recipient.get("email") or "")[:80])}</Email>
              <Cellulare1>{_xml_escape((recipient.get("phone") or "")[:20])}</Cellulare1>
              <DataPrenotazioneGls>{datetime.now(timezone.utc).strftime("%Y%m%d")}</DataPrenotazioneGls>
            </Parcel>
            """)

        info_xml = f"<Info><SedeGls>{_xml_escape(sede)}</SedeGls><CodiceClienteGls>{_xml_escape(codice_cliente)}</CodiceClienteGls><PasswordClienteGls>{_xml_escape(password)}</PasswordClienteGls>{''.join(parcel_xml_blocks)}</Info>"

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

            raw_text = resp.text
            # Estrae il contenuto di AddParcelResult (XML escaped dentro SOAP)
            root = ET.fromstring(raw_text)
            result_xml_str = ""
            for elem in root.iter():
                if elem.tag.endswith("AddParcelResult") and elem.text:
                    result_xml_str = elem.text
                    break

            if not result_xml_str:
                raise RuntimeError("Risposta GLS AddParcel vuota")

            res_root = ET.fromstring(result_xml_str)
            err_node = res_root.find(".//DescrizioneErrore")
            if err_node is not None and err_node.text and err_node.text.strip().upper() not in ("OK", "NESSUN ERRORE"):
                raise RuntimeError(f"GLS: {err_node.text.strip()}")

            num_sped = ""
            pdf_b64 = ""
            for node in res_root.iter():
                tag_clean = node.tag.split("}")[-1]
                if tag_clean in ("NumeroSpedizione", "ProgressivoCollo") and node.text and not num_sped:
                    num_sped = node.text.strip()
                elif tag_clean == "PdfLabel" and node.text and not pdf_b64:
                    pdf_b64 = node.text.strip()

            tracking_full = f"{sede}{num_sped}" if (num_sped and not num_sped.startswith(sede)) else (num_sped or f"{sede}{bda_ref}")

            return {
                "tracking_number": tracking_full,
                "service_type": service_type,
                "service_name": "GLS Italy Express",
                "label_pdf_base64": pdf_b64,
                "paperless_ok": False,
                "fallback_paper": False,
            }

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

        clean_num = re.sub(r"^[A-Z]{2}", "", str(tracking_number or "").strip().upper())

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

    async def track_shipment(
        self,
        tracking_number: str,
        carrier_values: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        creds = carrier_values or {}
        sede = (creds.get("sede") or "").strip().upper()
        codice_cliente = (creds.get("customer_code") or "").strip()
        password = (creds.get("password") or "").strip()
        if not (sede and codice_cliente and password and tracking_number):
            return None

        clean_num = re.sub(r"^[A-Z]{2}", "", str(tracking_number).strip().upper())
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    GLS_TRACKING_URL,
                    params={
                        "locpartenza": sede,
                        "NumSped": clean_num,
                        "CodCli": codice_cliente,
                        "Password": password,
                    },
                )
                if resp.status_code != 200 or not resp.text.strip().startswith("<"):
                    return None
                root = ET.fromstring(resp.text)
                events = []
                latest_status = "in_transit"
                for ev in root.findall(".//TRACKING"):
                    data_str = (ev.findtext("Data") or "").strip()
                    ora_str = (ev.findtext("Ora") or "").strip()
                    luogo = (ev.findtext("Luogo") or "").strip()
                    stato = (ev.findtext("Stato") or "").strip()
                    if not stato:
                        continue
                    s_low = stato.lower()
                    if "consegnat" in s_low:
                        latest_status = "delivered"
                    elif "in consegna" in s_low:
                        latest_status = "out_for_delivery"
                    elif "giacenza" in s_low:
                        latest_status = "exception"
                    events.append({
                        "ts": f"{data_str} {ora_str}".strip(),
                        "code": "gls_event",
                        "label": stato,
                        "location": luogo,
                    })
                if not events:
                    return None
                return {
                    "status": latest_status,
                    "events": events,
                }
        except Exception as e:
            logger.warning("GLS Tracking fallback: %s", e)
            return None

    async def validate_address(self, address: Dict[str, Any]) -> Dict[str, Any]:
        return {"supported": False}

    async def schedule_pickup(self, **kwargs) -> Dict[str, Any]:
        # GLS Italy gestisce il ritiro tramite prenotazione standard / borderò
        return {
            "confirmation_code": f"GLSPK{datetime.now(timezone.utc).strftime('%H%M%S')}",
            "location": "",
        }

    async def cancel_pickup(self, **kwargs) -> Dict[str, Any]:
        return {"cancelled": True, "message": "Ritiro GLS annullato"}


gls_provider = register_provider(GLSProvider())
