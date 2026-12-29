import React, { useState, useEffect, useMemo } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import PickupPointModal from "@/components/PickupPointModal";
import CarrierLogo from "@/components/CarrierLogo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import {
  ArrowLeft, ArrowRight, Package, Plus, X, Printer, CheckCircle,
  User, AddressBook, Question, UploadSimple, Warning, FloppyDisk, Eraser,
  MagnifyingGlass, FileText, Cube, ShieldWarning, CreditCard, MapPin, Truck, Info,
  Globe, Sparkle, CaretDown, CaretUp, FilePdf, Storefront, PaperPlaneTilt,
} from "@phosphor-icons/react";

export const COUNTRIES = [
  { code: "IT", name: "Italia" },
  { code: "AF", name: "Afghanistan" },
  { code: "AL", name: "Albania" },
  { code: "DZ", name: "Algeria" },
  { code: "AD", name: "Andorra" },
  { code: "AO", name: "Angola" },
  { code: "SA", name: "Arabia Saudita" },
  { code: "AR", name: "Argentina" },
  { code: "AM", name: "Armenia" },
  { code: "AU", name: "Australia" },
  { code: "AT", name: "Austria" },
  { code: "AZ", name: "Azerbaigian" },
  { code: "BS", name: "Bahamas" },
  { code: "BH", name: "Bahrein" },
  { code: "BD", name: "Bangladesh" },
  { code: "BB", name: "Barbados" },
  { code: "BE", name: "Belgio" },
  { code: "BZ", name: "Belize" },
  { code: "BJ", name: "Benin" },
  { code: "BM", name: "Bermuda" },
  { code: "BT", name: "Bhutan" },
  { code: "BY", name: "Bielorussia" },
  { code: "BO", name: "Bolivia" },
  { code: "BA", name: "Bosnia ed Erzegovina" },
  { code: "BW", name: "Botswana" },
  { code: "BR", name: "Brasile" },
  { code: "BN", name: "Brunei" },
  { code: "BG", name: "Bulgaria" },
  { code: "BF", name: "Burkina Faso" },
  { code: "BI", name: "Burundi" },
  { code: "KH", name: "Cambogia" },
  { code: "CM", name: "Camerun" },
  { code: "CA", name: "Canada" },
  { code: "CV", name: "Capo Verde" },
  { code: "CL", name: "Cile" },
  { code: "CN", name: "Cina" },
  { code: "CY", name: "Cipro" },
  { code: "VA", name: "Città del Vaticano" },
  { code: "CO", name: "Colombia" },
  { code: "KR", name: "Corea del Sud" },
  { code: "CI", name: "Costa d'Avorio" },
  { code: "CR", name: "Costa Rica" },
  { code: "HR", name: "Croazia" },
  { code: "DK", name: "Danimarca" },
  { code: "EC", name: "Ecuador" },
  { code: "EG", name: "Egitto" },
  { code: "SV", name: "El Salvador" },
  { code: "AE", name: "Emirati Arabi Uniti" },
  { code: "EE", name: "Estonia" },
  { code: "ET", name: "Etiopia" },
  { code: "PH", name: "Filippine" },
  { code: "FI", name: "Finlandia" },
  { code: "FR", name: "Francia" },
  { code: "GA", name: "Gabon" },
  { code: "GE", name: "Georgia" },
  { code: "DE", name: "Germania" },
  { code: "GH", name: "Ghana" },
  { code: "JM", name: "Giamaica" },
  { code: "JP", name: "Giappone" },
  { code: "GI", name: "Gibilterra" },
  { code: "JO", name: "Giordania" },
  { code: "GR", name: "Grecia" },
  { code: "GT", name: "Guatemala" },
  { code: "HN", name: "Honduras" },
  { code: "HK", name: "Hong Kong" },
  { code: "IN", name: "India" },
  { code: "ID", name: "Indonesia" },
  { code: "IE", name: "Irlanda" },
  { code: "IS", name: "Islanda" },
  { code: "IL", name: "Israele" },
  { code: "KZ", name: "Kazakistan" },
  { code: "KE", name: "Kenya" },
  { code: "KW", name: "Kuwait" },
  { code: "LV", name: "Lettonia" },
  { code: "LB", name: "Libano" },
  { code: "LI", name: "Liechtenstein" },
  { code: "LT", name: "Lituania" },
  { code: "LU", name: "Lussemburgo" },
  { code: "MK", name: "Macedonia del Nord" },
  { code: "MG", name: "Madagascar" },
  { code: "MY", name: "Malesia" },
  { code: "MT", name: "Malta" },
  { code: "MA", name: "Marocco" },
  { code: "MU", name: "Mauritius" },
  { code: "MX", name: "Messico" },
  { code: "MD", name: "Moldavia" },
  { code: "MC", name: "Monaco (Principato)" },
  { code: "ME", name: "Montenegro" },
  { code: "MZ", name: "Mozambico" },
  { code: "NA", name: "Namibia" },
  { code: "NP", name: "Nepal" },
  { code: "NI", name: "Nicaragua" },
  { code: "NG", name: "Nigeria" },
  { code: "NO", name: "Norvegia" },
  { code: "NZ", name: "Nuova Zelanda" },
  { code: "OM", name: "Oman" },
  { code: "NL", name: "Paesi Bassi (Olanda)" },
  { code: "PK", name: "Pakistan" },
  { code: "PA", name: "Panama" },
  { code: "PY", name: "Paraguay" },
  { code: "PE", name: "Perù" },
  { code: "PL", name: "Polonia" },
  { code: "PT", name: "Portogallo" },
  { code: "PR", name: "Porto Rico" },
  { code: "QA", name: "Qatar" },
  { code: "GB", name: "Regno Unito (UK)" },
  { code: "CZ", name: "Repubblica Ceca" },
  { code: "DO", name: "Repubblica Dominicana" },
  { code: "RO", name: "Romania" },
  { code: "SM", name: "San Marino" },
  { code: "SN", name: "Senegal" },
  { code: "RS", name: "Serbia" },
  { code: "SG", name: "Singapore" },
  { code: "SK", name: "Slovacchia" },
  { code: "SI", name: "Slovenia" },
  { code: "ES", name: "Spagna" },
  { code: "US", name: "Stati Uniti (USA)" },
  { code: "ZA", name: "Sudafrica" },
  { code: "SE", name: "Svezia" },
  { code: "CH", name: "Svizzera" },
  { code: "TW", name: "Taiwan" },
  { code: "TZ", name: "Tanzania" },
  { code: "TH", name: "Thailandia" },
  { code: "TN", name: "Tunisia" },
  { code: "TR", name: "Turchia" },
  { code: "UA", name: "Ucraina" },
  { code: "UG", name: "Uganda" },
  { code: "HU", name: "Ungheria" },
  { code: "UY", name: "Uruguay" },
  { code: "UZ", name: "Uzbekistan" },
  { code: "VE", name: "Venezuela" },
  { code: "VN", name: "Vietnam" },
  { code: "ZM", name: "Zambia" },
  { code: "ZW", name: "Zimbabwe" },
];

export function CountryFlag({ code }) {
  const iso = ((code || "IT").toLowerCase() === "uk" ? "gb" : (code || "IT").toLowerCase()).slice(0, 2);
  return (
    <img
      src={`https://flagcdn.com/w20/${iso}.png`}
      alt={code}
      width={20}
      height={15}
      className="inline-block rounded-[2px] border border-slate-200 shrink-0 object-cover"
      onError={(e) => { e.currentTarget.style.display = "none"; }}
    />
  );
}

const EU_COUNTRIES = new Set([
  "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
  "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
  "SI", "ES", "SE",
]);

export const PROVINCE_COUNTRIES = new Set(["IT", "US", "CA", "AU"]);

const DOCUMENT_TYPES = [
  "Contratti / Atti legali / Procure",
  "Documenti aziendali / Fatture / Polizze di carico",
  "Biglietti da visita / Brochure / Listini cartacei",
  "Passaporti / Documenti d'identità / Certificati",
  "Disegni tecnici / Progetti su carta",
  "Altro documento privo di valore commerciale",
];

const PACKAGING_PRESETS = [
  {
    id: "busta_documenti",
    name: "Busta Documenti Standard",
    subtitle: "Max 0,5 kg · 35×25×2 cm",
    maxWeight: 0.5,
    length: 35,
    width: 25,
    height: 2,
    weight: 0.3,
    fixedDims: true,
    docsOnly: true,
  },
  {
    id: "busta_imbottita",
    name: "Busta Imbottita / Pak",
    subtitle: "Max 2,5 kg · 40×30×5 cm",
    maxWeight: 2.5,
    length: 40,
    width: 30,
    height: 5,
    weight: 1.0,
    fixedDims: true,
    docsOnly: false,
  },
  {
    id: "pacco",
    name: "Pacco / Scatola Personalizzata",
    subtitle: "Misure e peso liberi",
    maxWeight: 999,
    length: 30,
    width: 20,
    height: 15,
    weight: 1.0,
    fixedDims: false,
    docsOnly: false,
  },
];

const DOC_OR_GOODS_GUIDE = [
  { item: "Contratti firmati, atti notarili, fatture, polizze di carico", type: "Documenti", note: "Nessuna restrizione doganale significativa." },
  { item: "Etichette adesive / cartellini / packaging stampato (LABELS)", type: "Merce / Colli", note: "Articolo fisico: spedire come Merce. Nessuna restrizione particolare." },
  { item: "Campioni tessili, abbigliamento, calzature", type: "Merce / Colli", note: "Richiede fattura proforma/commerciale con composizione materiale se Extra-UE." },
  { item: "Piante, fiori stabilizzati, semi (PLANTS)", type: "Merce / Colli", note: "Richiede certificato fitosanitario originale del paese d'origine; possibili controlli e ritardi." },
  { item: "Giocattoli (TOYS)", type: "Merce / Colli", note: "Ammessi solo se conformi alla normativa CE/locale con dichiarazione di conformità." },
  { item: "Componenti elettronici, ricambi, dispositivi con batterie", type: "Merce / Colli", note: "Specificare codice HS e dichiarazione batterie al litio se presenti." },
];

const PROHIBITED_COMMON = [
  "Armi da fuoco, munizioni, repliche o parti di armi",
  "Esplosivi, fuochi d'artificio, gas compressi e liquidi infiammabili",
  "Denaro contante, lingotti di metalli preziosi, pietre preziose sfuse",
  "Sostanze stupefacenti, merci contraffatte o illegali",
  "Animali vivi, resti umani o ceneri, trofei di caccia",
  "Materiale pornografico o osceno",
  "Alimenti deperibili senza imballo isotermico autorizzato",
];

const PROHIBITED_EXTRA_BY_COUNTRY = {
  IT: ["Biglietti aerei o assegni in bianco", "Cannabis medica senza autorizzazione ministeriale", "Prodotti petroliferi sfusi"],
  US: ["Prodotti alimentari non registrati FDA", "Bevande alcoliche senza licenza importatore", "Articoli in avorio o pelli esotiche"],
  GB: ["Coltelli a serramanico o lame non conformi", "Prodotti lattiero-caseari o carni fresche senza certificato sanitario"],
  CH: ["Prodotti animali / carni oltre franchigia senza certificato veterinario", "Orologi contraffatti"],
};

const STORE_SOURCE_LABELS = {
  woocommerce: "WooCommerce",
  amazon: "Amazon (File Sync)",
  excel: "Excel / CSV",
};

const emptyAddr = { company_name: "", address: "", postal_code: "", city: "", province: "", country: "IT", reference: "", email: "", phone: "" };
const emptyParcel = { length: 30, width: 20, height: 15, weight: 1 };
const STEPS = ["Mittente", "Destinatario", "Cosa Spedisci & Colli", "Servizi & Dogana", "Preventivo", "Conferma"];

function createIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 11)}`;
}

function getNextBusinessDay() {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  while (d.getDay() === 0 || d.getDay() === 6) {
    d.setDate(d.getDate() + 1);
  }
  return d.toISOString().slice(0, 10);
}

function isSameAddress(a, b) {
  if (!a || !b) return false;
  const capA = (a.postal_code || "").trim().toUpperCase();
  const capB = (b.postal_code || "").trim().toUpperCase();
  const strA = (a.address || "").trim().toLowerCase().replace(/[^a-z0-9]/g, "");
  const strB = (b.address || "").trim().toLowerCase().replace(/[^a-z0-9]/g, "");
  return Boolean(capA && capA === capB && strA && strA === strB);
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

export default function NewShipment() {
  const nav = useNavigate();
  const location = useLocation();
  const quickState = location.state?.fromQuickQuote ? location.state : null;
  const storeOrder = location.state?.fromStoreOrder || null;

  const { user, refresh } = useAuth();
  const features = user?.features || {};
  const pkgs = user?.packages || {};
  const hasCustomsTools = user?.role === "super_admin" || !!pkgs.customs_tools || !!features.customs_tools;

  const enabledSurcharges = user?.enabled_surcharges || {
    insurance: true, cod: true, saturday_delivery: true, neutral_delivery: true, residential_delivery: true,
  };
  const allowDdp = !!user?.allow_ddp;
  const isResellerOrAdmin = ["reseller_admin", "super_admin", "admin"].includes(user?.role);
  const isInstantBilling = (user?.billing_type || "instant") === "instant" && user?.role !== "super_admin";

  const initialStoreRecipient = storeOrder?.recipient
    ? {
        ...emptyAddr,
        company_name: storeOrder.recipient.company_name || "",
        address: storeOrder.recipient.address || "",
        postal_code: storeOrder.recipient.postal_code || "",
        city: storeOrder.recipient.city || "",
        province: (storeOrder.recipient.province || "").toUpperCase().slice(0, 2),
        country: (storeOrder.recipient.country || "IT").toUpperCase().slice(0, 2),
        reference: storeOrder.recipient.reference || storeOrder.external_order_id || "",
        email: storeOrder.recipient.email || "",
        phone: storeOrder.recipient.phone || "",
      }
    : null;

  const initialStoreParcels = storeOrder?.parcels?.length
    ? storeOrder.parcels.map((p) => ({
        length: Number(p.length) || 30,
        width: Number(p.width) || 20,
        height: Number(p.height) || 15,
        weight: Number(p.weight) || 1,
      }))
    : null;

  const hasInitialSender = !!(
    user?.reseller_address?.address &&
    user?.reseller_address?.postal_code &&
    user?.reseller_address?.city
  );

  const [step, setStep] = useState(
    quickState ? 1 : storeOrder ? (hasInitialSender ? 1 : 0) : 0
  );
  const [sender, setSender] = useState(() => {
    if (quickState?.sender) return { ...emptyAddr, ...quickState.sender };
    const ra = user?.reseller_address;
    if (storeOrder && ra && (ra.company_name || ra.address || ra.postal_code || ra.city)) {
      return {
        ...emptyAddr,
        company_name: ra.company_name || user?.company_name || "",
        address: ra.address || "",
        postal_code: ra.postal_code || "",
        city: ra.city || "",
        province: ra.province || "",
        country: ra.country || "IT",
        phone: ra.phone || user?.phone || "",
        email: ra.email || user?.email || "",
      };
    }
    return { ...emptyAddr };
  });
  const [senderAutoLoaded, setSenderAutoLoaded] = useState(
    !!quickState?.sender || !!(storeOrder && hasInitialSender)
  );
  const [recipient, setRecipient] = useState(
    quickState?.recipient
      ? { ...emptyAddr, ...quickState.recipient }
      : initialStoreRecipient || { ...emptyAddr }
  );

  const [deliveryMode, setDeliveryMode] = useState("address");
  const [pickupPoint, setPickupPoint] = useState(null);
  const [locatorOpen, setLocatorOpen] = useState(false);

  const [shipmentCategory, setShipmentCategory] = useState(
    quickState?.shipment_category || "goods"
  );
  const [docSubType, setDocSubType] = useState(DOCUMENT_TYPES[0]);
  const [parcelType, setParcelType] = useState(
    quickState?.parcel_type || "pacco"
  );
  const [parcels, setParcels] = useState(
    quickState?.parcels?.length
      ? quickState.parcels
      : initialStoreParcels || [{ ...emptyParcel }]
  );
  const [goods, setGoods] = useState(
    quickState?.shipment_category === "documents"
      ? DOCUMENT_TYPES[0]
      : storeOrder?.goods_description || ""
  );

  const [helperOpen, setHelperOpen] = useState(false);
  const [prohibitedOpen, setProhibitedOpen] = useState(false);
  const [savePkgOpen, setSavePkgOpen] = useState(false);
  const [newPkgName, setNewPkgName] = useState("");
  const [newPkgDefault, setNewPkgDefault] = useState(true);
  const [savingPkg, setSavingPkg] = useState(false);

  const [customs, setCustoms] = useState({
    required: false,
    incoterms: "DAP",
    proforma_name: "",
    proforma_base64: "",
    dae_name: "",
    dae_base64: "",
    dual_use_name: "",
    dual_use_base64: "",
    eori_number: "",
    recipient_tax_id: "",
    hs_code: "",
    hs_duty_percent: null,
    customs_value:
      storeOrder && Number(storeOrder.order_total) > 0
        ? String(storeOrder.order_total)
        : "",
    customs_currency: storeOrder?.currency || "EUR",
  });

  // Integrazione Trade & Dogana Tools
  const [countryRule, setCountryRule] = useState(null);
  const [countryRuleExpanded, setCountryRuleExpanded] = useState(false);
  const [hsModalOpen, setHsModalOpen] = useState(false);
  const [hsQuery, setHsQuery] = useState("");
  const [hsResults, setHsResults] = useState([]);
  const [hsLoading, setHsLoading] = useState(false);
  const [proformaModalOpen, setProformaModalOpen] = useState(false);
  const [generatingDocs, setGeneratingDocs] = useState(false);
  const [includeDualUse, setIncludeDualUse] = useState(true);
  const [proformaForm, setProformaForm] = useState({
    doc_type: "PROFORMA INVOICE",
    invoice_number: "",
    export_reason: "Commercial Sale",
    notes: "",
    items: [{ description: "", hs_code: "", origin_country: "IT", quantity: 1, unit_weight_kg: 1, unit_value: 0 }],
  });

  const storeCodAmt = Number(storeOrder?.cod_amount || 0);
  const [services, setServices] = useState(() => ({
    insurance: false,
    insurance_value: 0,
    neutral_delivery: false,
    cod: storeCodAmt > 0,
    cod_amount: storeCodAmt > 0 ? storeCodAmt : 0,
    saturday_delivery: false,
    residential_delivery: false,
    pickup_requested: false,
    pickup_date: getNextBusinessDay(),
    pickup_ready_time: "10:00",
    pickup_close_time: "18:00",
    pickup_remarks: "",
    ...(quickState?.services || {}),
  }));
  const [pickupTouchedByUser, setPickupTouchedByUser] = useState(false);

  const [quotes, setQuotes] = useState(null);
  const [chosen, setChosen] = useState(quickState?.preselectedQuote || null);
  const [idempotencyKey, setIdempotencyKey] = useState(() => createIdempotencyKey());
  const [addrCheck, setAddrCheck] = useState(null);
  const [checkingAddr, setCheckingAddr] = useState(false);
  const [streetWarning, setStreetWarning] = useState(null);
  const [validatingStep, setValidatingStep] = useState(false);
  const [loading, setLoading] = useState(false);
  const [created, setCreated] = useState(null);
  const [addressbook, setAddressbook] = useState([]);
  const [savedParcels, setSavedParcels] = useState([]);

  // Stato Richiesta Quotazione in-app (RFQ)
  const [rfqNotes, setRfqNotes] = useState("");
  const [submittingRfq, setSubmittingRfq] = useState(false);
  const [submittedRfq, setSubmittedRfq] = useState(null);

  const destCountry = (recipient.country || "IT").toUpperCase();
  const isDocs = shipmentCategory === "documents";
  const isExtraEu = !isDocs && destCountry.length === 2 && !EU_COUNTRIES.has(destCountry);

  useEffect(() => {
    setCustoms(c => ({ ...c, required: isExtraEu, incoterms: allowDdp ? c.incoterms : "DAP" }));
  }, [isExtraEu, allowDdp]);

  // Carica regole Paese da Trade & Dogana quando la spedizione è Extra-UE
  useEffect(() => {
    if (!isExtraEu || !hasCustomsTools) {
      setCountryRule(null);
      return;
    }
    api.get(`/customs-tools/country-rules/${destCountry}`)
      .then((r) => setCountryRule(r.data))
      .catch(() => setCountryRule(null));
  }, [isExtraEu, destCountry, hasCustomsTools]);

  useEffect(() => {
    if (senderAutoLoaded) return;
    const ra = user?.reseller_address;
    if (ra && (ra.company_name || ra.address || ra.postal_code || ra.city)) {
      setSender({
        ...emptyAddr,
        company_name: ra.company_name || user?.company_name || "",
        address: ra.address || "",
        postal_code: ra.postal_code || "",
        city: ra.city || "",
        province: ra.province || "",
        country: ra.country || "IT",
        phone: ra.phone || user?.phone || "",
        email: ra.email || user?.email || "",
      });
      setSenderAutoLoaded(true);
    }
  }, [user, senderAutoLoaded]);

  useEffect(() => {
    if (pickupTouchedByUser || !user) return;
    const mode = user.auto_pickup_mode || "manual";
    const readyDef = user.default_pickup_ready || "10:00";
    const closeDef = user.default_pickup_close || "18:00";

    let shouldAutoPickup = false;
    if (mode === "always") {
      shouldAutoPickup = true;
    } else if (mode === "external_sender") {
      const refAddr = user.agency_address || user.reseller_address;
      if (refAddr && (refAddr.address || refAddr.postal_code) && (sender.address || sender.postal_code)) {
        shouldAutoPickup = !isSameAddress(sender, refAddr);
      }
    }

    setServices((prev) => ({
      ...prev,
      pickup_requested: shouldAutoPickup,
      pickup_date: prev.pickup_date || getNextBusinessDay(),
      pickup_ready_time: readyDef,
      pickup_close_time: closeDef,
    }));
  }, [user, sender, pickupTouchedByUser]);

  const reloadBook = () => {
    if (features.address_book !== false) {
      api.get("/addressbook").then(r => setAddressbook(r.data)).catch(() => {});
    }
  };

  const reloadParcels = () => {
    api.get("/parcels").then(r => {
      const list = r.data || [];
      setSavedParcels(list);
      if (!quickState?.parcels?.length && !initialStoreParcels?.length) {
        const def = list.find(p => p.is_default);
        if (def) {
          setParcelType("pacco");
          setParcels([{ length: def.length, width: def.width, height: def.height, weight: def.weight }]);
        }
      }
    }).catch(() => {});
  };

  useEffect(() => {
    reloadBook();
    reloadParcels();
  }, [features.address_book]);

  const handleCategoryChange = (cat) => {
    setShipmentCategory(cat);
    if (cat === "documents") {
      setParcelType("busta_documenti");
      setParcels([{ length: 35, width: 25, height: 2, weight: 0.3 }]);
      if (!goods.trim()) setGoods(docSubType);
    } else {
      const def = savedParcels.find(p => p.is_default);
      setParcelType("pacco");
      setParcels(def
        ? [{ length: def.length, width: def.width, height: def.height, weight: def.weight }]
        : [{ ...emptyParcel }]
      );
      if (DOCUMENT_TYPES.includes(goods)) setGoods("");
    }
  };

  const handleSelectPackagingPreset = (preset) => {
    setParcelType(preset.id);
    setParcels([{
      length: preset.length,
      width: preset.width,
      height: preset.height,
      weight: preset.weight,
    }]);
  };

  const saveCurrentParcelToFavorites = async () => {
    if (!newPkgName.trim()) {
      toast.error("Inserisci un nome per l'imballaggio (es. Scatola Media)");
      return;
    }
    const p0 = parcels[0] || emptyParcel;
    setSavingPkg(true);
    try {
      await api.post("/parcels", {
        name: newPkgName.trim(),
        length: Number(p0.length) || 30,
        width: Number(p0.width) || 20,
        height: Number(p0.height) || 15,
        weight: Number(p0.weight) || 1,
        is_default: newPkgDefault,
      });
      toast.success("Imballaggio salvato in 'I miei pacchi'!");
      setSavePkgOpen(false);
      setNewPkgName("");
      reloadParcels();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio imballaggio");
    } finally {
      setSavingPkg(false);
    }
  };

  const loadMyAddress = () => {
    const ra = user?.reseller_address || {};
    setSender({
      ...emptyAddr,
      company_name: ra.company_name || user?.company_name || "",
      address: ra.address || "",
      postal_code: ra.postal_code || "",
      city: ra.city || "",
      province: ra.province || "",
      country: ra.country || "IT",
      phone: ra.phone || user?.phone || "",
      email: ra.email || user?.email || "",
    });
    if (!ra.address) {
      toast.info("Indirizzo sede non ancora compilato dall'amministratore: completa Via, CAP e Città.");
    }
  };

  // --- Ricerca HS Code ---
  const openHsModal = async () => {
    setHsModalOpen(true);
    setHsLoading(true);
    const seed = goods.trim() || customs.hs_code || "";
    setHsQuery(seed);
    try {
      const r = await api.get(`/customs-tools/hs-search?q=${encodeURIComponent(seed)}`);
      setHsResults(r.data?.items || []);
    } catch {
      toast.error("Errore ricerca HS Code");
    } finally {
      setHsLoading(false);
    }
  };

  const runHsSearch = async (q) => {
    setHsQuery(q);
    setHsLoading(true);
    try {
      const r = await api.get(`/customs-tools/hs-search?q=${encodeURIComponent(q)}`);
      setHsResults(r.data?.items || []);
    } catch {} finally {
      setHsLoading(false);
    }
  };

  const selectHsItem = (item) => {
    setCustoms((c) => ({
      ...c,
      hs_code: item.hs,
      hs_duty_percent: item.duty_pct,
    }));
    setHsModalOpen(false);
    toast.success(`HS Code ${item.hs} applicato (dazio medio stimato: ${item.duty_pct}%)`);
  };

  // --- Generatore Proforma & Dual Use integrato ---
  const openProformaModal = () => {
    const totalWeight = parcels.reduce((acc, p) => acc + (parseFloat(p.weight) || 0), 0) || 1;
    const valNum = parseFloat(customs.customs_value) || 0;
    const invNo = `PRF-${new Date().toISOString().slice(0, 10).replace(/-/g, "")}`;
    const defaultItems = storeOrder?.items?.length
      ? storeOrder.items.map((it) => ({
          description: it.name || "Commercial goods",
          hs_code: customs.hs_code || "",
          origin_country: (sender.country || "IT").toUpperCase(),
          quantity: Number(it.quantity) || 1,
          unit_weight_kg: Math.round((totalWeight / Math.max(1, storeOrder.items.length)) * 100) / 100,
          unit_value: Number(it.price) > 0 ? Math.round((Number(it.price) / Math.max(1, Number(it.quantity) || 1)) * 100) / 100 : 0,
        }))
      : [{
          description: goods.trim() || "Commercial goods",
          hs_code: customs.hs_code || "",
          origin_country: (sender.country || "IT").toUpperCase(),
          quantity: 1,
          unit_weight_kg: Math.round(totalWeight * 100) / 100,
          unit_value: valNum,
        }];

    setProformaForm({
      doc_type: "PROFORMA INVOICE",
      invoice_number: invNo,
      export_reason: "Commercial Sale",
      notes: "",
      items: defaultItems,
    });
    setIncludeDualUse(true);
    setProformaModalOpen(true);
  };

  const generateAndAttachDocs = async () => {
    const cleanItems = proformaForm.items.filter((it) => (it.description || "").trim());
    if (cleanItems.length === 0) {
      toast.error("Inserisci almeno una riga articolo con descrizione");
      return;
    }
    setGeneratingDocs(true);
    try {
      const sigB64 = user?.customs_signature_base64 || "";
      const today = new Date().toISOString().slice(0, 10);
      const invNo = (proformaForm.invoice_number || `PRF-${today.replace(/-/g, "")}`).trim();
      const senderCityZip = `${sender.postal_code} ${sender.city}`.trim();
      const recipientCityZip = `${recipient.postal_code} ${recipient.city}`.trim();

      const prfResp = await api.post(
        "/customs-tools/generate-proforma-pdf",
        {
          doc_type: proformaForm.doc_type,
          invoice_number: invNo,
          invoice_date: today,
          currency: customs.customs_currency || "EUR",
          incoterms: customs.incoterms || "DAP",
          export_reason: proformaForm.export_reason || "Commercial Sale",
          include_truth_declaration: true,
          signature_base64: sigB64,
          sender_name: sender.company_name,
          sender_eori: customs.eori_number || "",
          sender_address: sender.address,
          sender_city_zip: senderCityZip,
          sender_country: (sender.country || "IT").toUpperCase(),
          recipient_name: recipient.company_name,
          recipient_vat: customs.recipient_tax_id || "",
          recipient_address: recipient.address,
          recipient_city_zip: recipientCityZip,
          recipient_country: destCountry,
          recipient_phone: recipient.phone || "",
          items: cleanItems,
          shipping_cost: 0,
          notes: proformaForm.notes || "",
        },
        { responseType: "blob" }
      );
      const prfB64 = await blobToBase64(prfResp.data);
      const goodsTotal = cleanItems.reduce((acc, it) => acc + (Number(it.quantity) || 1) * (Number(it.unit_value) || 0), 0);

      let dualB64 = "";
      let dualName = "";
      if (includeDualUse) {
        const dualResp = await api.post(
          "/customs-tools/generate-dual-use-pdf",
          {
            sender_name: sender.company_name,
            sender_eori: customs.eori_number || "",
            sender_address: sender.address,
            sender_city_zip: senderCityZip,
            invoice_number: invNo,
            invoice_date: today,
            destination_country: destCountry,
            signature_base64: sigB64,
          },
          { responseType: "blob" }
        );
        dualB64 = await blobToBase64(dualResp.data);
        dualName = `DualUse_${invNo}.pdf`;
      }

      setCustoms((c) => ({
        ...c,
        proforma_name: `${invNo}.pdf`,
        proforma_base64: prfB64,
        ...(includeDualUse ? { dual_use_name: dualName, dual_use_base64: dualB64 } : {}),
        customs_value: goodsTotal > 0 ? String(Math.round(goodsTotal * 100) / 100) : c.customs_value,
        hs_code: c.hs_code || cleanItems[0].hs_code || "",
      }));

      setProformaModalOpen(false);
      toast.success(
        includeDualUse
          ? "Proforma e Dichiarazione Dual Use generate e allegate (Paperless OK)!"
          : "Fattura Proforma generata e allegata (Paperless OK)!"
      );
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante la generazione dei documenti PDF");
    } finally {
      setGeneratingDocs(false);
    }
  };

  const getOptKey = (q) => q.option_key || `${q.carrier_id}:${q.service_type || ""}`;

  const handleSelectCarrier = async (q) => {
    setChosen(q);
    setIdempotencyKey(createIdempotencyKey());
    const carrierLabel =
      q.carrier_id === "ups"
        ? "UPS"
        : q.carrier_id === "tnt"
          ? "FedEx"
          : q.carrier_id === "gls"
            ? "GLS Italy"
            : q.carrier_id === "dhl"
              ? "DHL Express"
              : q.carrier_id === "poste"
                ? "Poste Italiane"
                : q.carrier_id === "brt"
                  ? (q.service_type === "BRT_DPD_EUROPE" ? "DPD / BRT" : "BRT")
                  : q.carrier_name;
    setAddrCheck(null);
    if (!pickupPoint && ["tnt", "ups", "gls", "dhl", "brt", "poste"].includes(q.carrier_id)) {
      setCheckingAddr(true);
      try {
        const r = await api.post("/shipments/validate-address", {
          carrier_id: q.carrier_id,
          address: recipient,
        });
        setAddrCheck({ ...r.data, carrier_label: carrierLabel });
      } catch {
        setAddrCheck({ supported: false, carrier_label: carrierLabel });
      } finally {
        setCheckingAddr(false);
      }
    }
  };

  const handlePdfUpload = async (fieldPrefix, file) => {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      toast.error("File troppo grande (max 5 MB)");
      return;
    }
    const b64 = await fileToBase64(file);
    setCustoms(c => ({
      ...c,
      [`${fieldPrefix}_name`]: file.name,
      [`${fieldPrefix}_base64`]: b64,
    }));
    toast.success(`Documento "${file.name}" allegato`);
  };

  const buildBody = () => ({
    sender,
    recipient,
    shipment_category: shipmentCategory,
    parcel_type: parcelType,
    parcels,
    goods_description: isDocs ? (goods.trim() || docSubType) : goods,
    customs: {
      ...customs,
      required: isExtraEu,
      customs_value: isExtraEu ? (parseFloat(customs.customs_value) || 0) : 0,
    },
    services,
    pickup_point: deliveryMode === "pickup_point" ? pickupPoint : null,
  });

  const fetchQuotes = async () => {
    if (isExtraEu && !goods.trim()) {
      toast.error("Inserisci la descrizione della merce (obbligatoria per spedizioni Extra-UE)");
      setStep(2);
      return;
    }
    if (isExtraEu && !customs.proforma_name?.trim()) {
      toast.error("Per spedizioni Extra-UE è obbligatorio caricare o generare la Fattura Proforma / Commerciale");
      return;
    }
    const parsedVal = parseFloat(customs.customs_value);
    if (isExtraEu && (!parsedVal || parsedVal <= 0)) {
      toast.error("Inserisci manualmente un valore doganale dichiarato maggiore di 0");
      return;
    }
    const prevKey = chosen ? getOptKey(chosen) : null;
    setLoading(true);
    setAddrCheck(null);
    setSubmittedRfq(null);
    setIdempotencyKey(createIdempotencyKey());
    try {
      const r = await api.post("/shipments/quote", buildBody());
      setQuotes(r.data);
      const primaryOpts = r.data?.quotes || [];
      const altOpts = r.data?.alternative_quotes || [];
      const allOpts = [...primaryOpts, ...altOpts];
      const routingMeta = r.data?.routing_meta || {};

      if (routingMeta.blocked_for_rfq) {
        setChosen(null);
      } else if (routingMeta.auto_select_single && allOpts.length === 1) {
        handleSelectCarrier(allOpts[0]);
      } else if (prevKey && allOpts.length) {
        const matched = allOpts.find((item) => getOptKey(item) === prevKey);
        setChosen(matched || null);
        if (matched) handleSelectCarrier(matched);
      } else {
        setChosen(null);
      }
      setStep(4);
    } catch (err) { toast.error(err?.response?.data?.detail || "Errore preventivo"); }
    finally { setLoading(false); }
  };

  const submitRfqRequest = async () => {
    if (submittingRfq) return;
    setSubmittingRfq(true);
    try {
      const r = await api.post("/rfq", {
        quote: buildBody(),
        block_reason:
          quotes?.routing_meta?.block_reason ||
          "Nessuna tariffa automatica disponibile per questa tratta / colli",
        client_notes: rfqNotes.trim(),
        billed_weight: quotes?.billed_weight || null,
        zone: quotes?.zone || "",
      });
      setSubmittedRfq(r.data);
      toast.success(`Richiesta di quotazione ${r.data?.code || ""} inviata all'agenzia!`);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante l'invio della richiesta di quotazione");
    } finally {
      setSubmittingRfq(false);
    }
  };

  const confirm = async () => {
    if (!chosen || loading) return;
    setLoading(true);
    try {
      const r = await api.post("/shipments", {
        quote: buildBody(),
        carrier_id: chosen.carrier_id,
        service_type: chosen.service_type || "",
        is_alternative: !!chosen.is_alternative,
        expect_live: !!chosen.is_live,
        origin_url: window.location.origin,
        idempotency_key: idempotencyKey,
        store_order_id: storeOrder?.id || null,
      });
      if (r.data?.requires_payment && r.data?.checkout_url) {
        window.location.href = r.data.checkout_url;
        return;
      }
      setCreated(r.data);
      await refresh();
      setStep(5);
      toast.success(
        storeOrder
          ? "Spedizione creata e ordine store aggiornato!"
          : "Spedizione creata!"
      );
    } catch (err) {
      setIdempotencyKey(createIdempotencyKey());
      toast.error(err?.response?.data?.detail || "Errore creazione");
    } finally {
      setLoading(false);
    }
  };

  const downloadLabel = async () => {
    const r = await api.get(`/shipments/${created.id}/label`, { responseType: "blob" });
    const url = URL.createObjectURL(r.data);
    const a = document.createElement("a"); a.href = url; a.download = `label-${created.tracking_number}.pdf`; a.click(); URL.revokeObjectURL(url);
  };

  const currentPreset = PACKAGING_PRESETS.find(p => p.id === parcelType) || PACKAGING_PRESETS[2];

  const canNext = () => {
    if (step === 0) return sender.company_name && sender.address && sender.postal_code && sender.city;
    if (step === 1) {
      if (deliveryMode === "pickup_point") {
        return (
          recipient.company_name?.trim() &&
          pickupPoint &&
          recipient.email?.trim() &&
          recipient.phone?.trim()
        );
      }
      return recipient.company_name && recipient.address && recipient.postal_code && recipient.city;
    }
    if (step === 2) {
      const validParcels = parcels.length > 0 && parcels.every(p => p.length > 0 && p.width > 0 && p.height > 0 && p.weight > 0);
      if (!validParcels) return false;
      if (isExtraEu && !goods.trim()) return false;
      return true;
    }
    return true;
  };

  const handleNextStep = async () => {
    if (step === 1 && deliveryMode === "pickup_point") {
      if (!pickupPoint) {
        toast.error("Seleziona un punto di ritiro / Fermo Deposito dal Locator prima di proseguire.");
        return;
      }
      if (!recipient.email?.trim() || !recipient.phone?.trim()) {
        toast.error("Per le spedizioni verso Punto di Ritiro / Locker sono obbligatori sia l'Email sia il Telefono del destinatario (per SMS/email con il codice PIN di ritiro).");
        return;
      }
      setStep(2);
      return;
    }

    const targetAddr = step === 0 ? sender : (step === 1 ? recipient : null);
    if (!targetAddr) {
      setStep(step + 1);
      return;
    }
    setValidatingStep(true);
    setStreetWarning(null);
    try {
      const cc = (targetAddr.country || "IT").toUpperCase();
      const geoRes = await api.get(`/geo/lookup?country=${cc}&cap=${encodeURIComponent(targetAddr.postal_code)}`);
      if (geoRes.data?.valid === false) {
        toast.error(`Il CAP "${targetAddr.postal_code}" non appartiene a ${cc}. Verifica Nazione e CAP.`);
        return;
      }
      const allowedCities = geoRes.data?.cities || [];
      if (allowedCities.length > 0) {
        const typedCity = (targetAddr.city || "").trim().toLowerCase();
        const match = allowedCities.some(
          c => c.toLowerCase() === typedCity || typedCity.includes(c.toLowerCase()) || c.toLowerCase().includes(typedCity)
        );
        if (!match) {
          toast.error(`La città "${targetAddr.city}" non corrisponde al CAP ${targetAddr.postal_code} (${allowedCities.join(", ")}).`);
          return;
        }
      }

      if (step === 1) {
        const valRes = await api.post("/geo/validate-address", {
          address: targetAddr.address,
          postal_code: targetAddr.postal_code,
          city: targetAddr.city,
          province: targetAddr.province || "",
          country: cc,
        });
        if (valRes.data?.ok === false) {
          setStreetWarning({
            warning: valRes.data.message,
            suggested_address: valRes.data.suggested_street || "",
            suggested_postal_code: targetAddr.postal_code,
            suggested_city: targetAddr.city,
          });
          return;
        }
      }

      setStep(step + 1);
    } catch {
      setStep(step + 1);
    } finally {
      setValidatingStep(false);
    }
  };

  const prohibitedList = [
    ...PROHIBITED_COMMON,
    ...(PROHIBITED_EXTRA_BY_COUNTRY[destCountry] || []),
  ];

  const renderRateSourceBadge = (q) => {
    if (!isResellerOrAdmin) return null;
    if (q.rate_source === "rate_card") {
      return (
        <span className="text-[10px] font-bold bg-indigo-100 text-indigo-800 px-1.5 py-0.5 rounded-sm">
          LISTINO CONTRATTUALE
        </span>
      );
    }
    if (q.rate_source === "demo") {
      return (
        <span className="text-[10px] font-bold bg-slate-200 text-slate-700 px-1.5 py-0.5 rounded-sm">
          SIMULAZIONE DEMO
        </span>
      );
    }
    if (q.is_live || q.rate_source === "api") {
      return (
        <span className="text-[10px] font-bold bg-green-100 text-green-800 px-1.5 py-0.5 rounded-sm">
          TARIFFA API REALE
        </span>
      );
    }
    return null;
  };

  const renderQuoteCard = (q, i, isAlt = false) => {
    const key = getOptKey(q);
    const isSelected = chosen && getOptKey(chosen) === key;
    const notesList = Array.isArray(q.surcharge_notes) ? q.surcharge_notes : [];
    const de = q.duty_estimate;

    return (
      <div
        key={key}
        onClick={() => handleSelectCarrier(q)}
        className={`rounded-sm p-4 cursor-pointer transition-all ${
          isSelected
            ? "bg-orange-50/45 border-2 border-orange-600 shadow-md ring-1 ring-orange-600/20"
            : isAlt
              ? "bg-slate-50/60 border border-slate-200 hover:border-slate-400 hover:bg-white"
              : "bg-white border border-slate-200 hover:border-slate-400 hover:shadow-sm"
        }`}
      >
        <div className="flex items-center gap-4">
          <CarrierLogo carrierId={q.carrier_id} carrierName={q.carrier_name} serviceType={q.service_type} size="md" />
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-bold text-slate-900">{q.carrier_name}</span>
              {isSelected && (
                <span className="inline-flex items-center gap-1 text-[10px] font-black uppercase bg-orange-600 text-white px-2 py-0.5 rounded-sm">
                  <CheckCircle size={12} weight="fill" /> Selezionato
                </span>
              )}
              {isAlt && q.missing_surcharges?.length > 0 && (
                <span className="text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-200 px-1.5 py-0.5 rounded-sm">
                  Senza: {q.missing_surcharges.join(", ")}
                </span>
              )}
              {renderRateSourceBadge(q)}
              {isResellerOrAdmin && q.contract_owner && (
                <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-sm ${q.contract_owner === "admin" ? "bg-orange-100 text-orange-800" : "bg-blue-100 text-blue-800"}`}>
                  {q.contract_owner === "admin" ? "Codice Piattaforma" : "Tuo Codice"}
                </span>
              )}
            </div>
            <div className="text-xs text-slate-600 mt-0.5">
              Consegna stimata: <b>{q.transit_days} {q.transit_days === 1 ? "giorno" : "giorni"} lav.</b>
              {q.commit_hint && <span className="text-slate-500"> · {q.commit_hint}</span>}
            </div>
            {!isAlt && i === 0 && <div className="mt-1 label-caps text-orange-600">Miglior prezzo</div>}
          </div>
          <div className="text-right shrink-0">
            <div className="text-2xl font-black text-slate-900" style={{ fontFamily: "Chivo" }}>€ {q.price.toFixed(2)}</div>
            <div className="text-[10px] text-slate-400">IVA esclusa</div>
          </div>
        </div>

        {/* Riga Stima Dazi / Oneri Doganali (solo Extra-UE con Trade & Dogana attivo) */}
        {isExtraEu && hasCustomsTools && de && (
          <div
            onClick={(e) => e.stopPropagation()}
            className="mt-2.5 flex items-center justify-between gap-2 bg-amber-50/70 border border-amber-200 rounded-sm px-3 py-1.5 text-xs text-amber-950"
          >
            <div className="flex items-center gap-1.5 flex-wrap">
              <Globe size={14} className="text-amber-700 shrink-0" />
              {de.below_de_minimis ? (
                <span>
                  <b>Sotto soglia De Minimis (€ {de.de_minimis_eur}):</b> esenzione stimata dazi e IVA locale.
                </span>
              ) : (
                <span>
                  Stima oneri doganali a carico <b>{de.payer}</b>:{" "}
                  <b className="font-mono text-amber-900">~€ {Number(de.total_customs_estimate_eur || 0).toFixed(2)}</b>
                </span>
              )}
            </div>
            <Popover>
              <PopoverTrigger asChild>
                <button type="button" className="inline-flex items-center gap-1 text-[11px] font-bold text-amber-800 hover:text-amber-950 shrink-0">
                  Dettaglio <Info size={13} weight="fill" />
                </button>
              </PopoverTrigger>
              <PopoverContent align="end" className="w-72 text-xs p-3 rounded-sm space-y-1.5">
                <div className="font-bold text-slate-900">Stima Dazi &amp; IVA ({de.destination_country})</div>
                <div className="flex justify-between"><span>Base CIF (merce + trasp.):</span><b className="font-mono">€ {Number(de.cif_value_eur).toFixed(2)}</b></div>
                <div className="flex justify-between"><span>Dazio stimato ({de.duty_percent}%):</span><b className="font-mono">€ {Number(de.estimated_duty_eur).toFixed(2)}</b></div>
                <div className="flex justify-between"><span>{de.vat_name} ({de.vat_percent}%):</span><b className="font-mono">€ {Number(de.estimated_vat_eur).toFixed(2)}</b></div>
                <div className="flex justify-between"><span>Diritti sdoganamento:</span><b className="font-mono">€ {Number(de.carrier_clearance_eur).toFixed(2)}</b></div>
                {de.ddp_advancement_eur > 0 && (
                  <div className="flex justify-between"><span>Anticipo DDP:</span><b className="font-mono">€ {Number(de.ddp_advancement_eur).toFixed(2)}</b></div>
                )}
                <div className="border-t pt-1 flex justify-between font-bold text-orange-700">
                  <span>Totale stimato:</span>
                  <span className="font-mono">€ {Number(de.total_customs_estimate_eur).toFixed(2)}</span>
                </div>
                <div className="text-[10px] text-slate-500 pt-1">
                  Stima indicativa basata su HS Code e regole del Paese. Gli importi definitivi sono determinati dalla dogana di destino.
                </div>
              </PopoverContent>
            </Popover>
          </div>
        )}

        {/* Box informativo specifico per corriere sui servizi extra selezionati */}
        {notesList.length > 0 && (
          <div className="mt-3 pt-2.5 border-t border-slate-100 bg-sky-50/70 border border-sky-200 rounded-sm p-2.5 text-xs text-sky-950 space-y-1.5">
            {notesList.map((note, nIdx) => (
              <div key={nIdx} className="flex items-start gap-2">
                <Info size={15} weight="fill" className="text-sky-600 shrink-0 mt-0.5" />
                <div>
                  <span className="font-bold">{note.title}:</span>{" "}
                  <span className="text-sky-900">{note.description}</span>
                </div>
              </div>
            ))}
          </div>
        )}

        {isResellerOrAdmin && q.reseller_base_freight !== undefined && (
          <div className={`mt-3 pt-3 border-t text-xs text-slate-600 px-3 py-2 rounded-sm ${isSelected ? "border-orange-200 bg-white/80" : "border-slate-100 bg-slate-50/70"}`}>
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              <span>Nolo base: <b className="text-slate-900">€ {q.reseller_base_freight.toFixed(2)}</b></span>
              <span>Supplementi: <b className="text-slate-900">€ {(q.reseller_surcharges_total ?? 0).toFixed(2)}</b></span>
              <span>Commissione Piattaforma: <b className="text-orange-700">€ {Number(q.platform_fee || 0).toFixed(2)}</b></span>
              {q.reseller_surcharge_items?.map((sc, idx) => (
                <span key={idx} className="text-slate-500">
                  - {sc.label}: € {sc.amount.toFixed(2)}
                </span>
              ))}
            </div>
          </div>
        )}

        {isSelected && (
          <div
            onClick={(e) => e.stopPropagation()}
            className="mt-3 pt-3 border-t border-orange-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
          >
            <div className="flex-1 text-xs">
              {pickupPoint ? (
                <div className="border rounded-sm px-3 py-2 bg-blue-50/70 border-blue-200 text-blue-900">
                  <b>Consegna presso Punto di Ritiro:</b> {pickupPoint.name} ({pickupPoint.address}, {pickupPoint.city})
                </div>
              ) : checkingAddr ? (
                <div className="text-slate-500 bg-white border border-slate-200 rounded-sm px-3 py-2">
                  Verifica indirizzo destinatario su database corriere in corso…
                </div>
              ) : addrCheck ? (
                addrCheck.supported ? (
                  <div className={`border rounded-sm px-3 py-2 space-y-1 ${addrCheck.resolved ? "bg-blue-50/70 border-blue-200 text-blue-900" : "bg-amber-50 border-amber-300 text-amber-900"}`}>
                    <div className="font-bold flex items-center gap-1.5">
                      <Warning size={14} weight="fill" />
                      Verifica Indirizzo {addrCheck.carrier_label || q.carrier_name}: {addrCheck.resolved ? "Indirizzo Riconosciuto" : "Indirizzo da verificare"}
                    </div>
                    {addrCheck.classification && addrCheck.classification !== "UNKNOWN" && (
                      <div>
                        Tipologia rilevata: <b>{addrCheck.classification === "RESIDENTIAL" ? "RESIDENZIALE (Privato)" : "AZIENDA / COMMERCIALE"}</b>
                        {addrCheck.is_residential && !services.residential_delivery && (
                          <span className="text-amber-800 font-semibold"> — Nota: civico classificato come residenziale dal corriere.</span>
                        )}
                      </div>
                    )}
                    {addrCheck.messages?.map((m, idx) => <div key={idx}>• {m}</div>)}
                  </div>
                ) : (
                  <div className="border rounded-sm px-3 py-2 bg-white border-slate-200 text-slate-700">
                    <b>Verifica Indirizzo {addrCheck.carrier_label || q.carrier_name}:</b> CAP e località validati (<b>{recipient.postal_code} {recipient.city}</b>). Classificazione civico non disponibile su questa tratta/ambiente.
                  </div>
                )
              ) : null}
            </div>

            <Button
              type="button"
              disabled={loading}
              onClick={confirm}
              className="bg-orange-600 hover:bg-orange-700 rounded-sm h-10 px-5 shrink-0 font-bold shadow-sm"
            >
              {isInstantBilling ? (
                <>
                  <CreditCard size={16} className="mr-2" weight="fill" />
                  {loading ? "Apertura pagamento…" : `Procedi al Pagamento (€ ${q.price.toFixed(2)})`}
                </>
              ) : (
                <>
                  <Package size={16} className="mr-2" weight="fill" />
                  {loading ? "Creazione…" : "Conferma & Crea"}
                </>
              )}
            </Button>
          </div>
        )}
      </div>
    );
  };

  const isBlockedForRfq = !!quotes?.routing_meta?.blocked_for_rfq;
  const noQuotesForSubclient =
    !isResellerOrAdmin &&
    !!quotes &&
    (quotes.quotes || []).length === 0 &&
    (quotes.alternative_quotes || []).length === 0;
  const showRfqPanel = isBlockedForRfq || noQuotesForSubclient;

  return (
    <div className="space-y-6">
      <div>
        <div className="label-caps text-orange-600 mb-1">Wizard</div>
        <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>Nuova Spedizione</h1>
      </div>

      {storeOrder && step < 5 && (
        <div className="bg-purple-50 border border-purple-200 rounded-sm px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs text-purple-950">
          <div className="flex items-center gap-2 flex-wrap">
            <Storefront size={16} weight="fill" className="text-purple-700 shrink-0" />
            <span>
              Dati precompilati dall&apos;ordine{" "}
              <b>{STORE_SOURCE_LABELS[storeOrder.source] || storeOrder.source}</b>{" "}
              <span className="font-mono font-bold">#{storeOrder.external_order_id}</span>
              {storeOrder.recipient?.city && (
                <> · Destinazione: <b>{storeOrder.recipient.city} ({storeOrder.recipient.country || "IT"})</b></>
              )}
              {Number(storeOrder.cod_amount || 0) > 0 && (
                <span className="ml-2 px-1.5 py-0.5 rounded-sm bg-orange-100 text-orange-800 font-bold">
                  COD € {Number(storeOrder.cod_amount).toFixed(2)}
                </span>
              )}
            </span>
          </div>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => nav("/store-orders")}
            className="h-8 rounded-sm bg-white border-purple-300 text-purple-900 hover:bg-purple-100 text-xs"
          >
            <ArrowLeft size={13} className="mr-1" /> Torna a Ordini Store
          </Button>
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {STEPS.map((s, i) => (
          <div key={s} className={`text-xs px-3 py-1.5 border rounded-sm font-semibold ${
            i === step ? "bg-orange-600 text-white border-orange-600" : i < step ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-500 border-slate-200"
          }`}>{i + 1}. {s}</div>
        ))}
      </div>

      <div className="bg-white border border-slate-200 rounded-sm p-6 sm:p-8">
        {step === 0 && (
          <AddressForm
            title="Dati Mittente"
            data={sender}
            setData={setSender}
            addressbook={addressbook}
            onSavedToBook={reloadBook}
            canSaveToBook={features.address_book !== false}
            onClient={loadMyAddress}
          />
        )}
        {step === 1 && (
          <div className="space-y-5">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pb-4 border-b border-slate-200">
              <button
                type="button"
                onClick={() => { setDeliveryMode("address"); setPickupPoint(null); }}
                className={`text-left border-2 rounded-sm p-3.5 transition-all ${
                  deliveryMode === "address"
                    ? "border-orange-600 bg-orange-50/40"
                    : "border-slate-200 bg-white hover:border-slate-400"
                }`}
              >
                <div className="font-bold text-sm text-slate-900 flex items-center gap-2">
                  <User size={16} weight="fill" className={deliveryMode === "address" ? "text-orange-600" : "text-slate-500"} />
                  Consegna all&apos;indirizzo del destinatario
                </div>
                <div className="text-xs text-slate-500 mt-0.5">Consegna standard a domicilio o in azienda</div>
              </button>

              <button
                type="button"
                onClick={() => {
                  setDeliveryMode("pickup_point");
                  setLocatorOpen(true);
                }}
                className={`text-left border-2 rounded-sm p-3.5 transition-all ${
                  deliveryMode === "pickup_point"
                    ? "border-orange-600 bg-orange-50/40"
                    : "border-slate-200 bg-white hover:border-slate-400"
                }`}
              >
                <div className="font-bold text-sm text-slate-900 flex items-center gap-2">
                  <MapPin size={16} weight="fill" className={deliveryMode === "pickup_point" ? "text-orange-600" : "text-slate-500"} />
                  Punto di Ritiro / Locker / Fermo Deposito
                </div>
                <div className="text-xs text-slate-500 mt-0.5">Ritiro presso Punto Poste / Locker, BRT Fermopoint, DPD Pickup, DHL, UPS, FedEx o GLS</div>
              </button>
            </div>

            {deliveryMode === "pickup_point" && (
              <div className="bg-blue-50/70 border border-blue-200 rounded-sm p-4 space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div className="text-xs font-bold text-blue-950 uppercase tracking-wider flex items-center gap-1.5">
                    <MapPin size={15} weight="fill" className="text-orange-600" />
                    Punto di Ritiro Selezionato
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => setLocatorOpen(true)}
                    className="bg-orange-600 hover:bg-orange-700 h-8 rounded-sm text-xs font-bold"
                  >
                    <MagnifyingGlass size={13} className="mr-1.5" />
                    {pickupPoint ? "Cambia Punto di Ritiro" : "Apri Mappa & Cerca Punto"}
                  </Button>
                </div>

                {pickupPoint ? (
                  <div className="bg-white border border-blue-200 rounded-sm p-3 text-xs flex items-center gap-3">
                    <CarrierLogo carrierId={pickupPoint.carrier_id} carrierName={pickupPoint.carrier_name} size="sm" />
                    <div className="space-y-0.5 min-w-0">
                      <div className="font-bold text-sm text-slate-900">{pickupPoint.name}</div>
                      <div className="text-slate-600">
                        {pickupPoint.address} · {pickupPoint.postal_code} {pickupPoint.city} {pickupPoint.province} ({pickupPoint.country})
                      </div>
                      {pickupPoint.hours && <div className="text-slate-500">{pickupPoint.hours}</div>}
                    </div>
                  </div>
                ) : (
                  <div className="text-xs text-blue-900">
                    Compila almeno il nome/ragione sociale e il CAP/Città del destinatario qui sotto, poi clicca su <b>Apri Mappa &amp; Cerca Punto</b>.
                  </div>
                )}

                <div className="text-xs bg-amber-50 border border-amber-200 text-amber-950 rounded-sm px-3 py-2">
                  <b>Nota importante per i Locker / Punti di Ritiro:</b> inserisci obbligatoriamente <b>Email</b> e <b>Telefono cellulare</b> del destinatario per ricevere l&apos;SMS/email di avviso arrivo e il codice PIN di ritiro.
                </div>
              </div>
            )}

            <AddressForm
              title={deliveryMode === "pickup_point" ? "Dati Anagrafici Destinatario (per avviso ritiro)" : "Dati Destinatario"}
              data={recipient}
              setData={(d) => { setStreetWarning(null); setRecipient(d); }}
              addressbook={addressbook}
              onSavedToBook={reloadBook}
              canSaveToBook={features.address_book !== false}
              requireContact={deliveryMode === "pickup_point"}
            />
            {streetWarning && deliveryMode === "address" && (
              <div className="bg-amber-50 border-2 border-amber-300 rounded-sm p-4 text-xs text-amber-950 space-y-2.5">
                <div className="font-bold flex items-center gap-1.5 text-sm text-amber-900">
                  <Warning size={18} weight="fill" className="text-amber-600" />
                  Verifica Indirizzo Destinatario
                </div>
                <p>{streetWarning.warning || "L'indirizzo inserito presenta una lieve difformità rispetto allo stradario ufficiale."}</p>
                {streetWarning.suggested_address && (
                  <div className="bg-white border border-amber-200 rounded-sm p-2.5 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      Indirizzo suggerito: <b>{streetWarning.suggested_address}</b> · {streetWarning.suggested_postal_code} {streetWarning.suggested_city}
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => {
                        setRecipient(r => ({
                          ...r,
                          address: streetWarning.suggested_address || r.address,
                          city: streetWarning.suggested_city || r.city,
                          postal_code: streetWarning.suggested_postal_code || r.postal_code,
                        }));
                        setStreetWarning(null);
                        setStep(2);
                      }}
                      className="bg-orange-600 hover:bg-orange-700 h-8 rounded-sm text-xs"
                    >
                      Usa indirizzo suggerito e prosegui
                    </Button>
                  </div>
                )}
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={() => { setStreetWarning(null); setStep(2); }}
                    className="underline font-semibold text-amber-800 hover:text-amber-950"
                  >
                    Mantieni comunque l&apos;indirizzo inserito e prosegui →
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
        {step === 2 && (
          <div className="space-y-6">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h2 className="text-2xl font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>Cosa stai spedendo?</h2>
              <div className="flex gap-2 flex-wrap">
                <button
                  type="button"
                  onClick={() => setHelperOpen(true)}
                  className="inline-flex items-center gap-1.5 text-xs font-bold bg-slate-100 hover:bg-orange-100 text-slate-800 px-3 py-1.5 rounded-sm"
                >
                  <Question size={15} weight="fill" className="text-orange-600" />
                  Non sei sicuro se è Merce o Documenti?
                </button>
                <button
                  type="button"
                  onClick={() => setProhibitedOpen(true)}
                  className="inline-flex items-center gap-1.5 text-xs font-bold bg-red-50 hover:bg-red-100 text-red-800 border border-red-200 px-3 py-1.5 rounded-sm"
                >
                  <ShieldWarning size={15} weight="fill" />
                  Articoli proibiti ({destCountry})
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <button
                type="button"
                onClick={() => handleCategoryChange("documents")}
                className={`text-left border-2 rounded-sm p-5 transition-all ${
                  isDocs ? "border-orange-600 bg-orange-50/40" : "border-slate-200 bg-white hover:border-slate-400"
                }`}
              >
                <div className="flex items-center gap-3">
                  <div className={`w-11 h-11 rounded-sm flex items-center justify-center ${isDocs ? "bg-orange-600 text-white" : "bg-slate-100 text-slate-700"}`}>
                    <FileText size={24} weight="fill" />
                  </div>
                  <div>
                    <div className="font-black text-lg" style={{ fontFamily: "Chivo" }}>Documenti</div>
                    <div className="text-xs text-slate-500 font-semibold">Nessuna dogana richiesta</div>
                  </div>
                </div>
                <p className="text-xs text-slate-600 mt-3 leading-relaxed">
                  Include ogni tipologia di documento cartaceo privo di valore commerciale (contratti, fatture, atti, disegni). Gli articoli aventi valore commerciale non possono essere considerati documenti.
                </p>
              </button>

              <button
                type="button"
                onClick={() => handleCategoryChange("goods")}
                className={`text-left border-2 rounded-sm p-5 transition-all ${
                  !isDocs ? "border-orange-600 bg-orange-50/40" : "border-slate-200 bg-white hover:border-slate-400"
                }`}
              >
                <div className="flex items-center gap-3">
                  <div className={`w-11 h-11 rounded-sm flex items-center justify-center ${!isDocs ? "bg-orange-600 text-white" : "bg-slate-100 text-slate-700"}`}>
                    <Cube size={24} weight="fill" />
                  </div>
                  <div>
                    <div className="font-black text-lg" style={{ fontFamily: "Chivo" }}>Merce / Colli</div>
                    <div className="text-xs text-slate-500 font-semibold">Pacchi, scatole e articoli commerciali</div>
                  </div>
                </div>
                <p className="text-xs text-slate-600 mt-3 leading-relaxed">
                  Include qualsiasi merce, campione o oggetto con valore commerciale. Nel caso di spedizione fuori dall&apos;Unione Europea, le merci saranno soggette a controllo doganale.
                </p>
              </button>
            </div>

            {isDocs && (
              <div className="bg-slate-50 border border-slate-200 rounded-sm p-4 space-y-3">
                <div>
                  <Label className="label-caps">Tipologia Documento*</Label>
                  <Select
                    value={docSubType}
                    onValueChange={(v) => {
                      setDocSubType(v);
                      setGoods(v);
                    }}
                  >
                    <SelectTrigger className="mt-1.5 rounded-sm h-10 bg-white"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {DOCUMENT_TYPES.map((dt) => (
                        <SelectItem key={dt} value={dt}>{dt}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-sm px-3 py-2">
                  <b>Oggetto non in lista o con valore commerciale?</b> Seleziona <b>Merce / Colli</b> qui sopra per evitare blocchi doganali.
                </div>
              </div>
            )}

            <div className="space-y-3 border-t border-slate-200 pt-4">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <Label className="label-caps text-orange-600">Seleziona Imballaggio</Label>
                <button
                  type="button"
                  onClick={() => { setNewPkgName(""); setNewPkgDefault(true); setSavePkgOpen(true); }}
                  className="inline-flex items-center gap-1 text-xs font-bold text-orange-700 bg-orange-50 hover:bg-orange-100 border border-orange-200 px-3 py-1.5 rounded-sm"
                >
                  <FloppyDisk size={14} weight="fill" /> Salva questo imballo in &quot;I miei pacchi&quot;
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                {PACKAGING_PRESETS.filter(p => (isDocs ? true : p.id !== "busta_documenti")).map((preset) => {
                  const active = parcelType === preset.id;
                  return (
                    <button
                      type="button"
                      key={preset.id}
                      onClick={() => handleSelectPackagingPreset(preset)}
                      className={`text-left border rounded-sm p-3.5 transition-all ${
                        active ? "border-orange-600 bg-orange-50/50 border-l-[3px]" : "border-slate-200 bg-white hover:border-slate-400"
                      }`}
                    >
                      <div className="font-bold text-sm text-slate-900">{preset.name}</div>
                      <div className="text-xs text-slate-500 mt-0.5">{preset.subtitle}</div>
                    </button>
                  );
                })}
              </div>

              {savedParcels.length > 0 && !isDocs && (
                <div className="pt-1">
                  <div className="text-[11px] font-bold uppercase text-slate-500 mb-1.5">I miei pacchi salvati:</div>
                  <div className="flex flex-wrap gap-2">
                    {savedParcels.map(sp => (
                      <button
                        type="button"
                        key={sp.id}
                        onClick={() => {
                          setParcelType("pacco");
                          setParcels([{ length: sp.length, width: sp.width, height: sp.height, weight: sp.weight }]);
                        }}
                        className="text-xs bg-slate-100 hover:bg-orange-100 border border-slate-200 px-3 py-1.5 rounded-sm font-semibold"
                      >
                        {sp.name} · {sp.length}×{sp.width}×{sp.height} cm · {sp.weight} kg{sp.is_default && " ★"}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {parcels.map((p, i) => (
              <div key={i} className="border border-slate-200 rounded-sm p-4 bg-slate-50/50 relative">
                <div className="flex items-center justify-between mb-3">
                  <div className="label-caps">Collo #{i + 1} · {currentPreset.name}</div>
                  {parcels.length > 1 && (
                    <button type="button" onClick={() => setParcels(parcels.filter((_, x) => x !== i))} className="text-slate-500 hover:text-red-600">
                      <X size={16} />
                    </button>
                  )}
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {["length", "width", "height", "weight"].map((k) => {
                    const isDim = k !== "weight";
                    const disabled = isDim && currentPreset.fixedDims;
                    return (
                      <div key={k}>
                        <Label className="label-caps">
                          {{ length: "Lung. (cm)", width: "Larg. (cm)", height: "Prof. (cm)", weight: `Peso (kg)${currentPreset.maxWeight < 999 ? ` max ${currentPreset.maxWeight}` : ""}` }[k]}
                        </Label>
                        <Input
                          type="number"
                          min="0.1"
                          step="0.1"
                          disabled={disabled}
                          value={p[k]}
                          onChange={(e) => {
                            let val = Math.max(0, parseFloat(e.target.value) || 0);
                            if (k === "weight" && parcelType === "busta_documenti" && val > 0.5) {
                              toast.info("Oltre 0,5 kg l'imballaggio passa automaticamente a Busta Imbottita / Pak");
                              setParcelType("busta_imbottita");
                              const np = [...parcels];
                              np[i] = { length: 40, width: 30, height: 5, weight: val };
                              setParcels(np);
                              return;
                            }
                            if (k === "weight" && parcelType === "busta_imbottita" && val > 2.5) {
                              toast.info("Oltre 2,5 kg l'imballaggio passa automaticamente a Pacco Personalizzato");
                              setParcelType("pacco");
                            }
                            const np = [...parcels];
                            np[i] = { ...np[i], [k]: val };
                            setParcels(np);
                          }}
                          className="mt-1.5 rounded-sm h-10 bg-white"
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}

            {parcelType !== "busta_documenti" && (
              <Button
                type="button"
                variant="outline"
                onClick={() => setParcels([...parcels, { ...parcels[0] }])}
                className="rounded-sm"
              >
                <Plus size={16} className="mr-2" /> Aggiungi collo dello stesso tipo
              </Button>
            )}

            {!isDocs && (
              <div>
                <Label className="label-caps">
                  Descrizione merce {isExtraEu && <span className="text-orange-600">* (obbligatoria per dogana Extra-UE)</span>}
                </Label>
                <Textarea
                  value={goods}
                  onChange={(e) => setGoods(e.target.value)}
                  placeholder={isExtraEu ? "Es. Cotton T-Shirts / Electronic Components (descrizione dettagliata in inglese)" : "Descrizione contenuto del collo"}
                  className="mt-1.5 rounded-sm"
                  rows={3}
                />
                {isExtraEu && !goods.trim() && (
                  <div className="text-xs text-orange-600 font-semibold mt-1">Compila la descrizione della merce per poter proseguire.</div>
                )}
              </div>
            )}
          </div>
        )}

        {step === 3 && (
          <div className="space-y-6">
            <h2 className="text-2xl font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>Servizi Accessori &amp; Ritiro</h2>

            <div className="border-2 border-slate-200 rounded-sm p-5 space-y-4 bg-slate-50/50">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div className="label-caps text-slate-800 flex items-center gap-1.5">
                  <Truck size={16} weight="fill" className="text-orange-600" />
                  Ritiro Corriere presso il Mittente
                </div>
                {user?.auto_pickup_mode && user.auto_pickup_mode !== "manual" && (
                  <span className="text-[10px] font-bold bg-orange-100 text-orange-800 px-2 py-0.5 rounded-sm">
                    Regola Agenzia: {user.auto_pickup_mode === "always" ? "Ritiro automatico attivo" : "Ritiro automatico per mittente esterno"}
                  </span>
                )}
              </div>

              <label className="flex items-start gap-3 cursor-pointer">
                <Checkbox
                  checked={!!services.pickup_requested}
                  onCheckedChange={(v) => {
                    setPickupTouchedByUser(true);
                    setServices({
                      ...services,
                      pickup_requested: !!v,
                      pickup_date: services.pickup_date || getNextBusinessDay(),
                    });
                  }}
                  className="mt-1"
                />
                <div className="flex-1">
                  <div className="font-semibold text-sm">Richiedi ritiro a domicilio del corriere</div>
                  <div className="text-xs text-slate-500">
                    Include l&apos;eventuale costo di presa nel preventivo e prenota automaticamente il passaggio del corriere all&apos;emissione dell&apos;etichetta.
                  </div>
                </div>
              </label>

              {services.pickup_requested && (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-slate-200">
                  <div>
                    <Label className="label-caps">Data Ritiro*</Label>
                    <Input
                      type="date"
                      value={services.pickup_date || getNextBusinessDay()}
                      onChange={(e) => {
                        setPickupTouchedByUser(true);
                        setServices({ ...services, pickup_date: e.target.value });
                      }}
                      className="mt-1 rounded-sm h-10 bg-white"
                    />
                  </div>
                  <div>
                    <Label className="label-caps">Dalle ore</Label>
                    <Input
                      type="time"
                      value={services.pickup_ready_time || "10:00"}
                      onChange={(e) => {
                        setPickupTouchedByUser(true);
                        setServices({ ...services, pickup_ready_time: e.target.value });
                      }}
                      className="mt-1 rounded-sm h-10 bg-white"
                    />
                  </div>
                  <div>
                    <Label className="label-caps">Alle ore</Label>
                    <Input
                      type="time"
                      value={services.pickup_close_time || "18:00"}
                      onChange={(e) => {
                        setPickupTouchedByUser(true);
                        setServices({ ...services, pickup_close_time: e.target.value });
                      }}
                      className="mt-1 rounded-sm h-10 bg-white"
                    />
                  </div>
                  <div className="sm:col-span-3">
                    <Label className="label-caps">Note per l&apos;autista (opzionale)</Label>
                    <Input
                      value={services.pickup_remarks || ""}
                      onChange={(e) => {
                        setPickupTouchedByUser(true);
                        setServices({ ...services, pickup_remarks: e.target.value });
                      }}
                      placeholder="es. Citofonare magazzino / Piano terra"
                      className="mt-1 rounded-sm h-10 bg-white"
                    />
                  </div>
                </div>
              )}
            </div>

            <div className="border border-slate-200 rounded-sm p-5 space-y-4">
              <div className="label-caps text-orange-600">Servizi Accessori &amp; Supplementi</div>

              {enabledSurcharges.insurance !== false && !isDocs && (
                <label className="flex items-start gap-3 cursor-pointer">
                  <Checkbox checked={services.insurance} onCheckedChange={(v) => setServices({ ...services, insurance: !!v })} className="mt-1" />
                  <div className="flex-1">
                    <div className="font-semibold text-sm">Assicurazione Merce</div>
                    <div className="text-xs text-slate-500">Copertura assicurativa sul valore dichiarato del contenuto (condizioni specifiche visibili nel preventivo).</div>
                    {services.insurance && (
                      <div className="mt-2 max-w-xs">
                        <Label className="label-caps">Valore assicurato (€)*</Label>
                        <Input type="number" min="1" value={services.insurance_value} onChange={(e) => setServices({ ...services, insurance_value: Math.max(0, parseFloat(e.target.value) || 0) })} className="mt-1 rounded-sm h-10" />
                      </div>
                    )}
                  </div>
                </label>
              )}

              {enabledSurcharges.cod !== false && (
                <label className="flex items-start gap-3 cursor-pointer">
                  <Checkbox checked={services.cod} onCheckedChange={(v) => setServices({ ...services, cod: !!v })} className="mt-1" />
                  <div className="flex-1">
                    <div className="font-semibold text-sm">Contrassegno (COD)</div>
                    <div className="text-xs text-slate-500">Incasso alla consegna da parte del corriere (limiti e modalità indicati per singolo vettore in preventivo).</div>
                    {services.cod && (
                      <div className="mt-2 max-w-xs">
                        <Label className="label-caps">Importo da incassare (€)*</Label>
                        <Input type="number" min="1" step="0.01" value={services.cod_amount} onChange={(e) => setServices({ ...services, cod_amount: Math.max(0, parseFloat(e.target.value) || 0) })} className="mt-1 rounded-sm h-10" />
                      </div>
                    )}
                  </div>
                </label>
              )}

              {enabledSurcharges.saturday_delivery !== false && (
                <label className="flex items-start gap-3 cursor-pointer">
                  <Checkbox checked={services.saturday_delivery} onCheckedChange={(v) => setServices({ ...services, saturday_delivery: !!v })} className="mt-1" />
                  <div>
                    <div className="font-semibold text-sm">Consegna al Sabato</div>
                    <div className="text-xs text-slate-500">Richiede il tentativo di consegna nella giornata di sabato (ove disponibile).</div>
                  </div>
                </label>
              )}

              {enabledSurcharges.residential_delivery !== false && !pickupPoint && (
                <label className="flex items-start gap-3 cursor-pointer">
                  <Checkbox checked={services.residential_delivery} onCheckedChange={(v) => setServices({ ...services, residential_delivery: !!v })} className="mt-1" />
                  <div>
                    <div className="font-semibold text-sm">Consegna a Indirizzo Privato / Residenziale</div>
                    <div className="text-xs text-slate-500">Seleziona se il destinatario è un&apos;abitazione privata (evita addebiti postumi di rettifica).</div>
                  </div>
                </label>
              )}

              {enabledSurcharges.neutral_delivery !== false && (
                <label className="flex items-start gap-3 cursor-pointer">
                  <Checkbox checked={services.neutral_delivery} onCheckedChange={(v) => setServices({ ...services, neutral_delivery: !!v })} className="mt-1" />
                  <div>
                    <div className="font-semibold text-sm">Consegna Neutra</div>
                    <div className="text-xs text-slate-500">Nessun riferimento commerciale del mittente reale sulla bolla di consegna.</div>
                  </div>
                </label>
              )}
            </div>

            {isExtraEu ? (
              <div className="border-2 border-amber-300 bg-amber-50/40 rounded-sm p-5 space-y-4">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div>
                    <div className="label-caps text-amber-800">Documenti Doganali Obbligatori (Destinazione Extra-UE: {destCountry})</div>
                    <p className="text-xs text-slate-600 mt-0.5">Carica o genera i documenti in PDF: verranno trasmessi elettronicamente (Paperless ETD) ai corrieri che lo supportano.</p>
                  </div>
                  <Popover>
                    <PopoverTrigger asChild>
                      <button type="button" className="inline-flex items-center gap-1 text-xs font-bold bg-amber-100 hover:bg-amber-200 text-amber-900 px-3 py-1.5 rounded-sm shrink-0">
                        <Question size={16} weight="fill" /> Guida Dogana &amp; Codici
                      </button>
                    </PopoverTrigger>
                    <PopoverContent align="end" className="w-96 text-xs space-y-2.5 p-4 rounded-sm leading-relaxed">
                      <div className="font-bold text-slate-900 text-sm">Guida Dogana, Rese &amp; Codici</div>
                      <p><b>• DAP (Delivered At Place):</b> dazi e IVA d&apos;importazione sono pagati dal <b>destinatario</b> alla consegna.</p>
                      <p><b>• DDP (Delivered Duty Paid):</b> dazi e IVA d&apos;importazione sono addebitati al <b>mittente</b> (richiede abilitazione espressa).</p>
                      <p><b>• Fattura Proforma / Commerciale (Obbligatoria):</b> documento che dichiara contenuto, valore della merce, valuta, paese d&apos;origine e causale dell&apos;esportazione.</p>
                      <p><b>• Codice Doganale HS Code (6-10 cifre):</b> codice tariffario internazionale che identifica la tipologia di merce (es. <code>620342</code> abbigliamento cotone, <code>850440</code> alimentatori).</p>
                      <p><b>• Codice EORI:</b> codice doganale dell&apos;esportatore (in Italia <code>IT</code> + Partita IVA).</p>
                      <p><b>• DAE:</b> obbligatorio per spedizioni commerciali di valore superiore a <b>1.000 €</b>.</p>
                    </PopoverContent>
                  </Popover>
                </div>

                {/* Striscia compatta Controllore Tratte / Info Paese (Trade & Dogana) */}
                {hasCustomsTools && countryRule && (
                  <div className="bg-white border border-amber-300 rounded-sm overflow-hidden">
                    <div className="px-3.5 py-2.5 flex items-center justify-between gap-2 flex-wrap bg-amber-100/50">
                      <div className="flex items-center gap-2 text-xs text-slate-800 flex-wrap">
                        <Globe size={15} className="text-orange-600 shrink-0" />
                        <span className="font-bold">{countryRule.country_name}</span>
                        <span className="text-slate-500">·</span>
                        <span>Tax ID: <b>{countryRule.tax_id_label}</b></span>
                        <span className="text-slate-500">·</span>
                        <span>De Minimis: <b>€ {countryRule.de_minimis_eur}</b></span>
                      </div>
                      <button
                        type="button"
                        onClick={() => setCountryRuleExpanded((v) => !v)}
                        className="inline-flex items-center gap-1 text-xs font-bold text-orange-700 hover:text-orange-900 shrink-0"
                      >
                        Info Paese &amp; Corrieri {countryRuleExpanded ? <CaretUp size={13} /> : <CaretDown size={13} />}
                      </button>
                    </div>
                    {countryRuleExpanded && (
                      <div className="p-3.5 space-y-3 text-xs border-t border-amber-200">
                        <div className="text-slate-700">
                          <b>{countryRule.tax_id_label}:</b> {countryRule.tax_id_help}
                        </div>
                        {countryRule.general_alerts?.length > 0 && (
                          <ul className="list-disc pl-4 space-y-0.5 text-amber-950">
                            {countryRule.general_alerts.map((al, idx) => <li key={idx}>{al}</li>)}
                          </ul>
                        )}
                        {countryRule.carriers && (
                          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                            {Object.entries(countryRule.carriers).map(([cid, info]) => (
                              <div
                                key={cid}
                                className={`p-2 rounded-sm border ${
                                  info.status === "red"
                                    ? "bg-red-50 border-red-200 text-red-950"
                                    : info.status === "yellow"
                                    ? "bg-amber-50 border-amber-200 text-amber-950"
                                    : "bg-green-50 border-green-200 text-green-950"
                                }`}
                              >
                                <div className="font-bold uppercase flex items-center justify-between">
                                  <span>{cid === "tnt" ? "FedEx" : cid}</span>
                                  <span className="text-[10px]">
                                    Paperless: {info.paperless ? "SÌ" : "NO"} · DDP: {info.ddp_allowed ? "SÌ" : "NO"}
                                  </span>
                                </div>
                                <div className="text-[11px] mt-0.5 opacity-90">{info.note}</div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}

                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <Label className="label-caps">Termini di Resa Doganale (Incoterms)*</Label>
                    <Select value={customs.incoterms} onValueChange={(v) => setCustoms({ ...customs, incoterms: v })}>
                      <SelectTrigger className="mt-1 rounded-sm h-10 bg-white"><SelectValue /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="DAP">DAP — Dazi e oneri doganali a carico del Destinatario</SelectItem>
                        {allowDdp && <SelectItem value="DDP">DDP — Dazi e oneri doganali a carico del Mittente</SelectItem>}
                      </SelectContent>
                    </Select>
                    {!allowDdp && (
                      <div className="text-[11px] text-slate-500 mt-1">Resa DDP disabilitata di default: per spedire in DDP richiedi l&apos;abilitazione all&apos;amministratore.</div>
                    )}
                  </div>

                  {/* Fattura Proforma + Generatore SpedPortal */}
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <Label className="label-caps">Fattura Proforma / Commerciale (PDF)*</Label>
                      {hasCustomsTools && (
                        <button
                          type="button"
                          onClick={openProformaModal}
                          className="inline-flex items-center gap-1 text-[11px] font-bold text-orange-700 hover:text-orange-900"
                        >
                          <Sparkle size={12} weight="fill" /> + Genera con SpedPortal
                        </button>
                      )}
                    </div>
                    <label className="mt-1 flex items-center justify-between gap-2 border border-slate-300 bg-white hover:bg-slate-50 rounded-sm h-10 px-3 cursor-pointer text-xs">
                      <span className="truncate font-medium text-slate-700">
                        {customs.proforma_name || "Carica PDF Proforma / Commerciale…"}
                      </span>
                      <UploadSimple size={16} className="text-orange-600 shrink-0" />
                      <input type="file" accept=".pdf,application/pdf" onChange={(e) => handlePdfUpload("proforma", e.target.files?.[0])} className="hidden" />
                    </label>
                    {customs.dual_use_name && (
                      <div className="mt-1 text-[11px] text-green-700 font-semibold flex items-center gap-1">
                        <FilePdf size={13} /> Dual Use allegata: {customs.dual_use_name}
                      </div>
                    )}
                  </div>

                  <div>
                    <Label className="label-caps">DAE (PDF — Obbligatorio oltre € 1.000)</Label>
                    <label className="mt-1 flex items-center justify-between gap-2 border border-slate-300 bg-white hover:bg-slate-50 rounded-sm h-10 px-3 cursor-pointer text-xs">
                      <span className="truncate font-medium text-slate-700">
                        {customs.dae_name || "Carica PDF DAE (se previsto)…"}
                      </span>
                      <UploadSimple size={16} className="text-orange-600 shrink-0" />
                      <input type="file" accept=".pdf,application/pdf" onChange={(e) => handlePdfUpload("dae", e.target.files?.[0])} className="hidden" />
                    </label>
                  </div>

                  <div>
                    <Label className="label-caps">Valore Doganale Dichiarato*</Label>
                    <div className="flex gap-2 mt-1">
                      <Select value={customs.customs_currency} onValueChange={(v) => setCustoms({ ...customs, customs_currency: v })}>
                        <SelectTrigger className="w-28 rounded-sm h-10 bg-white text-xs font-bold"><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="EUR">EUR (€)</SelectItem>
                          <SelectItem value="USD">USD ($)</SelectItem>
                          <SelectItem value="GBP">GBP (£)</SelectItem>
                          <SelectItem value="CHF">CHF</SelectItem>
                        </SelectContent>
                      </Select>
                      <Input
                        type="number"
                        min="0.01"
                        step="0.01"
                        placeholder="Inserisci valore merce"
                        value={customs.customs_value}
                        onChange={(e) => setCustoms({ ...customs, customs_value: e.target.value })}
                        className="rounded-sm h-10 bg-white flex-1"
                      />
                    </div>
                  </div>

                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <Label className="label-caps">
                        Codice Doganale HS Code
                        <FieldTooltip text="Codice tariffario internazionale a 6-10 cifre (es. 850440). Consigliato per velocizzare lo sdoganamento verso USA, UK e Svizzera." />
                      </Label>
                      {hasCustomsTools && (
                        <button
                          type="button"
                          onClick={openHsModal}
                          className="inline-flex items-center gap-1 text-[11px] font-bold text-orange-700 hover:text-orange-900"
                        >
                          <MagnifyingGlass size={12} /> Cerca HS
                        </button>
                      )}
                    </div>
                    <Input value={customs.hs_code} onChange={(e) => setCustoms({ ...customs, hs_code: e.target.value })} className="mt-1 rounded-sm h-10 bg-white" placeholder="es. 850440" />
                    {customs.hs_duty_percent !== null && customs.hs_duty_percent !== undefined && (
                      <div className="text-[11px] text-slate-600 mt-0.5">
                        Dazio medio stimato per HS: <b>{customs.hs_duty_percent}%</b>
                      </div>
                    )}
                  </div>

                  <div>
                    <Label className="label-caps">
                      Codice EORI Mittente
                      <FieldTooltip text="Codice doganale dell'esportatore (es. IT + Partita IVA). Obbligatorio per aziende B2B fuori UE; non necessario per privati." />
                    </Label>
                    <Input value={customs.eori_number} onChange={(e) => setCustoms({ ...customs, eori_number: e.target.value.toUpperCase() })} className="mt-1 rounded-sm h-10 bg-white" placeholder="es. IT12345678901" />
                  </div>

                  <div>
                    <Label className="label-caps">
                      {countryRule?.tax_id_label || "Tax ID / P.IVA Destinatario"}
                      {countryRule?.tax_id_help && <FieldTooltip text={countryRule.tax_id_help} />}
                    </Label>
                    <Input
                      value={customs.recipient_tax_id}
                      onChange={(e) => setCustoms({ ...customs, recipient_tax_id: e.target.value.toUpperCase() })}
                      className="mt-1 rounded-sm h-10 bg-white"
                      placeholder={countryRule?.tax_id_label ? `es. ${countryRule.tax_id_label}` : "opzionale / richiesto per BR, AR, TR"}
                    />
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-sm p-3">
                {isDocs
                  ? "Spedizione Documenti (privi di valore commerciale): nessun documento doganale richiesto."
                  : <>Destinazione <b>{destCountry}</b> (Italia / Unione Europea): nessun documento doganale richiesto.</>}
              </div>
            )}
          </div>
        )}

        {step === 4 && quotes && (
          <div className="space-y-5">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div>
                <h2 className="text-2xl font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>Preventivo</h2>
                <div className="text-sm text-slate-600">
                  Tipologia: <b>{isDocs ? "Documenti" : "Merce"}</b> · Macro-Zona: <b>{quotes.zone}</b> · Peso tassato: <b>{quotes.billed_weight} kg</b>
                  {services.pickup_requested && <span className="text-orange-700 font-semibold"> · Ritiro incluso ({services.pickup_date})</span>}
                </div>
              </div>
              {!showRfqPanel && !submittedRfq && (
                <div className="text-xs text-slate-500">Clicca sul servizio desiderato per selezionarlo</div>
              )}
            </div>

            {quotes.routing_meta?.summary && !showRfqPanel && !submittedRfq && (
              <div className="bg-orange-50/70 border border-orange-200 text-orange-950 rounded-sm px-3.5 py-2.5 text-xs flex items-center gap-2">
                <Sparkle size={15} weight="fill" className="text-orange-600 shrink-0" />
                <span>{quotes.routing_meta.summary}</span>
              </div>
            )}

            {quotes.warnings?.length > 0 && (
              <div className="bg-amber-50 border border-amber-300 text-amber-900 rounded-sm p-3 text-xs space-y-1">
                {quotes.warnings.map((w, idx) => <div key={idx}>• {w}</div>)}
              </div>
            )}

            {submittedRfq ? (
              <div className="bg-emerald-50 border-2 border-emerald-300 rounded-sm p-6 text-center space-y-4">
                <div className="w-14 h-14 mx-auto rounded-sm bg-emerald-100 flex items-center justify-center">
                  <CheckCircle size={30} weight="fill" className="text-emerald-600" />
                </div>
                <div className="space-y-1.5 max-w-lg mx-auto">
                  <div className="text-xl font-black text-emerald-950" style={{ fontFamily: "Chivo" }}>
                    Richiesta di Quotazione Inviata!
                  </div>
                  <div className="text-sm font-mono font-bold text-emerald-800">
                    Codice richiesta: {submittedRfq.code}
                  </div>
                  <p className="text-xs text-emerald-900 leading-relaxed">
                    La tua agenzia ha ricevuto tutti i dati della spedizione (indirizzi, colli, servizi{isExtraEu ? " e documenti doganali" : ""}). Appena l&apos;offerta sarà pronta riceverai un&apos;email e potrai accettarla con 1 clic dalla sezione <b>Quotazioni</b>.
                  </p>
                </div>
                <div className="flex items-center justify-center gap-2.5 flex-wrap pt-1">
                  <Button
                    type="button"
                    onClick={() => nav("/quotes-requests")}
                    className="bg-orange-600 hover:bg-orange-700 rounded-sm font-bold"
                  >
                    <FileText size={16} className="mr-1.5" /> Vai alle mie Quotazioni
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => nav("/dashboard")}
                    className="rounded-sm bg-white"
                  >
                    Torna alla Dashboard
                  </Button>
                </div>
              </div>
            ) : showRfqPanel ? (
              <div className="bg-rose-50/80 border-2 border-rose-300 rounded-sm p-6 space-y-4">
                <div className="flex flex-col items-center text-center space-y-2 max-w-xl mx-auto">
                  <div className="w-12 h-12 rounded-sm bg-rose-100 flex items-center justify-center">
                    <ShieldWarning size={26} weight="fill" className="text-rose-700" />
                  </div>
                  <div className="text-lg font-black text-rose-950" style={{ fontFamily: "Chivo" }}>
                    Quotazione dedicata richiesta
                  </div>
                  <p className="text-xs text-rose-900 leading-relaxed">
                    {quotes.routing_meta?.block_reason ||
                      "Nessun servizio automatico disponibile per il peso, le dimensioni o la tratta selezionati. Invia subito i dati già compilati alla tua agenzia per ricevere un'offerta dedicata."}
                  </p>
                </div>

                <div className="max-w-xl mx-auto bg-white border border-rose-200 rounded-sm p-4 space-y-2 text-left">
                  <Label className="label-caps text-slate-700">
                    Note aggiuntive per l&apos;agenzia (opzionale)
                  </Label>
                  <Textarea
                    rows={3}
                    value={rfqNotes}
                    onChange={(e) => setRfqNotes(e.target.value)}
                    placeholder="es. Merce su bancale 80x120, serve sponda idraulica, consegna tassativa entro venerdì…"
                    className="rounded-sm text-xs bg-white"
                  />
                  <div className="text-[11px] text-slate-500">
                    Tutti gli indirizzi, le misure dei colli, i servizi accessori{isExtraEu ? " e gli allegati doganali" : ""} verranno inclusi automaticamente nella richiesta.
                  </div>
                </div>

                <div className="flex items-center justify-center gap-2.5 flex-wrap pt-1">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setStep(2)}
                    className="rounded-sm bg-white"
                  >
                    <ArrowLeft size={15} className="mr-1.5" /> Modifica Colli / Servizi
                  </Button>
                  <Button
                    type="button"
                    disabled={submittingRfq}
                    onClick={submitRfqRequest}
                    className="bg-orange-600 hover:bg-orange-700 rounded-sm font-bold"
                  >
                    <PaperPlaneTilt size={15} weight="fill" className="mr-1.5" />
                    {submittingRfq ? "Invio richiesta…" : "Invia Richiesta Quotazione all'Agenzia"}
                  </Button>
                </div>
              </div>
            ) : (
              <>
                {quotes.quotes.length === 0 && (quotes.alternative_quotes || []).length === 0 && (
                  <div className="text-sm text-slate-500 bg-slate-50 border border-slate-200 rounded-sm p-6 text-center">
                    Nessun servizio disponibile per questa tratta o per le dimensioni/peso inseriti.
                  </div>
                )}

                {quotes.quotes.length > 0 && (
                  <div className="space-y-3">
                    {quotes.quotes.map((q, i) => renderQuoteCard(q, i, false))}
                  </div>
                )}

                {quotes.quotes.length === 0 && (quotes.alternative_quotes || []).length > 0 && (
                  <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded-sm p-3.5 text-xs">
                    Nessun corriere supporta tutti i supplementi selezionati su questa tratta. Puoi comunque scegliere una delle alternative standard qui sotto.
                  </div>
                )}

                {(quotes.alternative_quotes || []).length > 0 && (
                  <div className="space-y-3 pt-4 border-t border-slate-200">
                    <div>
                      <div className="label-caps text-slate-700">
                        Altre opzioni disponibili (senza {quotes.missing_surcharge_labels?.join(", ") || "supplemento opzionale"})
                      </div>
                      <p className="text-xs text-slate-500 mt-0.5">
                        Questi servizi coprono la tratta ma non includono il supplemento richiesto. Selezionandone uno, la spedizione verrà emessa senza quel servizio accessorio.
                      </p>
                    </div>
                    {quotes.alternative_quotes.map((q, i) => renderQuoteCard(q, i, true))}
                  </div>
                )}

                {isInstantBilling && chosen && (
                  <div className="bg-blue-50 border border-blue-200 rounded-sm p-3.5 text-xs text-blue-900">
                    <b>Modalità Pagamento Istantaneo:</b> cliccando su <b>Procedi al Pagamento</b> verrai reindirizzato al checkout sicuro (Carta / PayPal). La lettera di vettura e la fattura saranno emesse immediatamente alla conferma del pagamento.
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {step === 5 && created && (
          <div className="space-y-6 text-center py-6">
            <div className="w-16 h-16 mx-auto rounded-sm bg-green-100 flex items-center justify-center"><CheckCircle size={32} weight="fill" className="text-green-600" /></div>
            <div>
              <h2 className="text-3xl font-black tracking-tight" style={{ fontFamily: "Chivo" }}>Spedizione creata!</h2>
              <p className="text-slate-600 mt-1">Tracking: <span className="font-mono font-bold">{created.tracking_number}</span></p>
              <p className="text-slate-600">Corriere: <b>{created.carrier_name}</b> · <b>€ {created.price.toFixed(2)}</b></p>
              {created.pickup?.status === "scheduled" && (
                <p className="text-xs text-green-700 font-bold mt-1">
                  Ritiro prenotato per il {created.pickup.scheduled_date} ({created.pickup.ready_time}–{created.pickup.close_time}) · Cod. {created.pickup.confirmation_code}
                </p>
              )}
            </div>

            {storeOrder && (
              <div className="max-w-xl mx-auto text-left border border-purple-200 bg-purple-50 text-purple-950 rounded-sm p-4 text-xs flex items-start gap-2.5">
                <Storefront size={18} weight="fill" className="text-purple-700 shrink-0 mt-0.5" />
                <div>
                  <b>Ordine {STORE_SOURCE_LABELS[storeOrder.source] || storeOrder.source} #{storeOrder.external_order_id} marcato come spedito.</b>{" "}
                  {storeOrder.source === "woocommerce" && (
                    <span>Il codice di tracciamento è stato inviato a WooCommerce (verifica lo stato di sincronizzazione in Ordini Store).</span>
                  )}
                  {storeOrder.source === "amazon" && (
                    <span>È ora pronto per l&apos;esportazione nel file di conferma spedizioni Amazon (VTR) dalla pagina Ordini Store.</span>
                  )}
                  {storeOrder.source === "excel" && (
                    <span>Il tracking è stato associato alla riga importata in Ordini Store.</span>
                  )}
                </div>
              </div>
            )}

            {created.customs?.required && (
              <div className={`max-w-xl mx-auto text-left border rounded-sm p-4 text-xs ${created.customs?.paperless_ok ? "bg-green-50 border-green-200 text-green-900" : "bg-amber-50 border-amber-300 text-amber-900"}`}>
                {created.customs?.paperless_ok ? (
                  <div>
                    <b>Dogana Elettronica (Paperless ETD) attiva:</b> i documenti PDF sono stati trasmessi elettronicamente al corriere e salvati nel dettaglio spedizione.
                  </div>
                ) : (
                  <div>
                    <b>Attenzione — Documentazione Cartacea Richiesta:</b> per questa destinazione o corriere l&apos;invio doganale elettronico (Paperless) non è disponibile. Nonostante il caricamento dei file, è <b>obbligatorio stampare e allegare fisicamente 3 copie della Fattura Proforma/Commerciale (e DAE/Dual Use se presenti)</b> nella busta portadocumenti sul collo.
                  </div>
                )}
              </div>
            )}

            <div className="flex gap-3 justify-center flex-wrap">
              <Button onClick={downloadLabel} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-11"><Printer size={16} className="mr-2" /> Stampa Etichetta</Button>
              {storeOrder && (
                <Button variant="outline" onClick={() => nav("/store-orders")} className="rounded-sm h-11 border-purple-300 text-purple-900 hover:bg-purple-50">
                  <Storefront size={16} className="mr-2" /> Torna a Ordini Store
                </Button>
              )}
              <Button variant="outline" onClick={() => nav("/shipments")} className="rounded-sm h-11">Vai a Spedizioni</Button>
            </div>
          </div>
        )}
      </div>

      {step < 5 && !submittedRfq && (
        <div className="flex justify-between">
          <Button variant="outline" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0} className="rounded-sm"><ArrowLeft size={16} className="mr-2" /> Indietro</Button>
          {step < 3 && (
            <Button disabled={!canNext() || validatingStep} onClick={handleNextStep} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
              {validatingStep ? "Verifica indirizzo…" : <>Avanti <ArrowRight size={16} className="ml-2" /></>}
            </Button>
          )}
          {step === 3 && <Button disabled={loading} onClick={fetchQuotes} className="bg-orange-600 hover:bg-orange-700 rounded-sm">{loading ? "Calcolo…" : "Calcola tariffe"} <ArrowRight size={16} className="ml-2" /></Button>}
          {step === 4 && !showRfqPanel && (
            <Button disabled={!chosen || loading} onClick={confirm} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
              {isInstantBilling ? (
                <>
                  <CreditCard size={16} className="mr-2" weight="fill" />
                  {loading ? "Apertura pagamento…" : `Procedi al Pagamento (€ ${chosen ? chosen.price.toFixed(2) : "0.00"})`}
                </>
              ) : (
                <>
                  <Package size={16} className="mr-2" weight="fill" />
                  {loading ? "Creazione…" : "Conferma & Crea"}
                </>
              )}
            </Button>
          )}
        </div>
      )}

      {/* Modale Ricerca HS Code */}
      <Dialog open={hsModalOpen} onOpenChange={setHsModalOpen}>
        <DialogContent className="max-w-xl rounded-sm max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Cerca Codice Doganale (HS Code)</DialogTitle>
          </DialogHeader>
          <div className="space-y-3 text-xs">
            <div className="flex gap-2">
              <Input
                value={hsQuery}
                onChange={(e) => setHsQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && runHsSearch(hsQuery)}
                placeholder="es. maglietta, scarpe, bulloni, vino..."
                className="h-10 rounded-sm"
              />
              <Button onClick={() => runHsSearch(hsQuery)} disabled={hsLoading} className="bg-slate-900 hover:bg-slate-800 rounded-sm h-10">
                Cerca
              </Button>
            </div>
            <div className="divide-y divide-slate-100 border border-slate-200 rounded-sm max-h-80 overflow-y-auto">
              {hsResults.length === 0 ? (
                <div className="p-4 text-center text-slate-500">Nessun codice HS trovato.</div>
              ) : (
                hsResults.map((item) => (
                  <button
                    type="button"
                    key={item.hs}
                    onClick={() => selectHsItem(item)}
                    className="w-full text-left p-3 hover:bg-orange-50 flex items-center justify-between gap-2"
                  >
                    <div>
                      <div className="font-bold text-slate-900">
                        <span className="font-mono text-orange-700 mr-2">{item.hs}</span>
                        {item.category}
                      </div>
                      <div className="text-slate-600">{item.desc}</div>
                    </div>
                    <span className="text-[11px] font-mono font-bold bg-slate-100 px-2 py-0.5 rounded-sm shrink-0">
                      Dazio ~{item.duty_pct}%
                    </span>
                  </button>
                ))
              )}
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Modale Generatore Proforma & Dual Use integrato */}
      <Dialog open={proformaModalOpen} onOpenChange={setProformaModalOpen}>
        <DialogContent className="max-w-3xl rounded-sm max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Genera Fattura Proforma &amp; Dual Use (Paperless)</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-xs">
            <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 grid grid-cols-1 sm:grid-cols-2 gap-2">
              <div><span className="label-caps">Mittente:</span> <b>{sender.company_name}</b> — {sender.city} ({sender.country})</div>
              <div><span className="label-caps">Destinatario:</span> <b>{recipient.company_name}</b> — {recipient.city} ({destCountry})</div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <Label className="label-caps">Tipo Documento</Label>
                <select
                  value={proformaForm.doc_type}
                  onChange={(e) => setProformaForm({ ...proformaForm, doc_type: e.target.value })}
                  className="w-full h-9 mt-1 border border-slate-300 rounded-sm px-2 bg-white"
                >
                  <option value="PROFORMA INVOICE">Proforma Invoice</option>
                  <option value="COMMERCIAL INVOICE">Commercial Invoice</option>
                </select>
              </div>
              <div>
                <Label className="label-caps">Numero Documento</Label>
                <Input
                  value={proformaForm.invoice_number}
                  onChange={(e) => setProformaForm({ ...proformaForm, invoice_number: e.target.value })}
                  className="mt-1 h-9 rounded-sm font-mono"
                />
              </div>
              <div>
                <Label className="label-caps">Causale Export</Label>
                <select
                  value={proformaForm.export_reason}
                  onChange={(e) => setProformaForm({ ...proformaForm, export_reason: e.target.value })}
                  className="w-full h-9 mt-1 border border-slate-300 rounded-sm px-2 bg-white"
                >
                  <option value="Commercial Sale">Commercial Sale (Vendita)</option>
                  <option value="Sample">Sample (Campionario)</option>
                  <option value="Gift">Gift (Omaggio)</option>
                  <option value="Return / Repair">Return / Repair (Reso / Riparazione)</option>
                </select>
              </div>
            </div>

            <div className="border border-slate-200 rounded-sm overflow-hidden">
              <div className="bg-slate-50 px-3 py-2 border-b border-slate-200 flex items-center justify-between">
                <span className="label-caps text-slate-800">Righe Merce ({customs.customs_currency || "EUR"})</span>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setProformaForm((f) => ({
                    ...f,
                    items: [...f.items, { description: "", hs_code: customs.hs_code || "", origin_country: "IT", quantity: 1, unit_weight_kg: 1, unit_value: 0 }],
                  }))}
                  className="h-7 text-[11px] rounded-sm"
                >
                  <Plus size={12} className="mr-1" /> Aggiungi Riga
                </Button>
              </div>
              <div className="p-3 space-y-2">
                {proformaForm.items.map((it, idx) => (
                  <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                    <div className="col-span-4">
                      <Input
                        placeholder="Descrizione articolo"
                        value={it.description}
                        onChange={(e) => {
                          const next = [...proformaForm.items];
                          next[idx] = { ...next[idx], description: e.target.value };
                          setProformaForm({ ...proformaForm, items: next });
                        }}
                        className="h-8 rounded-sm"
                      />
                    </div>
                    <div className="col-span-2">
                      <Input
                        placeholder="HS Code"
                        value={it.hs_code}
                        onChange={(e) => {
                          const next = [...proformaForm.items];
                          next[idx] = { ...next[idx], hs_code: e.target.value };
                          setProformaForm({ ...proformaForm, items: next });
                        }}
                        className="h-8 rounded-sm font-mono"
                      />
                    </div>
                    <div className="col-span-1">
                      <Input
                        maxLength={2}
                        placeholder="IT"
                        value={it.origin_country}
                        onChange={(e) => {
                          const next = [...proformaForm.items];
                          next[idx] = { ...next[idx], origin_country: e.target.value.toUpperCase() };
                          setProformaForm({ ...proformaForm, items: next });
                        }}
                        className="h-8 rounded-sm font-mono"
                      />
                    </div>
                    <div className="col-span-1">
                      <Input
                        type="number"
                        min="1"
                        value={it.quantity}
                        onChange={(e) => {
                          const next = [...proformaForm.items];
                          next[idx] = { ...next[idx], quantity: parseInt(e.target.value, 10) || 1 };
                          setProformaForm({ ...proformaForm, items: next });
                        }}
                        className="h-8 rounded-sm font-mono"
                      />
                    </div>
                    <div className="col-span-2">
                      <Input
                        type="number"
                        min="0.01"
                        step="0.01"
                        placeholder="Kg cad."
                        value={it.unit_weight_kg}
                        onChange={(e) => {
                          const next = [...proformaForm.items];
                          next[idx] = { ...next[idx], unit_weight_kg: parseFloat(e.target.value) || 0 };
                          setProformaForm({ ...proformaForm, items: next });
                        }}
                        className="h-8 rounded-sm font-mono"
                      />
                    </div>
                    <div className="col-span-2 flex items-center gap-1">
                      <Input
                        type="number"
                        min="0"
                        step="0.01"
                        placeholder="Valore"
                        value={it.unit_value}
                        onChange={(e) => {
                          const next = [...proformaForm.items];
                          next[idx] = { ...next[idx], unit_value: parseFloat(e.target.value) || 0 };
                          setProformaForm({ ...proformaForm, items: next });
                        }}
                        className="h-8 rounded-sm font-mono"
                      />
                      {proformaForm.items.length > 1 && (
                        <button
                          type="button"
                          onClick={() => setProformaForm((f) => ({ ...f, items: f.items.filter((_, i) => i !== idx) }))}
                          className="text-slate-400 hover:text-red-600"
                        >
                          <X size={14} />
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <label className="flex items-center gap-2 cursor-pointer bg-amber-50 border border-amber-200 rounded-sm p-3">
              <Checkbox checked={includeDualUse} onCheckedChange={(v) => setIncludeDualUse(!!v)} />
              <span className="font-semibold text-amber-950">
                Genera e allega automaticamente anche la Dichiarazione di Libera Esportazione / Dual Use PDF
              </span>
            </label>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <Button variant="outline" onClick={() => setProformaModalOpen(false)} className="rounded-sm">
                Annulla
              </Button>
              <Button onClick={generateAndAttachDocs} disabled={generatingDocs} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                <Sparkle size={15} className="mr-1.5" weight="fill" />
                {generatingDocs ? "Generazione PDF…" : "Genera & Allega alla Spedizione"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Modale Locator Punti di Ritiro */}
      <PickupPointModal
        open={locatorOpen}
        onOpenChange={setLocatorOpen}
        initialAddress={recipient}
        onSelect={(pt) => {
          setPickupPoint(pt);
          setDeliveryMode("pickup_point");
          setRecipient((prev) => ({
            ...prev,
            postal_code: prev.postal_code || pt.postal_code,
            city: prev.city || pt.city,
            province: prev.province || pt.province,
            country: prev.country || pt.country,
            address: prev.address || pt.address,
          }));
          toast.success(`Punto di ritiro selezionato: ${pt.name}`);
        }}
      />

      {/* Dialog Helper: Documenti vs Merce */}
      <Dialog open={helperOpen} onOpenChange={setHelperOpen}>
        <DialogContent className="max-w-2xl rounded-sm max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Guida: Documento o Merce?</DialogTitle>
          </DialogHeader>
          <div className="space-y-3 text-xs">
            <p className="text-slate-600">
              Consulta la tabella per identificare correttamente il contenuto ed evitare ritardi o sanzioni doganali:
            </p>
            <div className="border border-slate-200 rounded-sm overflow-hidden">
              <table className="w-full text-left">
                <thead className="bg-slate-50 border-b border-slate-200">
                  <tr>
                    <th className="p-2.5">Tipologia Contenuto</th>
                    <th className="p-2.5">Categoria</th>
                    <th className="p-2.5">Osservazioni</th>
                  </tr>
                </thead>
                <tbody>
                  {DOC_OR_GOODS_GUIDE.map((row, idx) => (
                    <tr key={idx} className="border-t border-slate-100">
                      <td className="p-2.5 font-semibold text-slate-900">{row.item}</td>
                      <td className="p-2.5 whitespace-nowrap">
                        <span className={`px-2 py-0.5 rounded-sm font-bold ${row.type === "Documenti" ? "bg-blue-100 text-blue-800" : "bg-orange-100 text-orange-800"}`}>
                          {row.type}
                        </span>
                      </td>
                      <td className="p-2.5 text-slate-600">{row.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Dialog Articoli Proibiti */}
      <Dialog open={prohibitedOpen} onOpenChange={setProhibitedOpen}>
        <DialogContent className="max-w-lg rounded-sm max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Articoli Proibiti · Destinazione {destCountry}</DialogTitle>
          </DialogHeader>
          <div className="space-y-3 text-xs">
            <p className="text-slate-600">
              I seguenti articoli sono vietati o soggetti a restrizioni severe per il trasporto aereo/stradale verso <b>{destCountry}</b>:
            </p>
            <ul className="space-y-1.5 bg-red-50/60 border border-red-200 rounded-sm p-3.5 text-red-950">
              {prohibitedList.map((item, idx) => (
                <li key={idx}>• {item}</li>
              ))}
            </ul>
          </div>
        </DialogContent>
      </Dialog>

      {/* Dialog Salva Imballaggio in I miei pacchi */}
      <Dialog open={savePkgOpen} onOpenChange={setSavePkgOpen}>
        <DialogContent className="max-w-md rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Salva Imballaggio Preferito</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-sm">
            <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 text-xs text-slate-600">
              Misure attuali: <b>{parcels[0]?.length}×{parcels[0]?.width}×{parcels[0]?.height} cm</b> · Peso: <b>{parcels[0]?.weight} kg</b>
            </div>
            <div>
              <Label className="label-caps">Nome Imballaggio*</Label>
              <Input
                value={newPkgName}
                onChange={(e) => setNewPkgName(e.target.value)}
                placeholder="es. Scatola Standard 30x20x15"
                className="mt-1 rounded-sm h-10"
              />
            </div>
            <label className="flex items-center gap-2 cursor-pointer text-xs font-semibold">
              <Checkbox checked={newPkgDefault} onCheckedChange={(v) => setNewPkgDefault(!!v)} />
              <span>Imposta come predefinito per le prossime spedizioni</span>
            </label>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setSavePkgOpen(false)} className="rounded-sm">Annulla</Button>
              <Button onClick={saveCurrentParcelToFavorites} disabled={savingPkg} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {savingPkg ? "Salvataggio…" : "Salva Imballaggio"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function FieldTooltip({ text }) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" className="inline-flex items-center text-slate-400 hover:text-orange-600 ml-1 align-middle" title="Info campo">
          <Question size={14} weight="fill" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-72 text-xs p-3 rounded-sm text-slate-700 leading-relaxed">
        {text}
      </PopoverContent>
    </Popover>
  );
}

function AddressForm({ title, data, setData, addressbook = [], onClient, onSavedToBook, canSaveToBook, requireContact = false }) {
  const [savingBook, setSavingBook] = useState(false);
  const [bookSearch, setBookSearch] = useState("");
  const [cityOptions, setCityOptions] = useState([]);

  const set = (k) => (e) => setData({ ...data, [k]: e.target.value });
  const cc = (data.country || "IT").toUpperCase();
  const showProvince = PROVINCE_COUNTRIES.has(cc);

  const filteredBook = useMemo(() => {
    const q = bookSearch.trim().toLowerCase();
    if (!q) return addressbook;
    return addressbook.filter(b =>
      (b.company_name || "").toLowerCase().includes(q) ||
      (b.label || "").toLowerCase().includes(q) ||
      (b.city || "").toLowerCase().includes(q) ||
      (b.postal_code || "").toLowerCase().includes(q) ||
      (b.reference || "").toLowerCase().includes(q)
    );
  }, [addressbook, bookSearch]);

  const pickFromBook = (b) => {
    setCityOptions([]);
    setData({
      company_name: b.company_name,
      address: b.address,
      postal_code: b.postal_code,
      city: b.city,
      province: b.province || "",
      country: b.country,
      reference: b.reference || "",
      email: b.email || "",
      phone: b.phone || "",
    });
  };

  const saveCurrentToBook = async () => {
    if (!data.company_name || !data.address || !data.postal_code || !data.city) {
      toast.error("Compila almeno Ragione Sociale, Indirizzo, CAP e Città prima di salvare in rubrica");
      return;
    }
    setSavingBook(true);
    try {
      await api.post("/addressbook", {
        label: data.city,
        company_name: data.company_name,
        address: data.address,
        postal_code: data.postal_code,
        city: data.city,
        province: data.province || "",
        country: cc,
        reference: data.reference || "",
        email: data.email || "",
        phone: data.phone || "",
      });
      toast.success("Indirizzo salvato in rubrica!");
      if (onSavedToBook) onSavedToBook();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio in rubrica");
    } finally {
      setSavingBook(false);
    }
  };

  const clearForm = () => {
    setCityOptions([]);
    setData({ ...emptyAddr });
  };

  const handleCountryChange = (newCountry) => {
    const up = newCountry.toUpperCase();
    setCityOptions([]);
    setData(d => ({
      ...d,
      country: up,
      postal_code: "",
      city: "",
      province: "",
    }));
  };

  const lookupCap = async (cap) => {
    const cleanCap = (cap || "").trim();
    if (!cleanCap) return;
    try {
      const r = await api.get(`/geo/lookup?country=${cc}&cap=${encodeURIComponent(cleanCap)}`);
      if (r.data.valid === false) {
        toast.error(`Il CAP "${cleanCap}" non è valido per ${cc}. Correggilo prima di proseguire.`);
        setCityOptions([]);
        setData(d => ({ ...d, city: "", province: "" }));
        return;
      }
      const list = r.data.cities || (r.data.city ? [r.data.city] : []);
      setCityOptions(list);
      setData(d => ({
        ...d,
        postal_code: r.data.cap || cleanCap,
        city: r.data.city || "",
        province: PROVINCE_COUNTRIES.has(cc) ? (r.data.province || "") : "",
      }));
    } catch {}
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <h2 className="text-2xl font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>{title}</h2>
        <div className="flex gap-2 flex-wrap">
          {onClient && (
            <button type="button" onClick={onClient} className="inline-flex items-center gap-1 px-3 h-9 bg-slate-100 hover:bg-slate-200 rounded-sm text-xs font-semibold">
              <User size={14} weight="fill" /> Il mio indirizzo
            </button>
          )}
          <Popover>
            <PopoverTrigger asChild>
              <button type="button" className="inline-flex items-center gap-1 px-3 h-9 bg-slate-100 hover:bg-slate-200 rounded-sm text-xs font-semibold">
                <AddressBook size={14} weight="fill" /> Rubrica ({addressbook.length})
              </button>
            </PopoverTrigger>
            <PopoverContent className="w-80 p-0 rounded-sm">
              <div className="p-2 border-b border-slate-200 bg-slate-50 flex items-center gap-1.5">
                <MagnifyingGlass size={14} className="text-slate-400 shrink-0" />
                <input
                  type="text"
                  value={bookSearch}
                  onChange={(e) => setBookSearch(e.target.value)}
                  placeholder="Cerca ragione sociale, città, CAP…"
                  className="w-full bg-transparent text-xs outline-none text-slate-800"
                />
                {bookSearch && (
                  <button type="button" onClick={() => setBookSearch("")} className="text-slate-400 hover:text-slate-700">
                    <X size={12} />
                  </button>
                )}
              </div>
              <div className="max-h-72 overflow-y-auto">
                {filteredBook.length === 0 && (
                  <div className="p-4 text-xs text-slate-500 text-center">
                    {addressbook.length === 0 ? "Rubrica vuota." : "Nessun risultato trovato."}
                  </div>
                )}
                {filteredBook.map(b => (
                  <button type="button" key={b.id} onClick={() => pickFromBook(b)} className="block w-full text-left p-3 border-b border-slate-100 hover:bg-orange-50 text-sm">
                    <div className="font-semibold">{b.company_name} {b.label && <span className="text-xs text-slate-400">({b.label})</span>}</div>
                    <div className="text-xs text-slate-500">{b.address} · {b.postal_code} {b.city} {b.province} {b.country}</div>
                  </button>
                ))}
              </div>
            </PopoverContent>
          </Popover>
          {canSaveToBook && (
            <button type="button" onClick={saveCurrentToBook} disabled={savingBook}
              className="inline-flex items-center gap-1 px-3 h-9 bg-orange-50 hover:bg-orange-100 text-orange-800 border border-orange-200 rounded-sm text-xs font-semibold">
              <FloppyDisk size={14} weight="fill" /> {savingBook ? "Salvataggio…" : "Salva in rubrica"}
            </button>
          )}
          <button type="button" onClick={clearForm}
            className="inline-flex items-center gap-1 px-3 h-9 bg-white hover:bg-red-50 text-slate-600 hover:text-red-700 border border-slate-200 rounded-sm text-xs font-semibold">
            <Eraser size={14} /> Svuota
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Field label="Ragione Sociale" required><Input value={data.company_name} onChange={set("company_name")} className="rounded-sm h-11" /></Field>
        <Field label="Riferimento (opzionale)"><Input value={data.reference} onChange={set("reference")} className="rounded-sm h-11" /></Field>
        <Field label="Indirizzo" required className="sm:col-span-2"><Input value={data.address} onChange={set("address")} className="rounded-sm h-11" /></Field>
        <Field label="Nazione" required>
          <div className="flex items-center gap-2">
            <CountryFlag code={cc} />
            <Select value={cc} onValueChange={handleCountryChange}>
              <SelectTrigger className="rounded-sm h-11 bg-white flex-1">
                <SelectValue placeholder="Seleziona nazione" />
              </SelectTrigger>
              <SelectContent className="max-h-72">
                {COUNTRIES.map(c => (
                  <SelectItem key={c.code} value={c.code}>
                    <span className="inline-flex items-center gap-2">
                      <CountryFlag code={c.code} />
                      <span>{c.name} ({c.code})</span>
                    </span>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </Field>
        <Field
          label="CAP / ZIP Code"
          required
          tooltip="Inserisci solo il codice postale numerico o alfanumerico della località (es. 20121 per Italia, 98052 per USA, D02 XY45 per Irlanda). Non inserire qui la sigla dello Stato."
        >
          <Input value={data.postal_code} onChange={set("postal_code")} onBlur={(e) => lookupCap(e.target.value)} className="rounded-sm h-11" placeholder={cc === "IE" ? "es. D02 XY45" : cc === "US" ? "es. 98052" : "es. 20121"} />
        </Field>
        <Field label="Città" required className={showProvince ? "" : "sm:col-span-2"}>
          <Input value={data.city} onChange={set("city")} className="rounded-sm h-11" />
          {cityOptions.length > 1 && (
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-slate-500">Località per questo CAP:</span>
              {cityOptions.map(cName => (
                <button
                  type="button"
                  key={cName}
                  onClick={() => setData(d => ({ ...d, city: cName }))}
                  className={`text-[11px] px-2 py-0.5 rounded-sm border font-semibold transition-colors ${
                    (data.city || "").toLowerCase() === cName.toLowerCase()
                      ? "bg-orange-600 text-white border-orange-600"
                      : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-orange-50"
                  }`}
                >
                  {cName}
                </button>
              ))}
            </div>
          )}
        </Field>
        {showProvince && (
          <Field
            label={cc === "IT" ? "Provincia (sigla 2 lettere)" : "Stato / Provincia (sigla 2 lettere)"}
            required={cc !== "IT"}
            tooltip="Obbligatorio per USA (es. WA per Washington, NY per New York, CA per California), Canada (es. ON), Australia (es. NSW) e consigliato per Italia (es. MI, RM)."
          >
            <Input value={data.province || ""} maxLength={2} onChange={(e) => setData({ ...data, province: e.target.value.toUpperCase() })} className="rounded-sm h-11" placeholder={cc === "IT" ? "MI" : "WA"} />
          </Field>
        )}
        <Field label={requireContact ? "Email (per avviso ritiro)" : "Email (opzionale)"} required={requireContact}>
          <Input type="email" value={data.email} onChange={set("email")} placeholder={requireContact ? "Obbligatoria per notifiche Locker" : ""} className="rounded-sm h-11" />
        </Field>
        <Field label={requireContact ? "Telefono cellulare (per SMS/PIN)" : "Telefono (opzionale)"} required={requireContact}>
          <Input value={data.phone} onChange={set("phone")} placeholder={requireContact ? "Obbligatorio per SMS/PIN ritiro" : ""} className="rounded-sm h-11" />
        </Field>
      </div>
    </div>
  );
}

function Field({ label, required, tooltip, className = "", children }) {
  return (
    <div className={className}>
      <Label className="label-caps">
        {label}
        {required && <span className="text-orange-600">*</span>}
        {tooltip && <FieldTooltip text={tooltip} />}
      </Label>
      <div className="mt-1.5">{children}</div>
    </div>
  );
}
