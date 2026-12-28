import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import SuperAdminCustoms from "@/pages/SuperAdminCustoms";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import {
  Buildings, Plus, Receipt, Gear, Key, CheckCircle,
  WarningCircle, ShieldCheck, Wallet, EnvelopeSimple, PaperPlaneTilt, DownloadSimple,
  Pulse, ArrowsClockwise, HardDrives, Globe, Envelope, Check, LockKey, Prohibit,
  Table, UploadSimple, Trash, MapPin, Crown, Calendar, BellRinging, ShieldWarning
} from "@phosphor-icons/react";

const MODULAR_PACKAGE_DEFS = [
  { key: "ship_core", name: "Ship Core · Spedizioni Dirette", defaultFee: 0, desc: "Creazione LdV, preventivi, rubrica, pacchi e manifest.", comingSoon: false },
  { key: "ecommerce_sync", name: "E-commerce & Marketplace · Ordini Store", defaultFee: 29, desc: "Coda Ordini da Spedire, import Excel/CSV massivo, WooCommerce e Amazon File Sync (richiede Ship Core).", comingSoon: false },
  { key: "track_alert", name: "Track & Alert · Control Tower", defaultFee: 39, desc: "Importazione spedizioni, tracking centralizzato, eccezioni e alert.", comingSoon: false },
  { key: "customs_tools", name: "Trade & Dogana Tools", defaultFee: 29, desc: "Validazione indirizzi, EORI/VIES, stima dazi, Proforma e Dual Use PDF.", comingSoon: false },
  { key: "agency_b2b", name: "Agency B2B2B · Rete Clienti", defaultFee: 59, desc: "Sub-clienti, listini margini, comunicazioni e fatturazione clienti (richiede Ship Core).", comingSoon: false },
  { key: "audit_invoices", name: "Audit & Fatture · Controllo Costi", defaultFee: 49, desc: "Riconciliazione fatture corrieri e conguagli automatici.", comingSoon: true },
  { key: "analytics_kpi", name: "Analytics & KPI · Reportistica", defaultFee: 19, desc: "Statistiche avanzate di vendita e marginalità.", comingSoon: true },
];

const FEATURE_KEYS = [
  ["parcels", "I miei pacchi (solo se Ship Core attivo)"],
  ["client_prepaid", "Prepagato Sub-Clienti (solo se Agency + Spedizioni Fine Mese)"],
];

const SURCHARGE_KEYS = [
  ["insurance", "Assicurazione"],
  ["cod", "Contrassegno (COD)"],
  ["saturday_delivery", "Consegna al Sabato"],
  ["neutral_delivery", "Consegna Neutra"],
  ["residential_delivery", "Indirizzo Privato / Residenziale"],
];

const ROUTE_DEFS = [
  { key: "domestic", label: "Italia (IT → IT)", area: "domestic" },
  { key: "europe_export", label: "Europa Export", area: "europe" },
  { key: "europe_import", label: "Europa Import", area: "europe" },
  { key: "europe_cross", label: "Europa Cross-Trade", area: "europe" },
  { key: "world_export", label: "Mondo Export", area: "world" },
  { key: "world_import", label: "Mondo Import", area: "world" },
  { key: "world_cross", label: "Mondo Cross-Trade", area: "world" },
];

const CARRIER_CAPS = {
  gls: { domestic: true },
  brt: { domestic: true, europe_export: true, europe_import: true, europe_cross: true },
  poste: { domestic: true, europe_export: true, world_export: true },
  dhl: { domestic: true, europe_export: true, europe_import: true, europe_cross: true, world_export: true, world_import: true, world_cross: true },
  ups: { domestic: true, europe_export: true, europe_import: true, europe_cross: true, world_export: true, world_import: true, world_cross: true },
  tnt: { domestic: true, europe_export: true, europe_import: true, europe_cross: true, world_export: true, world_import: true, world_cross: true },
};

const defaultDomesticOnlyRoutesFor = (cid) => {
  const caps = CARRIER_CAPS[cid] || {};
  return Object.fromEntries(
    ROUTE_DEFS.map((r) => [r.key, r.key === "domestic" && !!caps.domestic])
  );
};

const normalizeRoutesFor = (cid, raw) => {
  const caps = CARRIER_CAPS[cid] || {};
  if (!raw || typeof raw !== "object") return defaultDomesticOnlyRoutesFor(cid);
  return Object.fromEntries(ROUTE_DEFS.map((r) => [r.key, !!raw[r.key] && !!caps[r.key]]));
};

const CARRIERS = ["brt", "gls", "dhl", "ups", "tnt", "poste"];
const DOMESTIC_ONLY_CARRIERS = new Set(["gls"]);

const POLICY_OPTIONS = [
  { value: "admin_only", label: "Codice Admin (Master)" },
  { value: "reseller_only", label: "Codice Reseller (Proprio)" },
  { value: "disabled", label: "Disabilitato" },
];

const DEFAULT_GLS_RATE_CARD = {
  volumetric_kg_per_mc: 250,
  tiers: [
    { min_kg: 0, max_kg: 5, base_cost: 3.5, extra_cost: 0 },
    { min_kg: 5, max_kg: 7, base_cost: 3.9, extra_cost: 0 },
    { min_kg: 7, max_kg: 14, base_cost: 6.0, extra_cost: 0 },
    { min_kg: 14, max_kg: 25, base_cost: 7.0, extra_cost: 0 },
    { min_kg: 25, max_kg: 35, base_cost: 7.8, extra_cost: 0 },
    { min_kg: 35, max_kg: 55, base_cost: 12.0, extra_cost: 0 },
    { min_kg: 55, max_kg: 75, base_cost: 22.0, extra_cost: 0 },
    { min_kg: 75, max_kg: 100, base_cost: 24.0, extra_cost: 0 },
  ],
  over_max_per_kg: 0.24,
  fuel_percent: 6.0,
  cod_fixed: 2.0,
  cod_percent: 0.0,
  islands_surcharge: 17.0,
  sardinia_first_tier_override: 3.5,
  remote_area_fixed: 0.0,
  oversize_fixed: 5.0,
  pickup_fixed: 0.0,
  insurance_min: 0.0,
  insurance_percent: 0.0,
  residential_fixed: 0.0,
  saturday_fixed: 0.0,
  neutral_fixed: 0.0,
  limits: {
    max_parcel_weight_kg: 70,
    max_shipment_weight_kg: 500,
    max_side_cm: 200,
    max_sum_sides_cm: 300,
    allow_multicollo: true,
  },
};

const DEFAULT_BRT_RATE_CARD = {
  volumetric_kg_per_mc: 300,
  europe_volumetric_kg_per_mc: 200,
  tiers: [
    { min_kg: 0, max_kg: 3, base_cost: 4.2, extra_cost: 0 },
    { min_kg: 3, max_kg: 5, base_cost: 4.8, extra_cost: 0 },
    { min_kg: 5, max_kg: 10, base_cost: 5.9, extra_cost: 0 },
    { min_kg: 10, max_kg: 20, base_cost: 7.5, extra_cost: 0 },
    { min_kg: 20, max_kg: 30, base_cost: 9.2, extra_cost: 0 },
    { min_kg: 30, max_kg: 50, base_cost: 12.8, extra_cost: 0 },
    { min_kg: 50, max_kg: 75, base_cost: 18.5, extra_cost: 0 },
    { min_kg: 75, max_kg: 100, base_cost: 23.0, extra_cost: 0 },
  ],
  over_max_per_kg: 0.25,
  europe_tiers: [
    { min_kg: 0, max_kg: 3, base_cost: 11.5, extra_cost: 0 },
    { min_kg: 3, max_kg: 5, base_cost: 13.8, extra_cost: 0 },
    { min_kg: 5, max_kg: 10, base_cost: 17.5, extra_cost: 0 },
    { min_kg: 10, max_kg: 20, base_cost: 23.0, extra_cost: 0 },
    { min_kg: 20, max_kg: 30, base_cost: 29.5, extra_cost: 0 },
    { min_kg: 30, max_kg: 50, base_cost: 42.0, extra_cost: 0 },
  ],
  europe_over_max_per_kg: 0.85,
  fuel_percent: 8.0,
  cod_fixed: 3.0,
  cod_percent: 0.0,
  islands_surcharge: 14.0,
  remote_area_fixed: 4.5,
  pickup_fixed: 2.5,
  insurance_min: 3.0,
  insurance_percent: 0.5,
  residential_fixed: 1.8,
  saturday_fixed: 7.5,
  neutral_fixed: 1.5,
  limits: {
    max_parcel_weight_kg: 50,
    max_shipment_weight_kg: 500,
    max_side_cm: 180,
    max_sum_sides_cm: 300,
    dpd_max_parcel_weight_kg: 31.5,
    dpd_max_side_cm: 175,
    dpd_max_sum_sides_cm: 300,
    allow_multicollo: true,
  },
};

const DEFAULT_POSTE_RATE_CARD = {
  volumetric_kg_per_mc: 300,
  europe_volumetric_kg_per_mc: 200,
  tiers: [
    { min_kg: 0, max_kg: 2, base_cost: 4.5, extra_cost: 0 },
    { min_kg: 2, max_kg: 5, base_cost: 5.2, extra_cost: 0 },
    { min_kg: 5, max_kg: 10, base_cost: 6.4, extra_cost: 0 },
    { min_kg: 10, max_kg: 20, base_cost: 7.9, extra_cost: 0 },
    { min_kg: 20, max_kg: 30, base_cost: 9.8, extra_cost: 0 },
  ],
  express_surcharge_it: 1.6,
  over_max_per_kg: 0.35,
  europe_tiers: [
    { min_kg: 0, max_kg: 2, base_cost: 12.5, extra_cost: 0 },
    { min_kg: 2, max_kg: 5, base_cost: 15.8, extra_cost: 0 },
    { min_kg: 5, max_kg: 10, base_cost: 21.0, extra_cost: 0 },
    { min_kg: 10, max_kg: 20, base_cost: 29.5, extra_cost: 0 },
    { min_kg: 20, max_kg: 30, base_cost: 39.0, extra_cost: 0 },
  ],
  europe_over_max_per_kg: 1.1,
  world_tiers: [
    { min_kg: 0, max_kg: 2, base_cost: 22.0, extra_cost: 0 },
    { min_kg: 2, max_kg: 5, base_cost: 31.0, extra_cost: 0 },
    { min_kg: 5, max_kg: 10, base_cost: 46.0, extra_cost: 0 },
    { min_kg: 10, max_kg: 20, base_cost: 68.0, extra_cost: 0 },
    { min_kg: 20, max_kg: 30, base_cost: 92.0, extra_cost: 0 },
  ],
  world_over_max_per_kg: 2.5,
  fuel_percent: 5.0,
  cod_fixed: 3.5,
  cod_percent: 0.0,
  islands_surcharge: 6.5,
  oversize_fixed: 4.5,
  pickup_fixed: 2.0,
  insurance_min: 3.5,
  insurance_percent: 0.6,
  residential_fixed: 0.0,
  saturday_fixed: 6.0,
  neutral_fixed: 0.0,
  limits: {
    max_parcel_weight_kg: 30,
    intl_max_parcel_weight_kg: 70,
    max_side_cm: 150,
    max_sum_sides_cm: 225,
    intl_max_side_cm: 200,
    intl_max_sum_sides_cm: 330,
    pudo_max_weight_kg: 15,
    pudo_max_dimensions_cm: "36x37x56",
    allow_multicollo_it: true,
    allow_multicollo_intl: false,
  },
};

const normalizeRule = (raw, fallback = 5, fallbackSurcharge = 0, isDomesticOnly = false) => {
  if (typeof raw === "number") {
    return { mode: "flat", flat: raw, domestic: raw, europe: raw, world: raw, surcharge_percent: fallbackSurcharge };
  }
  if (raw && typeof raw === "object") {
    const flat = Number(raw.flat ?? fallback) || 0;
    const mode = isDomesticOnly ? "flat" : (raw.mode === "area" ? "area" : "flat");
    return {
      mode,
      flat,
      domestic: Number(raw.domestic ?? flat) || 0,
      europe: Number(raw.europe ?? flat) || 0,
      world: Number(raw.world ?? flat) || 0,
      surcharge_percent: Number(raw.surcharge_percent ?? fallbackSurcharge) || 0,
    };
  }
  return { mode: "flat", flat: fallback, domestic: fallback, europe: fallback, world: fallback, surcharge_percent: fallbackSurcharge };
};

const formatRuleShort = (rule, isDomesticOnly = false) => {
  if (!rule) return isDomesticOnly ? "Nolo IT +5% · Suppl +0%" : "Nolo +5% · Suppl +0%";
  const r = normalizeRule(rule, 5, 0, isDomesticOnly);
  const surch = r.surcharge_percent ?? 0;
  if (isDomesticOnly) {
    return `Nolo IT +${r.flat}% · Suppl +${surch}%`;
  }
  if (r.mode === "area") {
    return `Nolo IT +${r.domestic}% · UE +${r.europe}% · Mondo +${r.world}% · Suppl +${surch}%`;
  }
  return `Nolo +${r.flat}% · Suppl +${surch}%`;
};

const summarizeRoutes = (cid, routesObj) => {
  const r = normalizeRoutesFor(cid, routesObj);
  const parts = [];
  if (r.domestic) parts.push("IT");
  const eu = [];
  if (r.europe_export) eu.push("Exp");
  if (r.europe_import) eu.push("Imp");
  if (r.europe_cross) eu.push("Cross");
  if (eu.length) parts.push(`UE(${eu.join("/")})`);
  const wld = [];
  if (r.world_export) wld.push("Exp");
  if (r.world_import) wld.push("Imp");
  if (r.world_cross) wld.push("Cross");
  if (wld.length) parts.push(`Mondo(${wld.join("/")})`);
  return parts.length ? parts.join(" · ") : "Nessuna tratta";
};

const computeMonthlyFeeClient = (pkgs, pkgFees, discountPct) => {
  let gross = 0;
  MODULAR_PACKAGE_DEFS.forEach((p) => {
    if (p.comingSoon || !pkgs?.[p.key]) return;
    gross += Number(pkgFees?.[p.key] ?? p.defaultFee) || 0;
  });
  const disc = Math.max(0, Math.min(100, Number(discountPct) || 0));
  return Math.round(gross * (1 - disc / 100) * 100) / 100;
};

const defaultNextRenewalStr = () => {
  const d = new Date();
  const nxt = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1));
  return nxt.toISOString().slice(0, 10);
};

