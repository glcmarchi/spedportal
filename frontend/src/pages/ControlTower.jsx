import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import CarrierLogo from "@/components/CarrierLogo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import {
  ArrowsClockwise, Warning, CheckCircle, EnvelopeSimple, Clock,
  PaperPlaneTilt, Copy, Gear, ArrowSquareOut, NotePencil, Truck,
} from "@phosphor-icons/react";

const TICKET_LABELS = {
  open: { label: "Aperta", cls: "bg-red-100 text-red-800" },
  in_progress: { label: "In lavorazione", cls: "bg-amber-100 text-amber-800" },
  waiting_recipient: { label: "In attesa cliente", cls: "bg-purple-100 text-purple-800" },
  instructions_received: { label: "Istruzioni ricevute", cls: "bg-blue-100 text-blue-800" },
  resolved: { label: "Risolta", cls: "bg-emerald-100 text-emerald-800" },
};

const RULE_OPTIONS = [
  { value: "reseller_only", label: "Solo Agenzia (Reseller)" },
  { value: "recipient_only", label: "Solo Destinatario" },
  { value: "both", label: "Entrambi (Agenzia + Destinatario)" },
  { value: "none", label: "Disattivata" },
];

export default function ControlTower() {
  const { user } = useAuth();
  const isResellerOrAdmin = ["reseller_admin", "super_admin", "admin"].includes(user?.role);

  const [kpis, setKpis] = useState({
    open_exceptions: 0,
    waiting_recipient: 0,
    instructions_received: 0,
    in_transit: 0,
    delivered_today: 0,
    badge_count: 0,
  });
  const [alerts, setAlerts] = useState([]);
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);

  // Modale istruzioni corriere
  const [carrierModalOpen, setCarrierModalOpen] = useState(false);
  const [carrierText, setCarrierText] = useState("");
  const [carrierModalTracking, setCarrierModalTracking] = useState("");

  // Modale nota interna
  const [noteTarget, setNoteTarget] = useState(null);
  const [noteText, setNoteText] = useState("");

  // Modale preferenze notifiche
  const [prefsOpen, setPrefsOpen] = useState(false);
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

  const loadSummary = async () => {
    setLoading(true);
    try {
      const r = await api.get("/control-tower/summary");
      setKpis(r.data.kpis || {});
      setAlerts(r.data.alerts || []);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore caricamento Control Tower");
    } finally {
      setLoading(false);
    }
  };

  const loadPrefs = async () => {
    try {
      const r = await api.get("/control-tower/preferences");
      setPrefs(r.data);
    } catch {}
  };

  useEffect(() => {
    loadSummary();
    if (isResellerOrAdmin) loadPrefs();
  }, []);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const r = await api.post("/control-tower/sync");
      toast.success(`Tracking aggiornati: ${r.data.synced} · Nuove anomalie: ${r.data.new_alerts}`);
      loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore sincronizzazione tracking");
    } finally {
      setSyncing(false);
    }
  };

  const handleNotifyRecipient = async (alert) => {
    try {
      const r = await api.post(`/control-tower/alerts/${alert.id}/notify-recipient`);
      toast.success(`Email di sblocco inviata a ${r.data.sent_to}`);
      loadSummary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Impossibile inviare l'email al destinatario");
    }
  };

  const handleOpenCarrierInstructions = async (alert) => {
    try {
      const r = await api.get(`/control-tower/alerts/${alert.id}/carrier-instructions`);
      setCarrierModalTracking(alert.tracking_number);
      setCarrierText(r.data.text || "");
      setCarrierModalOpen(true);
    } catch {
      toast.error("Errore generazione testo svincolo");
    }
  };

  const handleCopyText = () => {
    navigator.clipboard.writeText(carrierText);
    toast.success("Testo copiato negli appunti!");
  };

  const handleUpdateTicket = async (alertId, patch) => {
    try {
      await api.patch(`/control-tower/alerts/${alertId}`, patch);
      toast.success("Stato anomalia aggiornato");
      setNoteTarget(null);
      loadSummary();
    } catch {
      toast.error("Errore aggiornamento anomalia");
    }
  };

  const handleSavePrefs = async () => {
    try {
      await api.put("/control-tower/preferences", prefs);
      toast.success("Regole di notifica salvate!");
      setPrefsOpen(false);
    } catch {
      toast.error("Errore salvataggio preferenze");
    }
  };

  const filteredAlerts = alerts.filter((a) => {
    if (filter === "all") return true;
    if (filter === "open") return a.ticket_status === "open" || a.ticket_status === "in_progress";
    return a.ticket_status === filter;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <div className="label-caps text-orange-600 mb-1">Track &amp; Alert</div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Control Tower
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Monitora eccezioni, giacenze e blocchi doganali e sbloccali in pochi clic.
          </p>
        </div>
        <div className="flex gap-2 flex-wrap">
          {isResellerOrAdmin && (
            <Button variant="outline" onClick={() => setPrefsOpen(true)} className="rounded-sm h-11">
              <Gear size={16} className="mr-2" /> Regole Notifiche
            </Button>
          )}
          <Button onClick={handleSync} disabled={syncing} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-11">
            <ArrowsClockwise size={16} className={`mr-2 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "Sincronizzazione…" : "Aggiorna Tracking Attivi"}
          </Button>
        </div>
      </div>

      {/* KPI cliccabili */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <KpiCard
          label="Anomalie Aperte"
          value={kpis.open_exceptions}
          tone="red"
          active={filter === "open"}
          onClick={() => setFilter(filter === "open" ? "all" : "open")}
        />
        <KpiCard
          label="In attesa cliente"
          value={kpis.waiting_recipient}
          tone="purple"
          active={filter === "waiting_recipient"}
          onClick={() => setFilter(filter === "waiting_recipient" ? "all" : "waiting_recipient")}
        />
        <KpiCard
          label="Istruzioni ricevute"
          value={kpis.instructions_received}
          tone="blue"
          active={filter === "instructions_received"}
          onClick={() => setFilter(filter === "instructions_received" ? "all" : "instructions_received")}
        />
        <KpiCard
          label="In transito"
          value={kpis.in_transit}
          tone="slate"
          active={false}
          onClick={() => setFilter("all")}
        />
        <KpiCard
          label="Consegnate oggi"
          value={kpis.delivered_today}
          tone="green"
          active={false}
          onClick={() => setFilter("all")}
        />
      </div>

      {/* Lista anomalie */}
      <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
        <div className="px-5 py-3.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between flex-wrap gap-2">
          <div className="label-caps text-slate-800 flex items-center gap-2">
            <Warning size={16} weight="fill" className="text-red-600" />
            Coda Eccezioni ({filteredAlerts.length})
          </div>
          {filter !== "all" && (
            <button onClick={() => setFilter("all")} className="text-xs font-bold text-orange-600 hover:underline">
              Mostra tutte
            </button>
          )}
        </div>

        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Caricamento anomalie…</div>
        ) : filteredAlerts.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <CheckCircle size={32} weight="fill" className="mx-auto text-emerald-500" />
            <div className="font-bold text-slate-900">Nessuna anomalia attiva</div>
            <div className="text-xs text-slate-500">Tutte le spedizioni monitorate procedono regolarmente.</div>
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {filteredAlerts.map((a) => {
              const badge = TICKET_LABELS[a.ticket_status] || TICKET_LABELS.open;
              const ins = a.recipient_instructions;
              return (
                <div key={a.id} className="p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 hover:bg-slate-50/70">
                  <div className="flex items-start gap-3.5 min-w-0">
                    <CarrierLogo carrierId={a.carrier_id} carrierName={a.carrier_name} size="sm" />
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <Link
                          to={`/shipments/${a.shipment_id}`}
                          className="font-mono font-bold text-slate-900 hover:text-orange-600 inline-flex items-center gap-1"
                        >
                          {a.tracking_number} <ArrowSquareOut size={13} />
                        </Link>
                        <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm ${badge.cls}`}>
                          {badge.label}
                        </span>
                      </div>
                      <div className="text-sm font-semibold text-red-700">{a.status_label}</div>
                      <div className="text-xs text-slate-500 flex items-center gap-3 flex-wrap">
                        <span>Destinatario: <b>{a.recipient_name || "N/D"}</b></span>
                        {a.updated_at && (
                          <span className="inline-flex items-center gap-1">
                            <Clock size={12} /> {a.updated_at.replace("T", " ").slice(0, 16)}
                          </span>
                        )}
                      </div>
                      {ins && (
                        <div className="mt-2 text-xs bg-blue-50 border border-blue-200 text-blue-950 rounded-sm p-2.5">
                          <b>Istruzioni ricevute dal destinatario:</b> scelta <b>{ins.delivery_choice}</b>
                          {ins.corrected_address && ` · Indirizzo: ${ins.corrected_address}, ${ins.corrected_postal_code} ${ins.corrected_city}`}
                          {ins.phone && ` · Tel: ${ins.phone}`}
                          {ins.notes && ` · Note: "${ins.notes}"`}
                        </div>
                      )}
                      {a.internal_note && (
                        <div className="text-xs text-slate-600 italic">Nota interna: {a.internal_note}</div>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-2 shrink-0">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => handleNotifyRecipient(a)}
                      className="rounded-sm text-xs border-orange-200 text-orange-700 hover:bg-orange-50"
                    >
                      <EnvelopeSimple size={14} className="mr-1.5" /> Chiedi al Destinatario
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => handleOpenCarrierInstructions(a)}
                      className="rounded-sm text-xs"
                    >
                      <Truck size={14} className="mr-1.5" /> Svincolo Corriere
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => { setNoteTarget(a); setNoteText(a.internal_note || ""); }}
                      className="rounded-sm text-xs"
                    >
                      <NotePencil size={14} className="mr-1" /> Nota
                    </Button>
                    <Button
                      size="sm"
                      onClick={() => handleUpdateTicket(a.id, { ticket_status: "resolved" })}
                      className="rounded-sm text-xs bg-emerald-600 hover:bg-emerald-700"
                    >
                      <CheckCircle size={14} className="mr-1" /> Risolvi
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Dialog Testo Svincolo Corriere */}
      <Dialog open={carrierModalOpen} onOpenChange={setCarrierModalOpen}>
        <DialogContent className="max-w-xl rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              Istruzioni Svincolo Corriere · {carrierModalTracking}
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-3 text-xs">
            <p className="text-slate-600">
              Copia e incolla questo testo nell&apos;email verso l&apos;assistenza o la filiale del corriere:
            </p>
            <Textarea value={carrierText} onChange={(e) => setCarrierText(e.target.value)} rows={12} className="font-mono text-xs rounded-sm" />
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setCarrierModalOpen(false)} className="rounded-sm">Chiudi</Button>
              <Button onClick={handleCopyText} className="bg-slate-900 hover:bg-slate-800 rounded-sm">
                <Copy size={14} className="mr-1.5" /> Copia Testo
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Dialog Nota Interna */}
      <Dialog open={!!noteTarget} onOpenChange={(o) => !o && setNoteTarget(null)}>
        <DialogContent className="max-w-md rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Nota Interna — {noteTarget?.tracking_number}</DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <Textarea
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              placeholder="Es. Chiamato cliente, conferma civico 14 domani"
              rows={4}
              className="rounded-sm text-sm"
            />
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setNoteTarget(null)} className="rounded-sm">Annulla</Button>
              <Button
                onClick={() => handleUpdateTicket(noteTarget.id, { internal_note: noteText, ticket_status: "in_progress" })}
                className="bg-orange-600 hover:bg-orange-700 rounded-sm"
              >
                Salva Nota
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Dialog Preferenze Notifiche Control Tower */}
      <Dialog open={prefsOpen} onOpenChange={setPrefsOpen}>
        <DialogContent className="max-w-lg rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Regole Notifiche Control Tower</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-sm">
            <div>
              <Label className="label-caps">Nome Mittente / Brand nelle email al destinatario</Label>
              <Input
                value={prefs.custom_sender_name || ""}
                onChange={(e) => setPrefs({ ...prefs, custom_sender_name: e.target.value })}
                placeholder="Es. La Tua Agenzia Express"
                className="mt-1 rounded-sm h-10"
              />
            </div>

            <div className="space-y-3 border-t pt-3">
              {[
                ["exception", "Giacenza / Tentativo fallito / Indirizzo errato"],
                ["in_customs", "Blocco doganale / Verifica documenti"],
                ["delay", "Ritardo anomalo"],
                ["in_transit", "Spedizione partita / In transito"],
                ["delivered", "Consegna effettuata"],
              ].map(([key, label]) => (
                <div key={key} className="flex items-center justify-between gap-3">
                  <span className="text-xs font-semibold text-slate-800">{label}</span>
                  <Select
                    value={prefs.rules?.[key] || "none"}
                    onValueChange={(v) => setPrefs({ ...prefs, rules: { ...prefs.rules, [key]: v } })}
                  >
                    <SelectTrigger className="w-56 h-9 rounded-sm text-xs bg-white"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {RULE_OPTIONS.map((o) => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </div>
              ))}
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t">
              <Button variant="outline" onClick={() => setPrefsOpen(false)} className="rounded-sm">Annulla</Button>
              <Button onClick={handleSavePrefs} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                <PaperPlaneTilt size={15} className="mr-1.5" /> Salva Regole
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function KpiCard({ label, value, tone, active, onClick }) {
  const tones = {
    red: "border-red-200 bg-red-50/50 text-red-900",
    purple: "border-purple-200 bg-purple-50/50 text-purple-900",
    blue: "border-blue-200 bg-blue-50/50 text-blue-900",
    green: "border-emerald-200 bg-emerald-50/50 text-emerald-900",
    slate: "border-slate-200 bg-white text-slate-900",
  };
  return (
    <button
      type="button"
      onClick={onClick}
      className={`text-left p-4 rounded-sm border transition-all ${tones[tone]} ${active ? "ring-2 ring-orange-600 border-orange-600" : "hover:shadow-sm"}`}
    >
      <div className="label-caps opacity-80">{label}</div>
      <div className="text-3xl font-black font-mono mt-1">{value || 0}</div>
    </button>
  );
}
