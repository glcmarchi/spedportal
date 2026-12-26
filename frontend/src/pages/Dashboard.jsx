import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { COUNTRIES, CountryFlag } from "@/pages/NewShipment";
import {
  Package,
  Truck,
  CheckCircle,
  Wallet,
  ArrowRight,
  Warning,
  Archive,
  Lightning,
  Globe,
  ShieldCheck,
  Calculator,
  FilePdf,
  UploadSimple,
  MagnifyingGlass,
  ShieldWarning,
} from "@phosphor-icons/react";

const EXCEPTION_STATUSES = new Set([
  "in_storage",
  "giacenza",
  "exception",
  "failed_attempt",
  "address_error",
  "return_to_sender",
]);

const StatCard = ({ icon: Icon, label, value, sub, accent, testid, onClick }) => (
  <button
    data-testid={testid}
    onClick={onClick}
    className="fade-up text-left bg-white border border-slate-200 rounded-sm p-5 shadow-sm hover:shadow-md hover:-translate-y-[1px] transition-all"
  >
    <div className="flex items-center justify-between mb-3">
      <div className="label-caps">{label}</div>
      <div className={`w-8 h-8 rounded-sm flex items-center justify-center ${accent}`}>
        <Icon size={18} weight="fill" />
      </div>
    </div>
    <div className="text-3xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
      {value}
    </div>
    {sub && <div className="text-xs text-slate-500 mt-1">{sub}</div>}
  </button>
);

