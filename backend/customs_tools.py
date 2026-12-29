from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import io, re, base64, httpx, uuid, hashlib
from datetime import datetime, timezone, timedelta
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from reportlab.lib import colors as rl_colors
from reportlab.lib.utils import ImageReader

from server import (
    db,
    require_approved,
    Address,
    _validate_generic_address_osm,
    DEMO_MODE,
    now_iso,
)
from carriers.base import get_provider

customs_router = APIRouter(prefix="/api/customs-tools", tags=["customs_tools"])


async def _ensure_customs_tools_enabled(user: dict):
    if user.get("role") == "super_admin":
        return
    rid = user.get("reseller_id")
    if not rid:
        if user.get("role") == "user":
            raise HTTPException(403, "Funzionalità 'Trade & Dogana Tools' non abilitata.")
        return
    res = await db.resellers.find_one({"id": rid}, {"_id": 0, "packages": 1, "features": 1})
    if not res:
        raise HTTPException(403, "Agenzia non trovata.")
    pkgs = res.get("packages")
    if isinstance(pkgs, dict) and not pkgs.get("customs_tools", False):
        raise HTTPException(
            403,
            "Il pacchetto 'Trade & Dogana Tools' non è attivo su questo account. Attivalo da Il Mio Abbonamento.",
        )
    feats = res.get("features") or {}
    if feats.get("customs_tools") is False and not (isinstance(pkgs, dict) and pkgs.get("customs_tools")):
        raise HTTPException(403, "Funzionalità 'Trade & Dogana Tools' non abilitata.")
    if user.get("role") == "user":
        cmods = user.get("client_modules") or {}
        if not bool(cmods.get("customs_tools", False)):
            raise HTTPException(
                403,
                "Il modulo 'Trade & Dogana Tools' non è abilitato per questo sub-cliente. Richiedi l'attivazione alla tua agenzia.",
            )


def _require_super_admin(user: dict):
    if user.get("role") != "super_admin":
        raise HTTPException(403, "Operazione riservata al Super Admin")


# =========================================================================
# 1. CONTROLLORE CORRIERI, REGOLE DESTINAZIONE & SERVICE ALERTS
# =========================================================================

