import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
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
  Truck,
} from "@phosphor-icons/react";

const TICKET_BADGES = {
  open: { cls: "bg-red-50 text-red-700 border-red-200", label: "Aperta" },
  in_progress: { cls: "bg-amber-50 text-amber-800 border-amber-200", label: "In lavorazione" },
  waiting_recipient: { cls: "bg-purple-50 text-purple-800 border-purple-200", label: "In attesa cliente" },
  instructions_received: { cls: "bg-blue-50 text-blue-800 border-blue-200", label: "Istruzioni ricevute" },
  resolved: { cls: "bg-emerald-50 text-emerald-800 border-emerald-200", label: "Risolta" },
};

const RULE_OPTIONS = [
  { value: "reseller_only", label: "Solo Agenzia (Reseller)" },
  { value: "recipient_only", label: "Solo Destinatario" },
  { value: "both", label: "Entrambi (Agenzia + Destinatario)" },
  { value: "none", label: "Disattivata" },
];

const RULE_EVENTS = [
  { key: "exception", label: "Giacenza / Tentativo fallito / Indirizzo errato" },
  { key: "in_customs", label: "Blocco o verifica doganale" },
  { key: "delay", label: "Ritardo anomalo / Spedizione ferma (>48h)" },
  { key: "in_transit", label: "Partita / In transito" },
  { key: "delivered", label: "Consegnata" },
];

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