export default function Dashboard() {
  const { user } = useAuth();
  const nav = useNavigate();

  const isSuper = user?.role === "super_admin";
  const isResellerOrAdmin = ["reseller_admin", "super_admin", "admin"].includes(user?.role);
  const f = user?.features || {};
  const pkgs = user?.packages || { ship_core: true };
  const hasShipCore = isSuper || (pkgs.ship_core !== false && f.shipment_creation !== false);
  const hasTrackAlert = isSuper || !!pkgs.track_alert || !!f.tracking_control;
  const hasCustomsTools = isSuper || !!pkgs.customs_tools || !!f.customs_tools;

  const [ships, setShips] = useState([]);
  const [ctSummary, setCtSummary] = useState(null);
  const [mrnRecords, setMrnRecords] = useState([]);
  const [balance, setBalance] = useState(null);

  // Mini-barra Preventivo Rapido (solo Ship Core)
  const [quickCountry, setQuickCountry] = useState("IT");
  const [quickCap, setQuickCap] = useState("");
  const [quickWeight, setQuickWeight] = useState("1");

  useEffect(() => {
    if (hasShipCore || hasTrackAlert) {
      api.get("/shipments").then((r) => setShips(r.data || [])).catch(() => {});
    }
    if (hasTrackAlert) {
      api.get("/control-tower/summary").then((r) => setCtSummary(r.data || null)).catch(() => {});
    }
    if (hasCustomsTools) {
      api.get("/customs-tools/mrn/records").then((r) => setMrnRecords(r.data || [])).catch(() => {});
    }
    if (hasShipCore && user?.billing_type === "prepaid") {
      api.get("/wallet/balance").then((r) => setBalance(r.data)).catch(() => {});
    }
  }, [user, hasShipCore, hasTrackAlert, hasCustomsTools]);

  const stats = useMemo(() => {
    const ctKpis = hasTrackAlert ? ctSummary?.kpis : null;
    return {
      tot: ships.length,
      inTransit: ships.filter((s) => ["in_transit", "out_for_delivery", "created"].includes(s.status)).length,
      delivered: ships.filter((s) => s.status === "delivered").length,
      customs: ctKpis ? (ctKpis.in_customs ?? 0) : ships.filter((s) => s.status === "in_customs").length,
      storage: ctKpis ? (ctKpis.open_exceptions ?? 0) : ships.filter((s) => EXCEPTION_STATUSES.has(s.status)).length,
    };
  }, [ships, hasTrackAlert, ctSummary]);

  const mrnStats = useMemo(
    () => ({
      tot: mrnRecords.length,
      confirmed: mrnRecords.filter((r) => r.status === "exit_confirmed").length,
      pending: mrnRecords.filter((r) => r.status !== "exit_confirmed").length,
    }),
    [mrnRecords]
  );

  const go = (filter) => () => nav(`/shipments?filter=${filter}`);
  const goControlTower = () => nav("/control-tower");

  const handleQuickQuoteSubmit = (e) => {
    e.preventDefault();
    nav("/quote", {
      state: {
        presetDestCountry: quickCountry,
        presetDestCap: quickCap.trim(),
        presetWeight: parseFloat(quickWeight) || 1,
      },
    });
  };

  // --- VISTA DEDICATA: SOLO TRADE & DOGANA (senza Ship Core e senza Track & Alert) ---
  if (!hasShipCore && !hasTrackAlert && hasCustomsTools) {
    const quickTools = [
      { label: "Controllore Tratte", desc: "Regole Paperless, sigle e avvisi corrieri", icon: Globe },
      { label: "Validatore Indirizzi", desc: "Verifica via, civico, CAP e zone", icon: MagnifyingGlass },
      { label: "VIES & EORI", desc: "Controllo ufficiale P.IVA UE e EORI", icon: ShieldCheck },
      { label: "HS & Stima Dazi", desc: "Codici doganali e stima DAP / DDP", icon: Calculator },
      { label: "Proforma PDF", desc: "Commercial/Proforma con EUDR e firma", icon: FilePdf },
      { label: "Registro CDE / MRN", desc: "Caricamento PDF e scadenze IVA 90gg", icon: UploadSimple },
    ];

    return (
      <div className="space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
          <div>
            <div className="label-caps text-orange-600 mb-1">Dashboard · Trade &amp; Dogana</div>
            <h1 className="text-4xl sm:text-5xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
              Ciao, {user?.company_name?.split(" ")[0] || "Cliente"}.
            </h1>
          </div>
          <Link
            to="/customs-tools"
            className="inline-flex items-center gap-2 bg-orange-600 hover:bg-orange-700 text-white px-5 h-11 rounded-sm font-semibold"
          >
            <Globe size={18} weight="fill" /> Apri Trade &amp; Dogana
          </Link>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <StatCard
            icon={UploadSimple}
            label="CDE / MRN Registrate"
            value={mrnStats.tot}
            accent="bg-slate-100 text-slate-700"
            onClick={() => nav("/customs-tools")}
          />
          <StatCard
            icon={CheckCircle}
            label="Visto Uscire OK"
            value={mrnStats.confirmed}
            accent="bg-green-100 text-green-700"
            onClick={() => nav("/customs-tools")}
          />
          <StatCard
            icon={Warning}
            label="In Attesa Uscita"
            value={mrnStats.pending}
            sub="Monitoraggio scadenza IVA 90gg"
            accent="bg-amber-100 text-amber-700"
            onClick={() => nav("/customs-tools")}
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {quickTools.map(({ label, desc, icon: Icon }) => (
            <button
              key={label}
              onClick={() => nav("/customs-tools")}
              className="text-left bg-white border border-slate-200 rounded-sm p-5 hover:border-orange-300 hover:shadow-md transition-all flex items-start gap-3"
            >
              <div className="w-9 h-9 rounded-sm bg-orange-50 text-orange-600 flex items-center justify-center shrink-0">
                <Icon size={20} weight="fill" />
              </div>
              <div>
                <div className="font-bold text-sm text-slate-900">{label}</div>
                <div className="text-xs text-slate-500 mt-0.5">{desc}</div>
              </div>
            </button>
          ))}
        </div>

        <div className="bg-white border border-slate-200 rounded-sm">
          <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
            <h2 className="text-lg font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>
              Ultime CDE / MRN registrate
            </h2>
            <Link to="/customs-tools" className="text-orange-600 text-sm font-semibold hover:underline inline-flex items-center gap-1">
              Vai al Registro <ArrowRight size={14} />
            </Link>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 border-b border-slate-200">
                <tr className="text-left label-caps">
                  <th className="px-5 py-3">MRN</th>
                  <th className="px-5 py-3">AWB</th>
                  <th className="px-5 py-3">Dest.</th>
                  <th className="px-5 py-3">Valore (€)</th>
                  <th className="px-5 py-3">Stato</th>
                </tr>
              </thead>
              <tbody>
                {mrnRecords.slice(0, 6).map((rec) => (
                  <tr key={rec.id} className="border-b border-slate-100 hover:bg-slate-50/60">
                    <td className="px-5 py-3 font-mono text-xs font-bold">{rec.mrn || "-"}</td>
                    <td className="px-5 py-3 font-mono text-xs">{rec.awb || "-"}</td>
                    <td className="px-5 py-3">{rec.destination_country || "-"}</td>
                    <td className="px-5 py-3">{rec.value_eur || "-"}</td>
                    <td className="px-5 py-3">
                      <span
                        className={`inline-block px-2.5 py-0.5 text-xs font-semibold border rounded-sm ${
                          rec.status === "exit_confirmed"
                            ? "bg-green-50 text-green-700 border-green-200"
                            : "bg-amber-50 text-amber-800 border-amber-200"
                        }`}
                      >
                        {rec.status === "exit_confirmed" ? "Visto Uscire OK" : "In attesa"}
                      </span>
                    </td>
                  </tr>
                ))}
                {mrnRecords.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-5 py-10 text-center text-slate-500">
                      Nessuna CDE / MRN caricata finora.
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

  const ctBadgeCount = ctSummary?.kpis?.badge_count ?? 0;

  // --- VISTA OPERATIVA: SHIP CORE e/o TRACK & ALERT ---
  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <div className="label-caps text-orange-600 mb-1">
            {hasShipCore ? "Dashboard" : "Dashboard · Track & Alert"}
          </div>
          <h1 className="text-4xl sm:text-5xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Ciao, {user?.company_name?.split(" ")[0] || "Cliente"}.
          </h1>
        </div>
        <div className="flex gap-2 flex-wrap">
          {hasShipCore ? (
            <Link
              to="/shipments/new"
              data-testid="dashboard-new-shipment"
              className="inline-flex items-center gap-2 bg-orange-600 hover:bg-orange-700 text-white px-5 h-11 rounded-sm font-semibold"
            >
              <Package size={18} weight="fill" /> Nuova Spedizione
            </Link>
          ) : (
            <>
              {isResellerOrAdmin && (
                <Link
                  to="/shipments/import"
                  className="inline-flex items-center gap-2 bg-white hover:bg-slate-50 text-slate-900 border border-slate-200 px-4 h-11 rounded-sm font-semibold"
                >
                  <UploadSimple size={18} weight="bold" /> Importa Spedizioni
                </Link>
              )}
              {hasTrackAlert && (
                <Link
                  to="/control-tower"
                  className="inline-flex items-center gap-2 bg-orange-600 hover:bg-orange-700 text-white px-5 h-11 rounded-sm font-semibold"
                >
                  <ShieldWarning size={18} weight="fill" /> Apri Control Tower
                </Link>
              )}
            </>
          )}
        </div>
      </div>

      {/* Mini-Barra Preventivo Rapido (solo se Ship Core è attivo) */}
      {hasShipCore && (
        <form onSubmit={handleQuickQuoteSubmit} className="bg-white border-2 border-orange-200 rounded-sm p-4 shadow-sm flex flex-col lg:flex-row lg:items-center gap-3">
          <div className="flex items-center gap-2 text-orange-700 font-black text-xs uppercase tracking-wider shrink-0">
            <Lightning size={18} weight="fill" className="text-orange-600" />
            Preventivo al Volo
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 flex-1">
            <div className="sm:col-span-5 flex items-center gap-2 border border-slate-200 rounded-sm px-2.5 h-10 bg-slate-50">
              <CountryFlag code={quickCountry} />
              <select
                value={quickCountry}
                onChange={(e) => setQuickCountry(e.target.value)}
                className="w-full bg-transparent text-xs font-semibold text-slate-800 outline-none"
              >
                {COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.name} ({c.code})
                  </option>
                ))}
              </select>
            </div>
            <div className="sm:col-span-4">
              <input
                type="text"
                value={quickCap}
                onChange={(e) => setQuickCap(e.target.value)}
                placeholder="CAP destinazione (es. 00100)"
                className="w-full h-10 px-3 border border-slate-200 rounded-sm text-xs bg-white outline-none focus:border-orange-500"
              />
            </div>
            <div className="sm:col-span-3 flex items-center border border-slate-200 rounded-sm px-3 h-10 bg-white">
              <input
                type="number"
                min="0.1"
                step="0.1"
                value={quickWeight}
                onChange={(e) => setQuickWeight(e.target.value)}
                className="w-full text-xs font-bold text-slate-900 outline-none"
              />
              <span className="text-[11px] font-bold text-slate-400 ml-1">kg</span>
            </div>
          </div>
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-1.5 bg-slate-900 hover:bg-orange-600 text-white px-5 h-10 rounded-sm text-xs font-bold shrink-0 transition-colors"
          >
            Calcola Subito <ArrowRight size={14} />
          </button>
        </form>
      )}

      {/* Banner Alert Control Tower se ci sono segnalazioni aperte */}
      {hasTrackAlert && ctBadgeCount > 0 && (
        <div className="bg-red-50 border-2 border-red-200 rounded-sm p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <ShieldWarning size={22} weight="fill" className="text-red-600 shrink-0 mt-0.5" />
            <div className="text-xs text-red-950 space-y-0.5">
              <div className="font-bold text-sm text-red-900">
                Control Tower: {ctBadgeCount} {ctBadgeCount === 1 ? "segnalazione da gestire" : "segnalazioni da gestire"}
              </div>
              <div>
                Giacenze, pacchi al Locker/Point non ritirati, ritardi oltre 48h, dogane o istruzioni dei destinatari attendono la tua attenzione.
              </div>
            </div>
          </div>
          <Link
            to="/control-tower"
            className="inline-flex items-center justify-center gap-1.5 bg-red-600 hover:bg-red-700 text-white px-4 h-9 rounded-sm text-xs font-bold shrink-0"
          >
            Gestisci Ora <ArrowRight size={13} />
          </Link>
        </div>
      )}

      {hasShipCore && user?.billing_type === "prepaid" && (
        <div className="bg-gradient-to-r from-slate-900 to-slate-800 text-white rounded-sm p-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div>
            <div className="label-caps text-slate-400 mb-1">Credito residuo</div>
            <div className="text-5xl font-black tracking-tighter text-orange-400" style={{ fontFamily: "Chivo" }} data-testid="dashboard-balance">
              € {(balance?.balance ?? user?.credit_balance ?? 0).toFixed(2)}
            </div>
          </div>
          <Link to="/billing/topup" data-testid="dashboard-topup" className="inline-flex items-center gap-2 bg-orange-600 hover:bg-orange-700 px-5 h-11 rounded-sm font-semibold">
            <Wallet size={18} weight="fill" /> Ricarica
          </Link>
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <StatCard testid="stat-total" icon={Package} label="Spedizioni Totali" value={stats.tot} accent="bg-slate-100 text-slate-700" onClick={go("all")} />
        <StatCard testid="stat-transit" icon={Truck} label="In Transito" value={stats.inTransit} accent="bg-blue-100 text-blue-700" onClick={go("in_transit")} />
        <StatCard testid="stat-delivered" icon={CheckCircle} label="Consegnate" value={stats.delivered} accent="bg-green-100 text-green-700" onClick={go("delivered")} />
        <StatCard
          testid="stat-customs"
          icon={Warning}
          label="In Dogana"
          value={stats.customs}
          sub={hasTrackAlert ? "Apri Control Tower →" : undefined}
          accent="bg-yellow-100 text-yellow-700"
          onClick={hasTrackAlert ? goControlTower : go("in_customs")}
        />
        <StatCard
          testid="stat-storage"
          icon={Archive}
          label="Giacenze / Anomalie"
          value={stats.storage}
          sub={hasTrackAlert ? "Apri Control Tower →" : undefined}
          accent="bg-red-100 text-red-700"
          onClick={hasTrackAlert ? goControlTower : go("in_storage")}
        />
      </div>

      <div className="bg-white border border-slate-200 rounded-sm">
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
          <h2 className="text-lg font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>
            Ultime spedizioni
          </h2>
          <Link to="/shipments" className="text-orange-600 text-sm font-semibold hover:underline inline-flex items-center gap-1">
            Tutte <ArrowRight size={14} />
          </Link>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 border-b border-slate-200">
              <tr className="text-left label-caps">
                <th className="px-5 py-3">Tracking</th>
                <th className="px-5 py-3">Corriere</th>
                <th className="px-5 py-3">Destinatario</th>
                <th className="px-5 py-3">Prezzo</th>
                <th className="px-5 py-3">Stato</th>
              </tr>
            </thead>
            <tbody>
              {ships.slice(0, 6).map((s) => {
                const isImported = s.source_channel === "imported";
                const isReturn = s.direction === "return";
                const importCost = Number(s.cost || s.reseller_cost || 0);
                return (
                  <tr key={s.id} className="border-b border-slate-100 hover:bg-slate-50/60">
                    <td className="px-5 py-3 font-mono text-xs whitespace-nowrap">
                      <Link to={`/shipments/${s.id}`} className="text-orange-600 font-semibold hover:underline">
                        {s.tracking_number}
                      </Link>
                      {isReturn ? (
                        <span className="ml-2 inline-block bg-rose-50 text-rose-800 border border-rose-200 px-1.5 py-0.5 rounded-sm font-sans font-bold text-[10px] uppercase">
                          Reso
                        </span>
                      ) : isImported ? (
                        <span className="ml-2 inline-block bg-indigo-50 text-indigo-800 border border-indigo-200 px-1.5 py-0.5 rounded-sm font-sans font-bold text-[10px] uppercase">
                          Importata
                        </span>
                      ) : null}
                    </td>
                    <td className="px-5 py-3 font-semibold">{s.carrier_name}</td>
                    <td className="px-5 py-3">{s.recipient?.company_name}</td>
                    <td className="px-5 py-3 font-semibold whitespace-nowrap">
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
                    <td className="px-5 py-3">
                      <StatusBadge status={s.status} />
                    </td>
                  </tr>
                );
              })}
              {ships.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-5 py-10 text-center text-slate-500">
                    Nessuna spedizione.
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

export function StatusBadge({ status }) {
  const map = {
    created: { c: "bg-slate-100 text-slate-700 border-slate-200", l: "Creata" },
    in_transit: { c: "bg-blue-50 text-blue-700 border-blue-200", l: "In Transito" },
    out_for_delivery: { c: "bg-indigo-50 text-indigo-700 border-indigo-200", l: "In Consegna" },
    ready_for_pickup: { c: "bg-teal-50 text-teal-800 border-teal-200", l: "Al Locker / Point" },
    delivered: { c: "bg-green-50 text-green-700 border-green-200", l: "Consegnata" },
    in_customs: { c: "bg-yellow-50 text-yellow-800 border-yellow-200", l: "In Dogana" },
    delay: { c: "bg-amber-50 text-amber-800 border-amber-200", l: "In Ritardo" },
    in_storage: { c: "bg-red-50 text-red-700 border-red-200", l: "Giacenza" },
    giacenza: { c: "bg-red-50 text-red-700 border-red-200", l: "Giacenza" },
    exception: { c: "bg-red-50 text-red-700 border-red-200", l: "Anomalia" },
    failed_attempt: { c: "bg-red-50 text-red-700 border-red-200", l: "Tentativo Fallito" },
    address_error: { c: "bg-red-50 text-red-700 border-red-200", l: "Indirizzo Errato" },
    return_to_sender: { c: "bg-rose-50 text-rose-800 border-rose-200", l: "Reso al Mittente" },
    cancelled: { c: "bg-red-100 text-red-800 border-red-300", l: "Annullata" },
  };
  const m = map[status] || map.created;
  return <span className={`inline-block px-2.5 py-0.5 text-xs font-semibold border rounded-sm ${m.c}`}>{m.l}</span>;
}