COUNTRY_CARRIER_RULES: Dict[str, Dict[str, Any]] = {
    "AE": {
        "country_name": "Emirati Arabi Uniti (AE)",
        "tax_id_label": "TRN (Tax Registration Number)",
        "tax_id_help": "Equivalente della Partita IVA locale. Va richiesto al destinatario aziendale (si trova sul certificato fiscale emesso dalla Federal Tax Authority).",
        "de_minimis_eur": 75.0,
        "vat_name": "UAE VAT",
        "vat_pct": 5.0,
        "clearance_fee_eur": 18.0,
        "general_alerts": [
            "IVA locale 5% e dazio standard 5% oltre la soglia di esenzione.",
            "Consigliato indicare telefono ed email del destinatario in fattura per lo sdoganamento rapido.",
        ],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
        },
    },
    "AR": {
        "country_name": "Argentina (AR)",
        "tax_id_label": "CUIT (Aziende) / CUIL o DNI (Privati)",
        "tax_id_help": "Codice fiscale argentino obbligatorio per sdoganare. Va richiesto direttamente al destinatario prima della partenza.",
        "de_minimis_eur": 0.0,
        "vat_name": "IVA Argentina",
        "vat_pct": 21.0,
        "clearance_fee_eur": 25.0,
        "general_alerts": ["Obbligatorio indicare CUIT/CUIL/DNI del destinatario in fattura."],
        "carriers": {
            "ups": {"paperless": False, "ddp_allowed": False, "max_kg": 70, "status": "red", "note": "Paperless NON supportato in Sudamerica: allegare 3 copie cartacee firmate."},
            "dhl": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "Consigliate 2 copie cartacee di backup + CUIT/CUIL."},
            "tnt": {"paperless": False, "ddp_allowed": False, "max_kg": 68, "status": "yellow", "note": "Allegare copie cartacee firmate."},
        },
    },
    "AU": {
        "country_name": "Australia (AU)",
        "tax_id_label": "ABN (Australian Business Number)",
        "tax_id_help": "Identificativo fiscale per aziende australiane. Per privati non è obbligatorio salvo valori elevati.",
        "de_minimis_eur": 600.0,
        "vat_name": "GST Australia",
        "vat_pct": 10.0,
        "clearance_fee_eur": 20.0,
        "general_alerts": ["Esenzione standard fino a AUD 1.000 (circa €600). Controlli biosecurity molto severi su legno e alimenti."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
        },
    },
    "BR": {
        "country_name": "Brasile (BR)",
        "tax_id_label": "CPF (Privati) / CNPJ (Aziende)",
        "tax_id_help": "OBBLIGATORIO. CPF (11 cifre) è il codice fiscale delle persone fisiche; CNPJ (14 cifre) è la Partita IVA delle aziende. Senza questo codice il pacco resta bloccato in dogana: va chiesto sempre al destinatario prima di spedire.",
        "de_minimis_eur": 0.0,
        "vat_name": "ICMS / Imposte Federali",
        "vat_pct": 18.0,
        "clearance_fee_eur": 25.0,
        "general_alerts": [
            "Obbligatorio indicare CPF/CNPJ del destinatario in fattura e nei dati spedizione.",
            "Vietata importazione express di beni usati o effetti personali su molti canali.",
        ],
        "carriers": {
            "ups": {"paperless": False, "ddp_allowed": False, "max_kg": 70, "status": "red", "note": "Paperless NON supportato in Sudamerica: allegare 3 copie cartacee firmate. Resa DDP non ammessa."},
            "dhl": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "Richiesto CPF/CNPJ obbligatorio. Consigliate 2 copie cartacee di backup."},
            "tnt": {"paperless": False, "ddp_allowed": False, "max_kg": 68, "status": "yellow", "note": "Allegare copie cartacee firmate + CPF/CNPJ."},
        },
    },
    "CA": {
        "country_name": "Canada (CA)",
        "tax_id_label": "BN (Business Number) / GST",
        "tax_id_help": "Codice fiscale per aziende importatrici in Canada (rilasciato dalla Canada Revenue Agency).",
        "de_minimis_eur": 25.0,
        "vat_name": "GST / HST Canada",
        "vat_pct": 5.0,
        "clearance_fee_eur": 18.0,
        "general_alerts": ["Soglia De Minimis bassa (~CAD 40 per dazi/tasse standard su corrieri express)."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
        },
    },
    "CH": {
        "country_name": "Svizzera (CH)",
        "tax_id_label": "IDI / Numero IVA CH",
        "tax_id_help": "Numero di identificazione delle imprese svizzere (formato CHE-123.456.789). Facoltativo per privati, utile per aziende.",
        "de_minimis_eur": 65.0,
        "vat_name": "IVA Svizzera (MWST)",
        "vat_pct": 8.1,
        "clearance_fee_eur": 22.0,
        "general_alerts": [
            "Dazi svizzeri calcolati spesso a peso lordo. IVA locale 8,1%.",
            "Fino a €6.000 di merce di origine UE basta la dichiarazione in fattura per l'esenzione dazi.",
        ],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
            "brt": {"paperless": False, "ddp_allowed": False, "max_kg": 31.5, "status": "yellow", "note": "Richiesta documentazione doganale completa."},
        },
    },
    "CL": {
        "country_name": "Cile (CL)",
        "tax_id_label": "RUT (Rol Único Tributario)",
        "tax_id_help": "Codice fiscale cileno (aziende e privati). Obbligatorio per lo sdoganamento.",
        "de_minimis_eur": 35.0,
        "vat_name": "IVA Cile",
        "vat_pct": 19.0,
        "clearance_fee_eur": 22.0,
        "general_alerts": ["Obbligatorio indicare RUT del destinatario in fattura."],
        "carriers": {
            "ups": {"paperless": False, "ddp_allowed": False, "max_kg": 70, "status": "red", "note": "Paperless NON supportato in Sudamerica: allegare 3 copie cartacee firmate."},
            "dhl": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "Indicare RUT obbligatorio."},
            "tnt": {"paperless": False, "ddp_allowed": False, "max_kg": 68, "status": "yellow", "note": "Allegare copie cartacee firmate."},
        },
    },
    "CN": {
        "country_name": "Cina (CN)",
        "tax_id_label": "USCI / CR Code Importatore",
        "tax_id_help": "USCI (18 caratteri) è il codice unificato delle aziende cinesi; CR Code è il codice di registrazione doganale.",
        "de_minimis_eur": 0.0,
        "vat_name": "Import VAT Cina",
        "vat_pct": 13.0,
        "clearance_fee_eur": 25.0,
        "general_alerts": ["Richiesto codice CR/USCI dell'importatore e HS Code a 8-10 cifre."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "yellow", "note": "PLT attivo. Obbligatoria descrizione tecnica precisa in inglese."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "yellow", "note": "ETD attivo. Allegare scheda tecnica se elettronica."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "yellow", "note": "Paperless attivo con fattura dettagliata."},
        },
    },
    "CO": {
        "country_name": "Colombia (CO)",
        "tax_id_label": "NIT (Aziende) / Cédula (Privati)",
        "tax_id_help": "Identificativo fiscale colombiano obbligatorio in fattura.",
        "de_minimis_eur": 180.0,
        "vat_name": "IVA Colombia",
        "vat_pct": 19.0,
        "clearance_fee_eur": 22.0,
        "general_alerts": ["Obbligatorio NIT o Cédula del destinatario."],
        "carriers": {
            "ups": {"paperless": False, "ddp_allowed": False, "max_kg": 70, "status": "red", "note": "Paperless NON supportato in Sudamerica: allegare 3 copie cartacee firmate."},
            "dhl": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "Consigliate 2 copie cartacee di backup."},
        },
    },
    "GB": {
        "country_name": "Regno Unito (GB)",
        "tax_id_label": "UK VAT / EORI GB",
        "tax_id_help": "Richiesto per sdoganamento B2B (inizia con GB seguito da 9 o 12 cifre).",
        "de_minimis_eur": 155.0,
        "vat_name": "UK VAT",
        "vat_pct": 20.0,
        "clearance_fee_eur": 16.0,
        "general_alerts": [
            "Sotto £135 la UK VAT va gestita dal venditore (registrazione UK VAT). Oltre £135 dazi e IVA 20% in dogana.",
            "Consigliata dichiarazione di origine preferenziale UE in fattura (fino a €6.000 per dazio zero su merce di origine UE).",
        ],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo. Inserire EORI mittente e importatore."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
            "brt": {"paperless": False, "ddp_allowed": False, "max_kg": 31.5, "status": "yellow", "note": "DPD/BRT richiede dati doganali completi e max 31,5 kg per collo."},
        },
    },
    "HK": {
        "country_name": "Hong Kong (HK)",
        "tax_id_label": "Non obbligatorio (BR Number opzionale)",
        "tax_id_help": "Porto franco: generalmente non serve codice fiscale per spedizioni standard.",
        "de_minimis_eur": 999999.0,
        "vat_name": "Nessuna IVA / GST",
        "vat_pct": 0.0,
        "clearance_fee_eur": 0.0,
        "general_alerts": ["Porto franco: nessun dazio o IVA sulla quasi totalità delle merci commerciali."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
        },
    },
    "IN": {
        "country_name": "India (IN)",
        "tax_id_label": "IEC / GSTIN (Aziende) + KYC",
        "tax_id_help": "IEC e GSTIN vanno richiesti all'azienda indiana. Il destinatario deve completare la procedura KYC sul portale del corriere prima dello sdoganamento.",
        "de_minimis_eur": 0.0,
        "vat_name": "IGST India",
        "vat_pct": 18.0,
        "clearance_fee_eur": 22.0,
        "general_alerts": ["Procedura KYC (Know Your Customer) obbligatoria per il destinatario prima dell'arrivo in dogana."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "KYC obbligatorio del destinatario."},
            "tnt": {"paperless": True, "ddp_allowed": False, "max_kg": 68, "status": "yellow", "note": "KYC obbligatorio del destinatario."},
            "ups": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "KYC obbligatorio del destinatario."},
        },
    },
    "JP": {
        "country_name": "Giappone (JP)",
        "tax_id_label": "Corporate Number (opzionale)",
        "tax_id_help": "Normalmente basta telefono ed email del destinatario.",
        "de_minimis_eur": 60.0,
        "vat_name": "Consumption Tax JP",
        "vat_pct": 10.0,
        "clearance_fee_eur": 18.0,
        "general_alerts": ["Consigliato indicare la composizione esatta per tessili e calzature."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
        },
    },
    "KR": {
        "country_name": "Corea del Sud (KR)",
        "tax_id_label": "PCCC (Privati) / BRN (Aziende)",
        "tax_id_help": "Il PCCC (P + 12 cifre) è obbligatorio per i privati in Corea del Sud: va chiesto al destinatario.",
        "de_minimis_eur": 135.0,
        "vat_name": "VAT Corea del Sud",
        "vat_pct": 10.0,
        "clearance_fee_eur": 18.0,
        "general_alerts": ["Obbligatorio PCCC per destinazioni private (B2C)."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
        },
    },
    "MX": {
        "country_name": "Messico (MX)",
        "tax_id_label": "RFC (Registro Federal de Contribuyentes)",
        "tax_id_help": "Codice fiscale messicano (12-13 caratteri). Obbligatorio per sdoganamento commerciale.",
        "de_minimis_eur": 45.0,
        "vat_name": "IVA Messico",
        "vat_pct": 16.0,
        "clearance_fee_eur": 20.0,
        "general_alerts": ["Indicare sempre RFC del destinatario in fattura."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "yellow", "note": "Indicare RFC obbligatorio."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "yellow", "note": "Indicare RFC obbligatorio."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "yellow", "note": "Indicare RFC obbligatorio."},
        },
    },
    "NO": {
        "country_name": "Norvegia (NO)",
        "tax_id_label": "Organisasjonsnummer / VOEC",
        "tax_id_help": "Per aziende norvegesi serve il numero organizzazione (9 cifre).",
        "de_minimis_eur": 0.0,
        "vat_name": "MVA Norvegia",
        "vat_pct": 25.0,
        "clearance_fee_eur": 20.0,
        "general_alerts": ["IVA norvegese 25%. Consigliata dichiarazione di origine preferenziale UE in fattura."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
        },
    },
    "PE": {
        "country_name": "Perù (PE)",
        "tax_id_label": "RUC (Aziende) / DNI (Privati)",
        "tax_id_help": "Codice fiscale peruviano obbligatorio in fattura.",
        "de_minimis_eur": 180.0,
        "vat_name": "IGV Perù",
        "vat_pct": 18.0,
        "clearance_fee_eur": 22.0,
        "general_alerts": ["Obbligatorio RUC o DNI del destinatario."],
        "carriers": {
            "ups": {"paperless": False, "ddp_allowed": False, "max_kg": 70, "status": "red", "note": "Paperless NON supportato in Sudamerica: allegare 3 copie cartacee firmate."},
            "dhl": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "Consigliate copie cartacee di backup."},
        },
    },
    "SA": {
        "country_name": "Arabia Saudita (SA)",
        "tax_id_label": "CR Number / VAT Number / National ID",
        "tax_id_help": "Per aziende serve il CR Number; per privati il National ID o Iqama.",
        "de_minimis_eur": 0.0,
        "vat_name": "VAT Arabia Saudita",
        "vat_pct": 15.0,
        "clearance_fee_eur": 22.0,
        "general_alerts": ["Per molte categorie merceologiche è richiesta registrazione SABER/SASO dell'importatore."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "Verificare certificazione SABER se merce regolamentata."},
            "tnt": {"paperless": True, "ddp_allowed": False, "max_kg": 68, "status": "yellow", "note": "Verificare certificazione SABER se merce regolamentata."},
            "ups": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "Indicare CR/National ID."},
        },
    },
    "SG": {
        "country_name": "Singapore (SG)",
        "tax_id_label": "UEN (Unique Entity Number)",
        "tax_id_help": "Identificativo unico delle aziende registrate a Singapore.",
        "de_minimis_eur": 0.0,
        "vat_name": "GST Singapore",
        "vat_pct": 9.0,
        "clearance_fee_eur": 15.0,
        "general_alerts": ["GST locale 9% applicata su importazioni."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
        },
    },
    "TR": {
        "country_name": "Turchia (TR)",
        "tax_id_label": "VKN (Aziende) / TCKN (Privati)",
        "tax_id_help": "Codice fiscale turco obbligatorio per lo sdoganamento.",
        "de_minimis_eur": 30.0,
        "vat_name": "KDV Turchia",
        "vat_pct": 20.0,
        "clearance_fee_eur": 22.0,
        "general_alerts": ["Per l'esenzione dazi tra UE e Turchia su merci industriali serve spesso il certificato A.TR. vidimato dalla Dogana."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "Indicare VKN/TCKN obbligatorio."},
            "tnt": {"paperless": True, "ddp_allowed": False, "max_kg": 68, "status": "yellow", "note": "Indicare VKN/TCKN obbligatorio."},
            "ups": {"paperless": True, "ddp_allowed": False, "max_kg": 70, "status": "yellow", "note": "Indicare VKN/TCKN obbligatorio."},
        },
    },
    "US": {
        "country_name": "Stati Uniti (US)",
        "tax_id_label": "EIN (Aziende) / SSN (Privati)",
        "tax_id_help": "EIN (XX-XXXXXXX) è il codice fiscale delle aziende USA; SSN è per i privati. Obbligatorio per valori > $2.500 o merci regolamentate FDA/FCC.",
        "de_minimis_eur": 750.0,
        "vat_name": "Sales Tax / MPF",
        "vat_pct": 0.0,
        "clearance_fee_eur": 18.0,
        "general_alerts": [
            "Esenzione De Minimis fino a $800 per spedizioni standard (esclusi alimentari, cosmetici, dispositivi medici soggetti a FDA).",
            "Obbligatoria descrizione merce dettagliata + HS Code almeno a 6 cifre.",
        ],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo. FDA/Prior Notice richiesto per alimentari e cosmetici."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo. Verificare requisiti FDA/FCC se elettronica o food."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless Invoice attivo. No caselle postali (PO Box)."},
            "poste": {"paperless": False, "ddp_allowed": False, "max_kg": 30, "status": "yellow", "note": "Allegare copie cartacee fattura proforma/commerciale."},
        },
    },
    "ZA": {
        "country_name": "Sudafrica (ZA)",
        "tax_id_label": "Importer Code / VAT Number",
        "tax_id_help": "Codice importatore rilasciato da SARS (South African Revenue Service).",
        "de_minimis_eur": 25.0,
        "vat_name": "VAT Sudafrica",
        "vat_pct": 15.0,
        "clearance_fee_eur": 22.0,
        "general_alerts": ["Consigliato indicare il codice importatore in fattura per spedizioni B2B."],
        "carriers": {
            "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "PLT attivo."},
            "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "ETD attivo."},
            "ups": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Paperless attivo."},
        },
    },
}


