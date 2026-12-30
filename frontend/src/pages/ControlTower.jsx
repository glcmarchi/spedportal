import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { toast } from "sonner";
import {
  ArrowsClockwise,
  GearSix,
  Warning,
  Clock,
  PaperPlaneTilt,
  Copy,
  CheckCircle,
  NotePencil,
  Globe,
  HourglassHigh,
  EnvelopeOpen,
  ArrowSquareOut,
  MapPin,
  Package,
  ArrowRight,
  CalendarBlank,
  Question,
  Truck,
  Buildings,
  X,
} from "@phosphor-icons/react";

const TICKET_BADGES = {
  open: { cls: "bg-red-50 text-red-700 border-red-200", label: "Aperta" },
  in_progress: { cls: "bg-amber-50 text-amber-800 border-amber-200", label: "In lavorazione" },
  waiting_recipient: { cls: "bg-purple-50 text-purple-700 border-purple-200", label: "In attesa cliente" },
  instructions_received: { cls: "bg-blue-50 text-blue-700 border-blue-200", label: "Istruzioni ricevute" },
  resolved: { cls: "bg-emerald-50 text-emerald-700 border-emerald-200", label: "Risolta" },
};

const PICKUP_STATE_BADGES = {
  missed: { cls: "bg-rose-100 text-rose-800 border-rose-300", label: "Ritiro Mancato" },
  today: { cls: "bg-blue-50 text-blue-800 border-blue-200", label: "In Programma Oggi" },
  upcoming: { cls: "bg-slate-100 text-slate-700 border-slate-200", label: "Programmato" },
  completed: { cls: "bg-emerald-50 text-emerald-800 border-emerald-200", label: "Ritirato" },
};

const RULE_OPTIONS = [
  { value: "reseller_only", label: "Solo Agenzia (Reseller)" },
  { value: "recipient_only", label: "Solo Destinatario" },
  { value: "both", label: "Entrambi (Agenzia + Destinatario)" },
  { value: "none", label: "Disattivata" },
];

const AGENCY_ONLY_RULE_OPTIONS = [
  { value: "reseller_only", label: "Solo Agenzia (Reseller)" },
  { value: "none", label: "Disattivata" },
];

const RULE_EVENTS = [
  { key: "exception", label: "Giacenza / Tentativo fallito / Indirizzo errato / Reso" },
  { key: "pickup_missed", label: "Ritiro prenotato mancato / non effettuato", agencyOnly: true, shipCoreOnly: true },
  { key: "in_customs", label: "Blocco o verifica doganale" },
  { key: "ready_for_pickup", label: "Arrivata al Locker / Punto Ritiro (in attesa ritiro)" },
  { key: "delay", label: "Ritardo anomalo / Spedizione ferma oltre soglia lavorativa" },
  { key: "in_transit", label: "Partita / In transito" },
  { key: "delivered", label: "Consegnata" },
];

const DEFAULT_STALL_THRESHOLDS = {
  IT: 24,
  EU: 48,
  WORLD: 72,
  created: 36,
  out_for_delivery: 24,
  pickup_grace_hours: 3,
};

const STALL_THRESHOLD_FIELDS = [
  {
    key: "pickup_grace_hours",
    shipCoreOnly: true,
    label: "Tolleranza ritiro prenotato (dopo chiusura)",
    tooltip:
      "Per le spedizioni con ritiro prenotato, scatta l'allarme 'Ritiro Mancato' se trascorso questo margine dopo l'orario di chiusura (es. 18:00 + 3h = 21:00) il corriere non ha ancora scansionato il collo.",
    options: [
      { value: 2, label: "2 ore dopo chiusura (molto reattivo)" },
      { value: 3, label: "3 ore dopo chiusura (consigliato)" },
      { value: 4, label: "4 ore dopo chiusura (tolleranza serale)" },
      { value: 14, label: "Mattina successiva (+14 ore dopo chiusura)" },
      { value: 24, label: "24 ore dopo chiusura" },
    ],
  },
  {
    key: "IT",
    label: "Transito Italia (Nazionale)",
    tooltip: "Tempo massimo senza nuovi avanzamenti di tracking per spedizioni Italia → Italia già affidate al corriere.",
    options: [
      { value: 12, label: "12 ore lav. (mezza giornata · molto reattivo)" },
      { value: 24, label: "24 ore lav. (1 giorno lavorativo · consigliato)" },
      { value: 36, label: "36 ore lav. (1,5 giorni lavorativi)" },
      { value: 48, label: "48 ore lav. (2 giorni lavorativi)" },
      { value: 72, label: "72 ore lav. (3 giorni lavorativi)" },
    ],
  },
  {
    key: "EU",
    label: "Transito Europa (UE / Extra-UE Europa)",
    tooltip: "Tempo massimo senza scansioni di transito per spedizioni su tratte europee (es. DPD, DHL, UPS, FedEx).",
    options: [
      { value: 24, label: "24 ore lav. (1 giorno lavorativo)" },
      { value: 36, label: "36 ore lav. (1,5 giorni lavorativi)" },
      { value: 48, label: "48 ore lav. (2 giorni lavorativi · consigliato)" },
      { value: 72, label: "72 ore lav. (3 giorni lavorativi)" },
      { value: 96, label: "96 ore lav. (4 giorni lavorativi)" },
    ],
  },
  {
    key: "WORLD",
    label: "Transito Mondo (Extra-Europa)",
    tooltip: "Tempo massimo senza aggiornamenti su spedizioni intercontinentali (include fisiologici tempi di volo e hub).",
    options: [
      { value: 48, label: "48 ore lav. (2 giorni lavorativi)" },
      { value: 72, label: "72 ore lav. (3 giorni lavorativi · consigliato)" },
      { value: 96, label: "96 ore lav. (4 giorni lavorativi)" },
      { value: 120, label: "120 ore lav. (5 giorni lavorativi)" },
      { value: 144, label: "144 ore lav. (6 giorni lavorativi)" },
    ],
  },
  {
    key: "created",
    label: "Etichetta creata senza ritiro prenotato",
    labelNoShipCore: "Etichetta creata / In attesa di ritiro",
    tooltip:
      "Valida solo per spedizioni SENZA prenotazione ritiro (ritiro fisso giornaliero, drop-off o importate): segnala etichette rimaste non ritirate oltre questa soglia. Le spedizioni con ritiro prenotato usano invece la tolleranza dedicata qui sopra.",
    tooltipNoShipCore:
      "Segnala spedizioni con dati trasmessi al corriere ma non ancora ritirate fisicamente entro il tempo impostato.",
    options: [
      { value: 24, label: "24 ore lav. (1 giorno lavorativo)" },
      { value: 36, label: "36 ore lav. (1,5 giorni lavorativi · consigliato)" },
      { value: 48, label: "48 ore lav. (2 giorni lavorativi)" },
      { value: 72, label: "72 ore lav. (3 giorni lavorativi)" },
    ],
  },
  {
    key: "out_for_delivery",
    label: "In consegna senza esito",
    tooltip: "Segnala pacchi usciti sul furgone in consegna che non risultano né consegnati né in anomalia entro la soglia.",
    options: [
      { value: 12, label: "12 ore lav. (stessa giornata / mattina succ.)" },
      { value: 24, label: "24 ore lav. (1 giorno lavorativo · consigliato)" },
      { value: 36, label: "36 ore lav. (1,5 giorni lavorativi)" },
      { value: 48, label: "48 ore lav. (2 giorni lavorativi)" },
    ],
  },
];

const CARRIER_SUPPORT_FIELDS = [
  { id: "brt", label: "BRT / DPD" },
  { id: "gls", label: "GLS" },
  { id: "poste", label: "Poste Italiane" },
  { id: "dhl", label: "DHL Express" },
  { id: "ups", label: "UPS" },
  { id: "tnt", label: "FedEx" },
];

const AREA_LABELS = {
  IT: "Italia",
  EU: "Europa",
  WORLD: "Mondo",
};

function getNextBusinessDay() {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  while (d.getDay() === 0 || d.getDay() === 6) {
    d.setDate(d.getDate() + 1);
  }
  return d.toISOString().slice(0, 10);
}

function getCarrierTrackingUrl(carrierId, trackingNumber, carrierShipmentId = null) {
  const tn = (trackingNumber || "").trim();
  const csid = (carrierShipmentId || "").trim();
  if (!tn && !csid) return null;
  const enc = encodeURIComponent(tn);
  switch ((carrierId || "").toLowerCase()) {
    case "brt": {
      const shipDigits = csid.replace(/\D/g, "");
      if (shipDigits.length >= 10 && shipDigits.length <= 14) {
        return `https://vas.brt.it/vas/sped_det_show.hsm?referer=sped_numspe_par.htm&Nspediz=${encodeURIComponent(shipDigits)}`;
      }
      const tnDigits = tn.replace(/\D/g, "");
      if (tnDigits.length === 12) {
        return `https://vas.brt.it/vas/sped_det_show.hsm?referer=sped_numspe_par.htm&Nspediz=${encodeURIComponent(tnDigits)}`;
      }
      return `https://vas.brt.it/vas/sped_numspe_par.htm?lang=it`;
    }
    case "gls":
      return `https://www.gls-italy.com/?option=com_gls&view=track_e_trace&mode=search&numero_spedizione=${enc}&tipo_codice=nazionale`;
    case "poste":
      return `https://www.poste.it/cerca/index.html#/risultati-spedizioni/${enc}`;
    case "dhl":
      return `https://www.dhl.com/it-it/home/tracking.html?tracking-id=${enc}&submit=1`;
    case "ups":
      return `https://www.ups.com/track?loc=it_IT&tracknum=${enc}`;
    case "tnt":
    case "fedex":
      return `https://www.fedex.com/fedextrack/?trknbr=${enc}`;
    default:
      return null;
  }
}