export default function SuperAdmin() {
  const { logout } = useAuth();
  const hostname = typeof window !== "undefined" ? window.location.hostname.toLowerCase() : "";
  const isDemoEnv = hostname.includes("demo");

  const [tab, setTab] = useState("resellers");
  const [resellers, setResellers] = useState([]);
  const [upgradeRequests, setUpgradeRequests] = useState([]);
  const [masterData, setMasterData] = useState({ schemas: {}, carriers: {} });
  const [masterDrafts, setMasterDrafts] = useState({});
  const [masterRules, setMasterRules] = useState({});
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(null);

  // Stato audit anti-frode spedizioni annullate
  const [auditRunning, setAuditRunning] = useState(false);
  const [auditResult, setAuditResult] = useState(null);

  const [glsCardOpen, setGlsCardOpen] = useState(false);
  const [glsCardDraft, setGlsCardDraft] = useState(DEFAULT_GLS_RATE_CARD);
  const [savingGlsCard, setSavingGlsCard] = useState(false);

  const [brtCardOpen, setBrtCardOpen] = useState(false);
  const [brtCardDraft, setBrtCardDraft] = useState(DEFAULT_BRT_RATE_CARD);
  const [savingBrtCard, setSavingBrtCard] = useState(false);

  const [posteCardOpen, setPosteCardOpen] = useState(false);
  const [posteCardDraft, setPosteCardDraft] = useState(DEFAULT_POSTE_RATE_CARD);
  const [savingPosteCard, setSavingPosteCard] = useState(false);

  const [currentPw, setCurrentPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [savingPw, setSavingPw] = useState(false);

  const [billing, setBilling] = useState(null);
  const [billingResellerId, setBillingResellerId] = useState(null);
  const [billingFrom, setBillingFrom] = useState("");
  const [billingTo, setBillingTo] = useState("");
  const [billingLoading, setBillingLoading] = useState(false);

  const [topupTarget, setTopupTarget] = useState(null);
  const [topupAmount, setTopupAmount] = useState("250");
  const [topupNote, setTopupNote] = useState("");

  const [superNotifEmail, setSuperNotifEmail] = useState("");
  const [testEmailTo, setTestEmailTo] = useState("");
  const [testingEmail, setTestingEmail] = useState(false);

  const [healthData, setHealthData] = useState(null);
  const [healthLoading, setHealthLoading] = useState(false);
  const [healthLastCheck, setHealthLastCheck] = useState(null);

  const buildInitialRoutesMap = () =>
    Object.fromEntries(CARRIERS.map((cid) => [cid, defaultDomesticOnlyRoutesFor(cid)]));

  const defaultPackagesMap = {
    ship_core: true,
    ecommerce_sync: false,
    track_alert: false,
    customs_tools: false,
    agency_b2b: false,
    audit_invoices: false,
    analytics_kpi: false,
  };

  const defaultPackageFeesMap = Object.fromEntries(
    MODULAR_PACKAGE_DEFS.map((p) => [p.key, p.defaultFee])
  );

  const empty = {
    company_name: "", admin_email: "", notification_email: "", admin_password: "",
    address: "", postal_code: "", city: "", province: "", country: "IT", phone: "",
    plan: "modular",
    packages: { ...defaultPackagesMap },
    package_fees: { ...defaultPackageFeesMap },
    bundle_discount_percent: 0,
    monthly_fee: 0,
    included_imports_limit: 500,
    extra_import_fee: 0.03,
    agency_max_subclients: 25,
    next_renewal_date: defaultNextRenewalStr(),
    cancellation_notice_days: 15,
    contract_notes: "",
    billing_type: "prepaid",
    subscription_billing_type: "instant",
    allow_ddp: false,
    features: { parcels: true, client_prepaid: false },
    enabled_surcharges: Object.fromEntries(SURCHARGE_KEYS.map(([k]) => [k, true])),
    carrier_policies: Object.fromEntries(CARRIERS.map(c => [c, "admin_only"])),
    carrier_routes: buildInitialRoutesMap(),
    admin_carrier_markups: {},
    fee_on_admin_codes: 0.25,
    per_shipment_fee: 0.15,
    active: true,
  };
  const [form, setForm] = useState(empty);

  const loadHealth = async () => {
    setHealthLoading(true);
    try {
      const resp = await api.get("/health/deep");
      setHealthData(resp.data);
      setHealthLastCheck(new Date().toLocaleTimeString());
    } catch {
      toast.error("Impossibile recuperare la diagnostica dei sistemi");
    } finally {
      setHealthLoading(false);
    }
  };

  const runCancelledAudit = async () => {
    setAuditRunning(true);
    try {
      const r = await api.post("/super/audit-cancelled-shipments");
      setAuditResult(r.data);
      if (r.data?.flagged > 0) {
        toast.warning(`Rilevate ${r.data.flagged} anomalie su ${r.data.checked} spedizioni annullate controllate!`);
      } else {
        toast.success(`Controllo completato: ${r.data?.checked || 0} spedizioni annullate verificate, nessuna anomalia.`);
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante la verifica delle spedizioni annullate");
    } finally {
      setAuditRunning(false);
    }
  };

  const load = () => {
    api.get("/super/resellers").then(r => setResellers(r.data));
    api.get("/super/subscription-requests").then(r => setUpgradeRequests(r.data || [])).catch(() => {});
    api.get("/super/settings").then(r => {
      const em = r.data?.notification_email || "";
      setSuperNotifEmail(em);
      if (!testEmailTo) setTestEmailTo(em);
    }).catch(() => {});
    api.get("/super/master-carriers").then(r => {
      setMasterData(r.data);
      const drafts = {};
      const rules = {};
      Object.keys(r.data.schemas || {}).forEach(cid => {
        drafts[cid] = { ...(r.data.carriers?.[cid]?.values || {}) };
        if (cid === "brt") {
          drafts[cid].autoconfirm = !!drafts[cid].autoconfirm;
          drafts[cid].service_scope = drafts[cid].service_scope || "both";
        }
        rules[cid] = normalizeRule(
          r.data.carriers?.[cid]?.default_markup_rule,
          r.data.carriers?.[cid]?.default_markup_percent ?? 5,
          0,
          DOMESTIC_ONLY_CARRIERS.has(cid)
        );
      });
      setMasterDrafts(drafts);
      setMasterRules(rules);
      if (r.data.carriers?.gls?.rate_card) {
        setGlsCardDraft({ ...DEFAULT_GLS_RATE_CARD, ...r.data.carriers.gls.rate_card });
      }
      if (r.data.carriers?.brt?.rate_card) {
        setBrtCardDraft({ ...DEFAULT_BRT_RATE_CARD, ...r.data.carriers.brt.rate_card });
      }
      if (r.data.carriers?.poste?.rate_card) {
        setPosteCardDraft({
          ...DEFAULT_POSTE_RATE_CARD,
          ...r.data.carriers.poste.rate_card,
          limits: {
            ...DEFAULT_POSTE_RATE_CARD.limits,
            ...(r.data.carriers.poste.rate_card.limits || {}),
          },
        });
      }
    });
  };

  useEffect(() => {
    load();
    loadHealth();
  }, []);

  const handleApproveUpgrade = async (reqId) => {
    try {
      await api.post(`/super/subscription-requests/${reqId}/approve`);
      toast.success("Richiesta approvata e moduli attivati!");
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore approvazione richiesta");
    }
  };

  const handleRejectUpgrade = async (reqId) => {
    try {
      await api.post(`/super/subscription-requests/${reqId}/reject`);
      toast.info("Richiesta rifiutata");
      load();
    } catch {
      toast.error("Errore rifiuto richiesta");
    }
  };

  const openGlsRateCardModal = () => {
    const savedCard = masterData.carriers?.gls?.rate_card;
    setGlsCardDraft(savedCard ? { ...DEFAULT_GLS_RATE_CARD, ...savedCard } : { ...DEFAULT_GLS_RATE_CARD });
    setGlsCardOpen(true);
  };

  const openBrtRateCardModal = () => {
    const savedCard = masterData.carriers?.brt?.rate_card;
    setBrtCardDraft(savedCard ? { ...DEFAULT_BRT_RATE_CARD, ...savedCard } : { ...DEFAULT_BRT_RATE_CARD });
    setBrtCardOpen(true);
  };

  const openPosteRateCardModal = () => {
    const savedCard = masterData.carriers?.poste?.rate_card;
    setPosteCardDraft(
      savedCard
        ? {
            ...DEFAULT_POSTE_RATE_CARD,
            ...savedCard,
            limits: { ...DEFAULT_POSTE_RATE_CARD.limits, ...(savedCard.limits || {}) },
          }
        : { ...DEFAULT_POSTE_RATE_CARD }
    );
    setPosteCardOpen(true);
  };

  const saveGlsRateCard = async () => {
    setSavingGlsCard(true);
    try {
      const r = await api.put("/super/master-carriers/gls/rate-card", { rate_card: glsCardDraft });
      if (r.data?.rate_card) setGlsCardDraft(r.data.rate_card);
      toast.success("Listino costi Master GLS salvato!");
      setGlsCardOpen(false);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio listino GLS");
    } finally {
      setSavingGlsCard(false);
    }
  };

  const saveBrtRateCard = async () => {
    setSavingBrtCard(true);
    try {
      const r = await api.put("/super/master-carriers/brt/rate-card", { rate_card: brtCardDraft });
      if (r.data?.rate_card) setBrtCardDraft(r.data.rate_card);
      toast.success("Listino costi Master BRT / DPD salvato!");
      setBrtCardOpen(false);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio listino BRT");
    } finally {
      setSavingBrtCard(false);
    }
  };

  const savePosteRateCard = async () => {
    setSavingPosteCard(true);
    try {
      const r = await api.put("/super/master-carriers/poste/rate-card", { rate_card: posteCardDraft });
      if (r.data?.rate_card) setPosteCardDraft(r.data.rate_card);
      toast.success("Listino costi e limiti Master Poste Italiane salvati!");
      setPosteCardOpen(false);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio listino Poste");
    } finally {
      setSavingPosteCard(false);
    }
  };

  const handleImportGlsXlsx = async (file) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api.post("/super/master-carriers/gls/import-xlsx", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      if (r.data?.rate_card) {
        setGlsCardDraft(r.data.rate_card);
        toast.success(`Listino GLS importato da "${file.name}" (${r.data.rate_card.tiers?.length || 0} fasce peso)!`);
        load();
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore importazione file Excel GLS");
    }
  };

  const handleImportBrtXlsx = async (file) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api.post("/super/master-carriers/brt/import-xlsx", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      if (r.data?.rate_card) {
        setBrtCardDraft(r.data.rate_card);
        toast.success(`Listino BRT / DPD importato da "${file.name}"!`);
        load();
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore importazione file Excel BRT");
    }
  };

  const handleImportPosteXlsx = async (file) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api.post("/super/master-carriers/poste/import-xlsx", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      if (r.data?.rate_card) {
        setPosteCardDraft(r.data.rate_card);
        toast.success(`Listino Poste importato da "${file.name}"!`);
        load();
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore importazione file Excel Poste");
    }
  };

  const updateTierGeneric = (setter, listKey, idx, field, val) => {
    setter((prev) => {
      const nextTiers = [...(prev[listKey] || [])];
      nextTiers[idx] = { ...nextTiers[idx], [field]: parseFloat(val) || 0 };
      return { ...prev, [listKey]: nextTiers };
    });
  };

  const addTierGeneric = (setter, listKey, stepKg = 10, stepCost = 2) => {
    setter((prev) => {
      const list = prev[listKey] || [];
      const last = list[list.length - 1] || { max_kg: 0, base_cost: 0 };
      const nextMin = Number(last.max_kg || 0);
      return {
        ...prev,
        [listKey]: [...list, { min_kg: nextMin, max_kg: nextMin + stepKg, base_cost: Number(last.base_cost || 0) + stepCost, extra_cost: 0 }],
      };
    });
  };

  const removeTierGeneric = (setter, listKey, idx) => {
    setter((prev) => {
      const list = prev[listKey] || [];
      if (list.length <= 1) return prev;
      return { ...prev, [listKey]: list.filter((_, i) => i !== idx) };
    });
  };

  const handleChangeSuperPassword = async () => {
    if (!currentPw || !newPw) {
      toast.error("Inserisci la password attuale e quella nuova");
      return;
    }
    if (newPw.length < 8) {
      toast.error("La nuova password deve avere almeno 8 caratteri");
      return;
    }
    if (newPw !== confirmPw) {
      toast.error("La conferma della nuova password non coincide");
      return;
    }
    setSavingPw(true);
    try {
      await api.post("/auth/change-password", {
        current_password: currentPw,
        new_password: newPw,
      });
      toast.success("Password Super Admin aggiornata con successo!");
      setCurrentPw("");
      setNewPw("");
      setConfirmPw("");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore aggiornamento password");
    } finally {
      setSavingPw(false);
    }
  };

  const toggleResellerActive = async (r) => {
    const nextActive = r.active === false;
    try {
      await api.patch(`/super/resellers/${r.id}`, { active: nextActive });
      toast.success(nextActive ? `Reseller "${r.company_name}" riattivato` : `Reseller "${r.company_name}" reso inattivo`);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore aggiornamento stato reseller");
    }
  };

  const saveSuperNotifEmail = async () => {
    try {
      await api.put("/super/settings", { notification_email: superNotifEmail });
      toast.success("Email notifiche piattaforma salvata");
    } catch {
      toast.error("Errore salvataggio impostazioni");
    }
  };

  const sendTestEmail = async () => {
    if (!testEmailTo) {
      toast.error("Inserisci un indirizzo destinatario per il test");
      return;
    }
    setTestingEmail(true);
    try {
      const r = await api.post("/super/test-email", { to: testEmailTo });
      if (r.data?.ok) {
        toast.success(`Email di test inviata correttamente a ${testEmailTo}!`);
      } else {
        toast.error(`Invio fallito: ${r.data?.error || "Errore sconosciuto"}`, { duration: 9000 });
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore chiamata test email");
    } finally {
      setTestingEmail(false);
    }
  };

  const lookupCap = async (cap) => {
    if (!cap) return;
    try {
      const r = await api.get(`/geo/lookup?country=${form.country || "IT"}&cap=${encodeURIComponent(cap)}`);
      if (r.data.city || r.data.province) {
        setForm(f => ({ ...f, city: r.data.city || f.city, province: r.data.province || f.province }));
      }
    } catch {}
  };

  const applyPackagePreset = (presetKey) => {
    setForm((f) => {
      let nextPkgs = { ...defaultPackagesMap };
      let nextDisc = 0;
      if (presetKey === "ship_only") {
        nextPkgs = { ...defaultPackagesMap, ship_core: true };
      } else if (presetKey === "track_only") {
        nextPkgs = { ...defaultPackagesMap, ship_core: false, track_alert: true };
      } else if (presetKey === "customs_only") {
        nextPkgs = { ...defaultPackagesMap, ship_core: false, customs_tools: true };
      } else if (presetKey === "full_suite") {
        nextPkgs = {
          ship_core: true,
          ecommerce_sync: true,
          track_alert: true,
          customs_tools: true,
          agency_b2b: true,
          audit_invoices: false,
          analytics_kpi: false,
        };
        nextDisc = 15;
      }
      const nextMonthly = computeMonthlyFeeClient(nextPkgs, f.package_fees, nextDisc);
      return {
        ...f,
        packages: nextPkgs,
        bundle_discount_percent: nextDisc,
        monthly_fee: nextMonthly,
      };
    });
  };

  const toggleModularPackage = (pkgKey, checked) => {
    const def = MODULAR_PACKAGE_DEFS.find((p) => p.key === pkgKey);
    if (def?.comingSoon) return;
    setForm((f) => {
      if ((pkgKey === "agency_b2b" || pkgKey === "ecommerce_sync") && checked && !f.packages?.ship_core) {
        toast.error(
          pkgKey === "ecommerce_sync"
            ? "Attiva prima Ship Core per abilitare E-commerce & Marketplace."
            : "Attiva prima Ship Core per abilitare Agency B2B2B · Rete Clienti."
        );
        return f;
      }
      const nextPkgs = { ...(f.packages || defaultPackagesMap), [pkgKey]: !!checked };
      let nextFeatures = { ...f.features };
      if (pkgKey === "ship_core" && !checked) {
        nextPkgs.agency_b2b = false;
        nextPkgs.ecommerce_sync = false;
        nextFeatures.client_prepaid = false;
      }
      if (pkgKey === "agency_b2b" && !checked) {
        nextFeatures.client_prepaid = false;
      }
      const availableActive = MODULAR_PACKAGE_DEFS.filter((p) => !p.comingSoon).every((p) => !!nextPkgs[p.key]);
      const nextDisc = availableActive && Number(f.bundle_discount_percent || 0) === 0 ? 15 : Number(f.bundle_discount_percent || 0);
      const nextMonthly = computeMonthlyFeeClient(nextPkgs, f.package_fees, nextDisc);
      return {
        ...f,
        packages: nextPkgs,
        features: nextFeatures,
        bundle_discount_percent: nextDisc,
        monthly_fee: nextMonthly,
      };
    });
  };

  const updatePackageFee = (pkgKey, val) => {
    const num = Math.max(0, parseFloat(val) || 0);
    setForm((f) => {
      const nextFees = { ...(f.package_fees || defaultPackageFeesMap), [pkgKey]: num };
      const nextMonthly = computeMonthlyFeeClient(f.packages, nextFees, f.bundle_discount_percent);
      return {
        ...f,
        package_fees: nextFees,
        monthly_fee: nextMonthly,
      };
    });
  };

  const handleBillingTypeChange = (newBilling) => {
    setForm((f) => ({
      ...f,
      billing_type: newBilling,
      features: {
        ...f.features,
        client_prepaid: newBilling === "postpaid" ? f.features.client_prepaid : false,
      },
    }));
  };

  const saveReseller = async () => {
    try {
      const cleanPackages = { ...form.packages };
      if (!cleanPackages.ship_core) {
        cleanPackages.agency_b2b = false;
        cleanPackages.ecommerce_sync = false;
      }
      const cleanFeatures = { ...form.features };
      if (form.billing_type !== "postpaid" || !cleanPackages.agency_b2b) {
        cleanFeatures.client_prepaid = false;
      }
      const cleanRoutes = {};
      CARRIERS.forEach((cid) => {
        cleanRoutes[cid] = normalizeRoutesFor(cid, form.carrier_routes?.[cid]);
      });
      const payload = {
        ...form,
        packages: cleanPackages,
        features: cleanFeatures,
        carrier_routes: cleanRoutes,
        monthly_fee: parseFloat(form.monthly_fee) || 0,
        bundle_discount_percent: parseFloat(form.bundle_discount_percent) || 0,
        included_imports_limit: parseInt(form.included_imports_limit, 10) || 0,
        extra_import_fee: parseFloat(form.extra_import_fee) || 0,
        agency_max_subclients: parseInt(form.agency_max_subclients, 10) || 25,
        cancellation_notice_days: parseInt(form.cancellation_notice_days, 10) || 15,
        fee_on_admin_codes: parseFloat(form.fee_on_admin_codes) || 0,
        per_shipment_fee: parseFloat(form.per_shipment_fee) || 0,
      };
      if (editing) {
        await api.patch(`/super/resellers/${editing.id}`, payload);
        toast.success("Reseller aggiornato");
      } else {
        const r = await api.post("/super/resellers", payload);
        toast.success(`Reseller creato — pw: ${r.data.admin_credentials.password}`);
      }
      setOpen(false);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio");
    }
  };

  const submitTopup = async () => {
    if (!topupTarget) return;
    try {
      await api.post(`/super/resellers/${topupTarget.id}/topup`, {
        amount: parseFloat(topupAmount) || 0,
        note: topupNote,
      });
      toast.success("Saldo Reseller aggiornato");
      setTopupTarget(null);
      setTopupNote("");
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore accredito");
    }
  };

  const saveMasterCarrier = async (cid) => {
    try {
      const rule = normalizeRule(masterRules[cid], 5, 0, DOMESTIC_ONLY_CARRIERS.has(cid));
      const payload = {
        values: masterDrafts[cid] || {},
        default_markup_percent: rule.flat,
        default_markup_rule: rule,
      };
      if (cid === "gls") payload.rate_card = glsCardDraft;
      else if (cid === "brt") payload.rate_card = brtCardDraft;
      else if (cid === "poste") payload.rate_card = posteCardDraft;

      await api.put(`/super/master-carriers/${cid}`, payload);
      toast.success(`Configurazione e margini ${masterData.schemas[cid]?.name} salvati`);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio corriere");
    }
  };

  const authMasterCarrier = async (cid) => {
    try {
      const rule = normalizeRule(masterRules[cid], 5, 0, DOMESTIC_ONLY_CARRIERS.has(cid));
      await api.put(`/super/master-carriers/${cid}`, {
        values: masterDrafts[cid] || {},
        default_markup_percent: rule.flat,
        default_markup_rule: rule,
      });
      await api.post(`/super/master-carriers/${cid}/authenticate`);
      toast.success(`Account ${masterData.schemas[cid]?.name} autenticato con successo!`);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore autenticazione account");
    }
  };

  const startNew = () => {
    setEditing(null);
    setForm({ ...empty, carrier_routes: buildInitialRoutesMap(), next_renewal_date: defaultNextRenewalStr() });
    setOpen(true);
  };

  const startEdit = (r) => {
    setEditing(r);
    const cleanedMarkups = {};
    const mergedRoutes = {};
    CARRIERS.forEach((cid) => {
      const val = r.admin_carrier_markups?.[cid];
      cleanedMarkups[cid] = val !== undefined && val !== null
        ? normalizeRule(val, 5, 0, DOMESTIC_ONLY_CARRIERS.has(cid))
        : null;
      mergedRoutes[cid] = normalizeRoutesFor(cid, r.carrier_routes?.[cid]);
    });
    const effBilling = r.billing_type || "prepaid";
    const mergedPackages = { ...defaultPackagesMap, ...(r.packages || {}) };
    if (!mergedPackages.ship_core) {
      mergedPackages.agency_b2b = false;
      mergedPackages.ecommerce_sync = false;
    }
    const mergedPkgFees = { ...defaultPackageFeesMap, ...(r.package_fees || {}) };
    const mergedFeatures = { ...empty.features, ...(r.features || {}) };
    if (effBilling !== "postpaid" || !mergedPackages.agency_b2b) {
      mergedFeatures.client_prepaid = false;
    }
    setForm({
      ...empty,
      ...r,
      active: r.active !== false,
      packages: mergedPackages,
      package_fees: mergedPkgFees,
      bundle_discount_percent: r.bundle_discount_percent ?? 0,
      monthly_fee: r.monthly_fee ?? computeMonthlyFeeClient(mergedPackages, mergedPkgFees, r.bundle_discount_percent ?? 0),
      included_imports_limit: r.included_imports_limit ?? 500,
      extra_import_fee: r.extra_import_fee ?? 0.03,
      agency_max_subclients: r.agency_max_subclients ?? 25,
      next_renewal_date: r.next_renewal_date || defaultNextRenewalStr(),
      cancellation_notice_days: r.cancellation_notice_days ?? 15,
      contract_notes: r.contract_notes || "",
      billing_type: effBilling,
      subscription_billing_type: r.subscription_billing_type || (effBilling === "postpaid" ? "postpaid" : "instant"),
      fee_on_admin_codes: r.fee_on_admin_codes ?? 0,
      per_shipment_fee: r.per_shipment_fee ?? 0,
      notification_email: r.notification_email || r.admin_email || "",
      allow_ddp: !!r.allow_ddp,
      features: mergedFeatures,
      enabled_surcharges: { ...empty.enabled_surcharges, ...(r.enabled_surcharges || {}) },
      carrier_policies: { ...empty.carrier_policies, ...(r.carrier_policies || {}) },
      carrier_routes: mergedRoutes,
      admin_carrier_markups: cleanedMarkups,
      admin_email: r.admin_email,
      admin_password: "",
    });
    setOpen(true);
  };

  const loadBillingReport = async (rid, fromDt = billingFrom, toDt = billingTo) => {
    setBillingLoading(true);
    try {
      const params = new URLSearchParams();
      if (fromDt) params.set("date_from", fromDt);
      if (toDt) params.set("date_to", toDt);
      const qs = params.toString() ? `?${params.toString()}` : "";
      const resp = await api.get(`/super/resellers/${rid}/billing${qs}`);
      setBilling(resp.data);
    } catch {
      toast.error("Errore caricamento contabilità");
    } finally {
      setBillingLoading(false);
    }
  };

  const showBilling = async (r) => {
    setBillingResellerId(r.id);
    setBillingFrom("");
    setBillingTo("");
    await loadBillingReport(r.id, "", "");
  };

  const exportBillingXlsx = async () => {
    if (!billingResellerId) return;
    try {
      const params = new URLSearchParams();
      if (billingFrom) params.set("date_from", billingFrom);
      if (billingTo) params.set("date_to", billingTo);
      const qs = params.toString() ? `?${params.toString()}` : "";
      const resp = await api.get(`/super/resellers/${billingResellerId}/billing/export${qs}`, { responseType: "blob" });
      const url = URL.createObjectURL(resp.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `contabilita-${billing?.reseller?.slug || "reseller"}.xlsx`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success("Report contabile Excel scaricato");
    } catch {
      toast.error("Errore esportazione Excel");
    }
  };

  const updateMasterRule = (cid, patch) => {
    setMasterRules((prev) => ({
      ...prev,
      [cid]: { ...normalizeRule(prev[cid], 5, 0, DOMESTIC_ONLY_CARRIERS.has(cid)), ...patch },
    }));
  };

  const updateResellerCarrierMarkup = (cid, nextRuleOrNull) => {
    setForm((f) => ({
      ...f,
      admin_carrier_markups: {
        ...(f.admin_carrier_markups || {}),
        [cid]: nextRuleOrNull,
      },
    }));
  };

  const toggleResellerRoute = (cid, routeKey, checked) => {
    setForm((f) => {
      const cur = normalizeRoutesFor(cid, f.carrier_routes?.[cid]);
      return {
        ...f,
        carrier_routes: {
          ...(f.carrier_routes || {}),
          [cid]: { ...cur, [routeKey]: !!checked },
        },
      };
    });
  };

  const handleResellerPolicyChange = (cid, nextPol) => {
    setForm((f) => {
      const prevPol = f.carrier_policies?.[cid] || "admin_only";
      const curRoutes = normalizeRoutesFor(cid, f.carrier_routes?.[cid]);
      const hasAnyRoute = Object.values(curRoutes).some(Boolean);
      const nextRoutes =
        prevPol === "disabled" && nextPol !== "disabled" && !hasAnyRoute
          ? defaultDomesticOnlyRoutesFor(cid)
          : curRoutes;
      return {
        ...f,
        carrier_policies: { ...(f.carrier_policies || {}), [cid]: nextPol },
        carrier_routes: { ...(f.carrier_routes || {}), [cid]: nextRoutes },
      };
    });
  };

  const billingBadge = (r) => {
    const bt = r.billing_type || "prepaid";
    if (bt === "prepaid") {
      return {
        cls: "bg-green-100 text-green-800",
        label: `Spedizioni: Wallet € ${Number(r.credit_balance || 0).toFixed(2)}`,
      };
    }
    if (bt === "instant") {
      return {
        cls: "bg-blue-100 text-blue-800",
        label: "Spedizioni: Istantaneo",
      };
    }
    return {
      cls: "bg-amber-100 text-amber-800",
      label: "Spedizioni: Fine Mese",
    };
  };

  const renderHealthBadge = (status) => {
    if (status === "operational") {
      return (
        <span className="inline-flex items-center gap-1 text-[11px] font-bold bg-green-100 text-green-800 px-2 py-0.5 rounded-sm">
          <CheckCircle size={13} weight="fill" /> Operativo
        </span>
      );
    }
    if (status === "degraded") {
      return (
        <span className="inline-flex items-center gap-1 text-[11px] font-bold bg-amber-100 text-amber-800 px-2 py-0.5 rounded-sm">
          <WarningCircle size={13} weight="fill" /> Rallentato / Errore
        </span>
      );
    }
    if (status === "not_configured") {
      return (
        <span className="inline-flex items-center gap-1 text-[11px] font-bold bg-slate-200 text-slate-700 px-2 py-0.5 rounded-sm">
          Non Configurato
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 text-[11px] font-bold bg-red-100 text-red-800 px-2 py-0.5 rounded-sm">
        <WarningCircle size={13} weight="fill" /> Problema Rilevato
      </span>
    );
  };

  const canEnableClientPrepaid = form.billing_type === "postpaid" && !!form.packages?.ship_core && !!form.packages?.agency_b2b;
  const services = healthData?.services || {};

  const totalMrr = resellers
    .filter((r) => r.active !== false)
    .reduce((acc, r) => acc + Number(r.monthly_fee || 0), 0);

  return (
    <div className="min-h-screen bg-slate-50 p-6 lg:p-10 max-w-6xl mx-auto">
      <header className="flex items-end justify-between mb-6 flex-wrap gap-4">
        <div>
          <div className="label-caps text-orange-600 mb-1 flex items-center gap-2"><Gear size={14} weight="fill" /> Super Admin</div>
          <h1 className="text-4xl font-black tracking-tighter" style={{ fontFamily: "Chivo" }}>Pannello Piattaforma</h1>
        </div>
        <div className="flex gap-2 flex-wrap">
          {tab === "resellers" && (
            <>
              <Button
                variant="outline"
                onClick={runCancelledAudit}
                disabled={auditRunning}
                className="rounded-sm h-11 border-red-200 text-red-700 hover:bg-red-50"
              >
                <ShieldWarning size={16} className={`mr-2 ${auditRunning ? "animate-pulse" : ""}`} />
                {auditRunning ? "Verifica in corso…" : "Verifica Spedizioni Annullate"}
              </Button>
              <Button onClick={startNew} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-11"><Plus size={16} className="mr-2" /> Nuovo Reseller</Button>
            </>
          )}
          <Button variant="outline" onClick={logout} className="rounded-sm h-11">Esci</Button>
        </div>
      </header>

      {/* Navigazione Tab Super Admin */}
      <div className="flex gap-2 mb-6 border-b border-slate-200 pb-3 flex-wrap">
        <Button variant={tab === "resellers" ? "default" : "outline"} onClick={() => setTab("resellers")}
          className={`rounded-sm ${tab === "resellers" ? "bg-slate-900" : ""}`}>
          <Buildings size={16} className="mr-2" /> Reseller &amp; Pacchetti
          {upgradeRequests.length > 0 && (
            <span className="ml-2 px-1.5 py-0.5 text-[10px] font-bold rounded-sm bg-orange-600 text-white">
              {upgradeRequests.length}
            </span>
          )}
        </Button>
        <Button variant={tab === "master_carriers" ? "default" : "outline"} onClick={() => setTab("master_carriers")}
          className={`rounded-sm ${tab === "master_carriers" ? "bg-slate-900" : ""}`}>
          <Key size={16} className="mr-2" /> I Miei Codici Corrieri (Master)
        </Button>
        <Button variant={tab === "customs" ? "default" : "outline"} onClick={() => setTab("customs")}
          className={`rounded-sm ${tab === "customs" ? "bg-slate-900" : ""}`}>
          <BellRinging size={16} className="mr-2" /> Avvisi Corrieri &amp; ZTL
        </Button>
        <Button variant={tab === "settings" ? "default" : "outline"} onClick={() => setTab("settings")}
          className={`rounded-sm ${tab === "settings" ? "bg-slate-900" : ""}`}>
          <EnvelopeSimple size={16} className="mr-2" /> Notifiche &amp; Email
        </Button>
        <Button variant={tab === "health" ? "default" : "outline"} onClick={() => { setTab("health"); loadHealth(); }}
          className={`rounded-sm ${tab === "health" ? "bg-slate-900" : ""}`}>
          <Pulse size={16} className="mr-2" /> Stato Sistemi &amp; Diagnostica
        </Button>
        {!isDemoEnv && (
          <Button variant={tab === "security" ? "default" : "outline"} onClick={() => setTab("security")}
            className={`rounded-sm ${tab === "security" ? "bg-slate-900" : ""}`}>
            <LockKey size={16} className="mr-2" /> Impostazioni &amp; Sicurezza
          </Button>
        )}
      </div>

      {/* TAB AVVISI CORRIERI & ZTL (Integrata nativamente nel Pannello Super Admin) */}
      {tab === "customs" && (
        <SuperAdminCustoms />
      )}

      {/* TAB IMPOSTAZIONI & SICUREZZA */}
      {tab === "security" && !isDemoEnv && (
        <div className="max-w-lg bg-white border border-slate-200 rounded-sm p-6 space-y-4">
          <div>
            <div className="label-caps text-orange-600">Sicurezza Account Super Admin</div>
            <h3 className="text-xl font-bold tracking-tight mt-0.5" style={{ fontFamily: "Chivo" }}>Cambia Password di Accesso</h3>
            <p className="text-xs text-slate-500 mt-1">
              Aggiorna la password di <b>admin@spedportal.it</b> per questo ambiente.
            </p>
          </div>
          <div>
            <Label className="label-caps">Password Attuale*</Label>
            <Input type="password" value={currentPw} onChange={(e) => setCurrentPw(e.target.value)} className="mt-1 rounded-sm h-10" />
          </div>
          <div>
            <Label className="label-caps">Nuova Password (min. 8 caratteri)*</Label>
            <Input type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} className="mt-1 rounded-sm h-10" />
          </div>
          <div>
            <Label className="label-caps">Conferma Nuova Password*</Label>
            <Input type="password" value={confirmPw} onChange={(e) => setConfirmPw(e.target.value)} className="mt-1 rounded-sm h-10" />
          </div>
          <Button onClick={handleChangeSuperPassword} disabled={savingPw} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-10">
            <LockKey size={16} className="mr-2" /> {savingPw ? "Aggiornamento…" : "Salva Nuova Password"}
          </Button>
        </div>
      )}

      {/* TAB STATO SISTEMI & SALUTE */}
      {tab === "health" && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-sm p-5 space-y-4">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div>
                <h3 className="text-xl font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>Diagnostica Infrastruttura</h3>
                <p className="text-xs text-slate-500 mt-0.5">Stato di salute in tempo reale di Database Atlas, Corrieri (FedEx, DHL, BRT/DPD, Poste Italiane), Mappe, Lookup CAP, Stradario, Bandierine ed Email</p>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-xs text-slate-400">Ultimo controllo: <b>{healthLastCheck || "Caricamento…"}</b></span>
                <Button size="sm" onClick={loadHealth} disabled={healthLoading} className="bg-slate-900 hover:bg-slate-800 rounded-sm h-9">
                  <ArrowsClockwise size={14} className={`mr-1.5 ${healthLoading ? "animate-spin" : ""}`} />
                  {healthLoading ? "Verifica in corso…" : "Verifica Ora"}
                </Button>
              </div>
            </div>

            <div className={`p-4 rounded-sm border flex items-center justify-between flex-wrap gap-2 ${
              healthData?.status === "operational" ? "bg-green-50 border-green-200 text-green-900" : "bg-amber-50 border-amber-200 text-amber-900"
            }`}>
              <div className="flex items-center gap-2">
                <Pulse size={20} weight="fill" className={healthData?.status === "operational" ? "text-green-600" : "text-amber-600"} />
                <span className="font-bold text-sm">
                  {healthData?.status === "operational" ? "Tutti i sistemi sono perfettamente operativi" : "Uno o più servizi segnalano latenza elevata o anomalie"}
                </span>
              </div>
              <span className="text-xs uppercase font-mono px-2 py-0.5 rounded-sm bg-white/70 border border-current">
                Ambiente: <b>{healthData?.environment || "prod"}</b>
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 pt-2">
              <div className="bg-slate-50 border border-slate-200 p-4 rounded-sm space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <HardDrives size={16} className="text-slate-600" /> MongoDB Atlas
                  </span>
                  {renderHealthBadge(services.database?.status)}
                </div>
                <div className="text-xs text-slate-500">
                  Latenza Ping: <b>{services.database?.latency_ms != null ? `${services.database.latency_ms} ms` : "—"}</b>
                </div>
              </div>

              <div className="bg-slate-50 border border-slate-200 p-4 rounded-sm space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <Globe size={16} className="text-slate-600" /> FedEx API
                  </span>
                  {renderHealthBadge(services.fedex_carrier?.status)}
                </div>
                <div className="text-xs text-slate-500">
                  Modo: <b className="uppercase">{services.fedex_carrier?.mode || "sandbox"}</b> · Latenza: <b>{services.fedex_carrier?.latency_ms != null ? `${services.fedex_carrier.latency_ms} ms` : "—"}</b>
                </div>
              </div>

              <div className="bg-slate-50 border border-slate-200 p-4 rounded-sm space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <Globe size={16} className="text-slate-600" /> DHL Express (MyDHL)
                  </span>
                  {renderHealthBadge(services.dhl_carrier?.status)}
                </div>
                <div className="text-xs text-slate-500">
                  Modo: <b className="uppercase">{services.dhl_carrier?.mode || "sandbox"}</b> · Latenza: <b>{services.dhl_carrier?.latency_ms != null ? `${services.dhl_carrier.latency_ms} ms` : "—"}</b>
                </div>
              </div>

              <div className="bg-slate-50 border border-slate-200 p-4 rounded-sm space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <Globe size={16} className="text-slate-600" /> BRT / DPD REST API
                  </span>
                  {renderHealthBadge(services.brt_carrier?.status)}
                </div>
                <div className="text-xs text-slate-500">
                  Modo: <b className="uppercase">{services.brt_carrier?.mode || "production"}</b> · Latenza: <b>{services.brt_carrier?.latency_ms != null ? `${services.brt_carrier.latency_ms} ms` : "—"}</b>
                </div>
              </div>

              <div className="bg-slate-50 border border-slate-200 p-4 rounded-sm space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <Globe size={16} className="text-slate-600" /> Poste Italiane (PDB)
                  </span>
                  {renderHealthBadge(services.poste_carrier?.status)}
                </div>
                <div className="text-xs text-slate-500">
                  Modo: <b className="uppercase">{services.poste_carrier?.mode || "sandbox"}</b> · Latenza: <b>{services.poste_carrier?.latency_ms != null ? `${services.poste_carrier.latency_ms} ms` : "—"}</b>
                </div>
              </div>

              <div className="bg-slate-50 border border-slate-200 p-4 rounded-sm space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <MapPin size={16} className="text-slate-600" /> Mappe &amp; Tile Server
                  </span>
                  {renderHealthBadge(services.maps_service?.status)}
                </div>
                <div className="text-xs text-slate-500">
                  Provider: <b>OSM Tiles</b> · Latenza: <b>{services.maps_service?.latency_ms != null ? `${services.maps_service.latency_ms} ms` : "—"}</b>
                </div>
              </div>

              <div className="bg-slate-50 border border-slate-200 p-4 rounded-sm space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <Check size={16} className="text-slate-600" /> Lookup CAP (Geo)
                  </span>
                  {renderHealthBadge(services.geo_service?.status)}
                </div>
                <div className="text-xs text-slate-500">
                  Provider: <b>Zippopotam</b> · Latenza: <b>{services.geo_service?.latency_ms != null ? `${services.geo_service.latency_ms} ms` : "—"}</b>
                </div>
              </div>

              <div className="bg-slate-50 border border-slate-200 p-4 rounded-sm space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <Globe size={16} className="text-slate-600" /> Stradario &amp; Vie
                  </span>
                  {renderHealthBadge(services.address_validator?.status)}
                </div>
                <div className="text-xs text-slate-500">
                  Provider: <b>OSM Nominatim</b> · Latenza: <b>{services.address_validator?.latency_ms != null ? `${services.address_validator.latency_ms} ms` : "—"}</b>
                </div>
              </div>

              <div className="bg-slate-50 border border-slate-200 p-4 rounded-sm space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                    <Envelope size={16} className="text-slate-600" /> Servizio Email
                  </span>
                  {renderHealthBadge(services.email_service?.status)}
                </div>
                <div className="text-xs text-slate-500">
                  Provider: <b>Resend</b> · Latenza: <b>{services.email_service?.latency_ms != null ? `${services.email_service.latency_ms} ms` : "—"}</b>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB NOTIFICHE & EMAIL */}
      {tab === "settings" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="bg-white border border-slate-200 rounded-sm p-5 space-y-4">
            <div className="label-caps text-orange-600">Anagrafica Notifiche Super Admin</div>
            <div>
              <Label className="label-caps">Email Ricezione Notifiche Piattaforma</Label>
              <Input
                type="email"
                value={superNotifEmail}
                onChange={(e) => setSuperNotifEmail(e.target.value)}
                placeholder="notifiche@tuodominio.it"
                className="mt-1 rounded-sm h-10"
              />
            </div>
            <Button onClick={saveSuperNotifEmail} className="bg-slate-900 hover:bg-slate-800 rounded-sm h-10">
              Salva Email Notifiche
            </Button>
          </div>

          <div className="bg-white border border-slate-200 rounded-sm p-5 space-y-4">
            <div className="label-caps text-orange-600">Verifica Invio Email (Resend API)</div>
            <div>
              <Label className="label-caps">Invia Email di Test a</Label>
              <Input
                type="email"
                value={testEmailTo}
                onChange={(e) => setTestEmailTo(e.target.value)}
                placeholder="tuaemail@esempio.it"
                className="mt-1 rounded-sm h-10"
              />
            </div>
            <Button onClick={sendTestEmail} disabled={testingEmail} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-10">
              <PaperPlaneTilt size={16} className="mr-2" /> {testingEmail ? "Invio in corso…" : "Invia Email di Test"}
            </Button>
          </div>
        </div>
      )}

      {/* TAB RESELLER & PERMESSI */}
      {tab === "resellers" && (
        <div className="space-y-4">
          {upgradeRequests.length > 0 && (
            <div className="bg-amber-50 border-2 border-amber-300 rounded-sm p-4 space-y-2.5">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-950">
                <BellRinging size={16} weight="fill" className="text-orange-600" />
                Richieste Attivazione Moduli in Attesa ({upgradeRequests.length})
              </div>
              <div className="space-y-2">
                {upgradeRequests.map((rq) => (
                  <div key={rq.id} className="bg-white border border-amber-200 rounded-sm p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
                    <div>
                      <div className="font-bold text-slate-900">
                        {rq.reseller_name} <span className="font-normal text-slate-500">({rq.reseller_email})</span>
                      </div>
                      <div className="text-slate-700 mt-0.5">
                        Moduli richiesti:{" "}
                        <b>
                          {(rq.requested_packages || [])
                            .map((k) => MODULAR_PACKAGE_DEFS.find((p) => p.key === k)?.name || k)
                            .join(", ")}
                        </b>
                        {rq.notes && <span className="text-slate-500"> · Note: &ldquo;{rq.notes}&rdquo;</span>}
                      </div>
                    </div>
                    <div className="flex gap-2 shrink-0">
                      <Button size="sm" onClick={() => handleApproveUpgrade(rq.id)} className="bg-emerald-600 hover:bg-emerald-700 rounded-sm h-8 text-xs">
                        Approva &amp; Attiva
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => handleRejectUpgrade(rq.id)} className="border-red-200 text-red-700 hover:bg-red-50 rounded-sm h-8 text-xs">
                        Rifiuta
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* KPI Rapidi Ricavi & Scadenze Reseller */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="bg-white border border-slate-200 rounded-sm p-4">
              <div className="label-caps text-slate-500">Reseller Attivi</div>
              <div className="text-3xl font-black tracking-tight mt-1" style={{ fontFamily: "Chivo" }}>
                {resellers.filter((r) => r.active !== false).length} <span className="text-sm font-normal text-slate-400">/ {resellers.length}</span>
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-sm p-4">
              <div className="label-caps text-slate-500">Canoni Ricorrenti Mensili (MRR)</div>
              <div className="text-3xl font-black tracking-tight text-orange-600 mt-1" style={{ fontFamily: "Chivo" }}>
                € {totalMrr.toFixed(2)} <span className="text-xs font-normal text-slate-400">/ mese</span>
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-sm p-4">
              <div className="label-caps text-slate-500">Importazioni Esterno (Mese)</div>
              <div className="text-3xl font-black tracking-tight text-slate-900 mt-1" style={{ fontFamily: "Chivo" }}>
                {resellers.reduce((acc, r) => acc + Number(r.imported_month_count || 0), 0)} <span className="text-xs font-normal text-slate-400">tracking</span>
              </div>
            </div>
          </div>

          <div className="grid gap-4">
            {resellers.map(r => {
              const pols = r.carrier_policies || {};
              const customMk = r.admin_carrier_markups || {};
              const isPre = (r.billing_type || "prepaid") === "prepaid";
              const badge = billingBadge(r);
              const isInactive = r.active === false;
              const activePkgs = MODULAR_PACKAGE_DEFS.filter((p) => !p.comingSoon && !!r.packages?.[p.key]);
              const subBillingLabel = r.subscription_billing_type === "postpaid" ? "Pacchetti: Fine Mese" : "Pacchetti: Istantaneo";

              return (
                <div key={r.id} className={`bg-white border rounded-sm p-5 ${isInactive ? "border-red-200 bg-slate-50/80 opacity-80" : "border-slate-200"}`}>
                  <div className="flex items-start justify-between gap-4 flex-wrap">
                    <div className="flex items-center gap-4">
                      <div className={`w-12 h-12 rounded-sm flex items-center justify-center ${isInactive ? "bg-slate-400 text-white" : "bg-slate-900 text-white"}`}>
                        <Buildings size={22} weight="fill" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-black text-xl" style={{ fontFamily: "Chivo" }}>{r.company_name}</span>
                          {isInactive ? (
                            <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-red-100 text-red-800 border border-red-200">Inattivo</span>
                          ) : (
                            <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-emerald-100 text-emerald-800">Attivo</span>
                          )}
                          <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-slate-900 text-white">
                            Canone € {Number(r.monthly_fee || 0).toFixed(2)}/m
                          </span>
                          <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-purple-100 text-purple-800">
                            {subBillingLabel}
                          </span>
                          <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm ${badge.cls}`}>{badge.label}</span>
                          {r.next_renewal_date && (
                            <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-sm bg-sky-50 text-sky-800 border border-sky-200">
                              <Calendar size={11} /> Rinnovo: {r.next_renewal_date}
                            </span>
                          )}
                          {r.allow_ddp && (
                            <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-red-100 text-red-800">DDP Attivo</span>
                          )}
                        </div>

                        <div className="flex flex-wrap gap-1.5 mt-1.5">
                          {activePkgs.map((p) => (
                            <span key={p.key} className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-sm bg-orange-50 text-orange-800 border border-orange-200">
                              <Crown size={10} weight="fill" /> {p.name.split(" · ")[0]}
                            </span>
                          ))}
                          {r.packages?.track_alert && (
                            <span className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded-sm bg-slate-100 text-slate-700">
                              Import mese: {r.imported_month_count ?? 0} / {r.included_imports_limit ?? 500}
                            </span>
                          )}
                        </div>

                        <div className="text-xs text-slate-500 mt-1">
                          Login: <b>{r.admin_email}</b> · Notifiche: <b>{r.notification_email || r.admin_email}</b> {r.city && `· ${r.city} (${r.province})`} · sub-clienti: <b>{r.user_count}</b>
                        </div>
                        {r.packages?.ship_core !== false && (
                          <>
                            <div className="text-xs text-slate-600 mt-0.5">
                              Commissione Piattaforma: <b>€ {Number(r.fee_on_admin_codes || 0).toFixed(2)}</b> (su codici Admin) · <b>€ {Number(r.per_shipment_fee || 0).toFixed(2)}</b> (su codici Reseller)
                            </div>
                            <div className="flex flex-wrap gap-1.5 mt-2">
                              {CARRIERS.map(c => {
                                const p = pols[c] || "admin_only";
                                const isDom = DOMESTIC_ONLY_CARRIERS.has(c);
                                const defRule = masterData.carriers?.[c]?.default_markup_rule || masterData.carriers?.[c]?.default_markup_percent || 5;
                                const effRule = customMk[c] !== undefined && customMk[c] !== null ? customMk[c] : defRule;
                                const bCls = p === "reseller_only" ? "bg-blue-100 text-blue-800" : p === "disabled" ? "bg-slate-100 text-slate-400 line-through" : "bg-orange-100 text-orange-800";
                                const routeSummary = p !== "disabled" ? ` [${summarizeRoutes(c, r.carrier_routes?.[c])}]` : "";
                                const label = p === "reseller_only"
                                  ? `Reseller${routeSummary} (Comm. €${Number(r.per_shipment_fee || 0).toFixed(2)})`
                                  : p === "disabled"
                                    ? "Off"
                                    : `Admin${routeSummary} (${formatRuleShort(effRule, isDom)} + €${Number(r.fee_on_admin_codes || 0).toFixed(2)})`;
                                return <span key={c} className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm ${bCls}`}>{c}: {label}</span>;
                              })}
                            </div>
                          </>
                        )}
                      </div>
                    </div>
                    <div className="flex gap-2 flex-wrap">
                      {isPre && (
                        <Button variant="outline" size="sm" onClick={() => { setTopupTarget(r); setTopupAmount("250"); }} className="rounded-sm border-green-200 text-green-700 hover:bg-green-50">
                          <Wallet size={14} className="mr-1" /> Ricarica Saldo
                        </Button>
                      )}
                      <Button variant="outline" size="sm" onClick={() => showBilling(r)} className="rounded-sm"><Receipt size={14} className="mr-1" /> Contabilità</Button>
                      {!isDemoEnv && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => toggleResellerActive(r)}
                          className={`rounded-sm ${isInactive ? "border-green-200 text-green-700 hover:bg-green-50" : "border-red-200 text-red-700 hover:bg-red-50"}`}
                        >
                          {isInactive ? <><CheckCircle size={14} className="mr-1" /> Riattiva</> : <><Prohibit size={14} className="mr-1" /> Disattiva</>}
                        </Button>
                      )}
                      <Button variant="outline" size="sm" onClick={() => startEdit(r)} className="rounded-sm">Configura</Button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* TAB MASTER CARRIERS */}
      {tab === "master_carriers" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {CARRIERS.map(cid => {
            const schema = masterData.schemas?.[cid];
            if (!schema) return null;
            const saved = masterData.carriers?.[cid] || {};
            const draft = masterDrafts[cid] || {};
            const isDomesticOnly = DOMESTIC_ONLY_CARRIERS.has(cid) || !!schema.domestic_only;
            const rule = normalizeRule(masterRules[cid], 5, 0, isDomesticOnly);
            const isVerified = saved.status === "verified";
            const posteLim = saved.rate_card?.limits || DEFAULT_POSTE_RATE_CARD.limits;

            return (
              <div key={cid} className="bg-white border border-slate-200 rounded-sm p-5 space-y-4">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-black text-lg" style={{ fontFamily: "Chivo" }}>{schema.name}</span>
                      {isDomesticOnly && (
                        <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-sm bg-slate-100 text-slate-700 border border-slate-200">
                          Solo Italia
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-slate-500">
                      {schema.auth_type === "account_link" ? "Autenticazione Account (OAuth / Verifica)" : "Credenziali API dirette"}
                    </div>
                  </div>
                  {isVerified ? (
                    <span className="inline-flex items-center gap-1 text-xs font-bold bg-green-100 text-green-800 px-2.5 py-1 rounded-sm">
                      <CheckCircle size={14} weight="fill" /> Attivo ({saved.primary_code})
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-xs font-bold bg-amber-100 text-amber-800 px-2.5 py-1 rounded-sm">
                      <WarningCircle size={14} weight="fill" /> Da configurare / autenticare
                    </span>
                  )}
                </div>

                {schema.auth_note && (
                  <div className="text-xs bg-slate-50 border border-slate-200 p-2.5 rounded-sm text-slate-600">{schema.auth_note}</div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {schema.fields.map(f => (
                    <div key={f.key}>
                      <Label className="label-caps">{f.label}{f.required && "*"}</Label>
                      <Input
                        type={f.type === "password" ? "password" : "text"}
                        value={draft[f.key] || ""}
                        onChange={(e) => setMasterDrafts({ ...masterDrafts, [cid]: { ...draft, [f.key]: e.target.value } })}
                        className="mt-1 rounded-sm h-9 text-xs"
                      />
                    </div>
                  ))}

                  {cid === "poste" && (
                    <div className="sm:col-span-2 bg-amber-50/70 border border-amber-200 rounded-sm p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div className="text-xs text-amber-950">
                        <div className="font-bold">Listino Contrattuale &amp; Limiti Poste Delivery Business</div>
                        <div className="text-[11px] text-amber-800">
                          {(saved.rate_card?.tiers || DEFAULT_POSTE_RATE_CARD.tiers).length} fasce IT · Max {posteLim.max_parcel_weight_kg ?? 30}kg IT / {posteLim.intl_max_parcel_weight_kg ?? 70}kg Estero · Locker max {posteLim.pudo_max_weight_kg ?? 15}kg
                        </div>
                      </div>
                      <Button type="button" size="sm" variant="outline" onClick={openPosteRateCardModal} className="bg-white border-amber-300 text-amber-950 hover:bg-amber-100 rounded-sm h-8 text-xs shrink-0">
                        <Table size={14} className="mr-1.5" /> Configura Listino &amp; Limiti
                      </Button>
                    </div>
                  )}

                  {cid === "brt" && (
                    <>
                      <div>
                        <Label className="label-caps">Modalità Trasmissione Borderò</Label>
                        <Select
                          value={draft.autoconfirm ? "immediate" : "deferred"}
                          onValueChange={(v) => setMasterDrafts({ ...masterDrafts, brt: { ...draft, autoconfirm: v === "immediate" } })}
                        >
                          <SelectTrigger className="mt-1 rounded-sm h-9 text-xs bg-white">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="deferred">Conferma Differita (Chiusura Manifest)</SelectItem>
                            <SelectItem value="immediate">Autoconferma Immediata (Subito)</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>

                      <div className="sm:col-span-2 bg-red-50/60 border border-red-200 rounded-sm p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                        <div className="text-xs text-red-950">
                          <div className="font-bold">Listino Contrattuale &amp; Limiti BRT / DPD</div>
                          <div className="text-[11px] text-red-800">
                            {(saved.rate_card?.tiers || DEFAULT_BRT_RATE_CARD.tiers).length} fasce IT (max {saved.rate_card?.limits?.max_parcel_weight_kg ?? 50}kg) · {(saved.rate_card?.europe_tiers || DEFAULT_BRT_RATE_CARD.europe_tiers).length} fasce UE (max {saved.rate_card?.limits?.dpd_max_parcel_weight_kg ?? 31.5}kg)
                          </div>
                        </div>
                        <Button type="button" size="sm" variant="outline" onClick={openBrtRateCardModal} className="bg-white border-red-300 text-red-900 hover:bg-red-100 rounded-sm h-8 text-xs shrink-0">
                          <Table size={14} className="mr-1.5" /> Configura Listino &amp; Limiti
                        </Button>
                      </div>
                    </>
                  )}

                  {cid === "gls" && (
                    <div className="sm:col-span-2 bg-blue-50/70 border border-blue-200 rounded-sm p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div className="text-xs text-blue-950">
                        <div className="font-bold">Listino Contrattuale &amp; Limiti GLS Italy</div>
                        <div className="text-[11px] text-blue-800">
                          {(saved.rate_card?.tiers || DEFAULT_GLS_RATE_CARD.tiers).length} fasce peso · Fuel {saved.rate_card?.fuel_percent ?? 6}% · Max {saved.rate_card?.limits?.max_parcel_weight_kg ?? 70}kg/collo · Lato max {saved.rate_card?.limits?.max_side_cm ?? 200}cm
                        </div>
                      </div>
                      <Button type="button" size="sm" variant="outline" onClick={openGlsRateCardModal} className="bg-white border-blue-300 text-blue-900 hover:bg-blue-100 rounded-sm h-8 text-xs shrink-0">
                        <Table size={14} className="mr-1.5" /> Configura Listino &amp; Limiti
                      </Button>
                    </div>
                  )}

                  <div className="sm:col-span-2 bg-orange-50/60 border border-orange-200 p-3 rounded-sm space-y-3">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="label-caps text-orange-800">Margine Admin Default (%)</div>
                      {!isDomesticOnly && (
                        <Select value={rule.mode} onValueChange={(m) => updateMasterRule(cid, { mode: m })}>
                          <SelectTrigger className="w-56 h-8 rounded-sm text-xs bg-white">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="flat">Nolo: Margine unico (tutte le aree)</SelectItem>
                            <SelectItem value="area">Nolo: Differenziato per Macro-Area</SelectItem>
                          </SelectContent>
                        </Select>
                      )}
                    </div>

                    {isDomesticOnly || rule.mode === "flat" ? (
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] text-slate-600">
                          {isDomesticOnly ? "Margine Nolo Base Italia (%)" : "Margine Nolo Base (Italia, Europa, Mondo)"}
                        </span>
                        <div className="flex items-center gap-1">
                          <Input
                            type="number"
                            step="0.5"
                            min="0"
                            value={rule.flat}
                            onChange={(e) => {
                              const v = Math.max(0, parseFloat(e.target.value) || 0);
                              updateMasterRule(cid, { mode: "flat", flat: v, domestic: v, europe: v, world: v });
                            }}
                            className="w-24 rounded-sm h-8 text-xs font-bold text-right bg-white"
                          />
                          <span className="text-xs font-bold text-slate-600">%</span>
                        </div>
                      </div>
                    ) : (
                      <div className="grid grid-cols-3 gap-2">
                        <div>
                          <Label className="label-caps text-[10px]">Nolo Italia %</Label>
                          <Input
                            type="number"
                            step="0.5"
                            min="0"
                            value={rule.domestic}
                            onChange={(e) => updateMasterRule(cid, { domestic: Math.max(0, parseFloat(e.target.value) || 0) })}
                            className="mt-0.5 rounded-sm h-8 text-xs font-bold text-right bg-white"
                          />
                        </div>
                        <div>
                          <Label className="label-caps text-[10px]">Nolo Europa %</Label>
                          <Input
                            type="number"
                            step="0.5"
                            min="0"
                            value={rule.europe}
                            onChange={(e) => updateMasterRule(cid, { europe: Math.max(0, parseFloat(e.target.value) || 0) })}
                            className="mt-0.5 rounded-sm h-8 text-xs font-bold text-right bg-white"
                          />
                        </div>
                        <div>
                          <Label className="label-caps text-[10px]">Nolo Mondo %</Label>
                          <Input
                            type="number"
                            step="0.5"
                            min="0"
                            value={rule.world}
                            onChange={(e) => updateMasterRule(cid, { world: Math.max(0, parseFloat(e.target.value) || 0) })}
                            className="mt-0.5 rounded-sm h-8 text-xs font-bold text-right bg-white"
                          />
                        </div>
                      </div>
                    )}

                    <div className="pt-2 border-t border-orange-200/80 flex items-center justify-between gap-2">
                      <span className="text-[11px] font-semibold text-orange-900">Margine Supplementi % (unico su tutti i supplementi)</span>
                      <div className="flex items-center gap-1">
                        <Input
                          type="number"
                          step="0.5"
                          min="0"
                          value={rule.surcharge_percent ?? 0}
                          onChange={(e) => updateMasterRule(cid, { surcharge_percent: Math.max(0, parseFloat(e.target.value) || 0) })}
                          className="w-24 rounded-sm h-8 text-xs font-bold text-right bg-white"
                        />
                        <span className="text-xs font-bold text-slate-600">%</span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="flex justify-end gap-2 pt-2">
                  {schema.auth_type === "account_link" ? (
                    <Button onClick={() => authMasterCarrier(cid)} className="bg-slate-900 hover:bg-slate-800 rounded-sm h-9 text-xs">
                      <ShieldCheck size={15} className="mr-1.5" /> Salva &amp; Autentica Account
                    </Button>
                  ) : (
                    <Button onClick={() => saveMasterCarrier(cid)} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-9 text-xs">
                      Salva Codice &amp; Margine
                    </Button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* DIALOG ESITO AUDIT ANTI-FRODE SPEDIZIONI ANNULLATE */}
      <Dialog open={!!auditResult} onOpenChange={(o) => !o && setAuditResult(null)}>
        <DialogContent className="max-w-2xl rounded-sm max-h-[85vh] overflow-y-auto">
          {auditResult && (
            <>
              <DialogHeader>
                <DialogTitle style={{ fontFamily: "Chivo" }}>
                  Esito Verifica Spedizioni Annullate
                </DialogTitle>
              </DialogHeader>
              <div className="space-y-4 text-sm">
                <div className="grid grid-cols-2 gap-3">
                  <div className="bg-slate-50 border border-slate-200 rounded-sm p-3">
                    <div className="label-caps text-slate-500">Controllate (ultimi 30 gg)</div>
                    <div className="text-2xl font-black font-mono mt-0.5">{auditResult.checked || 0}</div>
                  </div>
                  <div className={`border rounded-sm p-3 ${auditResult.flagged > 0 ? "bg-red-50 border-red-300 text-red-900" : "bg-emerald-50 border-emerald-200 text-emerald-900"}`}>
                    <div className="label-caps">Anomalie Rilevate</div>
                    <div className="text-2xl font-black font-mono mt-0.5">{auditResult.flagged || 0}</div>
                  </div>
                </div>

                {auditResult.details?.length > 0 ? (
                  <div className="border border-slate-200 rounded-sm overflow-hidden text-xs">
                    <table className="w-full text-left">
                      <thead className="bg-slate-100">
                        <tr>
                          <th className="p-2.5">Tracking</th>
                          <th className="p-2.5">Corriere</th>
                          <th className="p-2.5">Reseller</th>
                          <th className="p-2.5">Stato Rilevato</th>
                          <th className="p-2.5 text-right">Ri-addebito</th>
                        </tr>
                      </thead>
                      <tbody>
                        {auditResult.details.map((d) => (
                          <tr key={d.shipment_id} className="border-t">
                            <td className="p-2.5 font-mono font-bold">{d.tracking_number}</td>
                            <td className="p-2.5">{d.carrier}</td>
                            <td className="p-2.5">{d.reseller_name}</td>
                            <td className="p-2.5 font-semibold text-red-700">{d.detected_status}</td>
                            <td className="p-2.5 text-right font-mono font-bold">
                              {d.recharged_amount > 0 ? `€ ${Number(d.recharged_amount).toFixed(2)}` : "Fine mese"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-sm p-4 text-center">
                    Nessuna spedizione annullata risulta affidata al corriere.
                  </div>
                )}

                <div className="flex justify-end">
                  <Button variant="outline" onClick={() => setAuditResult(null)} className="rounded-sm">Chiudi</Button>
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* DIALOG LISTINO COSTI & LIMITI POSTE ITALIANE MASTER */}
      <Dialog open={posteCardOpen} onOpenChange={setPosteCardOpen}>
        <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto rounded-sm">
          <DialogHeader>
            <div className="flex items-center justify-between gap-2 flex-wrap pr-6">
              <DialogTitle style={{ fontFamily: "Chivo" }}>Listino Costi &amp; Limiti Master · Poste Italiane (PDB)</DialogTitle>
              <label className="inline-flex items-center gap-1.5 bg-slate-900 hover:bg-slate-800 text-white px-3 py-1.5 rounded-sm text-xs font-semibold cursor-pointer">
                <UploadSimple size={14} /> Importa da Excel Poste (.xlsx)
                <input
                  type="file"
                  accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                  className="hidden"
                  onChange={(e) => handleImportPosteXlsx(e.target.files?.[0])}
                />
              </label>
            </div>
          </DialogHeader>

          <div className="space-y-5 text-xs">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div className="lg:col-span-7 space-y-4">
                <div className="border border-slate-200 rounded-sm overflow-hidden bg-white">
                  <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                    <span className="label-caps text-slate-800">Scaglioni Peso Italia Standard (€)</span>
                    <Button type="button" size="sm" variant="outline" onClick={() => addTierGeneric(setPosteCardDraft, "tiers", 5, 1.5)} className="h-7 rounded-sm text-[11px]">
                      <Plus size={12} className="mr-1" /> Fascia IT
                    </Button>
                  </div>
                  <table className="w-full text-left">
                    <thead className="bg-slate-50/70 border-b border-slate-200 text-[10px] uppercase text-slate-500">
                      <tr>
                        <th className="p-2">Da (kg)</th>
                        <th className="p-2">A (kg)</th>
                        <th className="p-2">Costo Base (€)</th>
                        <th className="p-2 w-8"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {(posteCardDraft.tiers || []).map((t, idx) => (
                        <tr key={idx} className="border-b border-slate-100">
                          <td className="p-1.5"><Input type="number" step="0.5" min="0" value={t.min_kg} onChange={(e) => updateTierGeneric(setPosteCardDraft, "tiers", idx, "min_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.5" min="0.1" value={t.max_kg} onChange={(e) => updateTierGeneric(setPosteCardDraft, "tiers", idx, "max_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.01" min="0" value={t.base_cost} onChange={(e) => updateTierGeneric(setPosteCardDraft, "tiers", idx, "base_cost", e.target.value)} className="h-8 rounded-sm font-mono text-xs font-bold" /></td>
                          <td className="p-1.5 text-center"><button type="button" onClick={() => removeTierGeneric(setPosteCardDraft, "tiers", idx)} className="text-slate-400 hover:text-red-600 p-1"><Trash size={14} /></button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="border border-slate-200 rounded-sm overflow-hidden bg-white">
                  <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                    <span className="label-caps text-slate-800">Scaglioni Peso Europa International Plus (€)</span>
                    <Button type="button" size="sm" variant="outline" onClick={() => addTierGeneric(setPosteCardDraft, "europe_tiers", 5, 4)} className="h-7 rounded-sm text-[11px]">
                      <Plus size={12} className="mr-1" /> Fascia UE
                    </Button>
                  </div>
                  <table className="w-full text-left">
                    <thead className="bg-slate-50/70 border-b border-slate-200 text-[10px] uppercase text-slate-500">
                      <tr>
                        <th className="p-2">Da (kg)</th>
                        <th className="p-2">A (kg)</th>
                        <th className="p-2">Costo Base (€)</th>
                        <th className="p-2 w-8"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {(posteCardDraft.europe_tiers || []).map((t, idx) => (
                        <tr key={idx} className="border-b border-slate-100">
                          <td className="p-1.5"><Input type="number" step="0.5" min="0" value={t.min_kg} onChange={(e) => updateTierGeneric(setPosteCardDraft, "europe_tiers", idx, "min_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.5" min="0.1" value={t.max_kg} onChange={(e) => updateTierGeneric(setPosteCardDraft, "europe_tiers", idx, "max_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.01" min="0" value={t.base_cost} onChange={(e) => updateTierGeneric(setPosteCardDraft, "europe_tiers", idx, "base_cost", e.target.value)} className="h-8 rounded-sm font-mono text-xs font-bold" /></td>
                          <td className="p-1.5 text-center"><button type="button" onClick={() => removeTierGeneric(setPosteCardDraft, "europe_tiers", idx)} className="text-slate-400 hover:text-red-600 p-1"><Trash size={14} /></button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="border border-slate-200 rounded-sm overflow-hidden bg-white">
                  <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                    <span className="label-caps text-slate-800">Scaglioni Peso Mondo Extra-UE (€)</span>
                    <Button type="button" size="sm" variant="outline" onClick={() => addTierGeneric(setPosteCardDraft, "world_tiers", 5, 10)} className="h-7 rounded-sm text-[11px]">
                      <Plus size={12} className="mr-1" /> Fascia Mondo
                    </Button>
                  </div>
                  <table className="w-full text-left">
                    <thead className="bg-slate-50/70 border-b border-slate-200 text-[10px] uppercase text-slate-500">
                      <tr>
                        <th className="p-2">Da (kg)</th>
                        <th className="p-2">A (kg)</th>
                        <th className="p-2">Costo Base (€)</th>
                        <th className="p-2 w-8"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {(posteCardDraft.world_tiers || []).map((t, idx) => (
                        <tr key={idx} className="border-b border-slate-100">
                          <td className="p-1.5"><Input type="number" step="0.5" min="0" value={t.min_kg} onChange={(e) => updateTierGeneric(setPosteCardDraft, "world_tiers", idx, "min_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.5" min="0.1" value={t.max_kg} onChange={(e) => updateTierGeneric(setPosteCardDraft, "world_tiers", idx, "max_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.01" min="0" value={t.base_cost} onChange={(e) => updateTierGeneric(setPosteCardDraft, "world_tiers", idx, "base_cost", e.target.value)} className="h-8 rounded-sm font-mono text-xs font-bold" /></td>
                          <td className="p-1.5 text-center"><button type="button" onClick={() => removeTierGeneric(setPosteCardDraft, "world_tiers", idx)} className="text-slate-400 hover:text-red-600 p-1"><Trash size={14} /></button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="bg-amber-50/60 border border-amber-200 rounded-sm p-3.5 space-y-2">
                  <div className="label-caps text-amber-950">Limiti Tecnici &amp; Fattibilità Poste (Filtro Preventivatore)</div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                    <div>
                      <Label className="label-caps text-[10px]">Max Collo IT (kg)</Label>
                      <Input
                        type="number"
                        step="0.5"
                        min="1"
                        value={posteCardDraft.limits?.max_parcel_weight_kg ?? 30}
                        onChange={(e) => setPosteCardDraft({
                          ...posteCardDraft,
                          limits: { ...(posteCardDraft.limits || {}), max_parcel_weight_kg: parseFloat(e.target.value) || 30 },
                        })}
                        className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                      />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Max Collo Estero (kg)</Label>
                      <Input
                        type="number"
                        step="0.5"
                        min="1"
                        value={posteCardDraft.limits?.intl_max_parcel_weight_kg ?? 70}
                        onChange={(e) => setPosteCardDraft({
                          ...posteCardDraft,
                          limits: { ...(posteCardDraft.limits || {}), intl_max_parcel_weight_kg: parseFloat(e.target.value) || 70 },
                        })}
                        className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                      />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Lato Max IT (cm)</Label>
                      <Input
                        type="number"
                        step="5"
                        min="10"
                        value={posteCardDraft.limits?.max_side_cm ?? 150}
                        onChange={(e) => setPosteCardDraft({
                          ...posteCardDraft,
                          limits: { ...(posteCardDraft.limits || {}), max_side_cm: parseFloat(e.target.value) || 150 },
                        })}
                        className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                      />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Somma Lati IT (cm)</Label>
                      <Input
                        type="number"
                        step="5"
                        min="30"
                        value={posteCardDraft.limits?.max_sum_sides_cm ?? 225}
                        onChange={(e) => setPosteCardDraft({
                          ...posteCardDraft,
                          limits: { ...(posteCardDraft.limits || {}), max_sum_sides_cm: parseFloat(e.target.value) || 225 },
                        })}
                        className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                      />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Max Locker/PUDO (kg)</Label>
                      <Input
                        type="number"
                        step="0.5"
                        min="1"
                        value={posteCardDraft.limits?.pudo_max_weight_kg ?? 15}
                        onChange={(e) => setPosteCardDraft({
                          ...posteCardDraft,
                          limits: { ...(posteCardDraft.limits || {}), pudo_max_weight_kg: parseFloat(e.target.value) || 15 },
                        })}
                        className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                      />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Dim. Locker (cm)</Label>
                      <Input
                        type="text"
                        value={posteCardDraft.limits?.pudo_max_dimensions_cm || "36x37x56"}
                        onChange={(e) => setPosteCardDraft({
                          ...posteCardDraft,
                          limits: { ...(posteCardDraft.limits || {}), pudo_max_dimensions_cm: e.target.value },
                        })}
                        className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                      />
                    </div>
                  </div>
                </div>
              </div>

              <div className="lg:col-span-5 space-y-3 bg-slate-50 border border-slate-200 rounded-sm p-3.5">
                <div className="label-caps text-orange-700">Parametri &amp; Supplementi Poste</div>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <Label className="label-caps text-[10px]">Supplemento Express IT (€)</Label>
                    <Input type="number" step="0.1" min="0" value={posteCardDraft.express_surcharge_it ?? 1.6} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, express_surcharge_it: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Carburante (%)</Label>
                    <Input type="number" step="0.5" min="0" value={posteCardDraft.fuel_percent ?? 5} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, fuel_percent: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Peso/Vol IT (kg/m³)</Label>
                    <Input type="number" step="10" min="50" value={posteCardDraft.volumetric_kg_per_mc ?? 300} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, volumetric_kg_per_mc: parseFloat(e.target.value) || 300 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Peso/Vol Estero (kg/m³)</Label>
                    <Input type="number" step="10" min="50" value={posteCardDraft.europe_volumetric_kg_per_mc ?? 200} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, europe_volumetric_kg_per_mc: parseFloat(e.target.value) || 200 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Addizionale Isole (€)</Label>
                    <Input type="number" step="0.5" min="0" value={posteCardDraft.islands_surcharge ?? 6.5} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, islands_surcharge: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Collo Voluminoso (€)</Label>
                    <Input type="number" step="0.5" min="0" value={posteCardDraft.oversize_fixed ?? 4.5} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, oversize_fixed: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Contrassegno Fisso (€)</Label>
                    <Input type="number" step="0.1" min="0" value={posteCardDraft.cod_fixed ?? 3.5} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, cod_fixed: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Contrassegno (%)</Label>
                    <Input type="number" step="0.1" min="0" value={posteCardDraft.cod_percent ?? 0} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, cod_percent: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Copertura Full Min (€)</Label>
                    <Input type="number" step="0.5" min="0" value={posteCardDraft.insurance_min ?? 3.5} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, insurance_min: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Copertura Full (%)</Label>
                    <Input type="number" step="0.1" min="0" value={posteCardDraft.insurance_percent ?? 0.6} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, insurance_percent: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Consegna Sabato (€)</Label>
                    <Input type="number" step="0.5" min="0" value={posteCardDraft.saturday_fixed ?? 6} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, saturday_fixed: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Ritiro a Domicilio (€)</Label>
                    <Input type="number" step="0.5" min="0" value={posteCardDraft.pickup_fixed ?? 2} onChange={(e) => setPosteCardDraft({ ...posteCardDraft, pickup_fixed: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                </div>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
              <Button variant="outline" onClick={() => setPosteCardOpen(false)} className="rounded-sm">Annulla</Button>
              <Button onClick={savePosteRateCard} disabled={savingPosteCard} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {savingPosteCard ? "Salvataggio…" : "Salva Listino & Limiti Poste"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* DIALOG LISTINO COSTI & LIMITI BRT / DPD MASTER */}
      <Dialog open={brtCardOpen} onOpenChange={setBrtCardOpen}>
        <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto rounded-sm">
          <DialogHeader>
            <div className="flex items-center justify-between gap-2 flex-wrap pr-6">
              <DialogTitle style={{ fontFamily: "Chivo" }}>Listino Costi &amp; Limiti Master · BRT Italia &amp; DPD Europa</DialogTitle>
              <label className="inline-flex items-center gap-1.5 bg-slate-900 hover:bg-slate-800 text-white px-3 py-1.5 rounded-sm text-xs font-semibold cursor-pointer">
                <UploadSimple size={14} /> Importa da Excel BRT (.xlsx)
                <input
                  type="file"
                  accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                  className="hidden"
                  onChange={(e) => handleImportBrtXlsx(e.target.files?.[0])}
                />
              </label>
            </div>
          </DialogHeader>

          <div className="space-y-5 text-xs">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div className="lg:col-span-7 space-y-4">
                <div className="border border-slate-200 rounded-sm overflow-hidden bg-white">
                  <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                    <span className="label-caps text-slate-800">Scaglioni Peso Italia BRT (€)</span>
                    <Button type="button" size="sm" variant="outline" onClick={() => addTierGeneric(setBrtCardDraft, "tiers", 10, 3)} className="h-7 rounded-sm text-[11px]">
                      <Plus size={12} className="mr-1" /> Fascia IT
                    </Button>
                  </div>
                  <table className="w-full text-left">
                    <thead className="bg-slate-50/70 border-b border-slate-200 text-[10px] uppercase text-slate-500">
                      <tr>
                        <th className="p-2">Da (kg)</th>
                        <th className="p-2">A (kg)</th>
                        <th className="p-2">Costo Base (€)</th>
                        <th className="p-2 w-8"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {(brtCardDraft.tiers || []).map((t, idx) => (
                        <tr key={idx} className="border-b border-slate-100">
                          <td className="p-1.5"><Input type="number" step="0.5" min="0" value={t.min_kg} onChange={(e) => updateTierGeneric(setBrtCardDraft, "tiers", idx, "min_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.5" min="0.1" value={t.max_kg} onChange={(e) => updateTierGeneric(setBrtCardDraft, "tiers", idx, "max_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.01" min="0" value={t.base_cost} onChange={(e) => updateTierGeneric(setBrtCardDraft, "tiers", idx, "base_cost", e.target.value)} className="h-8 rounded-sm font-mono text-xs font-bold" /></td>
                          <td className="p-1.5 text-center"><button type="button" onClick={() => removeTierGeneric(setBrtCardDraft, "tiers", idx)} className="text-slate-400 hover:text-red-600 p-1"><Trash size={14} /></button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="border border-slate-200 rounded-sm overflow-hidden bg-white">
                  <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                    <span className="label-caps text-slate-800">Scaglioni Peso Europa DPD (€)</span>
                    <Button type="button" size="sm" variant="outline" onClick={() => addTierGeneric(setBrtCardDraft, "europe_tiers", 10, 5)} className="h-7 rounded-sm text-[11px]">
                      <Plus size={12} className="mr-1" /> Fascia UE
                    </Button>
                  </div>
                  <table className="w-full text-left">
                    <thead className="bg-slate-50/70 border-b border-slate-200 text-[10px] uppercase text-slate-500">
                      <tr>
                        <th className="p-2">Da (kg)</th>
                        <th className="p-2">A (kg)</th>
                        <th className="p-2">Costo Base (€)</th>
                        <th className="p-2 w-8"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {(brtCardDraft.europe_tiers || []).map((t, idx) => (
                        <tr key={idx} className="border-b border-slate-100">
                          <td className="p-1.5"><Input type="number" step="0.5" min="0" value={t.min_kg} onChange={(e) => updateTierGeneric(setBrtCardDraft, "europe_tiers", idx, "min_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.5" min="0.1" value={t.max_kg} onChange={(e) => updateTierGeneric(setBrtCardDraft, "europe_tiers", idx, "max_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" /></td>
                          <td className="p-1.5"><Input type="number" step="0.01" min="0" value={t.base_cost} onChange={(e) => updateTierGeneric(setBrtCardDraft, "europe_tiers", idx, "base_cost", e.target.value)} className="h-8 rounded-sm font-mono text-xs font-bold" /></td>
                          <td className="p-1.5 text-center"><button type="button" onClick={() => removeTierGeneric(setBrtCardDraft, "europe_tiers", idx)} className="text-slate-400 hover:text-red-600 p-1"><Trash size={14} /></button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="bg-red-50/50 border border-red-200 rounded-sm p-3.5 space-y-2">
                  <div className="label-caps text-red-900">Limiti Tecnici &amp; Fattibilità (Filtro Preventivatore)</div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                    <div>
                      <Label className="label-caps text-[10px]">Max Collo IT (kg)</Label>
                      <Input type="number" step="0.5" min="1" value={brtCardDraft.limits?.max_parcel_weight_kg ?? 50} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, limits: { ...(brtCardDraft.limits || {}), max_parcel_weight_kg: parseFloat(e.target.value) || 50 } })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Max Collo DPD UE (kg)</Label>
                      <Input type="number" step="0.5" min="1" value={brtCardDraft.limits?.dpd_max_parcel_weight_kg ?? 31.5} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, limits: { ...(brtCardDraft.limits || {}), dpd_max_parcel_weight_kg: parseFloat(e.target.value) || 31.5 } })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Lato Max IT (cm)</Label>
                      <Input type="number" step="5" min="10" value={brtCardDraft.limits?.max_side_cm ?? 180} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, limits: { ...(brtCardDraft.limits || {}), max_side_cm: parseFloat(e.target.value) || 180 } })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Somma Lati Max (cm)</Label>
                      <Input type="number" step="10" min="50" value={brtCardDraft.limits?.max_sum_sides_cm ?? 300} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, limits: { ...(brtCardDraft.limits || {}), max_sum_sides_cm: parseFloat(e.target.value) || 300 } })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                    </div>
                  </div>
                </div>
              </div>

              <div className="lg:col-span-5 space-y-3 bg-slate-50 border border-slate-200 rounded-sm p-3.5">
                <div className="label-caps text-orange-700">Parametri &amp; Supplementi BRT / DPD</div>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <Label className="label-caps text-[10px]">Peso/Vol IT (kg/m³)</Label>
                    <Input type="number" step="10" min="50" value={brtCardDraft.volumetric_kg_per_mc ?? 300} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, volumetric_kg_per_mc: parseFloat(e.target.value) || 300 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Peso/Vol DPD UE (kg/m³)</Label>
                    <Input type="number" step="10" min="50" value={brtCardDraft.europe_volumetric_kg_per_mc ?? 200} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, europe_volumetric_kg_per_mc: parseFloat(e.target.value) || 200 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Eccedenza IT (€/kg)</Label>
                    <Input type="number" step="0.01" min="0" value={brtCardDraft.over_max_per_kg ?? 0.25} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, over_max_per_kg: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Eccedenza UE (€/kg)</Label>
                    <Input type="number" step="0.01" min="0" value={brtCardDraft.europe_over_max_per_kg ?? 0.85} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, europe_over_max_per_kg: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Carburante (%)</Label>
                    <Input type="number" step="0.5" min="0" value={brtCardDraft.fuel_percent ?? 8} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, fuel_percent: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Addizionale Isole (€)</Label>
                    <Input type="number" step="0.5" min="0" value={brtCardDraft.islands_surcharge ?? 14} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, islands_surcharge: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Ritiro / Presa (€)</Label>
                    <Input type="number" step="0.5" min="0" value={brtCardDraft.pickup_fixed ?? 2.5} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, pickup_fixed: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Contrassegno Fisso (€)</Label>
                    <Input type="number" step="0.1" min="0" value={brtCardDraft.cod_fixed ?? 3} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, cod_fixed: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Contrassegno (%)</Label>
                    <Input type="number" step="0.1" min="0" value={brtCardDraft.cod_percent ?? 0} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, cod_percent: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Assicurazione Min (€)</Label>
                    <Input type="number" step="0.5" min="0" value={brtCardDraft.insurance_min ?? 3} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, insurance_min: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Assicurazione (%)</Label>
                    <Input type="number" step="0.1" min="0" value={brtCardDraft.insurance_percent ?? 0.5} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, insurance_percent: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Consegna Privato (€)</Label>
                    <Input type="number" step="0.1" min="0" value={brtCardDraft.residential_fixed ?? 1.8} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, residential_fixed: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                  <div className="col-span-2">
                    <Label className="label-caps text-[10px]">Consegna Sabato (€)</Label>
                    <Input type="number" step="0.5" min="0" value={brtCardDraft.saturday_fixed ?? 7.5} onChange={(e) => setBrtCardDraft({ ...brtCardDraft, saturday_fixed: parseFloat(e.target.value) || 0 })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                  </div>
                </div>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
              <Button variant="outline" onClick={() => setBrtCardOpen(false)} className="rounded-sm">Annulla</Button>
              <Button onClick={saveBrtRateCard} disabled={savingBrtCard} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {savingBrtCard ? "Salvataggio…" : "Salva Listino Costi BRT / DPD"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* DIALOG LISTINO COSTI & LIMITI GLS MASTER */}
      <Dialog open={glsCardOpen} onOpenChange={setGlsCardOpen}>
        <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto rounded-sm">
          <DialogHeader>
            <div className="flex items-center justify-between gap-2 flex-wrap pr-6">
              <DialogTitle style={{ fontFamily: "Chivo" }}>Listino Costi &amp; Limiti Master · GLS Italy (Solo Italia)</DialogTitle>
              <label className="inline-flex items-center gap-1.5 bg-slate-900 hover:bg-slate-800 text-white px-3 py-1.5 rounded-sm text-xs font-semibold cursor-pointer">
                <UploadSimple size={14} /> Importa da Excel GLS (.xlsx)
                <input
                  type="file"
                  accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                  className="hidden"
                  onChange={(e) => handleImportGlsXlsx(e.target.files?.[0])}
                />
              </label>
            </div>
          </DialogHeader>

          <div className="space-y-5 text-xs">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div className="lg:col-span-7 space-y-4">
                <div className="border border-slate-200 rounded-sm overflow-hidden bg-white">
                  <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                    <span className="label-caps text-slate-800">Scaglioni Peso Italia Terraferma (€)</span>
                    <Button type="button" size="sm" variant="outline" onClick={() => addTierGeneric(setGlsCardDraft, "tiers", 10, 2)} className="h-7 rounded-sm text-[11px]">
                      <Plus size={12} className="mr-1" /> Aggiungi Fascia
                    </Button>
                  </div>
                  <table className="w-full text-left">
                    <thead className="bg-slate-50/70 border-b border-slate-200 text-[10px] uppercase text-slate-500">
                      <tr>
                        <th className="p-2">Da (kg)</th>
                        <th className="p-2">A (kg)</th>
                        <th className="p-2">Costo Base (€)</th>
                        <th className="p-2">Addiz. (€)</th>
                        <th className="p-2 w-8"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {(glsCardDraft.tiers || []).map((t, idx) => (
                        <tr key={idx} className="border-b border-slate-100">
                          <td className="p-1.5">
                            <Input type="number" step="0.5" min="0" value={t.min_kg} onChange={(e) => updateTierGeneric(setGlsCardDraft, "tiers", idx, "min_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" />
                          </td>
                          <td className="p-1.5">
                            <Input type="number" step="0.5" min="0.1" value={t.max_kg} onChange={(e) => updateTierGeneric(setGlsCardDraft, "tiers", idx, "max_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" />
                          </td>
                          <td className="p-1.5">
                            <Input type="number" step="0.01" min="0" value={t.base_cost} onChange={(e) => updateTierGeneric(setGlsCardDraft, "tiers", idx, "base_cost", e.target.value)} className="h-8 rounded-sm font-mono text-xs font-bold" />
                          </td>
                          <td className="p-1.5">
                            <Input type="number" step="0.01" min="0" value={t.extra_cost ?? 0} onChange={(e) => updateTierGeneric(setGlsCardDraft, "tiers", idx, "extra_cost", e.target.value)} className="h-8 rounded-sm font-mono text-xs" />
                          </td>
                          <td className="p-1.5 text-center">
                            <button type="button" onClick={() => removeTierGeneric(setGlsCardDraft, "tiers", idx)} className="text-slate-400 hover:text-red-600 p-1">
                              <Trash size={14} />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="bg-blue-50/50 border border-blue-200 rounded-sm p-3.5 space-y-2">
                  <div className="label-caps text-blue-950">Limiti Tecnici &amp; Fattibilità GLS (Filtro Preventivatore)</div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                    <div>
                      <Label className="label-caps text-[10px]">Max Collo (kg)</Label>
                      <Input type="number" step="1" min="1" value={glsCardDraft.limits?.max_parcel_weight_kg ?? 70} onChange={(e) => setGlsCardDraft({ ...glsCardDraft, limits: { ...(glsCardDraft.limits || {}), max_parcel_weight_kg: parseFloat(e.target.value) || 70 } })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Max Spediz. (kg)</Label>
                      <Input type="number" step="5" min="1" value={glsCardDraft.limits?.max_shipment_weight_kg ?? 500} onChange={(e) => setGlsCardDraft({ ...glsCardDraft, limits: { ...(glsCardDraft.limits || {}), max_shipment_weight_kg: parseFloat(e.target.value) || 500 } })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Lato Max (cm)</Label>
                      <Input type="number" step="5" min="10" value={glsCardDraft.limits?.max_side_cm ?? 200} onChange={(e) => setGlsCardDraft({ ...glsCardDraft, limits: { ...(glsCardDraft.limits || {}), max_side_cm: parseFloat(e.target.value) || 200 } })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                    </div>
                    <div>
                      <Label className="label-caps text-[10px]">Somma Lati (cm)</Label>
                      <Input type="number" step="10" min="50" value={glsCardDraft.limits?.max_sum_sides_cm ?? 300} onChange={(e) => setGlsCardDraft({ ...glsCardDraft, limits: { ...(glsCardDraft.limits || {}), max_sum_sides_cm: parseFloat(e.target.value) || 300 } })} className="mt-1 h-8 rounded-sm bg-white font-mono text-xs" />
                    </div>
                  </div>
                </div>
              </div>

              <div className="lg:col-span-5 space-y-3 bg-slate-50 border border-slate-200 rounded-sm p-3.5">
                <div className="label-caps text-orange-700">Parametri &amp; Supplementi Contrattuali</div>

                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <Label className="label-caps text-[10px]">Rapporto Peso/Vol (kg/m³)*</Label>
                    <Input
                      type="number"
                      step="10"
                      min="50"
                      value={glsCardDraft.volumetric_kg_per_mc ?? 250}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, volumetric_kg_per_mc: parseFloat(e.target.value) || 250 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Eccedenza oltre max kg (€/kg)</Label>
                    <Input
                      type="number"
                      step="0.01"
                      min="0"
                      value={glsCardDraft.over_max_per_kg ?? 0.24}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, over_max_per_kg: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Supplemento Carburante (%)</Label>
                    <Input
                      type="number"
                      step="0.5"
                      min="0"
                      value={glsCardDraft.fuel_percent ?? 6}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, fuel_percent: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Addizionale Isole (€)</Label>
                    <Input
                      type="number"
                      step="0.5"
                      min="0"
                      value={glsCardDraft.islands_surcharge ?? 17}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, islands_surcharge: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Località Disagiate (€)</Label>
                    <Input
                      type="number"
                      step="0.5"
                      min="0"
                      value={glsCardDraft.remote_area_fixed ?? 0}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, remote_area_fixed: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Fuori Misura (&gt;120cm/35kg) (€)</Label>
                    <Input
                      type="number"
                      step="0.5"
                      min="0"
                      value={glsCardDraft.oversize_fixed ?? 5}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, oversize_fixed: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Ritiro a Domicilio / Presa (€)</Label>
                    <Input
                      type="number"
                      step="0.5"
                      min="0"
                      value={glsCardDraft.pickup_fixed ?? 0}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, pickup_fixed: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Sardegna 0-5 kg (€)</Label>
                    <Input
                      type="number"
                      step="0.1"
                      min="0"
                      placeholder="3.50"
                      value={glsCardDraft.sardinia_first_tier_override ?? ""}
                      onChange={(e) => setGlsCardDraft({
                        ...glsCardDraft,
                        sardinia_first_tier_override: e.target.value === "" ? null : parseFloat(e.target.value),
                      })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Contrassegno Fisso (€)</Label>
                    <Input
                      type="number"
                      step="0.1"
                      min="0"
                      value={glsCardDraft.cod_fixed ?? 2}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, cod_fixed: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Contrassegno (%)</Label>
                    <Input
                      type="number"
                      step="0.1"
                      min="0"
                      value={glsCardDraft.cod_percent ?? 0}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, cod_percent: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Assicurazione Min (€)</Label>
                    <Input
                      type="number"
                      step="0.5"
                      min="0"
                      value={glsCardDraft.insurance_min ?? 0}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, insurance_min: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Assicurazione (%)</Label>
                    <Input
                      type="number"
                      step="0.1"
                      min="0"
                      value={glsCardDraft.insurance_percent ?? 0}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, insurance_percent: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Consegna Privato (€)</Label>
                    <Input
                      type="number"
                      step="0.1"
                      min="0"
                      value={glsCardDraft.residential_fixed ?? 0}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, residential_fixed: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Consegna Sabato (€)</Label>
                    <Input
                      type="number"
                      step="0.5"
                      min="0"
                      value={glsCardDraft.saturday_fixed ?? 0}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, saturday_fixed: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                </div>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
              <Button variant="outline" onClick={() => setGlsCardOpen(false)} className="rounded-sm">Annulla</Button>
              <Button onClick={saveGlsRateCard} disabled={savingGlsCard} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {savingGlsCard ? "Salvataggio…" : "Salva Listino Costi GLS"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* DIALOG RICARICA SALDO RESELLER */}
      <Dialog open={!!topupTarget} onOpenChange={(o) => !o && setTopupTarget(null)}>
        <DialogContent className="max-w-md rounded-sm">
          {topupTarget && (
            <>
              <DialogHeader><DialogTitle style={{ fontFamily: "Chivo" }}>Accredita Credito — {topupTarget.company_name}</DialogTitle></DialogHeader>
              <div className="space-y-4 text-sm">
                <div className="bg-slate-50 p-3 rounded-sm border">
                  Saldo attuale: <b>€ {Number(topupTarget.credit_balance || 0).toFixed(2)}</b>
                </div>
                <div>
                  <Label className="label-caps">Importo da accreditare (€)</Label>
                  <Input type="number" step="10" value={topupAmount} onChange={(e) => setTopupAmount(e.target.value)} className="mt-1 rounded-sm h-10" />
                </div>
                <div>
                  <Label className="label-caps">Causale / Riferimento Bonifico</Label>
                  <Input placeholder="Es. Bonifico CRO 123456" value={topupNote} onChange={(e) => setTopupNote(e.target.value)} className="mt-1 rounded-sm h-10" />
                </div>
                <div className="flex justify-end gap-2">
                  <Button variant="outline" onClick={() => setTopupTarget(null)} className="rounded-sm">Annulla</Button>
                  <Button onClick={submitTopup} className="bg-green-600 hover:bg-green-700 rounded-sm">Conferma Accredito</Button>
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* DIALOG MODIFICA / CREAZIONE RESELLER */}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-4xl rounded-sm max-h-[90vh] overflow-y-auto">
          <DialogHeader><DialogTitle style={{ fontFamily: "Chivo" }}>{editing ? "Configura" : "Nuovo"} Reseller</DialogTitle></DialogHeader>
          <div className="space-y-5">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div><Label className="label-caps">Ragione Sociale*</Label><Input value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} className="mt-1 rounded-sm h-10" /></div>
              <div><Label className="label-caps">Email Login Reseller*</Label><Input type="email" disabled={!!editing} value={form.admin_email} onChange={(e) => setForm({ ...form, admin_email: e.target.value })} className="mt-1 rounded-sm h-10" /></div>
              <div><Label className="label-caps">Email Ricezione Notifiche (Registrazioni / Avvisi)</Label><Input type="email" value={form.notification_email || ""} onChange={(e) => setForm({ ...form, notification_email: e.target.value })} placeholder={form.admin_email || "notifiche@reseller.it"} className="mt-1 rounded-sm h-10" /></div>
              {!editing && <div><Label className="label-caps">Password*</Label><Input value={form.admin_password} onChange={(e) => setForm({ ...form, admin_password: e.target.value })} className="mt-1 rounded-sm h-10" /></div>}
              <div>
                <Label className="label-caps">Pagamento Spedizioni (Consumo LdV)</Label>
                <Select value={form.billing_type} onValueChange={handleBillingTypeChange}>
                  <SelectTrigger className="mt-1 rounded-sm h-10"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="prepaid">Wallet Prepagato (Solo Spedizioni)</SelectItem>
                    <SelectItem value="postpaid">Fatturazione Fine Mese</SelectItem>
                    <SelectItem value="instant">Pagamento Istantaneo per LdV</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label className="label-caps">Pagamento Pacchetti &amp; Abbonamento</Label>
                <Select
                  value={form.subscription_billing_type || "instant"}
                  onValueChange={(v) => setForm({ ...form, subscription_billing_type: v })}
                >
                  <SelectTrigger className="mt-1 rounded-sm h-10"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="instant">Pagamento Istantaneo (Attivazione Autonoma)</SelectItem>
                    <SelectItem value="postpaid">Fatturazione Fine Mese (Approvazione Admin)</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label className="label-caps">Prossima Data Rinnovo Abbonamento</Label>
                <Input type="date" value={form.next_renewal_date || ""} onChange={(e) => setForm({ ...form, next_renewal_date: e.target.value })} className="mt-1 rounded-sm h-10 font-mono" />
              </div>
            </div>

            {/* PACCHETTI MODULARI COMPONIBILI */}
            <div className="bg-slate-900 text-white rounded-sm p-4 space-y-3">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div>
                  <div className="label-caps text-orange-400 flex items-center gap-1.5">
                    <Crown size={14} weight="fill" /> Pacchetti Modulari &amp; Canone Mensile
                  </div>
                  <div className="text-xs text-slate-300 mt-0.5">
                    Attiva uno o più moduli combinabili oppure seleziona un preset rapido.
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <Button type="button" size="sm" variant="outline" onClick={() => applyPackagePreset("ship_only")} className="h-7 text-[11px] rounded-sm bg-slate-800 border-slate-700 text-white hover:bg-slate-700">
                    Solo Ship Core
                  </Button>
                  <Button type="button" size="sm" variant="outline" onClick={() => applyPackagePreset("track_only")} className="h-7 text-[11px] rounded-sm bg-slate-800 border-slate-700 text-white hover:bg-slate-700">
                    Solo Track &amp; Alert
                  </Button>
                  <Button type="button" size="sm" variant="outline" onClick={() => applyPackagePreset("customs_only")} className="h-7 text-[11px] rounded-sm bg-slate-800 border-slate-700 text-white hover:bg-slate-700">
                    Solo Trade &amp; Dogana
                  </Button>
                  <Button type="button" size="sm" onClick={() => applyPackagePreset("full_suite")} className="h-7 text-[11px] rounded-sm bg-orange-600 hover:bg-orange-700 text-white">
                    Bundle Suite (-15%)
                  </Button>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {MODULAR_PACKAGE_DEFS.map((pkg) => {
                  const lockedByShipCore = (pkg.key === "agency_b2b" || pkg.key === "ecommerce_sync") && !form.packages?.ship_core;
                  const isDisabled = pkg.comingSoon || lockedByShipCore;
                  const checked = !isDisabled && !!form.packages?.[pkg.key];
                  const feeVal = form.package_fees?.[pkg.key] ?? pkg.defaultFee;
                  return (
                    <div
                      key={pkg.key}
                      className={`p-3 rounded-sm border transition-colors ${
                        isDisabled
                          ? "bg-slate-800/20 border-slate-800 opacity-60"
                          : checked
                          ? "bg-slate-800 border-orange-500"
                          : "bg-slate-800/40 border-slate-700"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <label className={`flex items-start gap-2 ${isDisabled ? "cursor-not-allowed" : "cursor-pointer"}`}>
                          <Checkbox
                            checked={checked}
                            disabled={isDisabled}
                            onCheckedChange={(v) => toggleModularPackage(pkg.key, !!v)}
                            className="mt-0.5 border-slate-400"
                          />
                          <div>
                            <div className="text-xs font-bold text-white flex items-center gap-1.5 flex-wrap">
                              <span>{pkg.name}</span>
                              {pkg.comingSoon && (
                                <span className="text-[9px] uppercase px-1.5 py-0.5 rounded-sm bg-amber-500/20 text-amber-300 border border-amber-500/40">
                                  In arrivo
                                </span>
                              )}
                              {lockedByShipCore && (
                                <span className="text-[9px] uppercase px-1.5 py-0.5 rounded-sm bg-red-500/20 text-red-300 border border-red-500/40">
                                  Richiede Ship Core
                                </span>
                              )}
                            </div>
                            <div className="text-[11px] text-slate-400 mt-0.5">{pkg.desc}</div>
                          </div>
                        </label>
                        <div className="flex items-center gap-1 shrink-0">
                          <span className="text-[11px] text-slate-400">€</span>
                          <Input
                            type="number"
                            step="1"
                            min="0"
                            disabled={isDisabled}
                            value={feeVal}
                            onChange={(e) => updatePackageFee(pkg.key, e.target.value)}
                            className="w-16 h-7 rounded-sm bg-slate-900 border-slate-600 text-white font-mono text-xs text-right"
                          />
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Plafond, Sconto Bundle e Termini Recesso */}
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 pt-2 border-t border-slate-700 text-xs">
                <div>
                  <Label className="label-caps text-[10px] text-slate-300">Sconto Bundle (%)</Label>
                  <Input
                    type="number"
                    step="1"
                    min="0"
                    max="100"
                    value={form.bundle_discount_percent ?? 0}
                    onChange={(e) => {
                      const d = Math.max(0, Math.min(100, parseFloat(e.target.value) || 0));
                      setForm((f) => ({
                        ...f,
                        bundle_discount_percent: d,
                        monthly_fee: computeMonthlyFeeClient(f.packages, f.package_fees, d),
                      }));
                    }}
                    className="mt-1 h-8 rounded-sm bg-slate-800 border-slate-600 text-white font-mono text-xs"
                  />
                </div>
                <div>
                  <Label className="label-caps text-[10px] text-orange-400">Canone Finale (€/m)</Label>
                  <Input
                    type="number"
                    step="1"
                    min="0"
                    value={form.monthly_fee ?? 0}
                    onChange={(e) => setForm({ ...form, monthly_fee: parseFloat(e.target.value) || 0 })}
                    className="mt-1 h-8 rounded-sm bg-slate-800 border-orange-500 text-orange-300 font-mono text-xs font-bold"
                  />
                </div>
                <div>
                  <Label className="label-caps text-[10px] text-slate-300">Plafond Import/Mese</Label>
                  <Input
                    type="number"
                    step="50"
                    min="0"
                    value={form.included_imports_limit ?? 500}
                    onChange={(e) => setForm({ ...form, included_imports_limit: parseInt(e.target.value, 10) || 0 })}
                    className="mt-1 h-8 rounded-sm bg-slate-800 border-slate-600 text-white font-mono text-xs"
                  />
                </div>
                <div>
                  <Label className="label-caps text-[10px] text-slate-300">Extra Import (€/cad)</Label>
                  <Input
                    type="number"
                    step="0.01"
                    min="0"
                    value={form.extra_import_fee ?? 0.03}
                    onChange={(e) => setForm({ ...form, extra_import_fee: parseFloat(e.target.value) || 0 })}
                    className="mt-1 h-8 rounded-sm bg-slate-800 border-slate-600 text-white font-mono text-xs"
                  />
                </div>
                <div>
                  <Label className="label-caps text-[10px] text-slate-300">Preavviso Recesso (gg)</Label>
                  <Input
                    type="number"
                    step="1"
                    min="0"
                    value={form.cancellation_notice_days ?? 15}
                    onChange={(e) => setForm({ ...form, cancellation_notice_days: parseInt(e.target.value, 10) || 0 })}
                    className="mt-1 h-8 rounded-sm bg-slate-800 border-slate-600 text-white font-mono text-xs"
                  />
                </div>
              </div>
            </div>

            {form.packages?.ship_core && (
              <div className="bg-orange-50/60 border border-orange-200 rounded-sm p-3.5 space-y-3">
                <div className="label-caps text-orange-800">Commissioni Piattaforma per Lettera di Vettura (€)</div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <Label className="label-caps text-xs">Commissione su Codici Admin (Master) (€)</Label>
                    <Input
                      type="number"
                      step="0.01"
                      min="0"
                      value={form.fee_on_admin_codes}
                      onChange={(e) => setForm({ ...form, fee_on_admin_codes: e.target.value })}
                      className="mt-1 rounded-sm h-10 bg-white font-mono"
                    />
                    <div className="text-[11px] text-slate-500 mt-0.5">Aggiunta ad ogni spedizione emessa sui tuoi codici Master</div>
                  </div>
                  <div>
                    <Label className="label-caps text-xs">Commissione su Codici Reseller (Propri) (€)</Label>
                    <Input
                      type="number"
                      step="0.01"
                      min="0"
                      value={form.per_shipment_fee}
                      onChange={(e) => setForm({ ...form, per_shipment_fee: e.target.value })}
                      className="mt-1 rounded-sm h-10 bg-white font-mono"
                    />
                    <div className="text-[11px] text-slate-500 mt-0.5">Aggiunta ad ogni spedizione emessa sui codici propri del Reseller</div>
                  </div>
                </div>
              </div>
            )}

            <div className="border-t pt-4">
              <div className="label-caps text-slate-900 mb-2">Indirizzo Sede Reseller (per compilazione rapida Mittente)</div>
              <div className="grid grid-cols-1 sm:grid-cols-6 gap-2">
                <div className="sm:col-span-6"><Label className="label-caps">Indirizzo</Label><Input value={form.address || ""} onChange={(e) => setForm({ ...form, address: e.target.value })} className="mt-1 rounded-sm h-9 text-xs" placeholder="Via Roma 10" /></div>
                <div className="sm:col-span-1"><Label className="label-caps">Naz.</Label><Input maxLength={2} value={form.country || "IT"} onChange={(e) => setForm({ ...form, country: e.target.value.toUpperCase() })} className="mt-1 rounded-sm h-9 text-xs" /></div>
                <div className="sm:col-span-1"><Label className="label-caps">CAP</Label><Input value={form.postal_code || ""} onChange={(e) => setForm({ ...form, postal_code: e.target.value })} onBlur={(e) => lookupCap(e.target.value)} className="mt-1 rounded-sm h-9 text-xs" /></div>
                <div className="sm:col-span-2"><Label className="label-caps">Città</Label><Input value={form.city || ""} onChange={(e) => setForm({ ...form, city: e.target.value })} className="mt-1 rounded-sm h-9 text-xs" /></div>
                <div className="sm:col-span-1"><Label className="label-caps">Prov.</Label><Input maxLength={2} value={form.province || ""} onChange={(e) => setForm({ ...form, province: e.target.value.toUpperCase() })} className="mt-1 rounded-sm h-9 text-xs" /></div>
                <div className="sm:col-span-1"><Label className="label-caps">Tel.</Label><Input value={form.phone || ""} onChange={(e) => setForm({ ...form, phone: e.target.value })} className="mt-1 rounded-sm h-9 text-xs" /></div>
              </div>
            </div>

            {form.packages?.ship_core && (
              <div className="border-t pt-4">
                <div className="label-caps text-orange-600 mb-1">Assegnazione Corrieri, Direttrici (IT / UE / Mondo) &amp; Margine Admin</div>
                <p className="text-xs text-slate-500 mb-3">
                  Per default ogni corriere abilitato parte con <b>solo Italia (IT → IT)</b> attivo. Seleziona manualmente le eventuali tratte <b>Europa</b> o <b>Mondo</b> (Export / Import / Cross-Trade) che intendi concedere al Reseller.
                </p>
                <div className="space-y-2.5">
                  {CARRIERS.map(cid => {
                    const pol = form.carrier_policies?.[cid] || "admin_only";
                    const caps = CARRIER_CAPS[cid] || {};
                    const routesObj = normalizeRoutesFor(cid, form.carrier_routes?.[cid]);
                    const hasDomestic = !!routesObj.domestic;
                    const hasEurope = !!(routesObj.europe_export || routesObj.europe_import || routesObj.europe_cross);
                    const hasWorld = !!(routesObj.world_export || routesObj.world_import || routesObj.world_cross);
                    const activeAreaCount = (hasDomestic ? 1 : 0) + (hasEurope ? 1 : 0) + (hasWorld ? 1 : 0);
                    const isSingleArea = activeAreaCount <= 1;

                    const defRule = normalizeRule(
                      masterData.carriers?.[cid]?.default_markup_rule,
                      masterData.carriers?.[cid]?.default_markup_percent ?? 5,
                      0,
                      isSingleArea
                    );
                    const customVal = form.admin_carrier_markups?.[cid];
                    const hasCustom = customVal !== undefined && customVal !== null;
                    const activeRule = hasCustom ? normalizeRule(customVal, defRule.flat, defRule.surcharge_percent ?? 0, isSingleArea) : defRule;

                    return (
                      <div key={cid} className="bg-slate-50 p-3 rounded-sm border border-slate-200 space-y-2.5">
                        <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
                          <div className="sm:col-span-3 font-bold text-sm uppercase">{masterData.schemas?.[cid]?.name || cid}</div>
                          <div className="sm:col-span-5">
                            <Select
                              value={pol}
                              onValueChange={(v) => handleResellerPolicyChange(cid, v)}
                            >
                              <SelectTrigger className="h-9 rounded-sm bg-white text-xs"><SelectValue /></SelectTrigger>
                              <SelectContent>
                                {POLICY_OPTIONS.map(o => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}
                              </SelectContent>
                            </Select>
                          </div>
                          <div className="sm:col-span-4 flex justify-end">
                            {pol === "admin_only" ? (
                              <Select
                                value={hasCustom ? (isSingleArea ? "flat" : activeRule.mode) : "default"}
                                onValueChange={(v) => {
                                  if (v === "default") {
                                    updateResellerCarrierMarkup(cid, null);
                                  } else {
                                    updateResellerCarrierMarkup(cid, { ...activeRule, mode: isSingleArea ? "flat" : v });
                                  }
                                }}
                              >
                                <SelectTrigger className="h-9 rounded-sm bg-white text-xs">
                                  <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                  <SelectItem value="default">Usa Default ({formatRuleShort(defRule, isSingleArea)})</SelectItem>
                                  <SelectItem value="flat">Personalizza · Nolo Unico %</SelectItem>
                                  {!isSingleArea && <SelectItem value="area">Personalizza · Nolo per Area Attiva</SelectItem>}
                                </SelectContent>
                              </Select>
                            ) : (
                              <div className="text-xs font-semibold text-blue-700 bg-blue-50 px-2.5 py-1.5 rounded-sm">
                                {pol === "reseller_only" ? `Comm. € ${Number(form.per_shipment_fee || 0).toFixed(2)} / sped` : "Disabilitato"}
                              </div>
                            )}
                          </div>
                        </div>

                        {pol !== "disabled" && (
                          <div className="pt-2 border-t border-slate-200 space-y-1.5">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                              Direttrici di Spedizione Concesse su {masterData.schemas?.[cid]?.name || cid.toUpperCase()}
                            </div>
                            <div className="flex flex-wrap gap-3">
                              {ROUTE_DEFS.filter((rd) => !!caps[rd.key]).map((rd) => (
                                <label key={rd.key} className="inline-flex items-center gap-1.5 text-xs text-slate-800 cursor-pointer bg-white px-2 py-1 rounded-sm border border-slate-200">
                                  <Checkbox
                                    checked={!!routesObj[rd.key]}
                                    onCheckedChange={(v) => toggleResellerRoute(cid, rd.key, !!v)}
                                  />
                                  <span>{rd.label}</span>
                                </label>
                              ))}
                            </div>
                          </div>
                        )}

                        {pol === "admin_only" && hasCustom && (
                          <div className="pt-2 border-t border-slate-200 flex flex-wrap items-end justify-between gap-3">
                            <div>
                              {isSingleArea || activeRule.mode === "flat" ? (
                                <div className="flex items-center gap-2">
                                  <span className="text-xs text-slate-600">
                                    Margine Nolo (%):
                                  </span>
                                  <Input
                                    type="number"
                                    step="0.5"
                                    min="0"
                                    value={activeRule.flat}
                                    onChange={(e) => {
                                      const num = Math.max(0, parseFloat(e.target.value) || 0);
                                      updateResellerCarrierMarkup(cid, { ...activeRule, mode: "flat", flat: num, domestic: num, europe: num, world: num });
                                    }}
                                    className="h-8 w-24 rounded-sm bg-white text-xs text-right font-mono"
                                  />
                                  <span className="text-xs font-bold">%</span>
                                </div>
                              ) : (
                                <div className="flex flex-wrap gap-2">
                                  {hasDomestic && (
                                    <div>
                                      <Label className="label-caps text-[10px]">Nolo Italia %</Label>
                                      <Input
                                        type="number"
                                        step="0.5"
                                        min="0"
                                        value={activeRule.domestic}
                                        onChange={(e) => updateResellerCarrierMarkup(cid, { ...activeRule, mode: "area", domestic: Math.max(0, parseFloat(e.target.value) || 0) })}
                                        className="h-8 w-24 rounded-sm bg-white text-xs text-right font-mono"
                                      />
                                    </div>
                                  )}
                                  {hasEurope && (
                                    <div>
                                      <Label className="label-caps text-[10px]">Nolo Europa %</Label>
                                      <Input
                                        type="number"
                                        step="0.5"
                                        min="0"
                                        value={activeRule.europe}
                                        onChange={(e) => updateResellerCarrierMarkup(cid, { ...activeRule, mode: "area", europe: Math.max(0, parseFloat(e.target.value) || 0) })}
                                        className="h-8 w-24 rounded-sm bg-white text-xs text-right font-mono"
                                      />
                                    </div>
                                  )}
                                  {hasWorld && (
                                    <div>
                                      <Label className="label-caps text-[10px]">Nolo Mondo %</Label>
                                      <Input
                                        type="number"
                                        step="0.5"
                                        min="0"
                                        value={activeRule.world}
                                        onChange={(e) => updateResellerCarrierMarkup(cid, { ...activeRule, mode: "area", world: Math.max(0, parseFloat(e.target.value) || 0) })}
                                        className="h-8 w-24 rounded-sm bg-white text-xs text-right font-mono"
                                      />
                                    </div>
                                  )}
                                </div>
                              )}
                            </div>

                            <div className="flex items-center gap-2 bg-orange-50 border border-orange-200 px-2.5 py-1.5 rounded-sm">
                              <span className="text-xs font-semibold text-orange-900">Supplementi:</span>
                              <Input
                                type="number"
                                step="0.5"
                                min="0"
                                value={activeRule.surcharge_percent ?? 0}
                                onChange={(e) => updateResellerCarrierMarkup(cid, { ...activeRule, surcharge_percent: Math.max(0, parseFloat(e.target.value) || 0) })}
                                className="h-8 w-20 rounded-sm bg-white text-xs text-right font-mono"
                              />
                              <span className="text-xs font-bold">%</span>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 border-t pt-4">
              <div>
                <div className="label-caps mb-2 text-slate-900">Opzioni Aggiuntive &amp; Capacità</div>
                <div className="space-y-2">
                  {FEATURE_KEYS.map(([k, l]) => {
                    const isLockedClientPrepaid = k === "client_prepaid" && !canEnableClientPrepaid;
                    return (
                      <div key={k}>
                        <label className={`flex items-center gap-2 text-sm ${isLockedClientPrepaid ? "opacity-50 cursor-not-allowed" : "cursor-pointer"}`}>
                          <Checkbox
                            checked={isLockedClientPrepaid ? false : !!form.features[k]}
                            disabled={isLockedClientPrepaid}
                            onCheckedChange={(v) => {
                              if (isLockedClientPrepaid) return;
                              setForm({ ...form, features: { ...form.features, [k]: !!v } });
                            }}
                          />
                          <span>{l}</span>
                        </label>
                      </div>
                    );
                  })}
                  {form.packages?.agency_b2b && (
                    <div className="pt-1">
                      <Label className="label-caps text-[10px]">Scaglione Max Sub-Clienti</Label>
                      <Input
                        type="number"
                        min="1"
                        value={form.agency_max_subclients ?? 25}
                        onChange={(e) => setForm({ ...form, agency_max_subclients: parseInt(e.target.value, 10) || 25 })}
                        className="mt-1 h-8 w-32 rounded-sm font-mono text-xs"
                      />
                    </div>
                  )}
                  <div className="pt-1">
                    <Label className="label-caps text-[10px]">Note Contrattuali (visibili al Reseller)</Label>
                    <Input
                      value={form.contract_notes || ""}
                      onChange={(e) => setForm({ ...form, contract_notes: e.target.value })}
                      placeholder="Es. Canone promozionale primi 6 mesi"
                      className="mt-1 h-8 rounded-sm text-xs"
                    />
                  </div>
                </div>
              </div>
              <div>
                <div className="label-caps mb-2 text-slate-900">Supplementi &amp; Opzioni Doganali</div>
                <div className="space-y-2">
                  {SURCHARGE_KEYS.map(([k, l]) => (
                    <label key={k} className="flex items-center gap-2 cursor-pointer text-sm">
                      <Checkbox checked={form.enabled_surcharges?.[k] !== false} onCheckedChange={(v) => setForm({ ...form, enabled_surcharges: { ...(form.enabled_surcharges || {}), [k]: !!v } })} />{l}
                    </label>
                  ))}
                  <div className="pt-2 mt-2 border-t border-red-200 bg-red-50/60 p-2.5 rounded-sm">
                    <label className="flex items-start gap-2 cursor-pointer text-sm">
                      <Checkbox checked={!!form.allow_ddp} onCheckedChange={(v) => setForm({ ...form, allow_ddp: !!v })} className="mt-0.5" />
                      <div>
                        <div className="font-bold text-red-900 text-xs">Abilita resa doganale DDP (Dazi a carico mittente)</div>
                        <div className="text-[11px] text-red-700">Attenzione: in DDP eventuali dazi e IVA esteri vengono addebitati sul codice pagante del trasporto.</div>
                      </div>
                    </label>
                  </div>
                </div>
              </div>
            </div>

            <label className="flex items-center gap-2 cursor-pointer border-t pt-3"><Checkbox checked={form.active} onCheckedChange={(v) => setForm({ ...form, active: !!v })} /><span className="text-sm font-semibold">Account Reseller Attivo</span></label>
            <div className="flex justify-end gap-2"><Button variant="outline" onClick={() => setOpen(false)} className="rounded-sm">Annulla</Button><Button onClick={saveReseller} className="bg-orange-600 hover:bg-orange-700 rounded-sm">Salva Configurazione</Button></div>
          </div>
        </DialogContent>
      </Dialog>

      {/* DIALOG REPORT CONTABILITA' */}
      <Dialog open={!!billing} onOpenChange={(o) => !o && setBilling(null)}>
        <DialogContent className="rounded-sm max-w-4xl max-h-[90vh] overflow-y-auto">
          {billing && (
            <>
              <DialogHeader>
                <div className="flex items-center justify-between gap-2 flex-wrap pr-6">
                  <DialogTitle style={{ fontFamily: "Chivo" }}>
                    Contabilità &amp; Estratto Conto — {billing.reseller.company_name}
                  </DialogTitle>
                  <Button size="sm" variant="outline" onClick={exportBillingXlsx} className="rounded-sm">
                    <DownloadSimple size={15} className="mr-1.5" /> Esporta Excel
                  </Button>
                </div>
              </DialogHeader>

              <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 flex flex-wrap items-end gap-3 text-xs">
                <div>
                  <Label className="label-caps text-[10px]">Dal</Label>
                  <Input type="date" value={billingFrom} onChange={(e) => setBillingFrom(e.target.value)} className="mt-1 h-8 rounded-sm bg-white text-xs" />
                </div>
                <div>
                  <Label className="label-caps text-[10px]">Al</Label>
                  <Input type="date" value={billingTo} onChange={(e) => setBillingTo(e.target.value)} className="mt-1 h-8 rounded-sm bg-white text-xs" />
                </div>
                <Button size="sm" onClick={() => loadBillingReport(billingResellerId, billingFrom, billingTo)} disabled={billingLoading} className="h-8 bg-slate-900 rounded-sm">
                  {billingLoading ? "Calcolo…" : "Filtra Periodo"}
                </Button>
                {(billingFrom || billingTo) && (
                  <Button size="sm" variant="ghost" onClick={() => { setBillingFrom(""); setBillingTo(""); loadBillingReport(billingResellerId, "", ""); }} className="h-8 text-xs">
                    Azzera
                  </Button>
                )}
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                <div className="border border-slate-200 rounded-sm p-3 bg-white">
                  <div className="label-caps text-slate-500">Canone &amp; Extra Import</div>
                  <div className="font-black font-mono text-lg mt-1">
                    € {(Number(billing.subscription_due || 0) + Number(billing.import_overage_due || 0)).toFixed(2)}
                  </div>
                  <div className="text-slate-500">
                    Canone €{Number(billing.subscription_due || 0).toFixed(2)} · Extra €{Number(billing.import_overage_due || 0).toFixed(2)}
                  </div>
                </div>
                <div className="border border-slate-200 rounded-sm p-3 bg-white">
                  <div className="label-caps text-slate-500">Trasporto Codici Admin</div>
                  <div className="font-black font-mono text-lg mt-1">€ {Number(billing.amount_due_standard || 0).toFixed(2)}</div>
                  <div className="text-green-700">Margine Admin: +€ {Number(billing.admin_margin_earned || 0).toFixed(2)}</div>
                </div>
                <div className="border border-slate-200 rounded-sm p-3 bg-white">
                  <div className="label-caps text-slate-500">Commissioni LdV</div>
                  <div className="font-black font-mono text-lg mt-1">
                    € {(Number(billing.fees_due_master || 0) + Number(billing.amount_due_premium || 0)).toFixed(2)}
                  </div>
                  <div className="text-slate-500">
                    Admin €{Number(billing.fees_due_master || 0).toFixed(2)} · Propri €{Number(billing.amount_due_premium || 0).toFixed(2)}
                  </div>
                </div>
                <div className="border-2 border-slate-900 rounded-sm p-3 bg-slate-900 text-white">
                  <div className="label-caps text-orange-400">Totale Imponibile</div>
                  <div className="font-black font-mono text-xl mt-1">€ {Number(billing.amount_due_total || 0).toFixed(2)}</div>
                  <div className="text-slate-400">{billing.shipments_total} spedizioni ({billing.imported_shipments_count || 0} importate)</div>
                </div>
              </div>

              {billing.breakdown_by_origin?.length > 0 && (
                <div className="mt-3">
                  <div className="label-caps text-orange-600 mb-2">Riepilogo per Origine (Spedizioni Dirette vs Sub-Clienti)</div>
                  <div className="border rounded-sm overflow-hidden text-xs">
                    <table className="w-full text-left">
                      <thead className="bg-slate-100">
                        <tr>
                          <th className="p-2.5">Origine / Sub-Cliente</th>
                          <th className="p-2.5 text-center">Spedizioni</th>
                          <th className="p-2.5 text-right">Trasporto (€)</th>
                          <th className="p-2.5 text-right">Comm. Piattaforma (€)</th>
                          <th className="p-2.5 text-right">Totale Imponibile (€)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {billing.breakdown_by_origin.map((row) => (
                          <tr key={row.group_key} className="border-t">
                            <td className="p-2.5 font-semibold">
                              {row.company_name}
                              {!row.is_reseller_direct && (
                                <span className="ml-2 text-[10px] uppercase px-1.5 py-0.5 rounded-sm bg-slate-100 text-slate-600">
                                  {row.client_billing_type}
                                </span>
                              )}
                            </td>
                            <td className="p-2.5 text-center font-mono">{row.shipments_count}</td>
                            <td className="p-2.5 text-right font-mono">€ {row.transport_due.toFixed(2)}</td>
                            <td className="p-2.5 text-right font-mono text-slate-600">€ {row.fees_due.toFixed(2)}</td>
                            <td className="p-2.5 text-right font-mono font-bold text-slate-900">€ {row.total_due.toFixed(2)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {billing.recent_shipments?.length > 0 && (
                <div className="mt-4">
                  <div className="label-caps mb-2">Dettaglio spedizioni nel periodo</div>
                  <div className="border rounded-sm overflow-hidden text-xs">
                    <table className="w-full text-left">
                      <thead className="bg-slate-100">
                        <tr>
                          <th className="p-2">Data</th>
                          <th className="p-2">Tracking</th>
                          <th className="p-2">Origine</th>
                          <th className="p-2">Corriere</th>
                          <th className="p-2">Contratto</th>
                          <th className="p-2 text-right">Trasporto</th>
                          <th className="p-2 text-right">Comm. Piatt.</th>
                          <th className="p-2 text-right">Totale Reseller</th>
                        </tr>
                      </thead>
                      <tbody>
                        {billing.recent_shipments.map(s => {
                          const isAdm = (s.contract_owner || (s.on_master_codes ? "admin" : "reseller")) === "admin";
                          return (
                            <tr key={s.id} className="border-t">
                              <td className="p-2 font-mono text-slate-500">{(s.created_at || "").slice(0, 10)}</td>
                              <td className="p-2 font-mono">{s.tracking_number}</td>
                              <td className="p-2 font-semibold">{s.user_company_name || "Reseller"}</td>
                              <td className="p-2">{s.carrier_name}</td>
                              <td className="p-2">
                                <span className={`px-1.5 py-0.5 rounded-sm font-bold ${isAdm ? "bg-orange-100 text-orange-800" : "bg-blue-100 text-blue-800"}`}>
                                  {isAdm ? `Admin (+${s.admin_markup_percent ?? 0}%)` : "Reseller"}
                                </span>
                              </td>
                              <td className="p-2 text-right font-mono">€ {Number(s._calc_transport_due || 0).toFixed(2)}</td>
                              <td className="p-2 text-right font-mono text-slate-600">€ {Number(s._calc_fee_due || 0).toFixed(2)}</td>
                              <td className="p-2 text-right font-mono font-bold">€ {Number(s._calc_admin_due || 0).toFixed(2)}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {billing.ledger?.length > 0 && (
                <div className="mt-4">
                  <div className="label-caps mb-2">Cronostoria Movimenti Wallet (Ricariche &amp; Addebiti)</div>
                  <div className="border rounded-sm overflow-hidden text-xs">
                    <table className="w-full text-left">
                      <thead className="bg-slate-100">
                        <tr>
                          <th className="p-2">Data</th>
                          <th className="p-2">Tipo</th>
                          <th className="p-2">Causale</th>
                          <th className="p-2 text-right">Importo</th>
                        </tr>
                      </thead>
                      <tbody>
                        {billing.ledger.map((m, i) => {
                          const amt = Number(m.amount || 0);
                          return (
                            <tr key={m.id || i} className="border-t">
                              <td className="p-2 font-mono">{(m.created_at || "").replace("T", " ").slice(0, 16)}</td>
                              <td className="p-2 font-semibold">{m.type}</td>
                              <td className="p-2 text-slate-600">{m.note || "-"}</td>
                              <td className={`p-2 text-right font-mono font-bold ${amt >= 0 ? "text-green-700" : "text-red-600"}`}>
                                {amt >= 0 ? `+ € ${amt.toFixed(2)}` : `- € ${Math.abs(amt).toFixed(2)}`}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