export default function ControlTower() {
  const { user } = useAuth();
  const nav = useNavigate();
  const isResellerOrAdmin = ["reseller_admin", "super_admin", "admin"].includes(user?.role);

  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [summary, setSummary] = useState({
    last_sync_at: null,
    kpis: {
      open_exceptions: 0,
      in_customs: 0,
      delayed: 0,
      waiting_recipient: 0,
      instructions_received: 0,
      active_monitored: 0,
      badge_count: 0,
    },
    alerts: [],
  });

  const [activeFilter, setActiveFilter] = useState("all");
  const [searchQ, setSearchQ] = useState("");

  // Dialog preferenze notifiche
  const [prefsOpen, setPrefsOpen] = useState(false);
  const [prefsSaving, setPrefsSaving] = useState(false);
  const [prefs, setPrefs] = useState({
    custom_sender_name: "",
    rules: {
      exception: "both",
      in_customs: "reseller_only",
      delay: "reseller_only",
      in_transit: "none",
      delivered: "none",
    },
  });

  // Dialog testo svincolo corriere
  const [carrierTextOpen, setCarrierTextOpen] = useState(false);
  const [carrierText, setCarrierText] = useState("");

  // Dialog nota interna
  const [noteAlert, setNoteAlert] = useState(null);
  const [noteValue, setNoteValue] = useState("");
  const [noteSaving, setNoteSaving] = useState(false);

  // Stato invio email singolo alert
  const [notifyingId, setNotifyingId] = useState("");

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
        `Tracking aggiornati: ${r.data.synced ?? 0} · Nuove anomalie: ${r.data.new_alerts ?? 0}`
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
          in_customs: "reseller_only",
          delay: "reseller_only",
          in_transit: "none",
          delivered: "none",
          ...(r.data.rules || {}),
        },
      });
      setPrefsOpen(true);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Impossibile caricare le regole di notifica");
    }
  };

  const savePrefs = async (e) => {
    e.preventDefault();
    setPrefsSaving(true);
    try {
      await api.put("/control-tower/preferences", prefs);
      toast.success("Regole di notifica salvate");
      setPrefsOpen(false);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio preferenze");
    } finally {
      setPrefsSaving(false);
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

  const openCarrierInstructions = async (aid) => {
    try {
      const r = await api.get(`/control-tower/alerts/${aid}/carrier-instructions`);
      setCarrierText(r.data.text || "");
      setCarrierTextOpen(true);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore generazione testo svincolo");
    }
  };

  const copyCarrierText = async () => {
    try {
      await navigator.clipboard.writeText(carrierText);
      toast.success("Testo svincolo copiato negli appunti");
    } catch {
      toast.error("Copia non riuscita");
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
    if (!window.confirm("Segnare questa anomalia come risolta?")) return;
    try {
      await api.patch(`/control-tower/alerts/${aid}`, { ticket_status: "resolved" });
      toast.success("Anomalia segnata come risolta");
      await loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore chiusura anomalia");
    }
  };

  const filteredAlerts = useMemo(() => {
    const list = summary.alerts || [];
    return list.filter((a) => {
      const isOpenState = ["open", "in_progress"].includes(a.ticket_status);
      if (activeFilter === "exceptions" && !(isOpenState && !["in_customs", "delay"].includes(a.status))) {
        return false;
      }
      if (activeFilter === "in_customs" && !(isOpenState && a.status === "in_customs")) {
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
      if (!searchQ.trim()) return true;
      const t = searchQ.toLowerCase();
      return (
        a.tracking_number?.toLowerCase().includes(t) ||
        a.carrier_name?.toLowerCase().includes(t) ||
        a.recipient_name?.toLowerCase().includes(t) ||
        a.status_label?.toLowerCase().includes(t) ||
        a.internal_note?.toLowerCase().includes(t)
      );
    });
  }, [summary.alerts, activeFilter, searchQ]);

  const kpis = summary.kpis || {};

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-end lg:justify-between gap-4">
        <div>
          <div className="label-caps text-orange-600 mb-1">Track &amp; Alert</div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Control Tower
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Monitoraggio proattivo di anomalie, giacenze, blocchi doganali e ritardi oltre 48h.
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
              <GearSix size={16} className="mr-2" /> Regole Notifiche
            </Button>
          )}
        </div>
      </div>

      {/* 6 KPI Operativi cliccabili */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        <KpiCard
          active={activeFilter === "exceptions"}
          onClick={() => setActiveFilter(activeFilter === "exceptions" ? "all" : "exceptions")}
          icon={Warning}
          label="Giacenze / Anomalie"
          value={kpis.open_exceptions ?? 0}
          accent="bg-red-100 text-red-700"
          borderActive="border-red-500 ring-1 ring-red-200"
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
          label="Ferme >48h"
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
        <KpiCard
          active={false}
          onClick={() => nav("/shipments?filter=in_transit")}
          icon={Truck}
          label="Attive Monitorate"
          value={kpis.active_monitored ?? 0}
          accent="bg-slate-100 text-slate-700"
          borderActive="border-slate-500"
          sub="Vai a Spedizioni →"
        />
      </div>

      {/* Barra filtri e ricerca */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex gap-1.5 flex-wrap">
          {[
            ["all", `Tutte aperte (${(summary.alerts || []).length})`],
            ["exceptions", "Giacenze / Anomalie"],
            ["in_customs", "In Dogana"],
            ["delayed", "Ferme >48h"],
            ["waiting_recipient", "Attesa Cliente"],
            ["instructions_received", "Istruzioni Ricevute"],
          ].map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              onClick={() => setActiveFilter(k)}
              className={`text-xs px-3 h-9 rounded-sm font-semibold border transition-colors ${
                activeFilter === k
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>
        <div className="w-full sm:w-64">
          <Input
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            placeholder="Filtra tracking, destinatario…"
            className="h-9 rounded-sm text-xs"
          />
        </div>
      </div>

      {/* Lista Anomalie / Coda Operativa */}
      <div className="space-y-3">
        {loading ? (
          <div className="bg-white border border-slate-200 rounded-sm p-10 text-center text-sm text-slate-500">
            Caricamento coda anomalie…
          </div>
        ) : filteredAlerts.length === 0 ? (
          <div className="bg-white border border-slate-200 rounded-sm p-12 text-center space-y-2">
            <CheckCircle size={36} weight="fill" className="mx-auto text-emerald-500" />
            <div className="font-bold text-slate-900">Nessuna anomalia aperta in questa vista</div>
            <p className="text-xs text-slate-500">
              Tutte le spedizioni monitorate procedono regolarmente oppure sono già state risolte.
            </p>
          </div>
        ) : (
          filteredAlerts.map((a) => {
            const tb = TICKET_BADGES[a.ticket_status] || TICKET_BADGES.open;
            const ins = a.recipient_instructions;
            const isDelay = a.status === "delay";
            const isCustoms = a.status === "in_customs";
            const leftBorder = isCustoms
              ? "border-l-orange-500"
              : isDelay
              ? "border-l-amber-500"
              : "border-l-red-600";

            return (
              <div
                key={a.id}
                className={`bg-white border border-slate-200 border-l-4 ${leftBorder} rounded-sm p-4 space-y-3`}
              >
                <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-3">
                  <div className="space-y-1 min-w-0">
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
                      <span className={`text-[11px] font-bold px-2 py-0.5 rounded-sm border ${tb.cls}`}>
                        {tb.label}
                      </span>
                      <span className="text-xs font-semibold text-slate-700">
                        · {a.status_label}
                      </span>
                    </div>

                    <div className="text-xs text-slate-600 flex items-center gap-3 flex-wrap">
                      <span>
                        Destinatario: <b className="text-slate-900">{a.recipient_name || "—"}</b>
                        {a.recipient_email ? ` (${a.recipient_email})` : ""}
                      </span>
                      {a.estimated_delivery && (
                        <span>
                          Consegna stimata: <b className="text-slate-800">{String(a.estimated_delivery).slice(0, 10)}</b>
                        </span>
                      )}
                    </div>

                    {a.last_event_label && (
                      <div className="text-xs text-slate-500">
                        Ultimo evento: <span className="text-slate-700 font-medium">{a.last_event_label}</span>
                        {a.last_event_ts ? ` (${a.last_event_ts})` : ""}
                      </div>
                    )}

                    {a.internal_note && (
                      <div className="text-xs bg-amber-50 border border-amber-200 text-amber-950 px-2.5 py-1.5 rounded-sm mt-1">
                        <b>Nota interna:</b> {a.internal_note}
                      </div>
                    )}
                  </div>

                  <div className="flex items-center gap-2 flex-wrap shrink-0">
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
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => openCarrierInstructions(a.id)}
                      className="rounded-sm text-xs h-8"
                    >
                      <Copy size={14} className="mr-1.5" /> Svincolo Corriere
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => openNoteModal(a)}
                      className="rounded-sm text-xs h-8"
                    >
                      <NotePencil size={14} className="mr-1.5" /> Nota
                    </Button>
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

      {/* Dialog Regole Notifiche */}
      <Dialog open={prefsOpen} onOpenChange={setPrefsOpen}>
        <DialogContent className="rounded-sm max-w-lg">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Regole Notifiche Email · Control Tower</DialogTitle>
          </DialogHeader>
          <form onSubmit={savePrefs} className="space-y-4 text-sm">
            <div>
              <Label className="label-caps">Nome Mittente / Brand nelle Email al Destinatario</Label>
              <Input
                value={prefs.custom_sender_name}
                onChange={(e) => setPrefs({ ...prefs, custom_sender_name: e.target.value })}
                placeholder="Es. La Tua Azienda Spedizioni"
                className="mt-1 rounded-sm h-10"
              />
            </div>

            <div className="space-y-3 border-t border-slate-200 pt-3">
              <div className="label-caps text-slate-600">Chi avvisare per ogni evento</div>
              {RULE_EVENTS.map((ev) => (
                <div key={ev.key} className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-800">{ev.label}</span>
                  <select
                    value={prefs.rules[ev.key] || "reseller_only"}
                    onChange={(e) =>
                      setPrefs({ ...prefs, rules: { ...prefs.rules, [ev.key]: e.target.value } })
                    }
                    className="h-9 border border-slate-300 rounded-sm px-2.5 text-xs bg-white sm:w-56"
                  >
                    {RULE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setPrefsOpen(false)} className="rounded-sm">
                Annulla
              </Button>
              <Button type="submit" disabled={prefsSaving} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {prefsSaving ? "Salvataggio…" : "Salva Regole"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Dialog Testo Svincolo Corriere */}
      <Dialog open={carrierTextOpen} onOpenChange={setCarrierTextOpen}>
        <DialogContent className="rounded-sm max-w-lg">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Testo Svincolo per il Corriere</DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <Textarea value={carrierText} onChange={(e) => setCarrierText(e.target.value)} rows={12} className="font-mono text-xs rounded-sm" />
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setCarrierTextOpen(false)} className="rounded-sm">
                Chiudi
              </Button>
              <Button onClick={copyCarrierText} className="bg-slate-900 hover:bg-slate-800 rounded-sm">
                <Copy size={15} className="mr-1.5" /> Copia Testo
              </Button>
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
      className={`text-left bg-white border rounded-sm p-4 transition-all hover:shadow-sm ${
        active ? borderActive : "border-slate-200 hover:border-slate-300"
      }`}
    >
      <div className="flex items-center justify-between mb-2">
        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">{label}</div>
        <div className={`w-7 h-7 rounded-sm flex items-center justify-center shrink-0 ${accent}`}>
          <Icon size={15} weight="fill" />
        </div>
      </div>
      <div className="text-2xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
        {value}
      </div>
      {sub && <div className="text-[10px] font-semibold text-orange-600 mt-1">{sub}</div>}
    </button>
  );
}
