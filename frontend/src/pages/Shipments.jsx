import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import CarrierLogo from "@/components/CarrierLogo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { StatusBadge } from "@/pages/Dashboard";
import { toast } from "sonner";
import {
  DownloadSimple,
  ArrowClockwise,
  Package,
  MagnifyingGlass,
  Printer,
  ClipboardText,
  Warning,
  ArrowRight,
} from "@phosphor-icons/react";

export default function Shipments() {
  const { user } = useAuth();
  const isResellerOrAdmin = ["reseller_admin", "super_admin", "admin"].includes(user?.role);
  const features = user?.features || {};
  const hasTrackAlert =
    user?.role === "super_admin" ||
    !!user?.packages?.track_alert ||
    !!features.tracking_control;
  const hasShipCore =
    user?.role === "super_admin" ||
    (user?.packages?.ship_core !== false && features.shipment_creation !== false);

  const [params] = useSearchParams();
  const filter = params.get("filter") || "all";
  const [ships, setShips] = useState([]);
  const [pendingManifest, setPendingManifest] = useState(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [q, setQ] = useState("");
  const [originFilter, setOriginFilter] = useState("all");

  const load = async () => {
    setLoading(true);
    try {
      const [shipsRes, pendRes] = await Promise.all([
        api.get("/shipments"),
        features.manifests !== false
          ? api.get("/manifests/pending-summary").catch(() => ({ data: null }))
          : Promise.resolve({ data: null }),
      ]);
      setShips(shipsRes.data);
      setPendingManifest(pendRes.data);
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { load(); }, []);

  const handleRefreshTracking = async () => {
    setSyncing(true);
    try {
      if (hasTrackAlert) {
        const r = await api.post("/control-tower/sync");
        toast.success(`Tracking aggiornati: ${r.data.synced ?? 0} · Nuove anomalie: ${r.data.new_alerts ?? 0}`);
      } else {
        toast.success("Elenco spedizioni aggiornato");
      }
      await load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante l'aggiornamento tracking");
    } finally {
      setSyncing(false);
    }
  };

  const exportXlsx = async () => {
    try {
      const r = await api.get("/shipments/export/xlsx", { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a"); a.href = url; a.download = "spedizioni.xlsx"; a.click(); URL.revokeObjectURL(url);
      toast.success("Excel scaricato");
    } catch { toast.error("Errore export"); }
  };

  const label = async (s) => {
    const r = await api.get(`/shipments/${s.id}/label`, { responseType: "blob" });
    const url = URL.createObjectURL(r.data);
    const a = document.createElement("a"); a.href = url; a.download = `label-${s.tracking_number}.pdf`; a.click(); URL.revokeObjectURL(url);
  };

  const filtered = ships.filter(s => {
    if (filter !== "all") {
      if (filter === "in_transit" && !["in_transit", "out_for_delivery", "created"].includes(s.status)) return false;
      if (filter !== "in_transit" && s.status !== filter) return false;
    }
    if (isResellerOrAdmin && originFilter !== "all") {
      const isClient = s.created_by_role === "user";
      const isImported = s.source_channel === "imported";
      if (originFilter === "imported" && !isImported) return false;
      if (originFilter === "portal" && isImported) return false;
      if (originFilter === "reseller" && (isClient || isImported)) return false;
      if (originFilter === "subclients" && !isClient) return false;
    }
    if (!q) return true;
    const t = q.toLowerCase();
    return (
      s.tracking_number?.toLowerCase().includes(t) ||
      s.recipient?.company_name?.toLowerCase().includes(t) ||
      s.carrier_name?.toLowerCase().includes(t) ||
      s.user_company_name?.toLowerCase().includes(t)
    );
  });

  const cancelledByText = (s) => {
    if (s.status !== "cancelled") return null;
    if (s.cancelled_by_role === "reseller_admin") return "Annullata dal Reseller";
    if (s.cancelled_by_role === "super_admin") return "Annullata dall'Admin";
    if (s.cancelled_by_role === "user") return "Annullata dal Cliente";
    return null;
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <div className="label-caps text-orange-600 mb-1">Log Operativo</div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>Spedizioni</h1>
        </div>
        <div className="flex gap-2 flex-wrap">
          <Button variant="outline" onClick={handleRefreshTracking} disabled={loading || syncing} className="rounded-sm h-11">
            <ArrowClockwise size={16} className={`mr-2 ${loading || syncing ? "animate-spin" : ""}`} />
            {syncing ? "Sincronizzazione…" : "Aggiorna Tracking"}
          </Button>
          <Button variant="outline" onClick={exportXlsx} className="rounded-sm h-11"><DownloadSimple size={16} className="mr-2" /> Excel</Button>
          {hasShipCore && (
            <Link to="/shipments/new" className="inline-flex items-center gap-2 bg-orange-600 hover:bg-orange-700 text-white px-4 h-11 rounded-sm font-semibold">
              <Package size={16} weight="fill" /> Nuova
            </Link>
          )}
        </div>
      </div>

      {/* Banner Remind Chiusura Borderò / Manifest (GLS / BRT differito) */}
      {features.manifests !== false && pendingManifest?.total_pending > 0 && (
        <div className="bg-amber-50 border-2 border-amber-300 rounded-sm p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <Warning size={22} weight="fill" className="text-amber-600 shrink-0 mt-0.5" />
            <div className="text-xs text-amber-950 space-y-1">
              <div className="font-bold text-sm text-amber-900">
                Promemoria Chiusura Borderò: {pendingManifest.total_pending}{" "}
                {pendingManifest.total_pending === 1 ? "spedizione da chiudere" : "spedizioni da chiudere"} nel Manifest
              </div>
              <div>
                Hai spedizioni aperte per{" "}
                <b>
                  {pendingManifest.carriers
                    .map((c) => `${c.carrier_name} (${c.count})`)
                    .join(" · ")}
                </b>{" "}
                in attesa di chiusura giornata / trasmissione borderò prima del ritiro del corriere.
              </div>
            </div>
          </div>
          <Link
            to="/manifests"
            className="inline-flex items-center justify-center gap-1.5 bg-slate-900 hover:bg-slate-800 text-white px-4 h-9 rounded-sm text-xs font-bold shrink-0"
          >
            <ClipboardText size={15} weight="fill" />
            Genera Manifest Ora
            <ArrowRight size={13} />
          </Link>
        </div>
      )}

      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="relative max-w-md flex-1">
          <MagnifyingGlass size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <Input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={isResellerOrAdmin ? "Cerca tracking, destinatario, cliente, corriere…" : "Cerca per tracking, destinatario, corriere…"}
            className="pl-9 h-11 rounded-sm"
          />
        </div>

        {isResellerOrAdmin && (
          <div className="flex gap-1.5 flex-wrap">
            {[
              ["all", "Tutte"],
              ["portal", "Da Portale"],
              ["imported", "Importate"],
              ["reseller", "Reseller"],
              ["subclients", "Sub-Clienti"],
            ].map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setOriginFilter(k)}
                className={`text-xs px-3 h-10 rounded-sm font-semibold border transition-colors ${
                  originFilter === k
                    ? "bg-slate-900 text-white border-slate-900"
                    : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 border-b border-slate-200">
              <tr className="text-left label-caps">
                <th className="px-4 py-3">Data</th>
                <th className="px-4 py-3">Tracking</th>
                <th className="px-4 py-3">Corriere</th>
                {isResellerOrAdmin && <th className="px-4 py-3">Origine</th>}
                <th className="px-4 py-3">Destinatario</th>
                <th className="px-4 py-3">Città</th>
                <th className="px-4 py-3">Naz.</th>
                <th className="px-4 py-3 text-right">Prezzo</th>
                <th className="px-4 py-3">Stato</th>
                <th className="px-4 py-3"></th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((s, i) => {
                const isClientShip = s.created_by_role === "user";
                const isImported = s.source_channel === "imported";
                const cancelNote = cancelledByText(s);

                return (
                  <tr key={s.id} className={`border-b border-slate-100 hover:bg-slate-50/60 ${i % 2 === 0 ? "" : "bg-slate-50/40"}`}>
                    <td className="px-4 py-2.5 text-xs text-slate-500 whitespace-nowrap">{s.created_at?.slice(0, 10)}</td>
                    <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap">
                      <Link to={`/shipments/${s.id}`} className="text-orange-600 font-semibold hover:underline">{s.tracking_number}</Link>
                    </td>
                    <td className="px-4 py-2.5 font-semibold">
                      <div className="flex items-center gap-2">
                        <CarrierLogo carrierId={s.carrier_id} carrierName={s.carrier_name} size="sm" />
                        <span>{s.carrier_name}</span>
                      </div>
                    </td>
                    {isResellerOrAdmin && (
                      <td className="px-4 py-2.5 text-xs">
                        {isImported ? (
                          <span className="inline-block bg-indigo-50 text-indigo-800 border border-indigo-200 px-2 py-0.5 rounded-sm font-bold text-[10px] uppercase">
                            Importata
                          </span>
                        ) : isClientShip ? (
                          <span className="inline-block bg-blue-50 text-blue-800 border border-blue-200 px-2 py-0.5 rounded-sm font-semibold">
                            {s.user_company_name || "Sub-cliente"}
                          </span>
                        ) : (
                          <span className="inline-block bg-slate-100 text-slate-700 px-2 py-0.5 rounded-sm font-semibold">
                            Reseller
                          </span>
                        )}
                      </td>
                    )}
                    <td className="px-4 py-2.5">{s.recipient?.company_name}</td>
                    <td className="px-4 py-2.5">{s.recipient?.city}</td>
                    <td className="px-4 py-2.5 font-mono">{s.recipient?.country}</td>
                    <td className="px-4 py-2.5 text-right font-semibold whitespace-nowrap">€ {Number(s.price || 0).toFixed(2)}</td>
                    <td className="px-4 py-2.5">
                      <div className="flex flex-col items-start gap-1">
                        <StatusBadge status={s.status} />
                        {!isImported && s.requires_manifest_close && !s.manifest_id && s.status !== "cancelled" && (
                          <span className="text-[10px] font-bold px-1.5 py-0.5 rounded-sm bg-amber-100 text-amber-900">
                            Da chiudere su Manifest
                          </span>
                        )}
                        {cancelNote && (
                          <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-sm ${
                            s.cancelled_by_role === "reseller_admin"
                              ? "bg-orange-100 text-orange-800"
                              : "bg-slate-100 text-slate-600"
                          }`}>
                            {cancelNote}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      {!isImported && s.status !== "cancelled" && (
                        <button onClick={() => label(s)} title="Etichetta" className="text-slate-500 hover:text-orange-600">
                          <Printer size={16} />
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={isResellerOrAdmin ? 10 : 9} className="px-4 py-10 text-center text-slate-500">
                    Nessuna spedizione trovata.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
