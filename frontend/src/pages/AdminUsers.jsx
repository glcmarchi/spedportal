import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import CarrierRoutingEditor, { normalizeRoutingForUi } from "@/components/CarrierRoutingEditor";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import {
  CheckCircle, Prohibit, FileText, Plus, Copy, Wallet,
  PencilSimple, EnvelopeSimple, FloppyDisk, ClockCounterClockwise,
  Users, Receipt, Sparkle, Storefront, Globe, Warning, Crown,
} from "@phosphor-icons/react";

const ALL_CARRIERS = [
  { id: "brt", name: "BRT / DPD" },
  { id: "gls", name: "GLS Italy" },
  { id: "dhl", name: "DHL Express" },
  { id: "ups", name: "UPS" },
  { id: "tnt", name: "FedEx" },
  { id: "poste", name: "Poste Italiane" },
];

const ROUTE_DEFS = [
  { key: "domestic", label: "Italia (IT → IT)" },
  { key: "europe_export", label: "Europa Export" },
  { key: "europe_import", label: "Europa Import" },
  { key: "europe_cross", label: "Europa Cross-Trade" },
  { key: "world_export", label: "Mondo Export" },
  { key: "world_import", label: "Mondo Import" },
  { key: "world_cross", label: "Mondo Cross-Trade" },
];

const CLIENT_MODULE_DEFS = [
  {
    key: "ecommerce_sync",
    label: "Ordini Store (E-commerce & Marketplace)",
    shortLabel: "Ordini Store",
    desc: "Coda Ordini da Spedire, import Excel/CSV massivo, collegamento WooCommerce e Amazon File Sync.",
    icon: Storefront,
    badgeCls: "bg-purple-50 text-purple-800 border-purple-200",
  },
  {
    key: "customs_tools",
    label: "Trade & Dogana Tools",
    shortLabel: "Trade & Dogana",
    desc: "Validazione indirizzi, EORI/VIES, ricerca HS Code, stima dazi e generatore Proforma / Dual Use PDF.",
    icon: Globe,
    badgeCls: "bg-amber-50 text-amber-900 border-amber-200",
  },
  {
    key: "track_alert",
    label: "Control Tower (Monitoraggio Spedizioni)",
    shortLabel: "Control Tower",
    desc: "Dashboard anomalie e giacenze sulle sole spedizioni di questo cliente + download POD (note interne agenzia nascoste).",
    icon: Warning,
    badgeCls: "bg-sky-50 text-sky-800 border-sky-200",
  },
];

const defaultClientModules = () => ({
  ecommerce_sync: false,
  customs_tools: false,
  track_alert: false,
});

const emptyClientForm = {
  company_name: "",
  email: "",
  password: "",
  phone: "",
  address: "",
  postal_code: "",
  city: "",
  province: "",
  country: "IT",
  billing_type: "instant",
  rate_table_id: "",
  allowed_carriers: [],
  carrier_routes: {},
  carrier_routing: normalizeRoutingForUi(null, true),
  client_modules: defaultClientModules(),
};

function routingModeBadge(routing) {
  const m = routing?.mode;
  if (m === "cheapest") {
    return (
      <span className="inline-flex items-center gap-1 text-[10px] font-bold px-1.5 py-0.5 rounded-sm bg-emerald-50 text-emerald-800 border border-emerald-200">
        <Sparkle size={10} weight="fill" /> Routing: Più economico
      </span>
    );
  }
  if (m === "workflow") {
    const cnt = Array.isArray(routing?.rules) ? routing.rules.length : 0;
    return (
      <span className="inline-flex items-center gap-1 text-[10px] font-bold px-1.5 py-0.5 rounded-sm bg-orange-50 text-orange-800 border border-orange-200">
        <Sparkle size={10} weight="fill" /> Workflow ({cnt} {cnt === 1 ? "regola" : "regole"})
      </span>
    );
  }
  if (m === "inherit") {
    return (
      <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-1.5 py-0.5 rounded-sm bg-slate-100 text-slate-600">
        Routing: Eredita Agenzia
      </span>
    );
  }
  return null;
}

