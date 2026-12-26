import React, { useEffect, useMemo, useState } from "react";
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
  Funnel,
  X,
  CaretLeft,
  CaretRight,
  Trash,
} from "@phosphor-icons/react";

const EUROPE_COUNTRIES = new Set([
  "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
  "HU", "IE", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
  "SI", "ES", "SE", "GB", "UK", "CH", "NO", "IS", "LI", "AL", "RS",
  "BA", "ME", "MK", "MD", "UA", "TR",
]);

const EXCEPTION_SET = new Set([
  "exception",
  "giacenza",
  "in_storage",
  "failed_attempt",
  "address_error",
  "return_to_sender",
]);

function getMacroArea(s) {
  const cc = (s.recipient?.country || "").trim().toUpperCase();
  const scc = (s.sender?.country || "IT").trim().toUpperCase();
  if (cc === "IT" && scc === "IT") return "IT";
  if (!cc && s.zone === "NAZ") return "IT";
  if (EUROPE_COUNTRIES.has(cc) || ["UE", "EUR-EXTRA"].includes(s.zone)) return "EU";
  return "WORLD";
}

function mapUrlFilterToStatus(urlFilter) {
  if (!urlFilter || urlFilter === "all") return "all";
  if (urlFilter === "in_transit") return "active";
  if (urlFilter === "in_storage") return "exception";
  return urlFilter;
}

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
  const urlFilter = params.get("filter") || "all";

  const [ships, setShips] = useState([]);
  const [pendingManifest, setPendingManifest] = useState(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);

  // Selezione ed eliminazione spedizioni importate
  const [selectedIds, setSelectedIds] = useState([]);
  const [deleting, setDeleting] = useState(false);

  // Filtri operativi
  const [q, setQ] = useState("");
  const [periodFilter, setPeriodFilter] = useState("all");
  const [carrierFilter, setCarrierFilter] = useState("all");
  const [areaFilter, setAreaFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState(() => mapUrlFilterToStatus(urlFilter));
  const [originFilter, setOriginFilter] = useState("all");

  // Paginazione
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);

  useEffect(() => {
    setStatusFilter(mapUrlFilterToStatus(urlFilter));
  }, [urlFilter]);

  const load = async () => {
    setLoading(true);
    try {
      const [shipsRes, pendRes] = await Promise.all([
        api.get("/shipments"),
        features.manifests !== false
          ? api.get("/manifests/pending-summary").catch(() => ({ data: null }))
          : Promise.resolve({ data: null }),
      ]);
      setShips(shipsRes.data || []);
      setPendingManifest(pendRes.data);
      setSelectedIds([]);
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    load();
  }, []);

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
      const a = document.createElement("a");
      a.href = url;
      a.download = "spedizioni.xlsx";
      a.click();
      URL.revokeObjectURL(url);
      toast.success("Excel scaricato");
    } catch {
      toast.error("Errore export");
    }
  };

  const label = async (s) => {
    const r = await api.get(`/shipments/${s.id}/label`, { responseType: "blob" });
    const url = URL.createObjectURL(r.data);
    const a = document.createElement("a");
    a.href = url;
    a.download = `label-${s.tracking_number}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const resetFilters = () => {
    setQ("");
    setPeriodFilter("all");
    setCarrierFilter("all");
    setAreaFilter("all");
    setStatusFilter("all");
    setOriginFilter("all");
    setSelectedIds([]);
    setPage(1);
  };

  const hasActiveFilters =
    q.trim() !== "" ||
    periodFilter !== "all" ||
    carrierFilter !== "all" ||
    areaFilter !== "all" ||
    statusFilter !== "all" ||
    originFilter !== "all";

  const filtered = useMemo(() => {
    const now = Date.now();
    const todayStr = new Date().toISOString().slice(0, 10);

    return ships.filter((s) => {
      // Periodo
      if (periodFilter !== "all") {
        const created = s.created_at || "";
        if (periodFilter === "today") {
          if (created.slice(0, 10) !== todayStr) return false;
        } else {
          const days = periodFilter === "7d" ? 7 : 30;
          const ts = Date.parse(created);
          if (!Number.isNaN(ts) && now - ts > days * 86400000) return false;
        }
      }

      // Corriere
      if (carrierFilter !== "all" && s.carrier_id !== carrierFilter) {
        return false;
      }

      // Macroarea
      if (areaFilter !== "all" && getMacroArea(s) !== areaFilter) {
        return false;
      }

      // Stato
      if (statusFilter !== "all") {
        if (statusFilter === "active") {
          if (!["in_transit", "out_for_delivery", "created"].includes(s.status)) return false;
        } else if (statusFilter === "exception") {
          if (!EXCEPTION_SET.has(s.status)) return false;
        } else if (s.status !== statusFilter) {
          return false;
        }
      }

      // Origine / Canale
      if (isResellerOrAdmin && originFilter !== "all") {
        const isClient = s.created_by_role === "user";
        const isImported = s.source_channel === "imported";
        const isReturn = s.direction === "return";
        if (originFilter === "returns" && !isReturn) return false;
        if (originFilter === "imported" && (!isImported || isReturn)) return false;
        if (originFilter === "portal" && isImported) return false;
        if (originFilter === "reseller" && (isClient || isImported)) return false;
        if (originFilter === "subclients" && !isClient) return false;
      }

      // Ricerca testuale
      if (!q.trim()) return true;
      const t = q.trim().toLowerCase();
      return (
        s.tracking_number?.toLowerCase().includes(t) ||
        s.return_tracking_number?.toLowerCase().includes(t) ||
        s.parent_tracking_number?.toLowerCase().includes(t) ||
        s.recipient?.company_name?.toLowerCase().includes(t) ||
        s.recipient?.city?.toLowerCase().includes(t) ||
        s.carrier_name?.toLowerCase().includes(t) ||
        s.user_company_name?.toLowerCase().includes(t) ||
        s.external_reference?.toLowerCase().includes(t)
      );
    });
  }, [ships, periodFilter, carrierFilter, areaFilter, statusFilter, originFilter, q, isResellerOrAdmin]);

  useEffect(() => {
    setPage(1);
    setSelectedIds([]);
  }, [periodFilter, carrierFilter, areaFilter, statusFilter, originFilter, q, pageSize]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const startIdx = (safePage - 1) * pageSize;
  const pageRows = filtered.slice(startIdx, startIdx + pageSize);

  const filteredImportedIds = useMemo(
    () => filtered.filter((s) => s.source_channel === "imported").map((s) => s.id),
    [filtered]
  );

  const pageImportedIds = useMemo(
    () => pageRows.filter((s) => s.source_channel === "imported").map((s) => s.id),
    [pageRows]
  );

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);
  const allPageImportedSelected =
    pageImportedIds.length > 0 && pageImportedIds.every((id) => selectedSet.has(id));

  const toggleSelectOne = (id) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const toggleSelectPage = () => {
    if (allPageImportedSelected) {
      const pageSet = new Set(pageImportedIds);
      setSelectedIds((prev) => prev.filter((id) => !pageSet.has(id)));
    } else {
      setSelectedIds((prev) => Array.from(new Set([...prev, ...pageImportedIds])));
    }
  };

  const selectAllFilteredImported = () => {
    setSelectedIds(filteredImportedIds);
  };

  const deleteSingleImported = async (s) => {
    if (!window.confirm(`Eliminare definitivamente la spedizione importata ${s.tracking_number} (${s.carrier_name})?`)) {
      return;
    }
    setDeleting(true);
    try {
      await api.delete(`/shipments/${s.id}`);
      toast.success(`Spedizione ${s.tracking_number} eliminata`);
      setShips((prev) => prev.filter((x) => x.id !== s.id));
      setSelectedIds((prev) => prev.filter((x) => x !== s.id));
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore eliminazione spedizione");
    } finally {
      setDeleting(false);
    }
  };

  const deleteSelectedImported = async () => {
    if (selectedIds.length === 0) return;
    if (
      !window.confirm(
        `Eliminare definitivamente ${selectedIds.length} spedizioni importate selezionate (e i relativi alert in Control Tower)?`
      )
    ) {
      return;
    }
    setDeleting(true);
    try {
      const r = await api.post("/shipments/imported/delete-bulk", {
        shipment_ids: selectedIds,
      });
      const deletedSet = new Set(selectedIds);
      setShips((prev) => prev.filter((x) => !deletedSet.has(x.id)));
      setSelectedIds([]);
      toast.success(
        `Eliminate ${r.data.deleted_shipments ?? selectedIds.length} spedizioni importate` +
          (r.data.deleted_alerts ? ` e ${r.data.deleted_alerts} alert` : "")
      );
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante l'eliminazione multipla");
    } finally {
      setDeleting(false);
    }
  };

  const cancelledByText = (s) => {
    if (s.status !== "cancelled") return null;
    if (s.cancelled_by_role === "reseller_admin") return "Annullata dal Reseller";
    if (s.cancelled_by_role === "super_admin") return "Annullata dall'Admin";
    if (s.cancelled_by_role === "user") return "Annullata dal Cliente";
    return null;
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <div className="label-caps text-orange-600 mb-1">Log Operativo</div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Spedizioni
          </h1>
        </div>
        <div className="flex gap-2 flex-wrap">
          <Button
            variant="outline"
            onClick={handleRefreshTracking}
            disabled={loading || syncing}
            className="rounded-sm h-11"
          >
            <ArrowClockwise size={16} className={`mr-2 ${loading || syncing ? "animate-spin" : ""}`} />
            {syncing ? "Sincronizzazione…" : "Aggiorna Tracking"}
          </Button>
          <Button variant="outline" onClick={exportXlsx} className="rounded-sm h-11">
            <DownloadSimple size={16} className="mr-2" /> Excel
          </Button>
          {hasShipCore && (
            <Link
              to="/shipments/new"
              className="inline-flex items-center gap-2 bg-orange-600 hover:bg-orange-700 text-white px-4 h-11 rounded-sm font-semibold"
            >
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

      {/* Barra Filtri Avanzata */}
      <div className="bg-white border border-slate-200 rounded-sm p-4 space-y-3">
        <div className="flex flex-col lg:flex-row gap-2.5">
          <div className="relative flex-1 min-w-[220px]">
            <MagnifyingGlass size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <Input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={
                isResellerOrAdmin
                  ? "Cerca tracking, reso, destinatario, città, rif. ordine, cliente…"
                  : "Cerca per tracking, destinatario, città, corriere…"
              }
              className="pl-9 h-10 rounded-sm text-sm"
            />
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:flex gap-2 flex-wrap">
            <select
              value={periodFilter}
              onChange={(e) => setPeriodFilter(e.target.value)}
              aria-label="Periodo"
              className="h-10 border border-slate-200 rounded-sm px-2.5 text-xs font-semibold bg-white text-slate-700"
            >
              <option value="all">Periodo: Tutte</option>
              <option value="today">Oggi</option>
              <option value="7d">Ultimi 7 giorni</option>
              <option value="30d">Ultimi 30 giorni</option>
            </select>

            <select
              value={carrierFilter}
              onChange={(e) => setCarrierFilter(e.target.value)}
              aria-label="Corriere"
              className="h-10 border border-slate-200 rounded-sm px-2.5 text-xs font-semibold bg-white text-slate-700"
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
              aria-label="Macroarea"
              className="h-10 border border-slate-200 rounded-sm px-2.5 text-xs font-semibold bg-white text-slate-700"
            >
              <option value="all">Area: Tutte</option>
              <option value="IT">Italia (NAZ)</option>
              <option value="EU">Europa (UE / Extra-UE)</option>
              <option value="WORLD">Mondo (INT)</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Stato"
              className="h-10 border border-slate-200 rounded-sm px-2.5 text-xs font-semibold bg-white text-slate-700"
            >
              <option value="all">Stato: Tutti</option>
              <option value="active">Attive (Transito / Consegna)</option>
              <option value="created">Creata</option>
              <option value="in_transit">In Transito</option>
              <option value="out_for_delivery">In Consegna</option>
              <option value="ready_for_pickup">Al Locker / Point</option>
              <option value="in_customs">In Dogana</option>
              <option value="exception">Anomalia / Giacenza</option>
              <option value="return_to_sender">Reso al Mittente</option>
              <option value="delivered">Consegnata</option>
              <option value="cancelled">Annullata</option>
            </select>

            {isResellerOrAdmin && (
              <select
                value={originFilter}
                onChange={(e) => setOriginFilter(e.target.value)}
                aria-label="Origine"
                className="h-10 border border-slate-200 rounded-sm px-2.5 text-xs font-semibold bg-white text-slate-700"
              >
                <option value="all">Origine: Tutte</option>
                <option value="portal">Da Portale</option>
                <option value="imported">Importate</option>
                <option value="returns">Resi collegati</option>
                <option value="reseller">Reseller</option>
                <option value="subclients">Sub-Clienti</option>
              </select>
            )}
          </div>
        </div>

        <div className="flex items-center justify-between gap-2 text-xs text-slate-500 pt-1 border-t border-slate-100 flex-wrap">
          <div className="flex items-center gap-2">
            <Funnel size={14} className="text-slate-400" />
            <span>
              Mostrate{" "}
              <b className="text-slate-800">
                {filtered.length === 0 ? 0 : startIdx + 1}–{Math.min(startIdx + pageSize, filtered.length)}
              </b>{" "}
              di <b className="text-slate-800">{filtered.length}</b> spedizioni
              {filtered.length !== ships.length ? ` (su ${ships.length} totali)` : ""}
            </span>
            {hasActiveFilters && (
              <button
                type="button"
                onClick={resetFilters}
                className="inline-flex items-center gap-1 text-orange-600 hover:text-orange-700 font-semibold ml-2"
              >
                <X size={13} /> Reset filtri
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <span>Righe per pagina:</span>
            <select
              value={pageSize}
              onChange={(e) => setPageSize(Number(e.target.value))}
              className="border border-slate-200 rounded-sm px-2 py-1 text-xs font-semibold bg-white text-slate-700"
            >
              <option value={25}>25</option>
              <option value={50}>50</option>
              <option value={100}>100</option>
            </select>
          </div>
        </div>
      </div>

      {/* Barra Azioni Selezione Multipla (solo spedizioni importate) */}
      {isResellerOrAdmin && selectedIds.length > 0 && (
        <div className="bg-red-50 border border-red-200 rounded-sm px-4 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-3 flex-wrap text-red-950">
            <span>
              <b>{selectedIds.length}</b>{" "}
              {selectedIds.length === 1 ? "spedizione importata selezionata" : "spedizioni importate selezionate"}
            </span>
            {filteredImportedIds.length > selectedIds.length && (
              <button
                type="button"
                onClick={selectAllFilteredImported}
                className="font-bold text-red-700 hover:text-red-900 underline"
              >
                Seleziona tutte le {filteredImportedIds.length} importate filtrate
              </button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setSelectedIds([])}
              className="rounded-sm h-8 text-xs bg-white"
            >
              Deseleziona
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={deleting}
              onClick={deleteSelectedImported}
              className="bg-red-600 hover:bg-red-700 text-white rounded-sm h-8 text-xs font-semibold"
            >
              <Trash size={14} className="mr-1.5" />
              {deleting ? "Eliminazione…" : `Elimina selezionate (${selectedIds.length})`}
            </Button>
          </div>
        </div>
      )}

      {/* Tabella Spedizioni */}
      <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 border-b border-slate-200">
              <tr className="text-left label-caps">
                {isResellerOrAdmin && (
                  <th className="px-3 py-3 w-9">
                    {pageImportedIds.length > 0 && (
                      <input
                        type="checkbox"
                        checked={allPageImportedSelected}
                        onChange={toggleSelectPage}
                        title="Seleziona tutte le spedizioni importate in questa pagina"
                        className="rounded-sm cursor-pointer"
                      />
                    )}
                  </th>
                )}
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
              {pageRows.map((s, i) => {
                const isClientShip = s.created_by_role === "user";
                const isImported = s.source_channel === "imported";
                const isReturn = s.direction === "return";
                const cancelNote = cancelledByText(s);
                const importCost = Number(s.cost || s.reseller_cost || 0);
                const isSelected = selectedSet.has(s.id);

                return (
                  <tr
                    key={s.id}
                    className={`border-b border-slate-100 hover:bg-slate-50/60 ${
                      isSelected ? "bg-red-50/40" : i % 2 === 0 ? "" : "bg-slate-50/40"
                    }`}
                  >
                    {isResellerOrAdmin && (
                      <td className="px-3 py-2.5">
                        {isImported && (
                          <input
                            type="checkbox"
                            checked={isSelected}
                            onChange={() => toggleSelectOne(s.id)}
                            aria-label={`Seleziona ${s.tracking_number}`}
                            className="rounded-sm cursor-pointer"
                          />
                        )}
                      </td>
                    )}
                    <td className="px-4 py-2.5 text-xs text-slate-500 whitespace-nowrap">
                      {s.created_at?.slice(0, 10)}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap">
                      <Link to={`/shipments/${s.id}`} className="text-orange-600 font-semibold hover:underline">
                        {s.tracking_number}
                      </Link>
                    </td>
                    <td className="px-4 py-2.5 font-semibold whitespace-nowrap">
                      <div className="flex items-center gap-2">
                        <CarrierLogo carrierId={s.carrier_id} carrierName={s.carrier_name} size="sm" />
                        <span>{s.carrier_name}</span>
                      </div>
                    </td>
                    {isResellerOrAdmin && (
                      <td className="px-4 py-2.5 text-xs whitespace-nowrap">
                        {isReturn ? (
                          <span className="inline-block bg-rose-50 text-rose-800 border border-rose-200 px-2 py-0.5 rounded-sm font-bold text-[10px] uppercase">
                            Reso
                          </span>
                        ) : isImported ? (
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
                    <td className="px-4 py-2.5 text-right font-semibold whitespace-nowrap">
                      {isImported ? (
                        importCost > 0 ? (
                          <span className="text-slate-600">€ {importCost.toFixed(2)}</span>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )
                      ) : (
                        <>€ {Number(s.price || 0).toFixed(2)}</>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex flex-col items-start gap-1">
                        <StatusBadge status={s.status} />
                        {s.estimated_delivery && !["delivered", "cancelled", "return_to_sender"].includes(s.status) && (
                          <span className="text-[10px] text-slate-500 whitespace-nowrap">
                            Stima: <b>{String(s.estimated_delivery).slice(0, 10)}</b>
                          </span>
                        )}
                        {!isImported && s.requires_manifest_close && !s.manifest_id && s.status !== "cancelled" && (
                          <span className="text-[10px] font-bold px-1.5 py-0.5 rounded-sm bg-amber-100 text-amber-900">
                            Da chiudere su Manifest
                          </span>
                        )}
                        {cancelNote && (
                          <span
                            className={`text-[10px] font-bold px-1.5 py-0.5 rounded-sm ${
                              s.cancelled_by_role === "reseller_admin"
                                ? "bg-orange-100 text-orange-800"
                                : "bg-slate-100 text-slate-600"
                            }`}
                          >
                            {cancelNote}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      {!isImported && s.status !== "cancelled" && (
                        <button
                          onClick={() => label(s)}
                          title="Etichetta"
                          className="text-slate-500 hover:text-orange-600"
                        >
                          <Printer size={16} />
                        </button>
                      )}
                      {isResellerOrAdmin && isImported && (
                        <button
                          onClick={() => deleteSingleImported(s)}
                          disabled={deleting}
                          title="Elimina spedizione importata"
                          className="text-slate-400 hover:text-red-600 transition-colors"
                        >
                          <Trash size={16} />
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
              {pageRows.length === 0 && (
                <tr>
                  <td colSpan={isResellerOrAdmin ? 11 : 9} className="px-4 py-10 text-center text-slate-500">
                    Nessuna spedizione trovata con i filtri selezionati.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Controlli Paginazione */}
        {totalPages > 1 && (
          <div className="flex items-center justify-between px-4 py-3 border-t border-slate-200 bg-slate-50 text-xs">
            <span className="text-slate-600">
              Pagina <b>{safePage}</b> di <b>{totalPages}</b>
            </span>
            <div className="flex items-center gap-1.5">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="rounded-sm h-8 px-2.5 text-xs"
              >
                <CaretLeft size={14} className="mr-1" /> Precedente
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="rounded-sm h-8 px-2.5 text-xs"
              >
                Successiva <CaretRight size={14} className="ml-1" />
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