@customs_router.get("/country-rules/{country_code}")
async def get_country_carrier_rules(country_code: str, user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    cc = (country_code or "US").strip().upper()
    rule = COUNTRY_CARRIER_RULES.get(cc)
    if not rule:
        rule = {
            "country_name": cc,
            "tax_id_label": "Tax ID / Partita IVA Destinatario",
            "tax_id_help": "Codice fiscale o Partita IVA locale del destinatario. Consigliato per accelerare lo sdoganamento.",
            "de_minimis_eur": 50.0,
            "vat_name": "IVA / Imposta Locale Import",
            "vat_pct": 15.0,
            "clearance_fee_eur": 20.0,
            "general_alerts": ["Verifica eventuali restrizioni locali e allega sempre Fattura Proforma/Commerciale con HS Code e Paese d'origine."],
            "carriers": {
                "dhl": {"paperless": True, "ddp_allowed": True, "max_kg": 70, "status": "green", "note": "Verificare copertura PLT locale."},
                "tnt": {"paperless": True, "ddp_allowed": True, "max_kg": 68, "status": "green", "note": "Verificare copertura ETD locale."},
                "ups": {"paperless": False, "ddp_allowed": True, "max_kg": 70, "status": "yellow", "note": "Consigliate copie cartacee di backup se area remota."},
            },
        }
    return {"country_code": cc, **rule}


@customs_router.get("/alerts")
async def list_carrier_alerts(user=Depends(require_approved)):
    """Restituisce SOLO gli avvisi approvati/pubblicati per il ticker globale."""
    await _ensure_customs_tools_enabled(user)
    now_s = now_iso()
    docs = await db.carrier_alerts.find(
        {
            "active": {"$ne": False},
            "$or": [{"status": "published"}, {"status": {"$exists": False}}],
            "$and": [{"$or": [{"expires_at": {"$exists": False}}, {"expires_at": ""}, {"expires_at": {"$gte": now_s}}]}],
        },
        {"_id": 0},
    ).sort("created_at", -1).limit(50).to_list(50)
    return docs


# =========================================================================
# 2. VALIDAZIONE INDIRIZZI STANDALONE (FedEx/UPS + Controllo ZTL da db.ztl_caps)
# =========================================================================

class StandaloneValidateAddressInput(BaseModel):
    address: Address
    carrier_id: Optional[str] = "auto"


async def _check_ztl(postal_code: str, country: str) -> Dict[str, Any]:
    if (country or "").upper() != "IT" or not postal_code:
        return {"ztl_warning": False, "ztl_note": ""}
    cap = re.sub(r"\s+", "", str(postal_code))
    doc = await db.ztl_caps.find_one({"postal_code": cap, "active": {"$ne": False}}, {"_id": 0})
    if doc:
        return {
            "ztl_warning": True,
            "ztl_note": doc.get("note") or f"Possibile area ZTL / accesso limitato ({doc.get('city', '')} {cap}). Verificare varchi e orari prima della consegna.",
        }
    return {"ztl_warning": False, "ztl_note": ""}


@customs_router.post("/validate-address")
async def standalone_validate_address(inp: StandaloneValidateAddressInput, user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    addr = inp.address
    cc = (addr.country or "IT").strip().upper()
    ztl = await _check_ztl(addr.postal_code, cc)

    if DEMO_MODE:
        has_num = bool(re.search(r"\d+", addr.address or ""))
        is_res = "via" in (addr.address or "").lower()
        return {
            "source": "demo",
            "resolved": has_num and len((addr.postal_code or "").strip()) >= 4,
            "classification": "RESIDENTIAL" if is_res else "BUSINESS",
            "is_residential": is_res,
            **ztl,
            "normalized": {
                "address": addr.address,
                "postal_code": addr.postal_code,
                "city": addr.city,
                "province": (addr.province or "").upper(),
                "country": cc,
            },
            "messages": [] if has_num else ["Numero civico mancante o non rilevato nell'indirizzo."],
        }

    candidates = ["tnt", "ups"] if cc != "IT" else ["tnt", "ups", "gls"]
    preferred = (inp.carrier_id or "auto").lower()
    if preferred != "auto":
        candidates = [preferred] + [c for c in candidates if c != preferred]

    for cid in candidates:
        provider = get_provider(cid)
        if not provider or not provider.is_configured():
            continue
        try:
            v_res = await provider.validate_address(addr.model_dump())
            if v_res.get("supported"):
                return {
                    "source": provider.carrier_name,
                    "resolved": bool(v_res.get("resolved")),
                    "classification": v_res.get("classification", "UNKNOWN"),
                    "is_residential": bool(v_res.get("is_residential")),
                    **ztl,
                    "normalized": v_res.get("normalized") or {
                        "address": addr.address,
                        "postal_code": addr.postal_code,
                        "city": addr.city,
                        "province": (addr.province or "").upper(),
                        "country": cc,
                    },
                    "messages": v_res.get("messages") or [],
                }
        except Exception:
            continue

    res_osm = await _validate_generic_address_osm(addr)
    return {
        "source": "Stradario Internazionale (OSM)",
        "resolved": bool(res_osm.get("resolved")),
        "classification": res_osm.get("classification", "UNKNOWN"),
        "is_residential": bool(res_osm.get("is_residential")),
        **ztl,
        "normalized": {
            "address": addr.address,
            "postal_code": addr.postal_code,
            "city": addr.city,
            "province": (addr.province or "").upper(),
            "country": cc,
        },
        "messages": res_osm.get("messages") or ["Verifica stradario completata."],
    }


# =========================================================================
# 3. VERIFICA P.IVA UE (VIES) & CODICE EORI + RICEVUTA PDF UFFICIALE
# =========================================================================

class VerifyTaxCodeInput(BaseModel):
    code: str
    kind: str = "vat"  # "vat" | "eori"


@customs_router.post("/verify-tax-id")
async def verify_vat_or_eori(inp: VerifyTaxCodeInput, user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    raw = re.sub(r"[\s\.\-]", "", (inp.code or "").upper())
    if len(raw) < 4 or not raw[:2].isalpha():
        raise HTTPException(400, "Inserisci un codice valido con prefisso Paese (es. IT01234567890)")

    country_code, number_part = raw[:2], raw[2:]

    if inp.kind == "eori":
        is_format_ok = bool(re.match(r"^[A-Z]{2}[A-Z0-9]{4,15}$", raw))
        vies_valid, vies_company, vies_address, req_id = False, "", "", ""
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(f"https://ec.europa.eu/taxation_customs/vies/rest-api/ms/{country_code}/vat/{number_part}")
                if r.status_code == 200:
                    data = r.json()
                    vies_valid = bool(data.get("isValid"))
                    vies_company = "" if (data.get("name") or "").strip() == "---" else (data.get("name") or "").strip()
                    vies_address = "" if (data.get("address") or "").strip() == "---" else (data.get("address") or "").strip()
                    req_id = data.get("requestIdentifier") or ""
        except Exception:
            pass
        log_doc = {
            "id": str(uuid.uuid4()),
            "user_id": user["id"],
            "reseller_id": user.get("reseller_id"),
            "kind": "eori",
            "code": raw,
            "country_code": country_code,
            "valid": is_format_ok,
            "company_name": vies_company,
            "address": vies_address,
            "request_identifier": req_id,
            "request_date": now_iso(),
        }
        await db.vies_logs.insert_one(log_doc)
        log_doc.pop("_id", None)
        return {
            **log_doc,
            "vies_linked": vies_valid,
            "note": (
                "Formato EORI UE conforme."
                + (" Anagrafica fiscale confermata su VIES UE." if vies_valid else " Verificare attivazione doganale presso l'Agenzia delle Dogane se non già abilitato.")
            ),
        }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"https://ec.europa.eu/taxation_customs/vies/rest-api/ms/{country_code}/vat/{number_part}")
            if r.status_code != 200:
                raise HTTPException(502, "Servizio europeo VIES temporaneamente non raggiungibile")
            data = r.json()
            is_valid = bool(data.get("isValid"))
            c_name = "" if (data.get("name") or "").strip() == "---" else (data.get("name") or "").strip()
            c_addr = "" if (data.get("address") or "").strip() == "---" else (data.get("address") or "").strip()
            req_id = data.get("requestIdentifier") or ""
            req_date = data.get("requestDate") or now_iso()

            log_doc = {
                "id": str(uuid.uuid4()),
                "user_id": user["id"],
                "reseller_id": user.get("reseller_id"),
                "kind": "vat",
                "code": raw,
                "country_code": country_code,
                "valid": is_valid,
                "company_name": c_name,
                "address": c_addr,
                "request_identifier": req_id,
                "request_date": req_date,
            }
            await db.vies_logs.insert_one(log_doc)
            log_doc.pop("_id", None)
            return {
                **log_doc,
                "note": "Partita IVA abilitata alle operazioni intracomunitarie (VIES UE)." if is_valid else "Partita IVA non valida o non iscritta all'archivio VIES.",
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"Errore interrogazione VIES: {e}")


@customs_router.get("/vies-receipt/{log_id}")
async def download_vies_receipt_pdf(log_id: str, user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    q: Dict[str, Any] = {"id": log_id}
    if user.get("role") == "user":
        q["user_id"] = user["id"]
    elif user.get("role") == "reseller_admin":
        q["reseller_id"] = user.get("reseller_id")
    rec = await db.vies_logs.find_one(q, {"_id": 0})
    if not rec:
        raise HTTPException(404, "Ricevuta di consultazione non trovata")

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4

    c.setFillColor(rl_colors.HexColor("#0F172A"))
    c.rect(0, H - 26 * mm, W, 26 * mm, fill=1, stroke=0)
    c.setFillColor(rl_colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(16 * mm, H - 15 * mm, "ATTESTATO DI CONSULTAZIONE VIES / EORI UE")
    c.setFont("Helvetica", 9)
    c.drawString(16 * mm, H - 21 * mm, "Fonte ufficiale: Commissione Europea (ec.europa.eu/taxation_customs/vies)")

    y = H - 42 * mm
    c.setFillColor(rl_colors.black)
    rows = [
        ("ID Log Interno", rec.get("id", "-")),
        ("Identificativo Richiesta UE (requestIdentifier)", rec.get("request_identifier") or "Non rilasciato (consultazione anonima)"),
        ("Data / Ora Consultazione (UTC)", rec.get("request_date", "-")),
        ("Tipo Verifica", "EORI Doganale UE" if rec.get("kind") == "eori" else "Partita IVA Intra-UE (VIES)"),
        ("Codice Verificato", rec.get("code", "-")),
        ("Esito Verifica", "VALIDO / ATTIVO" if rec.get("valid") else "NON VALIDO / NON ATTIVO"),
        ("Ragione Sociale", rec.get("company_name") or "-"),
        ("Indirizzo", rec.get("address") or "-"),
    ]
    for label, val in rows:
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(16 * mm, y, f"{label}:")
        c.setFont("Helvetica", 9.5)
        c.drawString(92 * mm, y, str(val)[:62])
        y -= 9 * mm

    c.setFont("Helvetica-Oblique", 8)
    c.setFillColor(rl_colors.HexColor("#475569"))
    c.drawString(16 * mm, 24 * mm, "Documento generato lato server con salvataggio cronologico in archivio SpedPortal per finalità fiscali e doganali.")

    c.showPage()
    c.save()
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=VIES_{rec.get('code', 'receipt')}.pdf"},
    )


# =========================================================================
# 4. CATALOGO HS CODE AMPLIATO & STIMA DAZI / IVA
# =========================================================================

HS_CATALOG = [
    {"hs": "620342", "category": "Abbigliamento", "desc": "Pantaloni e shorts da uomo/bambino in cotone", "duty_pct": 12.0, "keywords": ["abbigliamento", "pantaloni", "cotone", "jeans", "vestiti", "moda"]},
    {"hs": "610910", "category": "Abbigliamento", "desc": "T-shirt, polo e magliette in cotone a maglia", "duty_pct": 12.0, "keywords": ["maglietta", "t-shirt", "polo", "maglieria", "felpa", "camicia"]},
    {"hs": "621490", "category": "Accessori Moda", "desc": "Sciarpe, scialli, foulard e mantiglie", "duty_pct": 8.0, "keywords": ["sciarpa", "sciarpe", "foulard", "scialle", "stola", "accessori"]},
    {"hs": "650500", "category": "Accessori Moda", "desc": "Cappelli, berretti e copricapo", "duty_pct": 2.7, "keywords": ["cappello", "cappelli", "berretto", "cappellino", "copricapo"]},
    {"hs": "640399", "category": "Calzature", "desc": "Calzature con suola in gomma/plastica e tomaia in pelle", "duty_pct": 8.0, "keywords": ["scarpe", "calzature", "sneakers", "stivali", "pelle"], "eudr": True},
    {"hs": "420221", "category": "Pelletteria", "desc": "Borse a mano, zaini e portafogli in cuoio/pelle", "duty_pct": 3.7, "keywords": ["borse", "borsa", "zaino", "portafoglio", "pelletteria", "pelle", "cuoio"], "eudr": True},
    {"hs": "731815", "category": "Ferramenta / Minuteria", "desc": "Viti, bulloni, dadi e rondelle in ferro o acciaio", "duty_pct": 3.7, "keywords": ["bulloni", "bullone", "viti", "vite", "dado", "dadi", "ferramenta", "minuteria", "rondella", "fissaggio"]},
    {"hs": "732690", "category": "Metallurgia", "desc": "Altri lavori in ferro o acciaio", "duty_pct": 2.7, "keywords": ["ferro", "acciaio", "metallo", "staffa", "carpenteria", "ricambi"]},
    {"hs": "401693", "category": "Gomma / Guarnizioni", "desc": "Guarnizioni, O-ring e giunti in gomma vulcanizzata", "duty_pct": 2.5, "keywords": ["guarnizione", "guarnizioni", "o-ring", "gomma", "giunto"], "eudr": True},
    {"hs": "847130", "category": "Elettronica / IT", "desc": "Computer portatili, laptop e tablet (< 10 kg)", "duty_pct": 0.0, "keywords": ["computer", "laptop", "tablet", "pc", "notebook"]},
    {"hs": "851713", "category": "Elettronica / IT", "desc": "Smartphone e telefoni cellulari", "duty_pct": 0.0, "keywords": ["telefono", "smartphone", "cellulare", "iphone"]},
    {"hs": "850440", "category": "Elettronica / Componenti", "desc": "Alimentatori, inverter e convertitori statici", "duty_pct": 2.5, "keywords": ["alimentatore", "caricabatterie", "inverter", "trasformatore", "cavo"]},
    {"hs": "848180", "category": "Meccanica", "desc": "Rubinetti, valvole e componenti meccanici industriali", "duty_pct": 2.2, "keywords": ["valvola", "rubinetto", "meccanica", "ricambi", "pompa", "cuscinetto"]},
    {"hs": "392690", "category": "Materie Plastiche", "desc": "Articoli in materie plastiche e cover", "duty_pct": 6.5, "keywords": ["plastica", "contenitore", "cover", "custodia", "scatola"]},
    {"hs": "330499", "category": "Cosmetica", "desc": "Prodotti di bellezza, creme e skincare", "duty_pct": 0.0, "keywords": ["cosmetici", "crema", "profumo", "skincare", "make-up", "shampoo"]},
    {"hs": "220421", "category": "Vini & Bevande", "desc": "Vini di uve fresche in bottiglia <= 2 litri", "duty_pct": 4.5, "keywords": ["vino", "prosecco", "spumante", "bottiglia", "liquore"]},
    {"hs": "150920", "category": "Alimentari", "desc": "Olio d'oliva extravergine", "duty_pct": 3.5, "keywords": ["olio", "extravergine", "oliva", "food", "alimentari"]},
    {"hs": "090121", "category": "Alimentari", "desc": "Caffè torrefatto non decaffeinato", "duty_pct": 7.5, "keywords": ["caffe", "caffè", "espresso", "cialde", "capsule"], "eudr": True},
    {"hs": "940360", "category": "Arredamento", "desc": "Mobili in legno e complementi d'arredo", "duty_pct": 0.0, "keywords": ["mobili", "tavolo", "sedia", "legno", "armadio", "design"], "eudr": True},
    {"hs": "691200", "category": "Casa / Ceramica", "desc": "Stoviglie e articoli per la casa in ceramica/porcellana", "duty_pct": 5.0, "keywords": ["ceramica", "porcellana", "piatti", "tazze", "stoviglie"]},
    {"hs": "701349", "category": "Casa / Vetro", "desc": "Bicchieri, calici e oggetti in vetro per la tavola", "duty_pct": 6.0, "keywords": ["vetro", "bicchieri", "calici", "vaso", "cristallo"]},
    {"hs": "950300", "category": "Giocattoli", "desc": "Giocattoli, modelli ridotti e giochi da tavolo", "duty_pct": 4.7, "keywords": ["giocattoli", "gioco", "bambini", "puzzle", "lego"]},
    {"hs": "711319", "category": "Gioielleria", "desc": "Gioielli e minuterie in metalli preziosi / bigiotteria", "duty_pct": 4.0, "keywords": ["gioielli", "anello", "collana", "bracciale", "bigiotteria", "orologio"]},
    {"hs": "490199", "category": "Editoria / Stampa", "desc": "Libri, cataloghi e stampati commerciali", "duty_pct": 0.0, "keywords": ["libri", "libro", "catalogo", "brochure", "stampa", "rivista"], "eudr": True},
]


@customs_router.get("/hs-search")
async def search_hs_codes(q: str = "", user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    term = (q or "").strip().lower()
    if not term:
        return {"items": HS_CATALOG}
    scored = []
    for item in HS_CATALOG:
        score = (10 if term in item["hs"] else 0) + (5 if term in item["desc"].lower() or term in item["category"].lower() else 0)
        for kw in item["keywords"]:
            if term in kw or kw in term:
                score += 4
        if score > 0:
            scored.append((score, item))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return {"items": HS_CATALOG[:8], "fallback": True}
    return {"items": [x[1] for x in scored], "fallback": False}


class DutyEstimateInput(BaseModel):
    destination_country: str
    goods_value_eur: float
    shipping_cost_eur: float = 0.0
    duty_percent: float = 5.0
    incoterms: str = "DAP"


@customs_router.post("/estimate-duties")
async def estimate_customs_duties(inp: DutyEstimateInput, user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    cc = (inp.destination_country or "US").strip().upper()
    rule = COUNTRY_CARRIER_RULES.get(cc, {
        "country_name": cc,
        "vat_name": "IVA / Imposta Locale Import",
        "vat_pct": 15.0,
        "de_minimis_eur": 50.0,
        "clearance_fee_eur": 20.0,
        "general_alerts": ["Stima indicativa basata sulle aliquote doganali medie Extra-UE."],
    })
    goods_val = max(0.0, float(inp.goods_value_eur or 0.0))
    ship_val = max(0.0, float(inp.shipping_cost_eur or 0.0))
    cif_value = round(goods_val + ship_val, 2)
    below_de_minimis = goods_val <= float(rule["de_minimis_eur"])
    duty_pct = 0.0 if below_de_minimis else max(0.0, float(inp.duty_percent or 0.0))
    estimated_duty = round(cif_value * (duty_pct / 100.0), 2)
    vat_pct = 0.0 if below_de_minimis else float(rule["vat_pct"])
    estimated_vat = round((cif_value + estimated_duty) * (vat_pct / 100.0), 2)
    carrier_clearance = 0.0 if below_de_minimis else float(rule["clearance_fee_eur"])
    ddp_advancement = 15.0 if (inp.incoterms or "DAP").upper() == "DDP" else 0.0
    return {
        "destination_country": cc,
        "country_name": rule["country_name"],
        "cif_value_eur": cif_value,
        "below_de_minimis": below_de_minimis,
        "de_minimis_eur": rule["de_minimis_eur"],
        "duty_percent": duty_pct,
        "estimated_duty_eur": estimated_duty,
        "vat_name": rule["vat_name"],
        "vat_percent": vat_pct,
        "estimated_vat_eur": estimated_vat,
        "carrier_clearance_eur": carrier_clearance,
        "ddp_advancement_eur": ddp_advancement,
        "total_customs_estimate_eur": round(estimated_duty + estimated_vat + carrier_clearance + ddp_advancement, 2),
        "payer": "Mittente (Resa DDP)" if (inp.incoterms or "DAP").upper() == "DDP" else "Destinatario (Resa DAP)",
        "note": (rule.get("general_alerts") or [""])[0],
    }


# =========================================================================
# 5. GENERAZIONE PDF (PROFORMA / COMMERCIAL + DUAL USE)
# =========================================================================

class InvoiceLineItem(BaseModel):
    description: str
    hs_code: Optional[str] = ""
    origin_country: str = "IT"
    quantity: int = 1
    unit_weight_kg: float = 1.0
    unit_value: float = 10.0
    merchant_pid: Optional[str] = ""
    standard_pid: Optional[str] = ""
    non_standard_pid: Optional[str] = ""
    eudr_applicable: bool = False
    eudr_cy_code: Optional[str] = ""
    eudr_dds_ref: Optional[str] = ""


class ProformaPdfInput(BaseModel):
    doc_type: str = "PROFORMA INVOICE"
    invoice_number: str = ""
    invoice_date: str = ""
    currency: str = "EUR"
    incoterms: str = "DAP"
    export_reason: str = "Commercial Sale"
    include_truth_declaration: bool = True
    signature_base64: Optional[str] = ""
    sender_name: str
    sender_vat: Optional[str] = ""
    sender_eori: Optional[str] = ""
    sender_address: str
    sender_city_zip: str
    sender_country: str = "IT"
    recipient_name: str
    recipient_vat: Optional[str] = ""
    recipient_address: str
    recipient_city_zip: str
    recipient_country: str = "US"
    recipient_phone: Optional[str] = ""
    items: List[InvoiceLineItem]
    shipping_cost: float = 0.0
    notes: Optional[str] = ""


@customs_router.post("/generate-proforma-pdf")
async def generate_proforma_pdf(inp: ProformaPdfInput, user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    if not inp.items:
        raise HTTPException(400, "Inserisci almeno una riga articolo")

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4

    c.setFillColor(rl_colors.HexColor("#0F172A"))
    c.rect(0, H - 28 * mm, W, 28 * mm, fill=1, stroke=0)
    c.setFillColor(rl_colors.HexColor("#EA580C"))
    c.rect(0, H - 28 * mm, 4 * mm, 28 * mm, fill=1, stroke=0)

    c.setFillColor(rl_colors.white)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(14 * mm, H - 14 * mm, (inp.doc_type or "PROFORMA INVOICE").upper())
    c.setFont("Helvetica", 9)
    inv_no = inp.invoice_number.strip() or f"PRF-{datetime.now(timezone.utc).strftime('%Y%m%d')}"
    inv_dt = inp.invoice_date.strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    c.drawString(14 * mm, H - 21 * mm, f"Doc N.: {inv_no}   |   Date: {inv_dt}   |   Incoterms: {inp.incoterms.upper()}")
    c.drawRightString(W - 14 * mm, H - 14 * mm, f"Currency: {inp.currency.upper()}")
    c.drawRightString(W - 14 * mm, H - 21 * mm, f"Reason: {inp.export_reason[:32]}")

    y = H - 38 * mm
    c.setFillColor(rl_colors.black)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(14 * mm, y, "EXPORTER / SHIPPER (MITTENTE)")
    c.drawString(110 * mm, y, "CONSIGNEE / IMPORTER (DESTINATARIO)")
    y -= 5 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(14 * mm, y, inp.sender_name[:42])
    c.drawString(110 * mm, y, inp.recipient_name[:42])
    y -= 4.5 * mm
    c.setFont("Helvetica", 9)
    c.drawString(14 * mm, y, inp.sender_address[:46])
    c.drawString(110 * mm, y, inp.recipient_address[:46])
    y -= 4.5 * mm
    c.drawString(14 * mm, y, f"{inp.sender_city_zip} ({inp.sender_country.upper()})")
    c.drawString(110 * mm, y, f"{inp.recipient_city_zip} ({inp.recipient_country.upper()})")
    y -= 4.5 * mm
    if inp.sender_vat or inp.sender_eori:
        c.drawString(14 * mm, y, f"VAT: {inp.sender_vat or '-'}  |  EORI: {inp.sender_eori or '-'}")
    if inp.recipient_vat or inp.recipient_phone:
        c.drawString(110 * mm, y, f"Tax ID: {inp.recipient_vat or '-'}  |  Tel: {inp.recipient_phone or '-'}")

    y -= 10 * mm
    c.setFillColor(rl_colors.HexColor("#F1F5F9"))
    c.rect(14 * mm, y - 2 * mm, W - 28 * mm, 7 * mm, fill=1, stroke=0)
    c.setFillColor(rl_colors.black)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(16 * mm, y, "Description of Goods")
    c.drawString(86 * mm, y, "HS Code")
    c.drawString(108 * mm, y, "Origin")
    c.drawRightString(132 * mm, y, "Qty")
    c.drawRightString(152 * mm, y, "Net Kg")
    c.drawRightString(173 * mm, y, "Unit Val")
    c.drawRightString(W - 16 * mm, y, "Total")
    y -= 7 * mm

    c.setFont("Helvetica", 8.5)
    tot_qty, tot_weight, subtotal = 0, 0.0, 0.0

    for it in inp.items:
        if y < 60 * mm:
            c.showPage()
            y = H - 20 * mm
        qty = max(1, int(it.quantity))
        w_line = round(qty * float(it.unit_weight_kg or 0), 2)
        v_line = round(qty * float(it.unit_value or 0), 2)
        tot_qty += qty
        tot_weight += w_line
        subtotal += v_line

        c.drawString(16 * mm, y, (it.description or "")[:38])
        c.drawString(86 * mm, y, (it.hs_code or "-")[:12])
        c.drawString(108 * mm, y, (it.origin_country or "IT").upper()[:4])
        c.drawRightString(132 * mm, y, str(qty))
        c.drawRightString(152 * mm, y, f"{w_line:.2f}")
        c.drawRightString(173 * mm, y, f"{float(it.unit_value or 0):.2f}")
        c.drawRightString(W - 16 * mm, y, f"{v_line:.2f}")
        y -= 4.5 * mm

        extra_bits = []
        if it.merchant_pid:
            extra_bits.append(f"SKU/M-PID: {it.merchant_pid}")
        if it.standard_pid:
            extra_bits.append(f"EAN/S-PID: {it.standard_pid}")
        if it.non_standard_pid:
            extra_bits.append(f"NS-PID: {it.non_standard_pid}")
        if it.eudr_applicable:
            extra_bits.append(f"EUDR: {it.eudr_cy_code or 'C716'} DDS:{it.eudr_dds_ref or 'N/A'}")
        if extra_bits:
            c.setFont("Helvetica", 6.8)
            c.setFillColor(rl_colors.HexColor("#475569"))
            c.drawString(18 * mm, y, " | ".join(extra_bits)[:105])
            c.setFillColor(rl_colors.black)
            c.setFont("Helvetica", 8.5)
            y -= 4.2 * mm
        else:
            y -= 1.2 * mm

    y -= 3 * mm
    c.setStrokeColor(rl_colors.HexColor("#CBD5E1"))
    c.line(14 * mm, y, W - 14 * mm, y)
    y -= 6 * mm

    ship_c = round(float(inp.shipping_cost or 0.0), 2)
    grand_tot = round(subtotal + ship_c, 2)
    curr = inp.currency.upper()

    c.setFont("Helvetica", 9)
    c.drawString(16 * mm, y, f"Total Pieces: {tot_qty}   |   Total Net Weight: {tot_weight:.2f} kg")
    c.drawRightString(173 * mm, y, "Goods Subtotal:")
    c.drawRightString(W - 16 * mm, y, f"{curr} {subtotal:.2f}")
    y -= 5 * mm
    if ship_c > 0:
        c.drawRightString(173 * mm, y, "Freight / Insurance:")
        c.drawRightString(W - 16 * mm, y, f"{curr} {ship_c:.2f}")
        y -= 5 * mm
    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(rl_colors.HexColor("#EA580C"))
    c.drawRightString(173 * mm, y, f"TOTAL ({inp.incoterms.upper()}):")
    c.drawRightString(W - 16 * mm, y, f"{curr} {grand_tot:.2f}")

    if inp.include_truth_declaration:
        y -= 14 * mm
        c.setFillColor(rl_colors.black)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(14 * mm, y, "DECLARATION:")
        y -= 4.5 * mm
        c.setFont("Helvetica", 8)
        c.drawString(14 * mm, y, "I/We hereby certify that the information on this invoice is true and correct and that the contents and value of this")
        y -= 4 * mm
        c.drawString(14 * mm, y, "shipment are as stated above.")

    if inp.notes:
        y -= 6 * mm
        c.setFillColor(rl_colors.black)
        c.setFont("Helvetica", 8)
        c.drawString(14 * mm, y, f"Notes: {inp.notes[:95]}")

    y -= 14 * mm
    c.setFillColor(rl_colors.black)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(14 * mm, y, f"Place and Date: {inp.sender_city_zip}, {inv_dt}")
    c.drawRightString(W - 14 * mm, y, "Stamp and Authorized Signature")

    if inp.signature_base64:
        try:
            raw_sig = inp.signature_base64.split(",", 1)[-1]
            sig_img = ImageReader(io.BytesIO(base64.b64decode(raw_sig)))
            c.drawImage(sig_img, W - 70 * mm, y - 16 * mm, width=48 * mm, height=14 * mm, mask="auto", preserveAspectRatio=True)
        except Exception:
            pass
    c.line(W - 85 * mm, y - 16 * mm, W - 14 * mm, y - 16 * mm)

    c.showPage()
    c.save()
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={inv_no}.pdf"},
    )


class DualUsePdfInput(BaseModel):
    sender_name: str
    sender_vat: Optional[str] = ""
    sender_eori: Optional[str] = ""
    sender_address: str
    sender_city_zip: str
    invoice_number: str = ""
    invoice_date: str = ""
    destination_country: str = "US"
    signature_base64: Optional[str] = ""


@customs_router.post("/generate-dual-use-pdf")
async def generate_dual_use_pdf(inp: DualUsePdfInput, user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4

    c.setFillColor(rl_colors.HexColor("#0F172A"))
    c.rect(0, H - 26 * mm, W, 26 * mm, fill=1, stroke=0)
    c.setFillColor(rl_colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(16 * mm, H - 15 * mm, "DICHIARAZIONE DI LIBERA ESPORTAZIONE / DUAL USE")
    c.setFont("Helvetica", 9)
    inv_dt = inp.invoice_date.strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    c.drawString(16 * mm, H - 21 * mm, f"Rif. Fattura: {inp.invoice_number or '-'}   |   Data: {inv_dt}   |   Destinazione: {inp.destination_country.upper()}")

    y = H - 45 * mm
    c.setFillColor(rl_colors.black)
    c.setFont("Helvetica", 10)
    c.drawString(16 * mm, y, f"Io sottoscritto/a, legale rappresentante della società {inp.sender_name},")
    y -= 6 * mm
    c.drawString(16 * mm, y, f"con sede in {inp.sender_address}, {inp.sender_city_zip} — P.IVA {inp.sender_vat or '-'} / EORI {inp.sender_eori or '-'},")
    y -= 10 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(16 * mm, y, "DICHIARO SOTTO LA MIA RESPONSABILITÀ CHE LE MERCI:")
    y -= 8 * mm
    c.setFont("Helvetica", 9.5)
    clauses = [
        "• Non rientrano nell'elenco dei beni a duplice uso (Dual Use - Reg. UE 2021/821) [Codice Y901];",
        "• Non sono soggette alle disposizioni del Regolamento UE sul commercio di beni utilizzabili",
        "  per la pena di morte o la tortura (Reg. UE 2019/125) [Codice Y904];",
        "• Non contengono pellicce di cane o gatto (Reg. CE 1523/2007) [Codice Y922];",
        "• Non rientrano nelle convenzioni CITES per specie di fauna e flora protette [Codice Y900];",
        "• Non sono destinate ad usi militari o a Paesi soggetti ad embargo UE/ONU.",
    ]
    for line in clauses:
        c.drawString(16 * mm, y, line)
        y -= 6 * mm

    y -= 20 * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawString(16 * mm, y, f"Luogo e data: {inp.sender_city_zip}, {inv_dt}")
    c.drawRightString(W - 16 * mm, y, "Timbro e Firma del Dichiarante")

    if inp.signature_base64:
        try:
            raw_sig = inp.signature_base64.split(",", 1)[-1]
            sig_img = ImageReader(io.BytesIO(base64.b64decode(raw_sig)))
            c.drawImage(sig_img, W - 70 * mm, y - 16 * mm, width=48 * mm, height=14 * mm, mask="auto", preserveAspectRatio=True)
        except Exception:
            pass
    c.line(W - 85 * mm, y - 16 * mm, W - 16 * mm, y - 16 * mm)

    c.showPage()
    c.save()
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=DualUse_{inp.invoice_number or 'export'}.pdf"},
    )


# =========================================================================
# 6. PARSER AUTOMATICO CDE / MRN & REGISTRO EXPORT (90GG IVA)
# =========================================================================

def _extract_cde_mrn_fields(text: str) -> Dict[str, Any]:
    clean = re.sub(r"\s+", " ", text or "")
    mrn_match = re.search(r"\b(\d{2}[A-Z]{2}[A-Z0-9]{14})\b", clean.upper())
    awb_match = re.search(r"AWB\s*(?:NR\.?|NO\.?|N\.?)?\s*[:\-]?\s*([A-Z0-9]{8,20})", clean, re.IGNORECASE)
    inv_match = re.search(r"Rif\.?\s*Vs\.?\s*Fattura\s*[:\-]?\s*([A-Z0-9\-\/ ]{3,28})", clean, re.IGNORECASE)
    exit_match = re.search(r"Uscita\s*conclusa\s*in\s*data\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})", clean, re.IGNORECASE)
    val_match = re.search(r"Valore\s*EUR\s*[:\-]?\s*([\d\.,]+)", clean, re.IGNORECASE)
    dest_match = re.search(r"Destino\s*[:\-]?\s*([A-Z]{2})\b", clean, re.IGNORECASE)
    return {
        "mrn": mrn_match.group(1) if mrn_match else "",
        "awb": awb_match.group(1) if awb_match else "",
        "invoice_ref": inv_match.group(1).strip() if inv_match else "",
        "exit_date": exit_match.group(1) if exit_match else "",
        "value_eur": val_match.group(1) if val_match else "",
        "destination_country": dest_match.group(1).upper() if dest_match else "",
    }


@customs_router.post("/mrn/upload-cde")
async def upload_cde_pdf(file: UploadFile = File(...), user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    raw_bytes = await file.read()
    extracted_text = ""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw_bytes))
        extracted_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception:
        extracted_text = raw_bytes.decode("latin-1", errors="ignore")

    fields = _extract_cde_mrn_fields(extracted_text)
    if not fields["mrn"] and not fields["awb"]:
        raise HTTPException(
            400,
            "Impossibile rilevare automaticamente MRN o AWB dal PDF caricato. Verifica che sia un PDF testuale (es. CDE DHL).",
        )

    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "reseller_id": user.get("reseller_id"),
        "filename": file.filename or "cde.pdf",
        "mrn": fields["mrn"],
        "awb": fields["awb"],
        "invoice_ref": fields["invoice_ref"],
        "exit_date": fields["exit_date"],
        "value_eur": fields["value_eur"],
        "destination_country": fields["destination_country"],
        "status": "exit_confirmed" if fields["exit_date"] else "pending_exit",
        "created_at": now_iso(),
    }
    await db.mrn_records.insert_one(doc)
    doc.pop("_id", None)
    return doc


@customs_router.get("/mrn/records")
async def list_mrn_records(user=Depends(require_approved)):
    await _ensure_customs_tools_enabled(user)
    q = {} if user.get("role") == "super_admin" else (
        {"reseller_id": user.get("reseller_id")} if user.get("role") == "reseller_admin" else {"user_id": user["id"]}
    )
    return await db.mrn_records.find(q, {"_id": 0}).sort("created_at", -1).limit(200).to_list(200)


# =========================================================================
# 7. SUPER ADMIN: CENSIMENTO ZTL & GESTIONE / APPROVAZIONE AVVISI CORRIERI
# =========================================================================

class ZtlEntryInput(BaseModel):
    postal_code: str
    city: str = ""
    note: str = ""


class ZtlBulkInput(BaseModel):
    raw_text: str  # una riga per CAP: es. "20121,Milano,Area C" oppure solo "20121"


@customs_router.get("/admin/ztl")
async def admin_list_ztl(user=Depends(require_approved)):
    _require_super_admin(user)
    return await db.ztl_caps.find({}, {"_id": 0}).sort("postal_code", 1).to_list(2000)


@customs_router.post("/admin/ztl")
async def admin_add_ztl(inp: ZtlEntryInput, user=Depends(require_approved)):
    _require_super_admin(user)
    cap = re.sub(r"\s+", "", inp.postal_code or "")
    if not cap:
        raise HTTPException(400, "CAP obbligatorio")
    doc = {
        "id": str(uuid.uuid4()),
        "postal_code": cap,
        "city": (inp.city or "").strip(),
        "note": (inp.note or f"Possibile area ZTL ({inp.city or cap})").strip(),
        "active": True,
        "updated_at": now_iso(),
    }
    await db.ztl_caps.update_one({"postal_code": cap}, {"$set": doc}, upsert=True)
    return doc


@customs_router.post("/admin/ztl/bulk")
async def admin_bulk_ztl(inp: ZtlBulkInput, user=Depends(require_approved)):
    _require_super_admin(user)
    inserted = 0
    for line in (inp.raw_text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in re.split(r"[;,]", line)]
        cap = re.sub(r"\s+", "", parts[0])
        if not cap or not cap.isdigit():
            continue
        city = parts[1] if len(parts) > 1 else ""
        note = parts[2] if len(parts) > 2 else f"Possibile area ZTL ({city or cap})"
        await db.ztl_caps.update_one(
            {"postal_code": cap},
            {"$set": {"postal_code": cap, "city": city, "note": note, "active": True, "updated_at": now_iso()}, "$setOnInsert": {"id": str(uuid.uuid4())}},
            upsert=True,
        )
        inserted += 1
    return {"imported": inserted}


@customs_router.delete("/admin/ztl/{postal_code}")
async def admin_delete_ztl(postal_code: str, user=Depends(require_approved)):
    _require_super_admin(user)
    cap = re.sub(r"\s+", "", postal_code or "")
    await db.ztl_caps.delete_one({"postal_code": cap})
    return {"deleted": cap}


class AlertInput(BaseModel):
    carrier: str = "ALL"
    title: str
    message: str = ""
    source_url: Optional[str] = ""
    status: str = "pending"  # "pending" (anteprima) | "published" (visibile)
    days_valid: int = 7


class AlertStatusPatch(BaseModel):
    status: str  # "pending" | "published" | "rejected"


@customs_router.get("/admin/alerts")
async def admin_list_all_alerts(user=Depends(require_approved)):
    _require_super_admin(user)
    return await db.carrier_alerts.find({}, {"_id": 0}).sort("created_at", -1).limit(200).to_list(200)


@customs_router.post("/admin/alerts")
async def admin_create_alert(inp: AlertInput, user=Depends(require_approved)):
    _require_super_admin(user)
    if not (inp.title or "").strip():
        raise HTTPException(400, "Titolo avviso obbligatorio")
    exp = (datetime.now(timezone.utc) + timedelta(days=max(1, inp.days_valid))).isoformat()
    doc = {
        "id": str(uuid.uuid4()),
        "carrier": (inp.carrier or "ALL").upper(),
        "title": inp.title.strip(),
        "message": (inp.message or "").strip(),
        "source_url": (inp.source_url or "").strip(),
        "status": inp.status if inp.status in ("pending", "published", "rejected") else "pending",
        "source": "manual",
        "active": True,
        "expires_at": exp,
        "created_at": now_iso(),
    }
    await db.carrier_alerts.insert_one(doc)
    doc.pop("_id", None)
    return doc


@customs_router.patch("/admin/alerts/{alert_id}")
async def admin_update_alert_status(alert_id: str, inp: AlertStatusPatch, user=Depends(require_approved)):
    _require_super_admin(user)
    if inp.status not in ("pending", "published", "rejected"):
        raise HTTPException(400, "Stato non valido")
    res = await db.carrier_alerts.update_one({"id": alert_id}, {"$set": {"status": inp.status, "updated_at": now_iso()}})
    if res.matched_count == 0:
        raise HTTPException(404, "Avviso non trovato")
    return {"id": alert_id, "status": inp.status}


@customs_router.delete("/admin/alerts/{alert_id}")
async def admin_delete_alert(alert_id: str, user=Depends(require_approved)):
    _require_super_admin(user)
    await db.carrier_alerts.delete_one({"id": alert_id})
    return {"deleted": alert_id}


def _extract_brt_news_with_links(html: str, base_url: str = "https://www.brt.it", max_items: int = 3) -> List[Dict[str, str]]:
    """Estrae titolo e URL assoluto delle ultime news dalla pagina /it/chi-siamo/news/ di BRT."""
    results: List[Dict[str, str]] = []
    seen_titles = set()
    for m in re.finditer(r'<a[^>]+href=["\']([^"\']*/it/news/[^"\']+)["\'][^>]*>(.*?)</a>', html or "", re.IGNORECASE | re.DOTALL):
        href = m.group(1).strip()
        raw_title = re.sub(r"<[^>]+>", " ", m.group(2))
        title = re.sub(r"\s+", " ", raw_title).strip()
        if len(title) < 15 or len(title) > 160:
            continue
        low = title.lower()
        if any(x in low for x in ("leggi tutto", "scopri di più", "cookie", "privacy", "archivio")):
            continue
        if title in seen_titles:
            continue
        seen_titles.add(title)
        full_url = href if href.startswith("http") else f"{base_url.rstrip('/')}/{href.lstrip('/')}"
        results.append({"title": title, "url": full_url})
        if len(results) >= max_items:
            break
    return results


def _extract_article_excerpt(html: str, max_chars: int = 260) -> str:
    """Estrae un breve estratto pulito dal primo paragrafo utile della pagina di dettaglio BRT."""
    cleaned = re.sub(r"<(script|style|nav|header|footer)[^>]*>.*?</\1>", " ", html or "", flags=re.IGNORECASE | re.DOTALL)
    for m in re.finditer(r"<p[^>]*>(.*?)</p>", cleaned, re.IGNORECASE | re.DOTALL):
        txt = re.sub(r"<[^>]+>", " ", m.group(1))
        txt = re.sub(r"\s+", " ", txt).strip()
        if len(txt) < 45:
            continue
        low = txt.lower()
        if any(x in low for x in ("cookie", "privacy", "diritti riservati", "copyright", "iscrizione", "newsletter")):
            continue
        return (txt[:max_chars].rstrip(" ,.;") + "...") if len(txt) > max_chars else txt
    return ""


@customs_router.post("/admin/alerts/sync")
async def admin_sync_carrier_alerts(user=Depends(require_approved)):
    """
    Job automatico dedicato a BRT: legge la pagina news ufficiale, estrae titolo,
    link alla pagina di dettaglio ('source_url') e un breve estratto del contenuto,
    salvando le nuove news come BOZZE ('pending') per l'anteprima Super Admin.
    """
    _require_super_admin(user)
    brt_url = "https://www.brt.it/it/chi-siamo/news/"
    headers = {"User-Agent": "Mozilla/5.0 (compatible; SpedPortalAlertsBot/1.0)"}
    added_total = 0
    report = []

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers=headers) as client:
        try:
            r = await client.get(brt_url)
            if r.status_code != 200:
                report.append({"carrier": "BRT", "ok": False, "note": f"HTTP {r.status_code}"})
            else:
                items = _extract_brt_news_with_links(r.text, max_items=3)
                added = 0
                for it in items:
                    title = it["title"]
                    detail_url = it["url"]
                    h = hashlib.md5(f"BRT:{title}".encode("utf-8")).hexdigest()
                    exists = await db.carrier_alerts.find_one({"hash": h})
                    if exists:
                        continue
                    excerpt = ""
                    try:
                        dr = await client.get(detail_url)
                        if dr.status_code == 200:
                            excerpt = _extract_article_excerpt(dr.text)
                    except Exception:
                        pass
                    exp = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
                    await db.carrier_alerts.insert_one({
                        "id": str(uuid.uuid4()),
                        "hash": h,
                        "carrier": "BRT",
                        "title": title,
                        "message": excerpt or "Apri il link ufficiale BRT per leggere il comunicato completo.",
                        "source_url": detail_url,
                        "status": "pending",
                        "source": "auto_web",
                        "active": True,
                        "expires_at": exp,
                        "created_at": now_iso(),
                    })
                    added += 1
                    added_total += 1
                report.append({"carrier": "BRT", "ok": True, "added_pending": added})
        except Exception as e:
            report.append({"carrier": "BRT", "ok": False, "note": str(e)[:80]})

    return {"added_pending_total": added_total, "report": report}