export default function AdminUsers() {
  const { user } = useAuth();
  const features = user?.features || {};
  const pkgs = user?.packages || {};
  const isSuper = user?.role === "super_admin";
  const hasAgencyShipCore = isSuper || (pkgs.ship_core !== false && features.shipment_creation !== false);

  const agencyEnabledModules = {
    ecommerce_sync: isSuper || (hasAgencyShipCore && (!!pkgs.ecommerce_sync || !!features.ecommerce_sync)),
    customs_tools: isSuper || !!pkgs.customs_tools || !!features.customs_tools,
    track_alert: isSuper || !!pkgs.track_alert || !!features.tracking_control,
  };
  const availableExtraModules = CLIENT_MODULE_DEFS.filter((m) => !!agencyEnabledModules[m.key]);

  const canGrantPrepaid =
    isSuper ||
    (user?.reseller_billing_type === "postpaid" && features.client_prepaid !== false);

  const hostname = typeof window !== "undefined" ? window.location.hostname.toLowerCase() : "";
  const isDemoEnv = hostname.includes("demo");

  const [tab, setTab] = useState("clients");
  const [users, setUsers] = useState([]);
  const [rates, setRates] = useState([]);
  const [availableCarriers, setAvailableCarriers] = useState([]);
  const [parentRoutes, setParentRoutes] = useState({});
  const [carriersLoaded, setCarriersLoaded] = useState(false);

  const [notifEmail, setNotifEmail] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);

  const [openModal, setOpenModal] = useState(false);
  const [editingUser, setEditingUser] = useState(null);
  const [form, setForm] = useState(emptyClientForm);
  const [cityOptions, setCityOptions] = useState([]);

  const [topupTarget, setTopupTarget] = useState(null);
  const [topupAmount, setTopupAmount] = useState("");
  const [topupNote, setTopupNote] = useState("");
  const [topupLoading, setTopupLoading] = useState(false);

  const [ledger, setLedger] = useState([]);
  const [ledgerFilterUser, setLedgerFilterUser] = useState("all");

  const [accounting, setAccounting] = useState(null);
  const [accClientFilter, setAccClientFilter] = useState("all");
  const [accFrom, setAccFrom] = useState("");
  const [accTo, setAccTo] = useState("");
  const [accLoading, setAccLoading] = useState(false);
  const [accError, setAccError] = useState("");

  const load = async () => {
    try {
      const [uRes, rRes] = await Promise.all([
        api.get("/admin/users"),
        api.get("/admin/rate-tables"),
      ]);
      setUsers(Array.isArray(uRes.data) ? uRes.data : []);
      setRates(Array.isArray(rRes.data) ? rRes.data : []);
    } catch {}

    if (user?.role === "reseller_admin") {
      try {
        const pRes = await api.get("/reseller/profile");
        setNotifEmail(pRes.data?.notification_email || pRes.data?.admin_email || "");
      } catch {}
      try {
        const cRes = await api.get("/reseller/carriers");
        const catalog = cRes.data?.catalog || [];
        const policies = cRes.data?.policies || {};
        const rRoutes = cRes.data?.carrier_routes || {};
        setParentRoutes(rRoutes);
        const list = catalog
          .filter((c) => policies[c.id] !== "disabled")
          .map((c) => ({ id: c.id, name: c.name }));
        setAvailableCarriers(list);
      } catch {
        setAvailableCarriers([]);
      } finally {
        setCarriersLoaded(true);
      }
    } else if (user?.role === "super_admin") {
      setParentRoutes(user?.carrier_routes || {});
      setAvailableCarriers(ALL_CARRIERS);
      setCarriersLoaded(true);
    }
  };

  const loadLedger = async (uid = ledgerFilterUser) => {
    try {
      const q = uid && uid !== "all" ? `?user_id=${encodeURIComponent(uid)}` : "";
      const r = await api.get(`/admin/users-ledger${q}`);
      setLedger(Array.isArray(r.data) ? r.data : []);
    } catch {}
  };

  const loadAccounting = async (cid = accClientFilter, fromDt = accFrom, toDt = accTo) => {
    if (user?.role !== "reseller_admin") return;
    setAccLoading(true);
    setAccError("");
    try {
      const params = new URLSearchParams();
      if (cid && cid !== "all") params.set("client_id", cid);
      if (fromDt) params.set("date_from", fromDt);
      if (toDt) params.set("date_to", toDt);
      const qs = params.toString() ? `?${params.toString()}` : "";
      const r = await api.get(`/reseller/accounting${qs}`);
      setAccounting(r.data);
    } catch (err) {
      setAccounting(null);
      setAccError(err?.response?.data?.detail || "Contabilità sub-clienti non ancora disponibile o errore di caricamento.");
    } finally {
      setAccLoading(false);
    }
  };

  useEffect(() => {
    if (!user) return;
    load();
    loadLedger("all");
  }, [user]);

  const defaultRateId = rates[0]?.id || "";
  const inviteUrl = `${window.location.origin}/register?reseller=${user?.reseller_slug || "demo"}`;

  const copyInvite = () => {
    navigator.clipboard.writeText(inviteUrl);
    toast.success("Link di registrazione copiato!");
  };

  const saveNotifEmail = async () => {
    setSavingProfile(true);
    try {
      await api.patch("/reseller/profile", { notification_email: notifEmail });
      toast.success("Email ricezione notifiche aggiornata!");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore aggiornamento email");
    } finally {
      setSavingProfile(false);
    }
  };

  const lookupCap = async (cap) => {
    if (!cap) return;
    try {
      const cc = (form.country || "IT").toUpperCase();
      const r = await api.get(`/geo/lookup?country=${cc}&cap=${encodeURIComponent(cap)}`);
      if (r.data?.valid === false) {
        toast.warning(`Il CAP "${cap}" non risulta valido per ${cc}`);
      }
      const list = r.data?.cities || (r.data?.city ? [r.data.city] : []);
      setCityOptions(list);
      if (r.data?.city || r.data?.province) {
        setForm((f) => ({
          ...f,
          postal_code: r.data.cap || f.postal_code,
          city: r.data.city || f.city,
          province: r.data.province || f.province,
        }));
      }
    } catch {}
  };

  const cloneParentRoutes = () => {
    const out = {};
    availableCarriers.forEach((c) => {
      out[c.id] = { ...(parentRoutes[c.id] || {}) };
    });
    return out;
  };

  const openCreateModal = () => {
    setEditingUser(null);
    setCityOptions([]);
    setForm({
      ...emptyClientForm,
      billing_type: "instant",
      rate_table_id: defaultRateId,
      allowed_carriers: availableCarriers.map((c) => c.id),
      carrier_routes: cloneParentRoutes(),
      carrier_routing: normalizeRoutingForUi(null, true),
      client_modules: defaultClientModules(),
    });
    setOpenModal(true);
  };

  const openEditModal = (u) => {
    setEditingUser(u);
    setCityOptions([]);
    const allowedSet = new Set(availableCarriers.map((c) => c.id));
    const userCarriers = (u.allowed_carriers || availableCarriers.map((c) => c.id)).filter((id) =>
      allowedSet.has(id)
    );
    const mergedRoutes = {};
    availableCarriers.forEach((c) => {
      const pRt = parentRoutes[c.id] || {};
      const uRt = u.carrier_routes?.[c.id];
      if (uRt && typeof uRt === "object") {
        mergedRoutes[c.id] = Object.fromEntries(
          ROUTE_DEFS.map((r) => [r.key, !!pRt[r.key] && !!uRt[r.key]])
        );
      } else {
        mergedRoutes[c.id] = { ...pRt };
      }
    });

    const rawMods = u.client_modules || {};
    const mergedModules = {
      ecommerce_sync: !!agencyEnabledModules.ecommerce_sync && !!rawMods.ecommerce_sync,
      customs_tools: !!agencyEnabledModules.customs_tools && !!rawMods.customs_tools,
      track_alert: !!agencyEnabledModules.track_alert && !!rawMods.track_alert,
    };

    setForm({
      company_name: u.company_name || "",
      email: u.email || "",
      password: "",
      phone: u.phone || "",
      address: u.address || "",
      postal_code: u.postal_code || "",
      city: u.city || "",
      province: u.province || "",
      country: u.country || "IT",
      billing_type: u.billing_type || "instant",
      rate_table_id: u.rate_table_id || defaultRateId,
      allowed_carriers: userCarriers,
      carrier_routes: mergedRoutes,
      carrier_routing: normalizeRoutingForUi(u.carrier_routing, true),
      client_modules: mergedModules,
    });
    setOpenModal(true);
  };

  const toggleCarrier = (cid, checked) => {
    setForm((f) => {
      const set = new Set(f.allowed_carriers || []);
      if (checked) set.add(cid);
      else set.delete(cid);
      const nextRoutes = { ...(f.carrier_routes || {}) };
      if (checked && !nextRoutes[cid]) {
        nextRoutes[cid] = { ...(parentRoutes[cid] || {}) };
      }
      return { ...f, allowed_carriers: Array.from(set), carrier_routes: nextRoutes };
    });
  };

  const toggleClientRoute = (cid, routeKey, checked) => {
    setForm((f) => {
      const cur = { ...(parentRoutes[cid] || {}), ...(f.carrier_routes?.[cid] || {}) };
      return {
        ...f,
        carrier_routes: {
          ...(f.carrier_routes || {}),
          [cid]: { ...cur, [routeKey]: !!checked },
        },
      };
    });
  };

  const toggleClientModule = (modKey, checked) => {
    setForm((f) => ({
      ...f,
      client_modules: {
        ...(f.client_modules || defaultClientModules()),
        [modKey]: !!checked,
      },
    }));
  };

  const saveClientModal = async () => {
    if (!form.company_name.trim()) {
      toast.error("Inserisci la Ragione Sociale");
      return;
    }
    try {
      const chosenRt = form.rate_table_id || defaultRateId || null;
      const validIds = new Set(availableCarriers.map((c) => c.id));
      const cleanCarriers = (form.allowed_carriers || []).filter((id) => validIds.has(id));
      const cleanRoutes = {};
      cleanCarriers.forEach((cid) => {
        const pRt = parentRoutes[cid] || {};
        const cRt = form.carrier_routes?.[cid] || pRt;
        cleanRoutes[cid] = Object.fromEntries(
          ROUTE_DEFS.map((r) => [r.key, !!pRt[r.key] && !!cRt[r.key]])
        );
      });
      const cleanRouting = normalizeRoutingForUi(form.carrier_routing, true);
      const cleanModules = {
        ecommerce_sync: !!agencyEnabledModules.ecommerce_sync && !!form.client_modules?.ecommerce_sync,
        customs_tools: !!agencyEnabledModules.customs_tools && !!form.client_modules?.customs_tools,
        track_alert: !!agencyEnabledModules.track_alert && !!form.client_modules?.track_alert,
      };

      if (editingUser) {
        await api.patch(`/admin/users/${editingUser.id}`, {
          company_name: form.company_name,
          phone: form.phone,
          address: form.address,
          postal_code: form.postal_code,
          city: form.city,
          province: form.province,
          country: form.country,
          billing_type: form.billing_type,
          rate_table_id: chosenRt,
          allowed_carriers: cleanCarriers,
          carrier_routes: cleanRoutes,
          carrier_routing: cleanRouting,
          client_modules: cleanModules,
        });
        toast.success("Sub-cliente aggiornato!");
      } else {
        if (!form.email.trim() || !form.password.trim()) {
          toast.error("Inserisci email e password iniziale");
          return;
        }
        if (form.password.trim().length < 8) {
          toast.error("La password iniziale deve avere almeno 8 caratteri");
          return;
        }
        await api.post("/admin/users", {
          ...form,
          email: form.email.trim().toLowerCase(),
          rate_table_id: chosenRt,
          allowed_carriers: cleanCarriers,
          carrier_routes: cleanRoutes,
          carrier_routing: cleanRouting,
          client_modules: cleanModules,
        });
        toast.success("Sub-cliente creato e attivo!");
      }
      setOpenModal(false);
      await load();
    } catch (err) {
      const detail = err?.response?.data?.detail;
      const msg = Array.isArray(detail) ? detail[0]?.msg || "Dati non validi" : detail || "Errore salvataggio cliente";
      toast.error(msg);
    }
  };

  const quickUpdate = async (id, patch) => {
    try {
      await api.patch(`/admin/users/${id}`, patch);
      if (patch.status === "suspended") {
        toast.success("Sub-cliente reso inattivo");
      } else if (patch.status === "approved") {
        toast.success("Sub-cliente attivato");
      } else {
        toast.success("Cliente aggiornato");
      }
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore");
    }
  };

  const submitTopup = async () => {
    if (!topupTarget) return;
    const amt = parseFloat(topupAmount);
    if (!amt || isNaN(amt)) {
      toast.error("Inserisci un importo valido (positivo per accredito, negativo per storno)");
      return;
    }
    setTopupLoading(true);
    try {
      await api.post(`/admin/users/${topupTarget.id}/topup`, {
        amount: amt,
        note: topupNote,
      });
      toast.success(`Saldo aggiornato di € ${amt.toFixed(2)} per ${topupTarget.company_name}`);
      setTopupTarget(null);
      setTopupAmount("");
      setTopupNote("");
      load();
      loadLedger(ledgerFilterUser);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore aggiornamento saldo");
    } finally {
      setTopupLoading(false);
    }
  };

  const generate = async (id) => {
    try {
      const r = await api.post(`/admin/invoices/generate/${id}`);
      toast.success(`Fattura ${r.data.invoice_number} creata`);
      if (tab === "accounting") {
        loadAccounting(accClientFilter, accFrom, accTo);
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore");
    }
  };

  const ledgerTypeLabel = (t) => {
    if (t === "reseller_topup") return "Accredito Agenzia";
    if (t === "reseller_adjustment") return "Rettifica Agenzia";
    if (t === "topup") return "Ricarica Online";
    if (t === "shipment_refund") return "Rimborso Annullamento";
    return "Addebito Spedizione";
  };

  const billingTypeBadge = (bt) => {
    if (bt === "prepaid") return <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-sm bg-green-100 text-green-800">Prepagato</span>;
    if (bt === "postpaid") return <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-sm bg-amber-100 text-amber-800">Fine Mese</span>;
    return <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-sm bg-blue-100 text-blue-800">Istantaneo</span>;
  };

  const clientEnabledCarrierList = availableCarriers.filter((c) =>
    (form.allowed_carriers || []).includes(c.id)
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <div className="label-caps text-orange-600 mb-1">Gestione Agenzia</div>
          <h1 className="text-4xl font-black tracking-tighter" style={{ fontFamily: "Chivo" }}>Sub-Clienti & Contabilità</h1>
        </div>
        {tab === "clients" && (
          <Button onClick={openCreateModal} disabled={!carriersLoaded} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-11">
            <Plus size={16} className="mr-2" /> Nuovo Sub-Cliente
          </Button>
        )}
      </div>

      {user?.role === "reseller_admin" && (
        <div className="flex gap-2 border-b border-slate-200 pb-3 flex-wrap">
          <Button
            variant={tab === "clients" ? "default" : "outline"}
            onClick={() => setTab("clients")}
            className={`rounded-sm ${tab === "clients" ? "bg-slate-900" : ""}`}
          >
            <Users size={16} className="mr-2" /> Anagrafica Sub-Clienti ({users.length})
          </Button>
          <Button
            variant={tab === "accounting" ? "default" : "outline"}
            onClick={() => {
              setTab("accounting");
              loadAccounting(accClientFilter, accFrom, accTo);
            }}
            className={`rounded-sm ${tab === "accounting" ? "bg-slate-900" : ""}`}
          >
            <Receipt size={16} className="mr-2" /> Contabilità & Estratto Conto Sub-Clienti
          </Button>
        </div>
      )}

      {tab === "accounting" && user?.role === "reseller_admin" && (
        <div className="space-y-6">
          <div className="bg-white border border-slate-200 rounded-sm p-4 flex flex-wrap items-end gap-3 text-xs">
            <div>
              <Label className="label-caps text-[10px]">Sub-Cliente</Label>
              <Select
                value={accClientFilter}
                onValueChange={(v) => {
                  setAccClientFilter(v);
                  loadAccounting(v, accFrom, accTo);
                }}
              >
                <SelectTrigger className="mt-1 h-9 rounded-sm text-xs w-56 bg-white">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">Tutti i sub-clienti</SelectItem>
                  {users.map((u) => (
                    <SelectItem key={u.id} value={u.id}>{u.company_name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label className="label-caps text-[10px]">Dal</Label>
              <Input type="date" value={accFrom} onChange={(e) => setAccFrom(e.target.value)} className="mt-1 h-9 rounded-sm text-xs bg-white" />
            </div>
            <div>
              <Label className="label-caps text-[10px]">Al</Label>
              <Input type="date" value={accTo} onChange={(e) => setAccTo(e.target.value)} className="mt-1 h-9 rounded-sm text-xs bg-white" />
            </div>
            <Button size="sm" onClick={() => loadAccounting(accClientFilter, accFrom, accTo)} disabled={accLoading} className="h-9 bg-slate-900 rounded-sm">
              {accLoading ? "Calcolo…" : "Filtra Periodo"}
            </Button>
            {(accFrom || accTo || accClientFilter !== "all") && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setAccClientFilter("all");
                  setAccFrom("");
                  setAccTo("");
                  loadAccounting("all", "", "");
                }}
                className="h-9 text-xs"
              >
                Azzera
              </Button>
            )}
          </div>

          {accError && (
            <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded-sm p-4 text-xs">
              {accError}
            </div>
          )}

          {accounting && (
            <>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="bg-white border border-slate-200 rounded-sm p-4">
                  <div className="label-caps text-slate-500">Costo Totale Reseller</div>
                  <div className="text-2xl font-black font-mono text-slate-900 mt-1">
                    € {Number(accounting.totals?.reseller_cost_total || 0).toFixed(2)}
                  </div>
                  <div className="text-[11px] text-slate-500 mt-0.5">
                    Incl. Comm. Piattaforma: € {Number(accounting.totals?.fees_total || 0).toFixed(2)}
                  </div>
                </div>
                <div className="bg-white border border-slate-200 rounded-sm p-4">
                  <div className="label-caps text-slate-500">Totale Addebitato ai Clienti</div>
                  <div className="text-2xl font-black font-mono text-slate-900 mt-1">
                    € {Number(accounting.totals?.client_price_total || 0).toFixed(2)}
                  </div>
                  <div className="text-[11px] text-slate-500 mt-0.5">
                    {accounting.totals?.shipments_count || 0} spedizioni nel periodo
                  </div>
                </div>
                <div className="bg-white border border-green-200 rounded-sm p-4">
                  <div className="label-caps text-green-800">Margine Netto Agenzia</div>
                  <div className="text-2xl font-black font-mono text-green-700 mt-1">
                    + € {Number(accounting.totals?.margin_total || 0).toFixed(2)}
                  </div>
                  <div className="text-[11px] text-slate-500 mt-0.5">Al netto di trasporto e fee</div>
                </div>
                <div className="bg-slate-900 text-white rounded-sm p-4">
                  <div className="label-caps text-orange-400">Da Fatturare (Fine Mese)</div>
                  <div className="text-2xl font-black font-mono mt-1">
                    € {(accounting.clients_summary || []).reduce((acc, c) => acc + Number(c.unbilled_amount || 0), 0).toFixed(2)}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">Spedizioni Fine Mese non fatturate</div>
                </div>
              </div>

              <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
                <div className="px-5 py-3.5 border-b border-slate-200">
                  <div className="label-caps text-orange-600">Riepilogo per Singolo Sub-Cliente</div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-slate-50 border-b border-slate-200">
                      <tr className="text-left label-caps">
                        <th className="px-4 py-3">Sub-Cliente</th>
                        <th className="px-4 py-3">Pagamento</th>
                        <th className="px-4 py-3 text-center">Sped.</th>
                        <th className="px-4 py-3 text-right">Costo Reseller</th>
                        <th className="px-4 py-3 text-right">Comm. Piatt.</th>
                        <th className="px-4 py-3 text-right">Totale Cliente</th>
                        <th className="px-4 py-3 text-right">Da Fatturare</th>
                        <th className="px-4 py-3 text-right">Margine</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(accounting.clients_summary || []).map((c) => (
                        <tr key={c.user_id} className="border-b border-slate-100 hover:bg-slate-50/60">
                          <td className="px-4 py-3 font-semibold">{c.company_name}</td>
                          <td className="px-4 py-3">{billingTypeBadge(c.billing_type)}</td>
                          <td className="px-4 py-3 text-center font-mono">{c.shipments_count}</td>
                          <td className="px-4 py-3 text-right font-mono">€ {c.reseller_cost_total.toFixed(2)}</td>
                          <td className="px-4 py-3 text-right font-mono text-slate-600">€ {c.fees_total.toFixed(2)}</td>
                          <td className="px-4 py-3 text-right font-mono font-bold">€ {c.client_price_total.toFixed(2)}</td>
                          <td className="px-4 py-3 text-right font-mono">
                            {c.billing_type === "postpaid" && c.unbilled_amount > 0 ? (
                              <span className="font-bold text-amber-800 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-sm">
                                € {c.unbilled_amount.toFixed(2)} ({c.unbilled_count})
                              </span>
                            ) : (
                              <span className="text-slate-400">—</span>
                            )}
                          </td>
                          <td className={`px-4 py-3 text-right font-mono font-bold ${c.margin_total >= 0 ? "text-green-700" : "text-red-600"}`}>
                            + € {c.margin_total.toFixed(2)}
                          </td>
                        </tr>
                      ))}
                      {(accounting.clients_summary || []).length === 0 && (
                        <tr><td colSpan={8} className="text-center py-8 text-slate-500 text-xs">Nessuna spedizione dei sub-clienti nel periodo selezionato.</td></tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
                <div className="px-5 py-3.5 border-b border-slate-200">
                  <div className="label-caps text-slate-700">Dettaglio Analitico Spedizioni Sub-Clienti</div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-slate-50 border-b border-slate-200">
                      <tr className="text-left label-caps">
                        <th className="px-4 py-2.5">Data</th>
                        <th className="px-4 py-2.5">Sub-Cliente</th>
                        <th className="px-4 py-2.5">Tracking</th>
                        <th className="px-4 py-2.5">Corriere</th>
                        <th className="px-4 py-2.5 text-right">Costo Reseller</th>
                        <th className="px-4 py-2.5 text-right">Comm. Piatt.</th>
                        <th className="px-4 py-2.5 text-right">Prezzo Cliente</th>
                        <th className="px-4 py-2.5 text-right">Margine</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(accounting.shipments || []).map((s) => (
                        <tr key={s.id} className="border-b border-slate-100">
                          <td className="px-4 py-2 font-mono text-slate-500">{(s.created_at || "").slice(0, 10)}</td>
                          <td className="px-4 py-2 font-semibold">{s.user_company_name}</td>
                          <td className="px-4 py-2 font-mono">{s.tracking_number}</td>
                          <td className="px-4 py-2">{s.carrier_name}</td>
                          <td className="px-4 py-2 text-right font-mono">€ {Number(s._reseller_cost || 0).toFixed(2)}</td>
                          <td className="px-4 py-2 text-right font-mono text-slate-500">€ {Number(s._applied_fee || 0).toFixed(2)}</td>
                          <td className="px-4 py-2 text-right font-mono font-bold">€ {Number(s.price || 0).toFixed(2)}</td>
                          <td className="px-4 py-2 text-right font-mono font-bold text-green-700">+ € {Number(s._margin || 0).toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </div>
      )}

      {tab === "clients" && (
        <>
          {!canGrantPrepaid && user?.role === "reseller_admin" && (
            <div className="bg-amber-50 border border-amber-200 rounded-sm p-3.5 text-xs text-amber-900">
              <b>Nota sulle modalità di pagamento:</b> la modalità <b>Prepagato (Wallet)</b> per i sub-clienti è attivabile solo quando la tua agenzia ha fatturazione a <b>Fine Mese</b> verso la piattaforma. Con la tua attuale configurazione puoi assegnare ai sub-clienti <b>Pagamento Istantaneo (Pay-per-Shipment)</b> oppure <b>Fine Mese</b>.
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-slate-900 text-white rounded-sm p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="text-xs">
                <div className="label-caps text-orange-400">Link registrazione diretta per i tuoi clienti</div>
                <div className="font-mono text-slate-300 mt-1 break-all">{inviteUrl}</div>
              </div>
              <Button size="sm" onClick={copyInvite} className="bg-orange-600 hover:bg-orange-700 rounded-sm shrink-0">
                <Copy size={14} className="mr-1.5" /> Copia Link
              </Button>
            </div>

            {user?.role === "reseller_admin" && (
              <div className="bg-white border border-slate-200 rounded-sm p-4 flex flex-col sm:flex-row sm:items-end justify-between gap-3">
                <div className="flex-1">
                  <Label className="label-caps text-slate-700 flex items-center gap-1.5">
                    <EnvelopeSimple size={14} weight="fill" className="text-orange-600" />
                    Email Ricezione Notifiche (Nuovi Clienti / Avvisi)
                  </Label>
                  <Input
                    type="email"
                    value={notifEmail}
                    onChange={(e) => setNotifEmail(e.target.value)}
                    placeholder="notifiche@tuaagenzia.it"
                    className="mt-1.5 h-9 rounded-sm text-xs"
                  />
                </div>
                <Button size="sm" onClick={saveNotifEmail} disabled={savingProfile} className="h-9 rounded-sm shrink-0">
                  <FloppyDisk size={14} className="mr-1.5" /> {savingProfile ? "Salvataggio…" : "Salva Email"}
                </Button>
              </div>
            )}
          </div>

          <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 border-b border-slate-200">
                  <tr className="text-left label-caps">
                    <th className="px-4 py-3">Azienda</th>
                    <th className="px-4 py-3">Email & Sede</th>
                    <th className="px-4 py-3">Stato</th>
                    <th className="px-4 py-3">Modalità</th>
                    <th className="px-4 py-3">Listino Assegnato</th>
                    <th className="px-4 py-3 text-right">Saldo</th>
                    <th className="px-4 py-3">Azioni</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => {
                    const effectiveRateId = rates.some((r) => r.id === u.rate_table_id) ? u.rate_table_id : defaultRateId;
                    const isSuspended = u.status === "suspended";
                    const isApproved = u.status === "approved";
                    const enabledClientMods = CLIENT_MODULE_DEFS.filter(
                      (m) => !!agencyEnabledModules[m.key] && !!u.client_modules?.[m.key]
                    );

                    return (
                      <tr key={u.id} className={`border-b border-slate-100 ${isSuspended ? "bg-slate-50/80 opacity-75" : ""}`}>
                        <td className="px-4 py-3">
                          <div className="font-semibold">{u.company_name}</div>
                          <div className="flex flex-wrap gap-1 mt-1">
                            {routingModeBadge(u.carrier_routing)}
                            {enabledClientMods.map((m) => {
                              const MIcon = m.icon;
                              return (
                                <span
                                  key={m.key}
                                  className={`inline-flex items-center gap-1 text-[10px] font-bold px-1.5 py-0.5 rounded-sm border ${m.badgeCls}`}
                                >
                                  <MIcon size={10} weight="fill" /> {m.shortLabel}
                                </span>
                              );
                            })}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div>{u.email}</div>
                          {u.city && (
                            <div className="text-[11px] text-slate-400">
                              {u.address ? `${u.address}, ` : ""}{u.postal_code} {u.city} ({u.country || "IT"})
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          <span className={`px-2 py-0.5 text-xs rounded-sm border font-semibold ${
                            isApproved
                              ? "bg-green-50 text-green-700 border-green-200"
                              : isSuspended
                              ? "bg-red-50 text-red-700 border-red-200"
                              : "bg-amber-50 text-amber-800 border-amber-200"
                          }`}>
                            {isApproved ? "Attivo" : isSuspended ? "Inattivo" : "In attesa"}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <Select value={u.billing_type || "instant"} onValueChange={(v) => quickUpdate(u.id, { billing_type: v })}>
                            <SelectTrigger className="h-8 rounded-sm text-xs w-44"><SelectValue /></SelectTrigger>
                            <SelectContent>
                              <SelectItem value="instant">Pagamento Istantaneo</SelectItem>
                              <SelectItem value="postpaid">Fine mese</SelectItem>
                              {canGrantPrepaid && <SelectItem value="prepaid">Prepagato (Wallet)</SelectItem>}
                            </SelectContent>
                          </Select>
                        </td>
                        <td className="px-4 py-3">
                          {rates.length > 0 ? (
                            <Select value={effectiveRateId || undefined} onValueChange={(v) => quickUpdate(u.id, { rate_table_id: v })}>
                              <SelectTrigger className="h-8 rounded-sm text-xs w-48"><SelectValue placeholder="Seleziona listino" /></SelectTrigger>
                              <SelectContent>
                                {rates.map((r) => (
                                  <SelectItem key={r.id} value={r.id}>{r.name}</SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          ) : (
                            <span className="text-xs text-slate-400">Listino Standard</span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right font-mono font-bold">
                          {u.billing_type === "prepaid" ? `€ ${(u.credit_balance || 0).toFixed(2)}` : "—"}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <Button size="sm" variant="outline" onClick={() => openEditModal(u)} className="rounded-sm h-8" title="Modifica Anagrafica, Moduli, Corrieri e Routing">
                              <PencilSimple size={14} />
                            </Button>
                            {u.billing_type === "prepaid" && canGrantPrepaid && (
                              <Button
                                size="sm"
                                onClick={() => { setTopupTarget(u); setTopupAmount(""); setTopupNote(""); }}
                                className="bg-orange-600 hover:bg-orange-700 rounded-sm h-8 text-xs px-2.5"
                                title="Ricarica Saldo Prepagato"
                              >
                                <Wallet size={14} className="mr-1" /> Ricarica
                              </Button>
                            )}
                            {!isApproved && (
                              <Button size="sm" onClick={() => quickUpdate(u.id, { status: "approved" })} className="bg-green-600 hover:bg-green-700 rounded-sm h-8 text-xs px-2.5" title="Attiva / Approva">
                                <CheckCircle size={14} weight="fill" className="mr-1" /> Attiva
                              </Button>
                            )}
                            {!isDemoEnv && isApproved && (
                              <Button size="sm" variant="outline" onClick={() => quickUpdate(u.id, { status: "suspended" })} className="rounded-sm h-8 text-xs px-2.5 border-red-200 text-red-700 hover:bg-red-50" title="Rendi Inattivo">
                                <Prohibit size={14} className="mr-1" /> Disattiva
                              </Button>
                            )}
                            {u.billing_type === "postpaid" && features.client_billing && (
                              <Button size="sm" variant="outline" onClick={() => generate(u.id)} className="rounded-sm h-8" title="Genera Fattura">
                                <FileText size={14} />
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                  {users.length === 0 && (
                    <tr><td colSpan={7} className="text-center py-10 text-slate-500">Nessun sub-cliente registrato.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <ClockCounterClockwise size={20} weight="fill" className="text-orange-600" />
                <h2 className="text-lg font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>
                  Storico Transazioni Sub-Clienti
                </h2>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-xs text-slate-500">Filtra per cliente:</span>
                <Select
                  value={ledgerFilterUser}
                  onValueChange={(v) => {
                    setLedgerFilterUser(v);
                    loadLedger(v);
                  }}
                >
                  <SelectTrigger className="h-9 rounded-sm text-xs w-56">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Tutti i sub-clienti</SelectItem>
                    {users.map((u) => (
                      <SelectItem key={u.id} value={u.id}>{u.company_name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 border-b border-slate-200">
                  <tr className="text-left label-caps">
                    <th className="px-5 py-3">Data</th>
                    <th className="px-5 py-3">Sub-Cliente</th>
                    <th className="px-5 py-3">Movimento</th>
                    <th className="px-5 py-3">Note / Riferimento</th>
                    <th className="px-5 py-3 text-right">Importo</th>
                  </tr>
                </thead>
                <tbody>
                  {ledger.map((l) => (
                    <tr key={l.id} className="border-b border-slate-100">
                      <td className="px-5 py-2.5 text-xs font-mono text-slate-500">
                        {l.created_at?.slice(0, 19).replace("T", " ")}
                      </td>
                      <td className="px-5 py-2.5 font-semibold">{l.company_name || "-"}</td>
                      <td className="px-5 py-2.5 text-xs font-semibold">{ledgerTypeLabel(l.type)}</td>
                      <td className="px-5 py-2.5 text-xs text-slate-600">{l.note || "-"}</td>
                      <td className={`px-5 py-2.5 text-right font-mono font-bold ${l.amount > 0 ? "text-green-600" : "text-slate-900"}`}>
                        {l.amount > 0 ? "+" : ""}€ {Number(l.amount || 0).toFixed(2)}
                      </td>
                    </tr>
                  ))}
                  {ledger.length === 0 && (
                    <tr><td colSpan={5} className="text-center py-8 text-slate-500 text-xs">Nessuna transazione registrata.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {/* Dialog Crea / Modifica Sub-Cliente */}
      <Dialog open={openModal} onOpenChange={setOpenModal}>
        <DialogContent className="max-w-3xl max-h-[90vh] overflow-y-auto rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              {editingUser ? `Modifica Sub-Cliente · ${editingUser.company_name}` : "Crea Nuovo Sub-Cliente"}
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-sm">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <Label className="label-caps">Ragione Sociale*</Label>
                <Input value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} className="mt-1 rounded-sm h-10" />
              </div>
              <div>
                <Label className="label-caps">Telefono</Label>
                <Input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} className="mt-1 rounded-sm h-10" />
              </div>
              {!editingUser && (
                <>
                  <div>
                    <Label className="label-caps">Email Accesso*</Label>
                    <Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="mt-1 rounded-sm h-10" />
                  </div>
                  <div>
                    <Label className="label-caps">Password Iniziale (min. 8 caratteri)*</Label>
                    <Input value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="mt-1 rounded-sm h-10" />
                  </div>
                </>
              )}
            </div>

            <div className="border-t border-slate-200 pt-3 space-y-3">
              <div className="label-caps text-orange-600">Indirizzo Sede Predefinito ("Il mio indirizzo" in Nuova Spedizione)</div>
              <div>
                <Label className="label-caps">Via e Numero Civico</Label>
                <Input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} className="mt-1 rounded-sm h-10" placeholder="es. Via Roma 10" />
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div>
                  <Label className="label-caps">CAP</Label>
                  <Input value={form.postal_code} onChange={(e) => setForm({ ...form, postal_code: e.target.value })} onBlur={(e) => lookupCap(e.target.value)} className="mt-1 rounded-sm h-10" placeholder="20121" />
                </div>
                <div className="col-span-2">
                  <Label className="label-caps">Città</Label>
                  <Input value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} className="mt-1 rounded-sm h-10" placeholder="Milano" />
                  {cityOptions.length > 1 && (
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] text-slate-500">Località CAP:</span>
                      {cityOptions.map((cName) => (
                        <button
                          type="button"
                          key={cName}
                          onClick={() => setForm((f) => ({ ...f, city: cName }))}
                          className={`text-[11px] px-2 py-0.5 rounded-sm border font-semibold transition-colors ${
                            (form.city || "").toLowerCase() === cName.toLowerCase()
                              ? "bg-orange-600 text-white border-orange-600"
                              : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-orange-50"
                          }`}
                        >
                          {cName}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                <div>
                  <Label className="label-caps">Prov. / Nazione</Label>
                  <div className="flex gap-1.5 mt-1">
                    <Input maxLength={2} value={form.province} onChange={(e) => setForm({ ...form, province: e.target.value.toUpperCase() })} className="rounded-sm h-10 w-14 text-center" placeholder="MI" />
                    <Input maxLength={2} value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value.toUpperCase() })} className="rounded-sm h-10 w-14 text-center" placeholder="IT" />
                  </div>
                </div>
              </div>
            </div>

            <div className="border-t border-slate-200 pt-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <Label className="label-caps">Modalità Pagamento</Label>
                <Select value={form.billing_type} onValueChange={(v) => setForm({ ...form, billing_type: v })}>
                  <SelectTrigger className="mt-1 rounded-sm h-10"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="instant">Pagamento Istantaneo (Pay-per-Shipment)</SelectItem>
                    <SelectItem value="postpaid">Fine mese</SelectItem>
                    {canGrantPrepaid && <SelectItem value="prepaid">Prepagato (Wallet)</SelectItem>}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label className="label-caps">Listino Assegnato</Label>
                {rates.length > 0 ? (
                  <Select value={(form.rate_table_id || defaultRateId) || undefined} onValueChange={(v) => setForm({ ...form, rate_table_id: v })}>
                    <SelectTrigger className="mt-1 rounded-sm h-10"><SelectValue placeholder="Seleziona listino" /></SelectTrigger>
                    <SelectContent>
                      {rates.map((r) => (
                        <SelectItem key={r.id} value={r.id}>{r.name}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                ) : (
                  <div className="mt-1 h-10 px-3 flex items-center text-xs text-slate-500 border border-slate-200 rounded-sm bg-slate-50">
                    Listino Standard (assegnato automaticamente)
                  </div>
                )}
              </div>
            </div>

            {/* Moduli Extra Abilitati per questo Sub-Cliente */}
            <div className="border-t border-slate-200 pt-3 space-y-2.5">
              <div className="label-caps text-orange-600 flex items-center gap-1.5">
                <Crown size={14} weight="fill" /> Moduli Extra Abilitati per questo Sub-Cliente
              </div>
              <p className="text-xs text-slate-500">
                I moduli extra sono <b>disattivati di default</b> sui sub-clienti. Puoi concedere selettivamente solo i pacchetti già attivi sulla tua agenzia.
              </p>
              {availableExtraModules.length > 0 ? (
                <div className="grid grid-cols-1 gap-2">
                  {availableExtraModules.map((mod) => {
                    const MIcon = mod.icon;
                    const checked = !!form.client_modules?.[mod.key];
                    return (
                      <label
                        key={mod.key}
                        className={`flex items-start gap-3 p-3 rounded-sm border cursor-pointer transition-colors ${
                          checked
                            ? "border-orange-500 bg-orange-50/40"
                            : "border-slate-200 bg-slate-50/60 hover:bg-white"
                        }`}
                      >
                        <Checkbox
                          checked={checked}
                          onCheckedChange={(v) => toggleClientModule(mod.key, !!v)}
                          className="mt-0.5"
                        />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
                            <MIcon size={14} weight="fill" className={checked ? "text-orange-600" : "text-slate-500"} />
                            <span>{mod.label}</span>
                          </div>
                          <div className="text-[11px] text-slate-500 mt-0.5 leading-snug">{mod.desc}</div>
                        </div>
                      </label>
                    );
                  })}
                </div>
              ) : (
                <div className="text-xs text-slate-500 bg-slate-50 border border-slate-200 p-3 rounded-sm">
                  Nessun modulo extra (Ordini Store, Trade &amp; Dogana, Control Tower) è attualmente attivo sul tuo abbonamento agenzia.
                </div>
              )}
            </div>

            <div className="border-t border-slate-200 pt-3 space-y-2.5">
              <div className="label-caps text-slate-700">Corrieri & Direttrici Abilitate per questo Sub-Cliente</div>
              <p className="text-xs text-slate-500">
                Puoi concedere al sub-cliente solo i corrieri e le tratte (Italia, Europa, Mondo Export/Import/Cross-Trade) attive sulla tua agenzia.
              </p>
              {availableCarriers.length > 0 ? (
                <div className="space-y-2.5">
                  {availableCarriers.map((c) => {
                    const checked = (form.allowed_carriers || []).includes(c.id);
                    const pRt = parentRoutes[c.id] || {};
                    const cRt = form.carrier_routes?.[c.id] || pRt;
                    const allowedRouteDefs = ROUTE_DEFS.filter((rd) => !!pRt[rd.key]);

                    return (
                      <div key={c.id} className="border border-slate-200 rounded-sm p-3 bg-slate-50/70 space-y-2">
                        <label className="flex items-center gap-2 cursor-pointer text-xs font-bold text-slate-900">
                          <Checkbox checked={checked} onCheckedChange={(v) => toggleCarrier(c.id, !!v)} />
                          <span>{c.name}</span>
                        </label>

                        {checked && allowedRouteDefs.length > 0 && (
                          <div className="pl-6 pt-1.5 border-t border-slate-200 flex flex-wrap gap-2">
                            {allowedRouteDefs.map((rd) => (
                              <label key={rd.key} className="inline-flex items-center gap-1.5 text-[11px] bg-white border border-slate-200 px-2 py-1 rounded-sm cursor-pointer">
                                <Checkbox
                                  checked={!!cRt[rd.key]}
                                  onCheckedChange={(v) => toggleClientRoute(c.id, rd.key, !!v)}
                                />
                                <span>{rd.label}</span>
                              </label>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 p-2.5 rounded-sm">
                  Nessun corriere attualmente abilitato sulla tua agenzia. Contatta l&apos;amministratore della piattaforma.
                </div>
              )}
            </div>

            <div className="border-t border-slate-200 pt-3 space-y-2.5">
              <div className="label-caps text-orange-600 flex items-center gap-1.5">
                <Sparkle size={14} weight="fill" /> Autoscelta &amp; Regole di Routing Corriere
              </div>
              <p className="text-xs text-slate-500">
                Configura come il preventivatore seleziona i corrieri per questo sub-cliente (tutti, solo il più economico oppure workflow per area/peso con fallback).
              </p>
              <CarrierRoutingEditor
                value={form.carrier_routing}
                onChange={(next) => setForm((f) => ({ ...f, carrier_routing: next }))}
                availableCarriers={clientEnabledCarrierList.length > 0 ? clientEnabledCarrierList : availableCarriers}
                allowInherit={true}
                isSubclient={true}
              />
            </div>

            <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
              <Button variant="outline" onClick={() => setOpenModal(false)} className="rounded-sm">Annulla</Button>
              <Button onClick={saveClientModal} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {editingUser ? "Salva Modifiche" : "Crea Cliente"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Dialog Ricarica Saldo Prepagato Sub-Cliente */}
      <Dialog open={!!topupTarget} onOpenChange={(v) => !v && setTopupTarget(null)}>
        <DialogContent className="max-w-md rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              Ricarica Saldo · {topupTarget?.company_name}
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-sm">
            <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 flex items-center justify-between">
              <span className="text-xs text-slate-500">Saldo attuale cliente:</span>
              <span className="font-mono font-black text-lg text-slate-900">
                € {(topupTarget?.credit_balance || 0).toFixed(2)}
              </span>
            </div>
            <div>
              <Label className="label-caps">Importo da accreditare (€)*</Label>
              <Input
                type="number"
                step="0.01"
                value={topupAmount}
                onChange={(e) => setTopupAmount(e.target.value)}
                placeholder="es. 250.00 (usa - per storno)"
                className="mt-1 rounded-sm h-10 font-mono"
              />
            </div>
            <div>
              <Label className="label-caps">Causale / Note (opzionale)</Label>
              <Input
                value={topupNote}
                onChange={(e) => setTopupNote(e.target.value)}
                placeholder="es. Bonifico ricevuto il 25/11"
                className="mt-1 rounded-sm h-10"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="outline" onClick={() => setTopupTarget(null)} className="rounded-sm">Annulla</Button>
              <Button onClick={submitTopup} disabled={topupLoading} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {topupLoading ? "Salvataggio…" : "Conferma Ricarica"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