function formatSyncTime(iso) {
  if (!iso) return "Mai eseguito";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso.slice(0, 16).replace("T", " ");
    return d.toLocaleString("it-IT", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso.slice(0, 16).replace("T", " ");
  }
}

function formatShortDate(isoDate) {
  if (!isoDate || isoDate.length < 10) return isoDate || "";
  return `${isoDate.slice(8, 10)}/${isoDate.slice(5, 7)}`;
}

function formatFullDate(isoDate) {
  if (!isoDate || isoDate.length < 10) return isoDate || "—";
  return `${isoDate.slice(8, 10)}/${isoDate.slice(5, 7)}/${isoDate.slice(0, 4)}`;
}

function InfoTooltip({ text, title, widthClass = "w-72" }) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="inline-flex items-center text-slate-400 hover:text-orange-600 ml-1 align-middle"
          aria-label={title || "Informazioni"}
        >
          <Question size={14} weight="fill" />
        </button>
      </PopoverTrigger>
      <PopoverContent className={`${widthClass} text-xs p-3 rounded-sm text-slate-700 leading-relaxed space-y-1.5`}>
        {title && <div className="font-bold text-slate-900">{title}</div>}
        <div>{text}</div>
      </PopoverContent>
    </Popover>
  );
}

export default function ControlTower() {
  const { user } = useAuth();
  const isResellerOrAdmin = ["reseller_admin", "super_admin", "admin"].includes(user?.role);
  const hasShipCore =
    user?.role === "super_admin" ||
    (user?.packages?.ship_core !== false && user?.features?.shipment_creation !== false);

  const [activeTab, setActiveTab] = useState("alerts"); // alerts | pickups
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [summary, setSummary] = useState({
    last_sync_at: null,
    holiday_notices: [],
    kpis: {
      open_exceptions: 0,
      pickup_missed: 0,
      in_customs: 0,
      ready_for_pickup: 0,
      delayed: 0,
      waiting_recipient: 0,
      instructions_received: 0,
      badge_count: 0,
    },
    alerts: [],
    pickups_summary: {
      missed: 0,
      today: 0,
      upcoming: 0,
      completed: 0,
      completed_today: 0,
      total: 0,
    },
    pickups: [],
  });

  // Filtri Coda Anomalie
  const [activeFilter, setActiveFilter] = useState("all");
  const [carrierFilter, setCarrierFilter] = useState("all");
  const [areaFilter, setAreaFilter] = useState("all");
  const [searchQ, setSearchQ] = useState("");

  // Filtri Monitor Ritiri
  const [pickupStateFilter, setPickupStateFilter] = useState("all");
  const [pickupCarrierFilter, setPickupCarrierFilter] = useState("all");
  const [pickupSearchQ, setPickupSearchQ] = useState("");

  // Dialog preferenze notifiche, soglie di stallo ed email filiali corrieri
  const [prefsOpen, setPrefsOpen] = useState(false);
  const [prefsSaving, setPrefsSaving] = useState(false);
  const [prefs, setPrefs] = useState({
    custom_sender_name: "",
    rules: {
      exception: "both",
      pickup_missed: "reseller_only",
      in_customs: "reseller_only",
      ready_for_pickup: "reseller_only",
      delay: "reseller_only",
      in_transit: "none",
      delivered: "none",
    },
    stall_thresholds: { ...DEFAULT_STALL_THRESHOLDS },
    carrier_support_emails: {
      brt: "",
      gls: "",
      poste: "",
      dhl: "",
      ups: "",
      tnt: "",
    },
  });

  // Dialog riprogrammazione ritiro
  const [rescheduleTarget, setRescheduleTarget] = useState(null);
  const [rescheduleForm, setRescheduleForm] = useState({
    pickup_date: getNextBusinessDay(),
    ready_time: "10:00",
    close_time: "18:00",
    remarks: "",
  });
  const [rescheduleSaving, setRescheduleSaving] = useState(false);

  // Dialog testo + invio email svincolo / sollecito corriere
  const [carrierModalAlert, setCarrierModalAlert] = useState(null);
  const [carrierEmail, setCarrierEmail] = useState("");
  const [carrierSubject, setCarrierSubject] = useState("");
  const [carrierText, setCarrierText] = useState("");
  const [carrierCcReseller, setCarrierCcReseller] = useState(true);
  const [carrierSending, setCarrierSending] = useState(false);

  // Dialog nota interna
  const [noteAlert, setNoteAlert] = useState(null);
  const [noteValue, setNoteValue] = useState("");
  const [noteSaving, setNoteSaving] = useState(false);

  // Stati azioni singole
  const [notifyingId, setNotifyingId] = useState("");
  const [remindingId, setRemindingId] = useState("");
  const [monitoringReturnId, setMonitoringReturnId] = useState("");

  useEffect(() => {
    if (!hasShipCore) {
      if (activeTab === "pickups") setActiveTab("alerts");
      if (activeFilter === "pickup_missed") setActiveFilter("all");
    }
  }, [hasShipCore, activeTab, activeFilter]);

  const loadSummary = async () => {
    setLoading(true);
    try {
      const r = await api.get("/control-tower/summary");
      setSummary(r.data);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore caricamento Control Tower");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSummary();
  }, []);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const r = await api.post("/control-tower/sync");
      toast.success(
        `Tracking aggiornati: ${r.data.synced ?? 0} · Nuove segnalazioni: ${r.data.new_alerts ?? 0}`
      );
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore sincronizzazione tracking");
    } finally {
      setSyncing(false);
    }
  };

  const openPrefs = async () => {
    try {
      const r = await api.get("/control-tower/preferences");
      setPrefs({
        custom_sender_name: r.data.custom_sender_name || "",
        rules: {
          exception: "both",
          pickup_missed: "reseller_only",
          in_customs: "reseller_only",
          ready_for_pickup: "reseller_only",
          delay: "reseller_only",
          in_transit: "none",
          delivered: "none",
          ...(r.data.rules || {}),
        },
        stall_thresholds: {
          ...DEFAULT_STALL_THRESHOLDS,
          ...(r.data.stall_thresholds || {}),
        },
        carrier_support_emails: {
          brt: "",
          gls: "",
          poste: "",
          dhl: "",
          ups: "",
          tnt: "",
          ...(r.data.carrier_support_emails || {}),
        },
      });
      setPrefsOpen(true);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Impossibile caricare le impostazioni della Control Tower");
    }
  };

  const savePrefs = async (e) => {
    e.preventDefault();
    setPrefsSaving(true);
    try {
      await api.put("/control-tower/preferences", prefs);
      toast.success("Regole, soglie di stallo e indirizzi assistenza salvati");
      setPrefsOpen(false);
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio preferenze");
    } finally {
      setPrefsSaving(false);
    }
  };

  const openRescheduleModal = (item) => {
    setRescheduleTarget({
      shipment_id: item.shipment_id,
      tracking_number: item.tracking_number,
      carrier_name: item.carrier_name,
      sender_name: item.sender_name || "",
      sender_address: item.sender_address || "",
      sender_postal_code: item.sender_postal_code || "",
      sender_city: item.sender_city || "",
      previous_date: item.scheduled_date || item.pickup_scheduled_date || "",
    });
    setRescheduleForm({
      pickup_date: getNextBusinessDay(),
      ready_time: item.ready_time || item.pickup_ready_time || "10:00",
      close_time: item.close_time || item.pickup_close_time || "18:00",
      remarks: item.remarks || item.pickup_remarks || "",
    });
  };

  const submitReschedulePickup = async (e) => {
    e.preventDefault();
    if (!rescheduleTarget) return;
    if (!rescheduleForm.pickup_date) {
      toast.error("Seleziona una data di ritiro valida");
      return;
    }
    setRescheduleSaving(true);
    try {
      const r = await api.post(
        `/control-tower/shipments/${rescheduleTarget.shipment_id}/reschedule-pickup`,
        rescheduleForm
      );
      toast.success(
        `Ritiro riprogrammato per il ${formatFullDate(r.data?.pickup?.scheduled_date)} · Cod. ${r.data?.pickup?.confirmation_code || ""}`
      );
      setRescheduleTarget(null);
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante la riprogrammazione del ritiro");
    } finally {
      setRescheduleSaving(false);
    }
  };

  const notifyRecipient = async (aid) => {
    setNotifyingId(aid);
    try {
      const r = await api.post(`/control-tower/alerts/${aid}/notify-recipient`);
      toast.success(`Richiesta istruzioni inviata a ${r.data.sent_to}`);
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore invio email al destinatario");
    } finally {
      setNotifyingId("");
    }
  };

  const remindPickup = async (aid) => {
    setRemindingId(aid);
    try {
      const r = await api.post(`/control-tower/alerts/${aid}/remind-pickup`);
      toast.success(`Promemoria ritiro inviato a ${r.data.sent_to}`);
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore invio promemoria ritiro");
    } finally {
      setRemindingId("");
    }
  };

  const monitorReturn = async (alertObj) => {
    setMonitoringReturnId(alertObj.id);
    try {
      const r = await api.post(`/control-tower/alerts/${alertObj.id}/monitor-return`);
      toast.success(
        r.data.already_existed
          ? `Reso ${r.data.tracking_number} già collegato`
          : `Reso ${r.data.tracking_number} aggiunto al monitoraggio`
      );
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore attivazione monitoraggio reso");
    } finally {
      setMonitoringReturnId("");
    }
  };

  const openCarrierInstructions = async (alertObj) => {
    try {
      const r = await api.get(`/control-tower/alerts/${alertObj.id}/carrier-instructions`);
      setCarrierModalAlert(alertObj);
      setCarrierText(r.data.text || "");
      setCarrierSubject(r.data.subject || `Istruzioni svincolo — ${alertObj.tracking_number}`);
      setCarrierEmail(r.data.carrier_support_email || "");
      setCarrierCcReseller(true);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore generazione comunicazione corriere");
    }
  };

  const copyCarrierText = async () => {
    try {
      await navigator.clipboard.writeText(carrierText);
      toast.success("Testo copiato negli appunti");
    } catch {
      toast.error("Copia non riuscita");
    }
  };

  const sendCarrierEmail = async () => {
    if (!carrierModalAlert) return;
    if (!carrierEmail.trim()) {
      toast.error("Inserisci l'indirizzo email della filiale o dell'assistenza corriere");
      return;
    }
    setCarrierSending(true);
    try {
      const r = await api.post(`/control-tower/alerts/${carrierModalAlert.id}/send-carrier-instructions`, {
        to_email: carrierEmail.trim(),
        subject: carrierSubject.trim(),
        text: carrierText,
        cc_reseller: carrierCcReseller,
      });
      toast.success(`Email inviata a ${r.data.sent_to}`);
      setCarrierModalAlert(null);
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore invio email al corriere");
    } finally {
      setCarrierSending(false);
    }
  };

  const openNoteModal = (alertObj) => {
    setNoteAlert(alertObj);
    setNoteValue(alertObj.internal_note || "");
  };

  const saveNote = async () => {
    if (!noteAlert) return;
    setNoteSaving(true);
    try {
      await api.patch(`/control-tower/alerts/${noteAlert.id}`, { internal_note: noteValue });
      toast.success("Nota salvata");
      setNoteAlert(null);
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio nota");
    } finally {
      setNoteSaving(false);
    }
  };

  const resolveAlert = async (aid) => {
    if (!window.confirm("Segnare questa segnalazione come risolta?")) return;
    try {
      await api.patch(`/control-tower/alerts/${aid}`, { ticket_status: "resolved" });
      toast.success("Segnalazione segnata come risolta");
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore chiusura segnalazione");
    }
  };

  const hasSubFilters = carrierFilter !== "all" || areaFilter !== "all" || searchQ.trim() !== "" || activeFilter !== "all";
  const hasPickupFilters = pickupStateFilter !== "all" || pickupCarrierFilter !== "all" || pickupSearchQ.trim() !== "";

  const resetFilters = () => {
    setActiveFilter("all");
    setCarrierFilter("all");
    setAreaFilter("all");
    setSearchQ("");
  };

  const resetPickupFilters = () => {
    setPickupStateFilter("all");
    setPickupCarrierFilter("all");
    setPickupSearchQ("");
  };

  const visibleStallFields = useMemo(
    () => STALL_THRESHOLD_FIELDS.filter((f) => hasShipCore || !f.shipCoreOnly),
    [hasShipCore]
  );

  const visibleRuleEvents = useMemo(
    () => RULE_EVENTS.filter((ev) => hasShipCore || !ev.shipCoreOnly),
    [hasShipCore]
  );

  const visibleAlertsPool = useMemo(() => {
    const list = summary.alerts || [];
    if (hasShipCore) return list;
    return list.filter((a) => a.status !== "pickup_missed");
  }, [summary.alerts, hasShipCore]);

  const filteredAlerts = useMemo(() => {
    return visibleAlertsPool.filter((a) => {
      const isOpenState = ["open", "in_progress"].includes(a.ticket_status);
      if (
        activeFilter === "exceptions" &&
        !(isOpenState && !["in_customs", "delay", "ready_for_pickup", "pickup_missed"].includes(a.status))
      ) {
        return false;
      }
      if (activeFilter === "pickup_missed" && !(isOpenState && a.status === "pickup_missed")) {
        return false;
      }
      if (activeFilter === "in_customs" && !(isOpenState && a.status === "in_customs")) {
        return false;
      }
      if (activeFilter === "ready_for_pickup" && a.status !== "ready_for_pickup") {
        return false;
      }
      if (activeFilter === "delayed" && !(isOpenState && a.status === "delay")) {
        return false;
      }
      if (activeFilter === "waiting_recipient" && a.ticket_status !== "waiting_recipient") {
        return false;
      }
      if (activeFilter === "instructions_received" && a.ticket_status !== "instructions_received") {
        return false;
      }
      if (carrierFilter !== "all" && (a.carrier_id || "").toLowerCase() !== carrierFilter) {
        return false;
      }
      if (areaFilter !== "all" && (a.macro_area || "IT") !== areaFilter) {
        return false;
      }
      if (!searchQ.trim()) return true;
      const t = searchQ.toLowerCase();
      return (
        a.tracking_number?.toLowerCase().includes(t) ||
        a.return_tracking_number?.toLowerCase().includes(t) ||
        a.carrier_name?.toLowerCase().includes(t) ||
        a.recipient_name?.toLowerCase().includes(t) ||
        a.recipient_city?.toLowerCase().includes(t) ||
        a.sender_name?.toLowerCase().includes(t) ||
        a.sender_city?.toLowerCase().includes(t) ||
        a.status_label?.toLowerCase().includes(t) ||
        a.internal_note?.toLowerCase().includes(t)
      );
    });
  }, [visibleAlertsPool, activeFilter, carrierFilter, areaFilter, searchQ]);

  const filteredPickups = useMemo(() => {
    const list = summary.pickups || [];
    return list.filter((p) => {
      if (pickupStateFilter !== "all" && p.pickup_state !== pickupStateFilter) {
        return false;
      }
      if (pickupCarrierFilter !== "all" && (p.carrier_id || "").toLowerCase() !== pickupCarrierFilter) {
        return false;
      }
      if (!pickupSearchQ.trim()) return true;
      const t = pickupSearchQ.toLowerCase();
      return (
        p.tracking_number?.toLowerCase().includes(t) ||
        p.confirmation_code?.toLowerCase().includes(t) ||
        p.carrier_name?.toLowerCase().includes(t) ||
        p.sender_name?.toLowerCase().includes(t) ||
        p.sender_city?.toLowerCase().includes(t) ||
        p.sender_address?.toLowerCase().includes(t) ||
        p.recipient_name?.toLowerCase().includes(t) ||
        p.client_name?.toLowerCase().includes(t)
      );
    });
  }, [summary.pickups, pickupStateFilter, pickupCarrierFilter, pickupSearchQ]);

  const kpis = summary.kpis || {};
  const pkSummary = summary.pickups_summary || {
    missed: 0,
    today: 0,
    upcoming: 0,
    completed: 0,
    completed_today: 0,
    total: 0,
  };
  const holidayNotices = summary.holiday_notices || [];
  const effectiveTab = hasShipCore ? activeTab : "alerts";

  const alertFilterButtons = [
    ["all", `Tutte aperte (${visibleAlertsPool.length})`],
    ["exceptions", "Giacenze / Anomalie"],
    ...(hasShipCore ? [["pickup_missed", "Ritiri Mancati"]] : []),
    ["ready_for_pickup", "Al Locker / Point"],
    ["in_customs", "In Dogana"],
    ["delayed", "In Ritardo / Ferme"],
    ["waiting_recipient", "Attesa Cliente"],
    ["instructions_received", "Istruzioni Ricevute"],
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-end lg:justify-between gap-4">
        <div>
          <div className="label-caps text-orange-600 mb-1">Track &amp; Alert</div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Control Tower
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            {hasShipCore
              ? "Monitoraggio proattivo di anomalie, ritiri prenotati, giacenze, locker/punti ritiro, dogane e ritardi oltre soglia lavorativa."
              : "Monitoraggio proattivo di anomalie, giacenze, locker/punti ritiro, dogane e ritardi oltre soglia lavorativa."}
          </p>
        </div>
        <div className="flex items-center gap-2.5 flex-wrap">
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 bg-white border border-slate-200 px-3 h-11 rounded-sm">
            <Clock size={15} className="text-slate-400" />
            <span>Ultimo agg.:</span>
            <span className="font-mono text-slate-900">{formatSyncTime(summary.last_sync_at)}</span>
          </div>
          <Button
            onClick={handleSync}
            disabled={syncing}
            className="bg-orange-600 hover:bg-orange-700 text-white rounded-sm h-11 font-semibold"
          >
            <ArrowsClockwise size={16} className={`mr-2 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "Sincronizzazione…" : "Aggiorna Tracking Attivi"}
          </Button>
          {isResellerOrAdmin && (
            <Button variant="outline" onClick={openPrefs} className="rounded-sm h-11">
              <GearSix size={16} className="mr-2" /> Regole, Soglie &amp; Corrieri
            </Button>
          )}
        </div>
      </div>

      {/* Selettore Tab: Coda Anomalie vs Monitor Ritiri (solo con Ship Core attivo) */}
      {hasShipCore && (
        <div className="flex items-center gap-2 border-b border-slate-200 pb-0">
          <button
            type="button"
            onClick={() => setActiveTab("alerts")}
            className={`inline-flex items-center gap-2 px-4 py-2.5 text-sm font-bold border-b-2 -mb-[1px] transition-colors ${
              effectiveTab === "alerts"
                ? "border-orange-600 text-orange-600"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            <Warning size={16} weight="fill" />
            <span>Coda Anomalie</span>
            <span
              className={`text-[11px] font-mono px-1.5 py-0.5 rounded-sm ${
                visibleAlertsPool.length > 0
                  ? "bg-red-100 text-red-800"
                  : "bg-slate-100 text-slate-600"
              }`}
            >
              {visibleAlertsPool.length}
            </span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("pickups")}
            className={`inline-flex items-center gap-2 px-4 py-2.5 text-sm font-bold border-b-2 -mb-[1px] transition-colors ${
              effectiveTab === "pickups"
                ? "border-orange-600 text-orange-600"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            <Truck size={16} weight="fill" />
            <span>Monitor Ritiri</span>
            {pkSummary.missed > 0 ? (
              <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-sm bg-rose-600 text-white">
                {pkSummary.missed} mancati
              </span>
            ) : (
              <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-sm bg-slate-100 text-slate-700">
                {pkSummary.today > 0 ? `${pkSummary.today} oggi` : pkSummary.total}
              </span>
            )}
          </button>
        </div>
      )}

      {/* ========================= TAB 1: CODA ANOMALIE ========================= */}
      {effectiveTab === "alerts" && (
        <div className="space-y-6">
          {/* Info Festività Nazionali & Santi Patroni sulle tratte attive */}
          {holidayNotices.length > 0 && (
            <div className="bg-sky-50 border border-sky-200 rounded-sm p-3.5 flex items-start gap-3">
              <CalendarBlank size={20} weight="fill" className="text-sky-700 shrink-0 mt-0.5" />
              <div className="space-y-1.5 text-xs text-sky-950 min-w-0">
                <div className="font-bold text-sky-900">
                  Festività sulle tue località di destinazione attive
                  <span className="font-normal text-sky-800 ml-1.5">
                    (il timer di stallo si sospende automaticamente nei festivi e nel weekend)
                  </span>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {holidayNotices.map((hn, idx) => (
                    <span
                      key={`${hn.date}-${hn.scope}-${idx}`}
                      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-sm border text-[11px] font-semibold ${
                        hn.is_today
                          ? "bg-sky-700 text-white border-sky-800"
                          : "bg-white text-sky-900 border-sky-200"
                      }`}
                    >
                      <span>{formatShortDate(hn.date)}</span>
                      <span>·</span>
                      <span>{hn.name}</span>
                      <span className={hn.is_today ? "text-sky-100" : "text-sky-600"}>
                        ({hn.scope} · {hn.affected_shipments} sped.)
                      </span>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* KPI Operativi cliccabili (7 con Ship Core, 6 solo Track & Alert) */}
          <div
            className={`grid grid-cols-2 gap-3 ${
              hasShipCore ? "sm:grid-cols-4 xl:grid-cols-7" : "sm:grid-cols-3 xl:grid-cols-6"
            }`}
          >
            <KpiCard
              active={activeFilter === "exceptions"}
              onClick={() => setActiveFilter(activeFilter === "exceptions" ? "all" : "exceptions")}
              icon={Warning}
              label="Giacenze / Anomalie"
              value={kpis.open_exceptions ?? 0}
              accent="bg-red-100 text-red-700"
              borderActive="border-red-500 ring-1 ring-red-200"
            />
            {hasShipCore && (
              <KpiCard
                active={activeFilter === "pickup_missed"}
                onClick={() => setActiveFilter(activeFilter === "pickup_missed" ? "all" : "pickup_missed")}
                icon={Truck}
                label="Ritiri Mancati"
                value={kpis.pickup_missed ?? 0}
                accent="bg-rose-100 text-rose-700"
                borderActive="border-rose-500 ring-1 ring-rose-200"
              />
            )}
            <KpiCard
              active={activeFilter === "ready_for_pickup"}
              onClick={() => setActiveFilter(activeFilter === "ready_for_pickup" ? "all" : "ready_for_pickup")}
              icon={MapPin}
              label="Al Locker / Point"
              value={kpis.ready_for_pickup ?? 0}
              accent="bg-teal-100 text-teal-700"
              borderActive="border-teal-500 ring-1 ring-teal-200"
            />
            <KpiCard
              active={activeFilter === "in_customs"}
              onClick={() => setActiveFilter(activeFilter === "in_customs" ? "all" : "in_customs")}
              icon={Globe}
              label="In Dogana"
              value={kpis.in_customs ?? 0}
              accent="bg-orange-100 text-orange-700"
              borderActive="border-orange-500 ring-1 ring-orange-200"
            />
            <KpiCard
              active={activeFilter === "delayed"}
              onClick={() => setActiveFilter(activeFilter === "delayed" ? "all" : "delayed")}
              icon={Clock}
              label="In Ritardo / Ferme"
              value={kpis.delayed ?? 0}
              accent="bg-amber-100 text-amber-800"
              borderActive="border-amber-500 ring-1 ring-amber-200"
            />
            <KpiCard
              active={activeFilter === "waiting_recipient"}
              onClick={() => setActiveFilter(activeFilter === "waiting_recipient" ? "all" : "waiting_recipient")}
              icon={HourglassHigh}
              label="Attesa Cliente"
              value={kpis.waiting_recipient ?? 0}
              accent="bg-purple-100 text-purple-700"
              borderActive="border-purple-500 ring-1 ring-purple-200"
            />
            <KpiCard
              active={activeFilter === "instructions_received"}
              onClick={() => setActiveFilter(activeFilter === "instructions_received" ? "all" : "instructions_received")}
              icon={EnvelopeOpen}
              label="Istruzioni Ricevute"
              value={kpis.instructions_received ?? 0}
              accent="bg-blue-100 text-blue-700"
              borderActive="border-blue-500 ring-1 ring-blue-200"
            />
          </div>

          {/* Barra filtri: Stato + Corriere + Macroarea + Ricerca */}
          <div className="bg-white border border-slate-200 rounded-sm p-3.5 space-y-3">
            <div className="flex gap-1.5 flex-wrap">
              {alertFilterButtons.map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setActiveFilter(k)}
                  className={`text-xs px-3 h-8 rounded-sm font-semibold border transition-colors ${
                    activeFilter === k
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>

            <div className="flex flex-col sm:flex-row sm:items-center gap-2.5 pt-2 border-t border-slate-100">
              <div className="flex items-center gap-2 flex-wrap">
                <select
                  value={carrierFilter}
                  onChange={(e) => setCarrierFilter(e.target.value)}
                  aria-label="Filtra per corriere"
                  className="h-9 border border-slate-200 rounded-sm px-2.5 text-xs font-semibold bg-white text-slate-700"
                >
                  <option value="all">Corriere: Tutti</option>
                  <option value="brt">BRT / DPD</option>
                  <option value="gls">GLS</option>
                  <option value="poste">Poste Italiane</option>
                  <option value="dhl">DHL Express</option>
                  <option value="ups">UPS</option>
                  <option value="tnt">FedEx</option>
                </select>

                <select
                  value={areaFilter}
                  onChange={(e) => setAreaFilter(e.target.value)}
                  aria-label="Filtra per macroarea"
                  className="h-9 border border-slate-200 rounded-sm px-2.5 text-xs font-semibold bg-white text-slate-700"
                >
                  <option value="all">Area: Tutte</option>
                  <option value="IT">Italia (Domestico)</option>
                  <option value="EU">Europa</option>
                  <option value="WORLD">Mondo (Extra-EU)</option>
                </select>
              </div>

              <div className="flex-1 sm:max-w-xs sm:ml-auto flex items-center gap-2">
                <Input
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  placeholder="Cerca tracking, reso, destinatario, città…"
                  className="h-9 rounded-sm text-xs"
                />
                {hasSubFilters && (
                  <button
                    type="button"
                    onClick={resetFilters}
                    title="Azzera filtri"
                    className="inline-flex items-center gap-1 text-xs font-semibold text-orange-600 hover:text-orange-700 whitespace-nowrap px-2"
                  >
                    <X size={13} /> Reset
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Lista Anomalie / Coda Operativa */}
          <div className="space-y-3">
            {loading ? (
              <div className="bg-white border border-slate-200 rounded-sm p-10 text-center text-sm text-slate-500">
                Caricamento coda operativa…
              </div>
            ) : filteredAlerts.length === 0 ? (
              <div className="bg-white border border-slate-200 rounded-sm p-12 text-center space-y-2">
                <CheckCircle size={36} weight="fill" className="mx-auto text-emerald-500" />
                <div className="font-bold text-slate-900">Nessuna segnalazione aperta in questa vista</div>
                <p className="text-xs text-slate-500">
                  Tutte le spedizioni monitorate procedono regolarmente oppure i filtri selezionati non hanno corrispondenze.
                </p>
              </div>
            ) : (
              filteredAlerts.map((a) => {
                const tb = TICKET_BADGES[a.ticket_status] || TICKET_BADGES.open;
                const ins = a.recipient_instructions;
                const isDelay = a.status === "delay";
                const isPickupMissed = a.status === "pickup_missed";
                const isCustoms = a.status === "in_customs";
                const isLocker = a.status === "ready_for_pickup";
                const isReturn = a.status === "return_to_sender";

                const leftBorder = isPickupMissed
                  ? "border-l-rose-600"
                  : isLocker
                  ? "border-l-teal-600"
                  : isCustoms
                  ? "border-l-orange-500"
                  : isDelay
                  ? "border-l-amber-500"
                  : isReturn
                  ? "border-l-rose-700"
                  : "border-l-red-600";

                const carrierTrackUrl = getCarrierTrackingUrl(
                  a.carrier_id,
                  a.tracking_number,
                  a.carrier_shipment_id
                );

                return (
                  <div
                    key={a.id}
                    className={`bg-white border border-slate-200 border-l-4 ${leftBorder} rounded-sm p-4 space-y-3`}
                  >
                    <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-3">
                      <div className="space-y-1.5 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <Link
                            to={`/shipments/${a.shipment_id}`}
                            className="font-mono text-sm font-black text-orange-600 hover:underline"
                          >
                            {a.tracking_number}
                          </Link>
                          <span className="text-xs font-bold bg-slate-100 text-slate-800 px-2 py-0.5 rounded-sm">
                            {a.carrier_name}
                          </span>
                          {a.macro_area && (
                            <span className="text-[10px] font-bold uppercase bg-slate-50 text-slate-600 border border-slate-200 px-1.5 py-0.5 rounded-sm">
                              {AREA_LABELS[a.macro_area] || a.macro_area}
                              {a.recipient_country && a.macro_area !== "IT" ? ` · ${a.recipient_country}` : ""}
                            </span>
                          )}
                          {isPickupMissed ? (
                            <span className="text-[11px] font-bold px-2 py-0.5 rounded-sm border bg-rose-100 text-rose-800 border-rose-300">
                              Ritiro Mancato
                            </span>
                          ) : isLocker ? (
                            <span className="text-[11px] font-bold px-2 py-0.5 rounded-sm border bg-teal-50 text-teal-800 border-teal-200">
                              Al Locker / Point
                              {typeof a.days_waiting_pickup === "number" ? ` · ${a.days_waiting_pickup}g` : ""}
                            </span>
                          ) : isReturn ? (
                            <span className="text-[11px] font-bold px-2 py-0.5 rounded-sm border bg-rose-50 text-rose-800 border-rose-200">
                              Reso al mittente
                            </span>
                          ) : (
                            <span className={`text-[11px] font-bold px-2 py-0.5 rounded-sm border ${tb.cls}`}>
                              {tb.label}
                            </span>
                          )}
                          <span className="text-xs font-semibold text-slate-700">
                            · {a.status_label}
                          </span>
                        </div>

                        {isPickupMissed ? (
                          <div className="bg-rose-50/70 border border-rose-200 rounded-sm p-2.5 text-xs text-rose-950 space-y-1">
                            <div className="flex flex-wrap gap-x-4 gap-y-1">
                              <span>
                                <b>Ritiro previsto:</b> {formatFullDate(a.pickup_scheduled_date)} ({a.pickup_ready_time || "10:00"}–{a.pickup_close_time || "18:00"})
                              </span>
                              {a.pickup_confirmation_code && (
                                <span>
                                  <b>Cod. ritiro:</b> <span className="font-mono">{a.pickup_confirmation_code}</span>
                                </span>
                              )}
                            </div>
                            <div>
                              <b>Sede ritiro (Mittente):</b> {a.sender_name || "—"}
                              {a.sender_address ? ` — ${a.sender_address}` : ""}
                              {a.sender_city ? `, ${a.sender_postal_code || ""} ${a.sender_city}` : ""}
                            </div>
                          </div>
                        ) : (
                          <div className="text-xs text-slate-600 flex items-center gap-3 flex-wrap">
                            <span>
                              Destinatario: <b className="text-slate-900">{a.recipient_name || "—"}</b>
                              {a.recipient_city ? ` (${a.recipient_city})` : ""}
                              {a.recipient_email ? ` · ${a.recipient_email}` : ""}
                            </span>
                            {a.estimated_delivery && (
                              <span>
                                Consegna stimata: <b className="text-slate-800">{String(a.estimated_delivery).slice(0, 10)}</b>
                              </span>
                            )}
                            {a.recent_holiday && (
                              <span className="inline-flex items-center gap-1 bg-sky-50 text-sky-800 border border-sky-200 px-1.5 py-0.5 rounded-sm text-[11px] font-semibold">
                                <CalendarBlank size={12} weight="fill" />
                                Festivo dest.: {formatShortDate(a.recent_holiday.date)} {a.recent_holiday.name}
                              </span>
                            )}
                          </div>
                        )}

                        {a.last_event_label && (
                          <div className="text-xs text-slate-500">
                            Ultimo evento: <span className="text-slate-700 font-medium">{a.last_event_label}</span>
                            {a.last_event_ts ? ` (${a.last_event_ts})` : ""}
                          </div>
                        )}

                        {/* Riquadro Codice Reso Collegato */}
                        {a.return_tracking_number && (
                          <div className="inline-flex items-center gap-2.5 flex-wrap bg-rose-50 border border-rose-200 text-rose-950 px-2.5 py-1.5 rounded-sm text-xs mt-1">
                            <span>
                              Codice spedizione di reso: <b className="font-mono">{a.return_tracking_number}</b>
                            </span>
                            {a.return_shipment_id ? (
                              <Link
                                to={`/shipments/${a.return_shipment_id}`}
                                className="inline-flex items-center gap-1 font-bold text-rose-700 hover:text-rose-900 underline"
                              >
                                Apri spedizione reso <ArrowRight size={12} />
                              </Link>
                            ) : (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={monitoringReturnId === a.id}
                                onClick={() => monitorReturn(a)}
                                className="h-7 px-2.5 text-[11px] font-bold border-rose-300 bg-white text-rose-800 hover:bg-rose-100 rounded-sm"
                              >
                                <Package size={13} className="mr-1" />
                                {monitoringReturnId === a.id ? "Attivazione…" : `Monitora Reso (${a.return_tracking_number})`}
                              </Button>
                            )}
                          </div>
                        )}

                        {/* Conferme invio promemoria / svincolo */}
                        <div className="flex items-center gap-3 flex-wrap">
                          {a.pickup_reminder_sent_at && (
                            <span className="text-[11px] text-teal-700 font-medium">
                              ✓ Promemoria ritiro inviato ({formatSyncTime(a.pickup_reminder_sent_at)}
                              {a.pickup_reminder_count > 1 ? ` · ${a.pickup_reminder_count}x` : ""})
                            </span>
                          )}
                          {a.carrier_notified_at && (
                            <span className="text-[11px] text-blue-700 font-medium">
                              ✓ Email inviata al corriere ({a.carrier_notified_to} · {formatSyncTime(a.carrier_notified_at)})
                            </span>
                          )}
                        </div>

                        {a.internal_note && (
                          <div className="text-xs bg-amber-50 border border-amber-200 text-amber-950 px-2.5 py-1.5 rounded-sm mt-1">
                            <b>Nota interna:</b> {a.internal_note}
                          </div>
                        )}
                      </div>

                      <div className="flex items-center gap-2 flex-wrap shrink-0">
                        {isResellerOrAdmin && carrierTrackUrl && (
                          <a
                            href={carrierTrackUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            title="Apri tracking sul sito ufficiale del corriere"
                            className="inline-flex items-center justify-center gap-1 px-2.5 h-8 rounded-sm border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium transition-colors"
                          >
                            <ArrowSquareOut size={14} />
                            Sito Corriere
                          </a>
                        )}

                        {isPickupMissed && hasShipCore ? (
                          <Button
                            size="sm"
                            onClick={() => openRescheduleModal(a)}
                            className="bg-orange-600 hover:bg-orange-700 text-white rounded-sm text-xs h-8 font-bold"
                          >
                            <Truck size={14} className="mr-1.5" weight="fill" />
                            Riprogramma Ritiro
                          </Button>
                        ) : isLocker ? (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={remindingId === a.id || !a.recipient_email}
                            onClick={() => remindPickup(a.id)}
                            title={!a.recipient_email ? "Email destinatario non presente" : "Invia email promemoria per il ritiro al Locker / Punto Ritiro"}
                            className="rounded-sm text-xs h-8 border-teal-300 text-teal-800 hover:bg-teal-50"
                          >
                            <PaperPlaneTilt size={14} className="mr-1.5" />
                            {remindingId === a.id ? "Invio…" : "Ricorda Ritiro"}
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={notifyingId === a.id || !a.recipient_email}
                            onClick={() => notifyRecipient(a.id)}
                            title={!a.recipient_email ? "Email destinatario non presente" : "Invia email con modulo sblocco al destinatario"}
                            className="rounded-sm text-xs h-8"
                          >
                            <PaperPlaneTilt size={14} className="mr-1.5" />
                            {notifyingId === a.id ? "Invio…" : "Chiedi al Destinatario"}
                          </Button>
                        )}

                        {isResellerOrAdmin && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => openCarrierInstructions(a)}
                            className="rounded-sm text-xs h-8"
                          >
                            <Copy size={14} className="mr-1.5" />
                            {isPickupMissed ? "Sollecito Corriere" : "Svincolo Corriere"}
                          </Button>
                        )}

                        {isResellerOrAdmin && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => openNoteModal(a)}
                            className="rounded-sm text-xs h-8"
                          >
                            <NotePencil size={14} className="mr-1.5" /> Nota
                          </Button>
                        )}

                        <Button
                          size="sm"
                          onClick={() => resolveAlert(a.id)}
                          className="bg-emerald-600 hover:bg-emerald-700 text-white rounded-sm text-xs h-8"
                        >
                          <CheckCircle size={14} className="mr-1.5" /> Risolvi
                        </Button>
                      </div>
                    </div>

                    {ins && (
                      <div className="bg-blue-50 border border-blue-200 rounded-sm p-3 text-xs text-blue-950 space-y-1">
                        <div className="font-bold text-blue-900">
                          Istruzioni ricevute dal destinatario ({ins.submitted_at?.slice(0, 16).replace("T", " ")})
                        </div>
                        <div className="flex flex-wrap gap-x-4 gap-y-1">
                          <span><b>Scelta:</b> {ins.delivery_choice}</span>
                          {ins.corrected_address && (
                            <span>
                              <b>Indirizzo:</b> {ins.corrected_address}, {ins.corrected_postal_code} {ins.corrected_city}
                            </span>
                          )}
                          {ins.phone && <span><b>Tel:</b> {ins.phone}</span>}
                          {ins.intercom_name && <span><b>Citofono:</b> {ins.intercom_name}</span>}
                          {ins.notes && <span><b>Note:</b> {ins.notes}</span>}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* ========================= TAB 2: MONITOR RITIRI (solo Ship Core) ========================= */}
      {hasShipCore && effectiveTab === "pickups" && (
        <div className="space-y-5">
          {/* 4 KPI Ritiri cliccabili */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <KpiCard
              active={pickupStateFilter === "missed"}
              onClick={() => setPickupStateFilter(pickupStateFilter === "missed" ? "all" : "missed")}
              icon={Warning}
              label="Ritiri Mancati"
              value={pkSummary.missed ?? 0}
              sub={pkSummary.missed > 0 ? "Da riprogrammare subito" : "Nessun ritiro saltato"}
              accent="bg-rose-100 text-rose-700"
              borderActive="border-rose-500 ring-1 ring-rose-200"
            />
            <KpiCard
              active={pickupStateFilter === "today"}
              onClick={() => setPickupStateFilter(pickupStateFilter === "today" ? "all" : "today")}
              icon={Truck}
              label="In Programma Oggi"
              value={pkSummary.today ?? 0}
              sub="In attesa passaggio corriere"
              accent="bg-blue-100 text-blue-700"
              borderActive="border-blue-500 ring-1 ring-blue-200"
            />
            <KpiCard
              active={pickupStateFilter === "completed"}
              onClick={() => setPickupStateFilter(pickupStateFilter === "completed" ? "all" : "completed")}
              icon={CheckCircle}
              label="Ritirati (ultimi 14 gg)"
              value={pkSummary.completed ?? 0}
              sub={`${pkSummary.completed_today ?? 0} ritirati oggi`}
              accent="bg-emerald-100 text-emerald-700"
              borderActive="border-emerald-500 ring-1 ring-emerald-200"
            />
            <KpiCard
              active={pickupStateFilter === "upcoming"}
              onClick={() => setPickupStateFilter(pickupStateFilter === "upcoming" ? "all" : "upcoming")}
              icon={CalendarBlank}
              label="Programmati Futuri"
              value={pkSummary.upcoming ?? 0}
              sub="Nei prossimi giorni"
              accent="bg-slate-100 text-slate-700"
              borderActive="border-slate-500 ring-1 ring-slate-200"
            />
          </div>

          {/* Barra filtri Monitor Ritiri */}
          <div className="bg-white border border-slate-200 rounded-sm p-3.5 space-y-3">
            <div className="flex gap-1.5 flex-wrap">
              {[
                ["all", `Tutti i ritiri (${pkSummary.total ?? 0})`],
                ["missed", `Mancati (${pkSummary.missed ?? 0})`],
                ["today", `Oggi (${pkSummary.today ?? 0})`],
                ["upcoming", `Futuri (${pkSummary.upcoming ?? 0})`],
                ["completed", `Ritirati (${pkSummary.completed ?? 0})`],
              ].map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setPickupStateFilter(k)}
                  className={`text-xs px-3 h-8 rounded-sm font-semibold border transition-colors ${
                    pickupStateFilter === k
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>

            <div className="flex flex-col sm:flex-row sm:items-center gap-2.5 pt-2 border-t border-slate-100">
              <select
                value={pickupCarrierFilter}
                onChange={(e) => setPickupCarrierFilter(e.target.value)}
                aria-label="Filtra ritiri per corriere"
                className="h-9 border border-slate-200 rounded-sm px-2.5 text-xs font-semibold bg-white text-slate-700 sm:w-48"
              >
                <option value="all">Corriere: Tutti</option>
                <option value="brt">BRT / DPD</option>
                <option value="gls">GLS</option>
                <option value="poste">Poste Italiane</option>
                <option value="dhl">DHL Express</option>
                <option value="ups">UPS</option>
                <option value="tnt">FedEx</option>
              </select>

              <div className="flex-1 sm:max-w-sm sm:ml-auto flex items-center gap-2">
                <Input
                  value={pickupSearchQ}
                  onChange={(e) => setPickupSearchQ(e.target.value)}
                  placeholder="Cerca tracking, codice ritiro, mittente, città…"
                  className="h-9 rounded-sm text-xs"
                />
                {hasPickupFilters && (
                  <button
                    type="button"
                    onClick={resetPickupFilters}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-orange-600 hover:text-orange-700 whitespace-nowrap px-2"
                  >
                    <X size={13} /> Reset
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Elenco Ritiri */}
          <div className="space-y-3">
            {loading ? (
              <div className="bg-white border border-slate-200 rounded-sm p-10 text-center text-sm text-slate-500">
                Caricamento stato ritiri…
              </div>
            ) : filteredPickups.length === 0 ? (
              <div className="bg-white border border-slate-200 rounded-sm p-12 text-center space-y-2">
                <Truck size={36} weight="duotone" className="mx-auto text-slate-400" />
                <div className="font-bold text-slate-900">Nessun ritiro prenotato in questa vista</div>
                <p className="text-xs text-slate-500 max-w-md mx-auto">
                  Qui compaiono tutte le spedizioni con ritiro a domicilio prenotato (mancati, in programma oggi, futuri e ritirati negli ultimi 14 giorni).
                </p>
              </div>
            ) : (
              filteredPickups.map((p) => {
                const pb = PICKUP_STATE_BADGES[p.pickup_state] || PICKUP_STATE_BADGES.upcoming;
                const isMissed = p.pickup_state === "missed";
                const isCompleted = p.pickup_state === "completed";
                const borderLeft = isMissed
                  ? "border-l-rose-600"
                  : p.pickup_state === "today"
                  ? "border-l-blue-600"
                  : isCompleted
                  ? "border-l-emerald-600"
                  : "border-l-slate-400";
                const trackUrl = getCarrierTrackingUrl(p.carrier_id, p.tracking_number, p.carrier_shipment_id);

                return (
                  <div
                    key={p.shipment_id}
                    className={`bg-white border border-slate-200 border-l-4 ${borderLeft} rounded-sm p-4`}
                  >
                    <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
                      <div className="space-y-1.5 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <Link
                            to={`/shipments/${p.shipment_id}`}
                            className="font-mono text-sm font-black text-orange-600 hover:underline"
                          >
                            {p.tracking_number}
                          </Link>
                          <span className="text-xs font-bold bg-slate-100 text-slate-800 px-2 py-0.5 rounded-sm">
                            {p.carrier_name}
                          </span>
                          <span className={`text-[11px] font-bold px-2 py-0.5 rounded-sm border ${pb.cls}`}>
                            {pb.label}
                          </span>
                          {p.reschedule_count > 0 && (
                            <span className="text-[10px] font-bold uppercase bg-amber-50 text-amber-800 border border-amber-200 px-1.5 py-0.5 rounded-sm">
                              Riprogrammato {p.reschedule_count}x
                            </span>
                          )}
                          {p.client_name && (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold bg-slate-50 text-slate-700 border border-slate-200 px-2 py-0.5 rounded-sm">
                              <Buildings size={12} className="text-orange-600" /> {p.client_name}
                            </span>
                          )}
                        </div>

                        <div className="text-xs text-slate-700 flex flex-wrap items-center gap-x-4 gap-y-1">
                          <span>
                            <b>Data ritiro:</b> {formatFullDate(p.scheduled_date)} ({p.ready_time}–{p.close_time})
                          </span>
                          {p.confirmation_code && (
                            <span>
                              <b>Cod. conferma:</b> <span className="font-mono font-semibold">{p.confirmation_code}</span>
                            </span>
                          )}
                          {isCompleted && p.picked_up_at && (
                            <span className="text-emerald-700 font-semibold">
                              ✓ Preso in carico: {String(p.picked_up_at).replace("T", " ").slice(0, 16)}
                            </span>
                          )}
                        </div>

                        <div className="text-xs text-slate-600 flex flex-wrap items-center gap-x-4 gap-y-1">
                          <span>
                            <b>Mittente (Ritiro):</b> {p.sender_name || "—"} — {p.sender_address}, {p.sender_postal_code} {p.sender_city}
                            {p.sender_phone ? ` · Tel. ${p.sender_phone}` : ""}
                          </span>
                          <span>
                            <b>Destinatario:</b> {p.recipient_name || "—"} ({p.recipient_city || "—"})
                          </span>
                        </div>

                        {p.remarks && (
                          <div className="text-xs text-slate-500">
                            <b>Note ritiro:</b> {p.remarks}
                          </div>
                        )}
                      </div>

                      <div className="flex items-center gap-2 flex-wrap shrink-0">
                        {isResellerOrAdmin && trackUrl && (
                          <a
                            href={trackUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center justify-center gap-1 px-2.5 h-8 rounded-sm border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium"
                          >
                            <ArrowSquareOut size={14} /> Sito Corriere
                          </a>
                        )}
                        {p.shipment_status === "created" && (
                          <Button
                            size="sm"
                            variant={isMissed ? "default" : "outline"}
                            onClick={() => openRescheduleModal(p)}
                            className={
                              isMissed
                                ? "bg-orange-600 hover:bg-orange-700 text-white rounded-sm text-xs h-8 font-bold"
                                : "rounded-sm text-xs h-8"
                            }
                          >
                            <Truck size={14} className="mr-1.5" weight="fill" />
                            {isMissed ? "Riprogramma Ritiro" : "Modifica Data Ritiro"}
                          </Button>
                        )}
                        <Link
                          to={`/shipments/${p.shipment_id}`}
                          className="inline-flex items-center justify-center gap-1 px-2.5 h-8 rounded-sm border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold"
                        >
                          Dettaglio <ArrowRight size={13} />
                        </Link>
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* Dialog Riprogramma Ritiro */}
      {hasShipCore && (
        <Dialog open={!!rescheduleTarget} onOpenChange={(o) => !o && setRescheduleTarget(null)}>
          <DialogContent className="rounded-sm max-w-md">
            <DialogHeader>
              <DialogTitle style={{ fontFamily: "Chivo" }}>
                Riprogramma Ritiro · {rescheduleTarget?.tracking_number}
              </DialogTitle>
            </DialogHeader>
            <form onSubmit={submitReschedulePickup} className="space-y-4 text-sm">
              <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 text-xs text-slate-700 space-y-1">
                <div>
                  <b>Corriere:</b> {rescheduleTarget?.carrier_name}
                  {rescheduleTarget?.previous_date && (
                    <span className="text-slate-500"> · Prec.: {formatFullDate(rescheduleTarget.previous_date)}</span>
                  )}
                </div>
                <div>
                  <b>Sede ritiro:</b> {rescheduleTarget?.sender_name || "—"}
                  {rescheduleTarget?.sender_address ? ` — ${rescheduleTarget.sender_address}` : ""}
                  {rescheduleTarget?.sender_city ? `, ${rescheduleTarget.sender_postal_code || ""} ${rescheduleTarget.sender_city}` : ""}
                </div>
              </div>

              <div>
                <Label className="label-caps">Nuova Data Ritiro*</Label>
                <Input
                  type="date"
                  required
                  value={rescheduleForm.pickup_date}
                  onChange={(e) => setRescheduleForm({ ...rescheduleForm, pickup_date: e.target.value })}
                  className="mt-1 rounded-sm h-10"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <Label className="label-caps">Merce pronta dalle</Label>
                  <Input
                    type="time"
                    value={rescheduleForm.ready_time}
                    onChange={(e) => setRescheduleForm({ ...rescheduleForm, ready_time: e.target.value })}
                    className="mt-1 rounded-sm h-10"
                  />
                </div>
                <div>
                  <Label className="label-caps">Chiusura sede alle</Label>
                  <Input
                    type="time"
                    value={rescheduleForm.close_time}
                    onChange={(e) => setRescheduleForm({ ...rescheduleForm, close_time: e.target.value })}
                    className="mt-1 rounded-sm h-10"
                  />
                </div>
              </div>

              <div>
                <Label className="label-caps">Note per l&apos;autista (opzionale)</Label>
                <Input
                  maxLength={70}
                  value={rescheduleForm.remarks}
                  onChange={(e) => setRescheduleForm({ ...rescheduleForm, remarks: e.target.value })}
                  placeholder="Es. Ritiro urgente — citofonare magazzino"
                  className="mt-1 rounded-sm h-10 text-xs"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setRescheduleTarget(null)} className="rounded-sm">
                  Annulla
                </Button>
                <Button type="submit" disabled={rescheduleSaving} className="bg-orange-600 hover:bg-orange-700 rounded-sm font-bold">
                  <Truck size={15} className="mr-1.5" weight="fill" />
                  {rescheduleSaving ? "Prenotazione…" : "Conferma Nuovo Ritiro"}
                </Button>
              </div>
            </form>
          </DialogContent>
        </Dialog>
      )}

      {/* Dialog Regole Notifiche, Soglie Stallo & Email Assistenza Corrieri */}
      <Dialog open={prefsOpen} onOpenChange={setPrefsOpen}>
        <DialogContent className="rounded-sm max-w-2xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Regole, Soglie di Stallo &amp; Corrieri</DialogTitle>
          </DialogHeader>
          <form onSubmit={savePrefs} className="space-y-5 text-sm">
            <div>
              <Label className="label-caps">Nome Mittente / Brand nelle Email al Destinatario</Label>
              <Input
                value={prefs.custom_sender_name}
                onChange={(e) => setPrefs({ ...prefs, custom_sender_name: e.target.value })}
                placeholder="Es. La Tua Azienda Spedizioni"
                className="mt-1 rounded-sm h-10"
              />
            </div>

            {/* Soglie di stallo guidate + tooltip esplicativo */}
            <div className="space-y-3 border-t border-slate-200 pt-3">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center">
                  <span className="label-caps text-orange-700">
                    {hasShipCore ? "Soglie di Stallo & Controllo Ritiri" : "Soglie di Stallo / Ritardo (ore lavorative)"}
                  </span>
                  <InfoTooltip
                    widthClass="w-80"
                    title="Come funzionano le soglie della Control Tower?"
                    text={
                      <div className="space-y-1.5">
                        {hasShipCore && (
                          <p>
                            <b>Ritiri prenotati:</b> usano la <b>Tolleranza ritiro prenotato</b> dopo l&apos;orario di chiusura concordato (es. 18:00 + 3h). Se il corriere non ritira, scatta subito <b>Ritiro Mancato</b>.
                          </p>
                        )}
                        <p>
                          <b>Stallo transito (ore lavorative):</b> indica dopo quante <b>ore lavorative</b> senza avanzamenti segnalare una spedizione come ferma. Il cronometro esclude weekend, festività nazionali e Santi Patroni locali (1 giorno lavorativo = 24h lav.).
                        </p>
                        <p>
                          <b>Come scegliere:</b> usa gli intervalli consigliati per evitare falsi allarmi mantenendo interventi tempestivi.
                        </p>
                      </div>
                    }
                  />
                </div>
                <button
                  type="button"
                  onClick={() =>
                    setPrefs((p) => ({ ...p, stall_thresholds: { ...DEFAULT_STALL_THRESHOLDS } }))
                  }
                  className="text-[11px] font-bold text-slate-600 hover:text-orange-600 underline"
                >
                  Ripristina consigliati
                </button>
              </div>
              <p className="text-xs text-slate-500">
                {hasShipCore
                  ? "Al salvataggio la Control Tower rivaluta subito spedizioni e ritiri attivi applicando le nuove soglie."
                  : "Al salvataggio la Control Tower rivaluta subito le spedizioni attive applicando le nuove soglie (weekend e festivi esclusi)."}
              </p>

              <div className="space-y-2.5 bg-slate-50 border border-slate-200 rounded-sm p-3.5">
                {visibleStallFields.map((field) => {
                  const fieldLabel = !hasShipCore && field.labelNoShipCore ? field.labelNoShipCore : field.label;
                  const fieldTooltip = !hasShipCore && field.tooltipNoShipCore ? field.tooltipNoShipCore : field.tooltip;
                  const currentVal = Number(
                    prefs.stall_thresholds?.[field.key] ?? DEFAULT_STALL_THRESHOLDS[field.key]
                  );
                  const hasCurrentInOptions = field.options.some((o) => o.value === currentVal);
                  return (
                    <div
                      key={field.key}
                      className="flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                    >
                      <span className="text-xs font-semibold text-slate-800 inline-flex items-center">
                        {fieldLabel}
                        <InfoTooltip text={fieldTooltip} title={fieldLabel} />
                      </span>
                      <select
                        value={currentVal}
                        onChange={(e) =>
                          setPrefs((p) => ({
                            ...p,
                            stall_thresholds: {
                              ...DEFAULT_STALL_THRESHOLDS,
                              ...(p.stall_thresholds || {}),
                              [field.key]: Number(e.target.value),
                            },
                          }))
                        }
                        className="h-9 border border-slate-300 rounded-sm px-2.5 text-xs bg-white sm:w-72"
                      >
                        {!hasCurrentInOptions && (
                          <option value={currentVal}>{currentVal} ore (valore attuale)</option>
                        )}
                        {field.options.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="space-y-2.5 border-t border-slate-200 pt-3">
              <div className="label-caps text-slate-600">Chi avvisare per ogni evento</div>
              {visibleRuleEvents.map((ev) => {
                const opts = ev.agencyOnly ? AGENCY_ONLY_RULE_OPTIONS : RULE_OPTIONS;
                const val = prefs.rules[ev.key] || "reseller_only";
                return (
                  <div key={ev.key} className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-800">{ev.label}</span>
                    <select
                      value={ev.agencyOnly && !["reseller_only", "none"].includes(val) ? "reseller_only" : val}
                      onChange={(e) =>
                        setPrefs({ ...prefs, rules: { ...prefs.rules, [ev.key]: e.target.value } })
                      }
                      className="h-9 border border-slate-300 rounded-sm px-2.5 text-xs bg-white sm:w-56"
                    >
                      {opts.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                );
              })}
            </div>

            <div className="space-y-2.5 border-t border-slate-200 pt-3">
              <div className="label-caps text-slate-600">
                {hasShipCore
                  ? "Email Filiali / Assistenza Corrieri (per svincolo e sollecito 1-clic)"
                  : "Email Filiali / Assistenza Corrieri (per invio svincolo 1-clic)"}
              </div>
              <p className="text-xs text-slate-500">
                {hasShipCore ? (
                  <>
                    Indirizzi precompilati automaticamente quando clicchi <b>Svincolo Corriere</b> o <b>Sollecito Corriere</b> su un&apos;anomalia.
                  </>
                ) : (
                  <>
                    Indirizzi precompilati automaticamente quando clicchi <b>Svincolo Corriere</b> su un&apos;anomalia.
                  </>
                )}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                {CARRIER_SUPPORT_FIELDS.map((cf) => (
                  <div key={cf.id}>
                    <Label className="text-[11px] font-bold text-slate-700">{cf.label}</Label>
                    <Input
                      type="email"
                      value={prefs.carrier_support_emails?.[cf.id] || ""}
                      onChange={(e) =>
                        setPrefs({
                          ...prefs,
                          carrier_support_emails: {
                            ...(prefs.carrier_support_emails || {}),
                            [cf.id]: e.target.value,
                          },
                        })
                      }
                      placeholder={`assistenza@${cf.id}.it`}
                      className="mt-1 rounded-sm h-9 text-xs"
                    />
                  </div>
                ))}
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setPrefsOpen(false)} className="rounded-sm">
                Annulla
              </Button>
              <Button type="submit" disabled={prefsSaving} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {prefsSaving ? "Salvataggio…" : "Salva Impostazioni"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Dialog Testo & Invio Email Svincolo / Sollecito Corriere */}
      <Dialog open={!!carrierModalAlert} onOpenChange={(o) => !o && setCarrierModalAlert(null)}>
        <DialogContent className="rounded-sm max-w-lg">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              {carrierModalAlert?.status === "pickup_missed" ? "Sollecito Ritiro Corriere" : "Svincolo Corriere"} ·{" "}
              {carrierModalAlert?.tracking_number}
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-3 text-sm">
            <div>
              <Label className="label-caps">Email Filiale / Assistenza {carrierModalAlert?.carrier_name}</Label>
              <Input
                type="email"
                value={carrierEmail}
                onChange={(e) => setCarrierEmail(e.target.value)}
                placeholder="Inserisci email filiale o configura in Regole, Soglie & Corrieri"
                className="mt-1 rounded-sm h-9 text-xs"
              />
            </div>
            <div>
              <Label className="label-caps">Oggetto Email</Label>
              <Input
                value={carrierSubject}
                onChange={(e) => setCarrierSubject(e.target.value)}
                className="mt-1 rounded-sm h-9 text-xs"
              />
            </div>
            <div>
              <Label className="label-caps">Testo Comunicazione</Label>
              <Textarea
                value={carrierText}
                onChange={(e) => setCarrierText(e.target.value)}
                rows={10}
                className="mt-1 font-mono text-xs rounded-sm"
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={carrierCcReseller}
                onChange={(e) => setCarrierCcReseller(e.target.checked)}
                className="rounded-sm"
              />
              Invia una copia di conferma all&apos;email notifiche della mia agenzia
            </label>
            <div className="flex items-center justify-between gap-2 pt-2 flex-wrap">
              <Button type="button" variant="outline" onClick={copyCarrierText} className="rounded-sm text-xs">
                <Copy size={15} className="mr-1.5" /> Copia Testo
              </Button>
              <div className="flex items-center gap-2">
                <Button type="button" variant="outline" onClick={() => setCarrierModalAlert(null)} className="rounded-sm text-xs">
                  Chiudi
                </Button>
                <Button
                  type="button"
                  onClick={sendCarrierEmail}
                  disabled={carrierSending || !carrierEmail.trim()}
                  className="bg-orange-600 hover:bg-orange-700 text-white rounded-sm text-xs"
                >
                  <PaperPlaneTilt size={15} className="mr-1.5" />
                  {carrierSending ? "Invio…" : "Invia Email al Corriere"}
                </Button>
              </div>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Dialog Nota Interna */}
      <Dialog open={!!noteAlert} onOpenChange={(o) => !o && setNoteAlert(null)}>
        <DialogContent className="rounded-sm max-w-md">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              Nota Interna · {noteAlert?.tracking_number}
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <Textarea
              value={noteValue}
              onChange={(e) => setNoteValue(e.target.value)}
              rows={4}
              placeholder="Es. Chiamato destinatario, riconsegna richiesta per venerdì mattina…"
              className="rounded-sm text-sm"
            />
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setNoteAlert(null)} className="rounded-sm">
                Annulla
              </Button>
              <Button onClick={saveNote} disabled={noteSaving} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {noteSaving ? "Salvataggio…" : "Salva Nota"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function KpiCard({ icon: Icon, label, value, accent, active, borderActive, onClick, sub }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`text-left bg-white border rounded-sm p-3.5 transition-all hover:shadow-sm ${
        active ? borderActive : "border-slate-200 hover:border-slate-300"
      }`}
    >
      <div className="flex items-center justify-between mb-2 gap-1">
        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500 leading-tight">{label}</div>
        <div className={`w-7 h-7 rounded-sm flex items-center justify-center shrink-0 ${accent}`}>
          <Icon size={15} weight="fill" />
        </div>
      </div>
      <div className="text-2xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
        {value}
      </div>
      {sub && <div className="text-[10px] font-semibold text-slate-500 mt-1">{sub}</div>}
    </button>
  );
}
