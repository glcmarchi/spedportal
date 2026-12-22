import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Megaphone,
  MapPin,
  ArrowsClockwise,
  CheckCircle,
  XCircle,
  Trash,
  Plus,
  UploadSimple,
  ArrowSquareOut,
} from "@phosphor-icons/react";

const Badge = ({ children, className = "" }) => (
  <span className={`inline-flex items-center px-2 py-0.5 text-xs font-semibold rounded-sm ${className}`}>
    {children}
  </span>
);

export default function SuperAdminCustoms() {
  const [tab, setTab] = useState("alerts");

  // --- STATO AVVISI CORRIERI ---
  const [alerts, setAlerts] = useState([]);
  const [syncing, setSyncing] = useState(false);
  const [newAlert, setNewAlert] = useState({
    carrier: "DHL",
    title: "",
    message: "",
    source_url: "",
    status: "pending",
    days_valid: 7,
  });

  // --- STATO ZTL ---
  const [ztlList, setZtlList] = useState([]);
  const [ztlSearch, setZtlSearch] = useState("");
  const [newZtl, setNewZtl] = useState({ postal_code: "", city: "", note: "" });
  const [bulkZtl, setBulkZtl] = useState("");

  const loadAlerts = () => {
    api.get("/customs-tools/admin/alerts")
      .then((r) => setAlerts(Array.isArray(r.data) ? r.data : []))
      .catch(() => {});
  };

  const loadZtl = () => {
    api.get("/customs-tools/admin/ztl")
      .then((r) => setZtlList(Array.isArray(r.data) ? r.data : []))
      .catch(() => {});
  };

  useEffect(() => {
    loadAlerts();
    loadZtl();
  }, []);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const r = await api.post("/customs-tools/admin/alerts/sync");
      const added = r.data?.added_pending_total || 0;
      const brtReport = (r.data?.report || []).find((x) => x.carrier === "BRT");
      if (brtReport && !brtReport.ok) {
        toast.warning(`Sincronizzazione BRT non riuscita (${brtReport.note || "errore"})`);
      } else {
        toast.success(`Sincronizzazione BRT completata: ${added} nuove bozze aggiunte in anteprima.`);
      }
      loadAlerts();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante la sincronizzazione");
    } finally {
      setSyncing(false);
    }
  };

  const handleCreateAlert = async (e) => {
    e.preventDefault();
    if (!newAlert.title.trim()) return;
    try {
      await api.post("/customs-tools/admin/alerts", newAlert);
      toast.success(newAlert.status === "published" ? "Avviso pubblicato nel ticker!" : "Avviso salvato in anteprima (bozza).");
      setNewAlert({ carrier: "DHL", title: "", message: "", source_url: "", status: "pending", days_valid: 7 });
      loadAlerts();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore creazione avviso");
    }
  };

  const handleAlertStatus = async (id, status) => {
    try {
      await api.patch(`/customs-tools/admin/alerts/${id}`, { status });
      toast.success(
        status === "published"
          ? "Avviso approvato e pubblicato nel ticker!"
          : status === "rejected"
          ? "Avviso scartato."
          : "Avviso rimesso in bozza."
      );
      loadAlerts();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore aggiornamento stato");
    }
  };

  const handleDeleteAlert = async (id) => {
    try {
      await api.delete(`/customs-tools/admin/alerts/${id}`);
      toast.success("Avviso eliminato.");
      loadAlerts();
    } catch {
      toast.error("Errore eliminazione avviso");
    }
  };

  const handleAddZtl = async (e) => {
    e.preventDefault();
    if (!newZtl.postal_code.trim()) return;
    try {
      await api.post("/customs-tools/admin/ztl", newZtl);
      toast.success(`CAP ${newZtl.postal_code} salvato in ZTL.`);
      setNewZtl({ postal_code: "", city: "", note: "" });
      loadZtl();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio ZTL");
    }
  };

  const handleBulkZtl = async () => {
    if (!bulkZtl.trim()) return;
    try {
      const r = await api.post("/customs-tools/admin/ztl/bulk", { raw_text: bulkZtl });
      toast.success(`Importati ${r.data?.imported || 0} CAP ZTL!`);
      setBulkZtl("");
      loadZtl();
    } catch {
      toast.error("Errore importazione multipla ZTL");
    }
  };

  const handleDeleteZtl = async (cap) => {
    try {
      await api.delete(`/customs-tools/admin/ztl/${cap}`);
      toast.success(`CAP ${cap} rimosso.`);
      loadZtl();
    } catch {
      toast.error("Errore rimozione CAP");
    }
  };

  const filteredZtl = ztlList.filter(
    (z) =>
      !ztlSearch.trim() ||
      (z.postal_code || "").includes(ztlSearch.trim()) ||
      (z.city || "").toLowerCase().includes(ztlSearch.trim().toLowerCase())
  );

  const pendingCount = alerts.filter((a) => a.status === "pending").length;
  const publishedCount = alerts.filter((a) => a.status === "published").length;

  return (
    <div className="space-y-6">
      <div>
        <div className="label-caps text-orange-600 mb-1">Super Admin · Trade &amp; Dogana</div>
        <h1 className="text-3xl font-black tracking-tight text-slate-900" style={{ fontFamily: "Chivo" }}>
          Gestione Avvisi Corrieri &amp; ZTL
        </h1>
        <p className="text-sm text-slate-600 mt-1">
          Approva le bozze raccolte automaticamente da BRT (con estratto e link ufficiale), inserisci avvisi manuali/da email per gli altri corrieri e gestisci l&apos;elenco dei CAP italiani ZTL.
        </p>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
        <Button
          variant={tab === "alerts" ? "default" : "outline"}
          onClick={() => setTab("alerts")}
          className={`rounded-sm ${tab === "alerts" ? "bg-orange-600 hover:bg-orange-700" : ""}`}
        >
          <Megaphone size={16} className="mr-2" />
          Avvisi Corrieri ({pendingCount} bozze · {publishedCount} attivi)
        </Button>
        <Button
          variant={tab === "ztl" ? "default" : "outline"}
          onClick={() => setTab("ztl")}
          className={`rounded-sm ${tab === "ztl" ? "bg-orange-600 hover:bg-orange-700" : ""}`}
        >
          <MapPin size={16} className="mr-2" />
          Censimento ZTL ({ztlList.length} CAP)
        </Button>
      </div>

      {/* TAB 1: AVVISI CORRIERI */}
      {tab === "alerts" && (
        <div className="space-y-6">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 bg-white border border-slate-200 rounded-sm p-4">
            <div className="text-sm text-slate-700">
              <strong>Raccolta automatica BRT:</strong> salva le nuove news come <b>Bozze</b> con breve estratto e link ufficiale. Per <b>UPS</b> e <b>FedEx</b> usa i link rapidi qui a fianco.
            </div>
            <div className="flex flex-wrap gap-2 shrink-0">
              <a
                href="https://www.ups.com/it/en/service-alerts"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center px-3 h-9 text-xs font-semibold border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 rounded-sm"
              >
                Apri UPS Alerts <ArrowSquareOut size={14} className="ml-1.5" />
              </a>
              <a
                href="https://www.fedex.com/en-it/service-news.html"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center px-3 h-9 text-xs font-semibold border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 rounded-sm"
              >
                Apri FedEx News <ArrowSquareOut size={14} className="ml-1.5" />
              </a>
              <Button onClick={handleSync} disabled={syncing} className="bg-slate-900 hover:bg-slate-800 rounded-sm h-9 text-xs">
                <ArrowsClockwise size={15} className={`mr-1.5 ${syncing ? "animate-spin" : ""}`} />
                {syncing ? "Sincronizzazione..." : "Sincronizza Ora BRT"}
              </Button>
            </div>
          </div>

          <form onSubmit={handleCreateAlert} className="bg-white border border-slate-200 rounded-sm p-5 space-y-4">
            <h3 className="font-bold text-sm">Nuovo Avviso Manuale / Da Email (es. DHL, UPS, FedEx)</h3>
            <div className="grid md:grid-cols-12 gap-3">
              <div className="md:col-span-2">
                <Label>Corriere</Label>
                <select
                  className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-2 text-sm bg-white"
                  value={newAlert.carrier}
                  onChange={(e) => setNewAlert({ ...newAlert, carrier: e.target.value })}
                >
                  <option value="ALL">TUTTI</option>
                  <option value="DHL">DHL</option>
                  <option value="FEDEX">FedEx</option>
                  <option value="UPS">UPS</option>
                  <option value="BRT">BRT</option>
                  <option value="GLS">GLS</option>
                  <option value="POSTE">Poste</option>
                </select>
              </div>
              <div className="md:col-span-5">
                <Label>Titolo avviso*</Label>
                <Input
                  value={newAlert.title}
                  onChange={(e) => setNewAlert({ ...newAlert, title: e.target.value })}
                  placeholder="es. Sciopero nazionale Hub Germania DHL"
                  required
                />
              </div>
              <div className="md:col-span-2">
                <Label>Validità (giorni)</Label>
                <Input
                  type="number"
                  min={1}
                  max={60}
                  value={newAlert.days_valid}
                  onChange={(e) => setNewAlert({ ...newAlert, days_valid: Number(e.target.value) })}
                />
              </div>
              <div className="md:col-span-3">
                <Label>Stato iniziale</Label>
                <select
                  className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-2 text-sm bg-white"
                  value={newAlert.status}
                  onChange={(e) => setNewAlert({ ...newAlert, status: e.target.value })}
                >
                  <option value="pending">Salva in Anteprima (Bozza)</option>
                  <option value="published">Pubblica Subito nel Ticker</option>
                </select>
              </div>
              <div className="md:col-span-7">
                <Label>Testo / Dettaglio (opzionale)</Label>
                <Input
                  value={newAlert.message}
                  onChange={(e) => setNewAlert({ ...newAlert, message: e.target.value })}
                  placeholder="Incolla qui il riassunto dell'email ricevuta dal corriere..."
                />
              </div>
              <div className="md:col-span-5">
                <Label>Link ufficiale (opzionale)</Label>
                <Input
                  value={newAlert.source_url}
                  onChange={(e) => setNewAlert({ ...newAlert, source_url: e.target.value })}
                  placeholder="https://..."
                />
              </div>
            </div>
            <Button type="submit" className="bg-orange-600 hover:bg-orange-700 rounded-sm">
              <Plus size={16} className="mr-1.5" /> Aggiungi Avviso
            </Button>
          </form>

          <div className="bg-white border border-slate-200 rounded-sm divide-y divide-slate-100">
            {alerts.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">
                Nessun avviso presente. Usa &quot;Sincronizza Ora BRT&quot; oppure inserisci un avviso manuale qui sopra.
              </div>
            ) : (
              alerts.map((al) => (
                <div key={al.id} className="p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge className="bg-slate-900 text-white">{al.carrier || "ALL"}</Badge>
                      <Badge
                        className={
                          al.status === "published"
                            ? "bg-green-100 text-green-800"
                            : al.status === "rejected"
                            ? "bg-red-100 text-red-800"
                            : "bg-amber-100 text-amber-900"
                        }
                      >
                        {al.status === "published" ? "Pubblicato" : al.status === "rejected" ? "Scartato" : "Bozza (Anteprima)"}
                      </Badge>
                      <span className="font-bold text-sm text-slate-900">{al.title}</span>
                    </div>
                    {al.message && <p className="text-xs text-slate-600">{al.message}</p>}
                    <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400">
                      <span>
                        Fonte: {al.source === "auto_web" ? "Job automatico web" : "Manuale"} · Scade: {(al.expires_at || "").slice(0, 10)}
                      </span>
                      {al.source_url && (
                        <a
                          href={al.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-orange-600 hover:text-orange-700 font-semibold underline"
                        >
                          Apri fonte ufficiale <ArrowSquareOut size={12} />
                        </a>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1.5 shrink-0">
                    {al.status !== "published" && (
                      <Button size="sm" onClick={() => handleAlertStatus(al.id, "published")} className="bg-green-600 hover:bg-green-700 rounded-sm">
                        <CheckCircle size={14} className="mr-1" /> Pubblica
                      </Button>
                    )}
                    {al.status === "published" && (
                      <Button size="sm" variant="outline" onClick={() => handleAlertStatus(al.id, "pending")} className="rounded-sm">
                        Metti in Bozza
                      </Button>
                    )}
                    {al.status === "pending" && (
                      <Button size="sm" variant="outline" onClick={() => handleAlertStatus(al.id, "rejected")} className="rounded-sm text-red-600">
                        <XCircle size={14} className="mr-1" /> Scarta
                      </Button>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => handleDeleteAlert(al.id)}>
                      <Trash size={15} className="text-red-500" />
                    </Button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* TAB 2: CENSIMENTO ZTL */}
      {tab === "ztl" && (
        <div className="space-y-6">
          <div className="grid lg:grid-cols-2 gap-6">
            <form onSubmit={handleAddZtl} className="bg-white border border-slate-200 rounded-sm p-5 space-y-3">
              <h3 className="font-bold text-sm">Aggiungi singolo CAP ZTL</h3>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <Label>CAP*</Label>
                  <Input
                    value={newZtl.postal_code}
                    onChange={(e) => setNewZtl({ ...newZtl, postal_code: e.target.value })}
                    placeholder="20121"
                    required
                  />
                </div>
                <div>
                  <Label>Città</Label>
                  <Input
                    value={newZtl.city}
                    onChange={(e) => setNewZtl({ ...newZtl, city: e.target.value })}
                    placeholder="Milano"
                  />
                </div>
              </div>
              <div>
                <Label>Nota (opzionale)</Label>
                <Input
                  value={newZtl.note}
                  onChange={(e) => setNewZtl({ ...newZtl, note: e.target.value })}
                  placeholder="es. Area C / ZTL Centro Storico"
                />
              </div>
              <Button type="submit" className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                <Plus size={16} className="mr-1.5" /> Salva CAP ZTL
              </Button>
            </form>

            <div className="bg-white border border-slate-200 rounded-sm p-5 space-y-3">
              <h3 className="font-bold text-sm">Import rapido in blocco</h3>
              <p className="text-xs text-slate-600">
                Una riga per CAP: <code>CAP,Città,Nota</code> (es. <code>20121,Milano,Area C</code>).
              </p>
              <textarea
                rows={4}
                value={bulkZtl}
                onChange={(e) => setBulkZtl(e.target.value)}
                placeholder={"20121,Milano,Area C\n00186,Roma,ZTL Centro Storico\n50122,Firenze,ZTL Centro"}
                className="w-full border border-slate-300 rounded-sm p-2.5 text-xs font-mono outline-none focus:border-orange-500"
              />
              <Button onClick={handleBulkZtl} variant="outline" className="rounded-sm">
                <UploadSimple size={16} className="mr-1.5" /> Importa Elenco CAP
              </Button>
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-sm">
            <div className="p-4 border-b border-slate-200 flex items-center justify-between gap-3">
              <span className="font-bold text-sm">Elenco CAP ZTL censiti ({filteredZtl.length})</span>
              <Input
                value={ztlSearch}
                onChange={(e) => setZtlSearch(e.target.value)}
                placeholder="Cerca CAP o città..."
                className="max-w-xs h-9"
              />
            </div>
            <div className="max-h-96 overflow-y-auto divide-y divide-slate-100">
              {filteredZtl.length === 0 ? (
                <div className="p-6 text-center text-xs text-slate-500">Nessun CAP ZTL censito.</div>
              ) : (
                filteredZtl.map((z) => (
                  <div key={z.postal_code} className="px-4 py-2.5 flex items-center justify-between text-sm">
                    <div>
                      <span className="font-mono font-bold mr-2">{z.postal_code}</span>
                      <span className="font-semibold text-slate-800 mr-2">{z.city}</span>
                      <span className="text-xs text-slate-500">{z.note}</span>
                    </div>
                    <Button size="sm" variant="ghost" onClick={() => handleDeleteZtl(z.postal_code)}>
                      <Trash size={14} className="text-red-500" />
                    </Button>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
