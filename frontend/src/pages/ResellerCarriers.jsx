import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import { Key, CheckCircle, ShieldCheck, Lock, Table, UploadSimple, Plus, Trash, Truck, FloppyDisk, Info } from "@phosphor-icons/react";

const ROUTE_LABELS = [
  ["domestic", "Italia"],
  ["europe_export", "Europa Export"],
  ["europe_import", "Europa Import"],
  ["europe_cross", "Europa Cross-Trade"],
  ["world_export", "Mondo Export"],
  ["world_import", "Mondo Import"],
  ["world_cross", "Mondo Cross-Trade"],
];

const EMPTY_GLS_RATE_CARD = {
  volumetric_kg_per_mc: 250,
  tiers: [
    { min_kg: 0, max_kg: 5, base_cost: 0, extra_cost: 0 },
  ],
  over_max_per_kg: 0,
  fuel_percent: 0,
  cod_fixed: 0,
  cod_percent: 0,
  islands_surcharge: 0,
  sardinia_first_tier_override: null,
  remote_area_fixed: 0,
  insurance_min: 0,
  insurance_percent: 0,
  residential_fixed: 0,
  saturday_fixed: 0,
  neutral_fixed: 0,
  pickup_fixed: 0,
};

function renderCarrierLimitsBox(cid, limitsObj) {
  if (!limitsObj) return null;
  if (limitsObj.note) {
    return (
      <div className="bg-slate-50 border border-slate-200 rounded-sm p-2.5 text-[11px] text-slate-600 flex items-center gap-1.5">
        <Info size={14} className="text-slate-500 shrink-0" />
        <span>{limitsObj.note}</span>
      </div>
    );
  }
  if (cid === "gls") {
    return (
      <div className="bg-slate-50 border border-slate-200 rounded-sm p-2.5 text-[11px] text-slate-700 space-y-1">
        <div className="font-bold text-slate-800 flex items-center gap-1">
          <Info size={13} className="text-blue-600" /> Limiti Tecnici & Fattibilità GLS
        </div>
        <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-slate-600">
          <span>Max collo: <b>{limitsObj.max_parcel_weight_kg ?? 70} kg</b></span>
          <span>Max spedizione: <b>{limitsObj.max_shipment_weight_kg ?? 500} kg</b></span>
          <span>Lato max: <b>{limitsObj.max_side_cm ?? 200} cm</b></span>
          <span>Somma 3 lati: <b>{limitsObj.max_sum_sides_cm ?? 300} cm</b></span>
        </div>
      </div>
    );
  }
  if (cid === "brt") {
    return (
      <div className="bg-slate-50 border border-slate-200 rounded-sm p-2.5 text-[11px] text-slate-700 space-y-1">
        <div className="font-bold text-slate-800 flex items-center gap-1">
          <Info size={13} className="text-red-600" /> Limiti Tecnici & Fattibilità BRT / DPD
        </div>
        <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-slate-600">
          <span>BRT IT max collo: <b>{limitsObj.max_parcel_weight_kg ?? 50} kg</b></span>
          <span>DPD UE max collo: <b>{limitsObj.dpd_max_parcel_weight_kg ?? 31.5} kg</b></span>
          <span>Lato max IT/UE: <b>{limitsObj.max_side_cm ?? 180}/{limitsObj.dpd_max_side_cm ?? 175} cm</b></span>
          <span>Somma 3 lati: <b>{limitsObj.max_sum_sides_cm ?? 300} cm</b></span>
        </div>
      </div>
    );
  }
  if (cid === "poste") {
    return (
      <div className="bg-slate-50 border border-slate-200 rounded-sm p-2.5 text-[11px] text-slate-700 space-y-1">
        <div className="font-bold text-slate-800 flex items-center gap-1">
          <Info size={13} className="text-amber-600" /> Limiti Tecnici Poste Delivery Business
        </div>
        <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-slate-600">
          <span>Max collo IT: <b>{limitsObj.max_parcel_weight_kg ?? 30} kg</b></span>
          <span>Max collo Estero: <b>{limitsObj.intl_max_parcel_weight_kg ?? 70} kg</b></span>
          <span>Lato max / Somma: <b>{limitsObj.max_side_cm ?? 150} / {limitsObj.max_sum_sides_cm ?? 225} cm</b></span>
          <span>Punto Poste/Locker: <b>max {limitsObj.pudo_max_weight_kg ?? 15} kg ({limitsObj.pudo_max_dimensions_cm || "36x37x56"} cm)</b></span>
        </div>
      </div>
    );
  }
  return null;
}

export default function ResellerCarriers() {
  const { refresh } = useAuth();
  const [carriers, setCarriers] = useState([]);
  const [carrierRoutes, setCarrierRoutes] = useState({});
  const [carrierLimits, setCarrierLimits] = useState({});
  const [fee, setFee] = useState(0);
  const [feeAdmin, setFeeAdmin] = useState(0);
  const [drafts, setDrafts] = useState({});

  const [glsCardOpen, setGlsCardOpen] = useState(false);
  const [glsCardDraft, setGlsCardDraft] = useState(EMPTY_GLS_RATE_CARD);
  const [savingGlsCard, setSavingGlsCard] = useState(false);

  const [pickupRule, setPickupRule] = useState({
    auto_pickup_mode: "manual",
    default_pickup_ready: "10:00",
    default_pickup_close: "18:00",
    address: "",
    postal_code: "",
    city: "",
  });
  const [savingPickupRule, setSavingPickupRule] = useState(false);

  const load = () => {
    api.get("/reseller/carriers").then(r => {
      const data = r.data || {};
      const catalog = data.catalog || [];
      const policies = data.policies || {};
      const credentials = data.credentials || {};
      const schemas = data.schemas || {};

      setCarrierRoutes(data.carrier_routes || {});
      setCarrierLimits(data.carrier_limits || {});
      setFee(data.per_shipment_fee || 0);
      setFeeAdmin(data.fee_on_admin_codes || 0);

      const mergedList = catalog
        .filter((item) => (policies[item.id] || "admin_only") !== "disabled")
        .map((item) => {
          const cid = item.id;
          const pol = policies[cid] || "admin_only";
          const schema = schemas[cid] || {};
          const own = credentials[cid] || {};
          return {
            carrier_id: cid,
            name: schema.name || item.name,
            policy: pol,
            can_configure_own: pol === "reseller_only",
            auth_type: schema.auth_type || "credentials",
            auth_note: schema.auth_note || "",
            fields: schema.fields || [],
            own_config: own,
          };
        });

      setCarriers(mergedList);

      const d = {};
      mergedList.forEach(c => {
        d[c.carrier_id] = { ...(c.own_config?.values || {}) };
        if (c.carrier_id === "gls") {
          setGlsCardDraft(
            c.own_config?.rate_card
              ? { ...EMPTY_GLS_RATE_CARD, ...c.own_config.rate_card }
              : { ...EMPTY_GLS_RATE_CARD }
          );
        }
      });
      setDrafts(d);
    }).catch(() => toast.error("Errore caricamento corrieri"));

    api.get("/reseller/profile").then(r => {
      const d = r.data || {};
      setPickupRule({
        auto_pickup_mode: d.auto_pickup_mode || "manual",
        default_pickup_ready: d.default_pickup_ready || "10:00",
        default_pickup_close: d.default_pickup_close || "18:00",
        address: d.address || "",
        postal_code: d.postal_code || "",
        city: d.city || "",
      });
    }).catch(() => {});
  };

  useEffect(() => { load(); }, []);

  const savePickupSettings = async () => {
    setSavingPickupRule(true);
    try {
      await api.patch("/reseller/profile", {
        auto_pickup_mode: pickupRule.auto_pickup_mode,
        default_pickup_ready: pickupRule.default_pickup_ready,
        default_pickup_close: pickupRule.default_pickup_close,
        address: pickupRule.address,
        postal_code: pickupRule.postal_code,
        city: pickupRule.city,
      });
      await refresh();
      toast.success("Regola ritiro automatico salvata!");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio regola ritiro");
    } finally {
      setSavingPickupRule(false);
    }
  };

  const save = async (c) => {
    try {
      const payload = { values: drafts[c.carrier_id] || {} };
      if (c.carrier_id === "gls") {
        payload.rate_card = glsCardDraft;
      }
      await api.put(`/reseller/carriers/${c.carrier_id}`, payload);
      toast.success(`Credenziali ${c.name} salvate`);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio");
    }
  };

  const authenticate = async (c) => {
    try {
      await api.put(`/reseller/carriers/${c.carrier_id}`, { values: drafts[c.carrier_id] || {} });
      toast.success(`Account ${c.name} salvato e attivo!`);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore verifica account");
    }
  };

  const openGlsRateCard = (c) => {
    const savedCard = c.own_config?.rate_card;
    setGlsCardDraft(savedCard ? { ...EMPTY_GLS_RATE_CARD, ...savedCard } : { ...EMPTY_GLS_RATE_CARD });
    setGlsCardOpen(true);
  };

  const saveGlsRateCard = async () => {
    setSavingGlsCard(true);
    try {
      const r = await api.put("/reseller/carriers/gls", {
        values: drafts.gls || {},
        rate_card: glsCardDraft,
      });
      if (r.data?.rate_card) setGlsCardDraft(r.data.rate_card);
      toast.success("Listino costi GLS salvato!");
      setGlsCardOpen(false);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio listino GLS");
    } finally {
      setSavingGlsCard(false);
    }
  };

  const handleImportGlsXlsx = async (file) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api.post("/reseller/carriers/gls/upload-rate-card", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      if (r.data?.rate_card) {
        setGlsCardDraft(r.data.rate_card);
        toast.success(`Listino importato da "${file.name}" (${r.data.rate_card.tiers?.length || 0} fasce peso)!`);
        load();
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore importazione file Excel GLS");
    }
  };

  const updateGlsTier = (idx, field, val) => {
    setGlsCardDraft((prev) => {
      const nextTiers = [...(prev.tiers || [])];
      nextTiers[idx] = { ...nextTiers[idx], [field]: parseFloat(val) || 0 };
      return { ...prev, tiers: nextTiers };
    });
  };

  const addGlsTier = () => {
    setGlsCardDraft((prev) => {
      const list = prev.tiers || [];
      const last = list[list.length - 1] || { max_kg: 0, base_cost: 0 };
      const nextMin = Number(last.max_kg || 0);
      return {
        ...prev,
        tiers: [...list, { min_kg: nextMin, max_kg: nextMin + 5, base_cost: 0, extra_cost: 0 }],
      };
    });
  };

  const removeGlsTier = (idx) => {
    setGlsCardDraft((prev) => {
      const list = prev.tiers || [];
      if (list.length <= 1) return prev;
      return { ...prev, tiers: list.filter((_, i) => i !== idx) };
    });
  };

  return (
    <div className="space-y-6">
      <div>
        <div className="label-caps text-orange-600 mb-1 flex items-center gap-1.5"><Key size={14} weight="fill" /> Contratti Corrieri</div>
        <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>I Miei Corrieri</h1>
        <p className="text-sm text-slate-500 mt-1">
          Consulta i corrieri abilitati sulla tua agenzia, le tratte autorizzate, i limiti tecnici di spedizione e configura eventuali codici propri (fee piattaforma: <b>€ {Number(feeAdmin).toFixed(2)}</b> su codici piattaforma · <b>€ {Number(fee).toFixed(2)}</b> su codici propri).
        </p>
      </div>

      {/* AUTOMAZIONE RITIRO CORRIERE (PICKUP) IN PREVENTIVO */}
      <div className="bg-white border-2 border-slate-200 rounded-sm p-5 space-y-4">
        <div className="flex items-start justify-between gap-2 flex-wrap border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <Truck size={20} weight="fill" className="text-orange-600 shrink-0" />
            <div>
              <div className="font-black text-base text-slate-900" style={{ fontFamily: "Chivo" }}>
                Automazione Ritiro Corriere (Pickup) in Preventivo
              </div>
              <div className="text-xs text-slate-500">
                Scegli se attivare automaticamente la richiesta di ritiro già nel preventivatore per includerne l&apos;eventuale costo e prenotarlo alla creazione dell&apos;etichetta.
              </div>
            </div>
          </div>
          <Button
            type="button"
            disabled={savingPickupRule}
            onClick={savePickupSettings}
            className="bg-orange-600 hover:bg-orange-700 rounded-sm h-9 text-xs font-bold shrink-0"
          >
            <FloppyDisk size={14} weight="fill" className="mr-1.5" />
            {savingPickupRule ? "Salvataggio…" : "Salva Regola Ritiro"}
          </Button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
          <div className="md:col-span-6">
            <Label className="label-caps">Modalità Prenotazione Ritiro</Label>
            <Select
              value={pickupRule.auto_pickup_mode}
              onValueChange={(v) => setPickupRule((p) => ({ ...p, auto_pickup_mode: v }))}
            >
              <SelectTrigger className="mt-1 rounded-sm h-9 text-xs bg-white">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="manual">Manuale (prenota solo dopo aver creato l&apos;etichetta)</SelectItem>
                <SelectItem value="external_sender">Automatico solo per mittenti diversi dalla sede agenzia</SelectItem>
                <SelectItem value="always">Automatico per tutte le spedizioni</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="md:col-span-3">
            <Label className="label-caps">Fascia Ritiro Dalle</Label>
            <Input
              type="time"
              value={pickupRule.default_pickup_ready}
              onChange={(e) => setPickupRule((p) => ({ ...p, default_pickup_ready: e.target.value }))}
              className="mt-1 rounded-sm h-9 text-xs"
            />
          </div>

          <div className="md:col-span-3">
            <Label className="label-caps">Fascia Ritiro Alle</Label>
            <Input
              type="time"
              value={pickupRule.default_pickup_close}
              onChange={(e) => setPickupRule((p) => ({ ...p, default_pickup_close: e.target.value }))}
              className="mt-1 rounded-sm h-9 text-xs"
            />
          </div>

          {pickupRule.auto_pickup_mode === "external_sender" && (
            <div className="md:col-span-12 bg-amber-50/70 border border-amber-200 rounded-sm p-3 space-y-2.5">
              <div className="text-xs text-amber-950 font-semibold">
                Indirizzo Sede Agenzia di Riferimento (se il mittente della spedizione differisce da questo indirizzo, il ritiro viene attivato automaticamente):
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
                <div className="sm:col-span-6">
                  <Label className="label-caps text-[10px]">Via e Civico Sede</Label>
                  <Input
                    value={pickupRule.address}
                    onChange={(e) => setPickupRule((p) => ({ ...p, address: e.target.value }))}
                    placeholder="es. Via Dante 10"
                    className="mt-1 rounded-sm h-8 text-xs bg-white"
                  />
                </div>
                <div className="sm:col-span-2">
                  <Label className="label-caps text-[10px]">CAP Sede</Label>
                  <Input
                    value={pickupRule.postal_code}
                    onChange={(e) => setPickupRule((p) => ({ ...p, postal_code: e.target.value }))}
                    placeholder="20121"
                    className="mt-1 rounded-sm h-8 text-xs bg-white"
                  />
                </div>
                <div className="sm:col-span-4">
                  <Label className="label-caps text-[10px]">Città Sede</Label>
                  <Input
                    value={pickupRule.city}
                    onChange={(e) => setPickupRule((p) => ({ ...p, city: e.target.value }))}
                    placeholder="Milano"
                    className="mt-1 rounded-sm h-8 text-xs bg-white"
                  />
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {carriers.map(c => {
          const own = c.own_config || {};
          const draft = drafts[c.carrier_id] || {};
          const isVerified = own.status === "verified";
          const hasConfiguredGlsRates = (own.rate_card?.tiers || []).some(t => Number(t.base_cost || 0) > 0);
          const routesObj = carrierRoutes[c.carrier_id] || {};
          const activeRouteBadges = ROUTE_LABELS.filter(([rk]) => !!routesObj[rk]);
          const limitsObj = carrierLimits[c.carrier_id];

          return (
            <div key={c.carrier_id} className="bg-white border border-slate-200 rounded-sm p-5 space-y-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-black text-xl" style={{ fontFamily: "Chivo" }}>{c.name}</span>
                  </div>
                  <div className="text-xs text-slate-500">
                    Contratto: <b>{c.can_configure_own ? "Codice Proprio Reseller" : "Contratto Piattaforma"}</b>
                  </div>
                </div>
                {c.can_configure_own ? (
                  isVerified ? (
                    <span className="inline-flex items-center gap-1 text-xs font-bold bg-green-100 text-green-800 px-2.5 py-1 rounded-sm">
                      <CheckCircle size={14} weight="fill" /> Attivo ({own.primary_code})
                    </span>
                  ) : (
                    <span className="text-xs font-bold bg-amber-100 text-amber-800 px-2.5 py-1 rounded-sm">Non configurato</span>
                  )
                ) : (
                  <span className="inline-flex items-center gap-1 text-xs font-semibold bg-slate-100 text-slate-600 px-2.5 py-1 rounded-sm">
                    <Lock size={13} /> Gestito da Piattaforma
                  </span>
                )}
              </div>

              {/* Tratte autorizzate sulla tua agenzia */}
              <div className="space-y-1">
                <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Tratte Autorizzate</div>
                <div className="flex flex-wrap gap-1">
                  {activeRouteBadges.length > 0 ? activeRouteBadges.map(([rk, rLabel]) => (
                    <span key={rk} className="text-[10px] font-bold px-2 py-0.5 rounded-sm bg-emerald-50 text-emerald-800 border border-emerald-200">
                      {rLabel}
                    </span>
                  )) : (
                    <span className="text-[11px] text-slate-400">Nessuna tratta abilitata</span>
                  )}
                </div>
              </div>

              {/* Limiti tecnici di fattibilità */}
              {renderCarrierLimitsBox(c.carrier_id, limitsObj)}

              {c.can_configure_own ? (
                <>
                  {c.auth_note && (
                    <div className="text-xs bg-blue-50 border border-blue-100 text-blue-800 p-2.5 rounded-sm">{c.auth_note}</div>
                  )}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {c.fields.map(f => (
                      <div key={f.key}>
                        <Label className="label-caps">{f.label}{f.required && "*"}</Label>
                        <Input
                          type={f.type === "password" ? "password" : "text"}
                          value={draft[f.key] || ""}
                          onChange={(e) => setDrafts({ ...drafts, [c.carrier_id]: { ...draft, [f.key]: e.target.value } })}
                          className="mt-1 rounded-sm h-9 text-xs"
                        />
                      </div>
                    ))}
                  </div>

                  {c.carrier_id === "gls" && (
                    <div className="bg-blue-50/70 border border-blue-200 rounded-sm p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div className="text-xs text-blue-950">
                        <div className="font-bold">Il Tuo Listino Costi GLS</div>
                        <div className="text-[11px] text-blue-800">
                          {hasConfiguredGlsRates
                            ? `${(own.rate_card?.tiers || []).length} fasce peso · Fuel ${own.rate_card?.fuel_percent ?? 0}% · Peso/Vol ${own.rate_card?.volumetric_kg_per_mc ?? 250} kg/m³`
                            : "Nessuna tariffa inserita (compila manualmente o importa Excel)"}
                        </div>
                      </div>
                      <Button type="button" size="sm" variant="outline" onClick={() => openGlsRateCard(c)} className="bg-white border-blue-300 text-blue-900 hover:bg-blue-100 rounded-sm h-8 text-xs shrink-0">
                        <Table size={14} className="mr-1.5" /> Configura Listino Costi
                      </Button>
                    </div>
                  )}

                  <div className="flex justify-end pt-1">
                    {c.auth_type === "account_link" ? (
                      <Button onClick={() => authenticate(c)} className="bg-slate-900 hover:bg-slate-800 rounded-sm h-9 text-xs">
                        <ShieldCheck size={15} className="mr-1.5" /> Salva & Autentica Account
                      </Button>
                    ) : (
                      <Button onClick={() => save(c)} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-9 text-xs">
                        Salva Credenziali
                      </Button>
                    )}
                  </div>
                </>
              ) : (
                <div className="text-xs text-slate-500">
                  Questo corriere utilizza automaticamente il contratto centrale fornito dall&apos;amministratore.
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* DIALOG LISTINO COSTI GLS RESELLER */}
      <Dialog open={glsCardOpen} onOpenChange={setGlsCardOpen}>
        <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto rounded-sm">
          <DialogHeader>
            <div className="flex items-center justify-between gap-2 flex-wrap pr-6">
              <DialogTitle style={{ fontFamily: "Chivo" }}>Il Tuo Listino Costi · GLS Italy (Solo Italia)</DialogTitle>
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
              <div className="lg:col-span-7 border border-slate-200 rounded-sm overflow-hidden bg-white">
                <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                  <span className="label-caps text-slate-800">Scaglioni Peso Italia Terraferma (€)</span>
                  <Button type="button" size="sm" variant="outline" onClick={addGlsTier} className="h-7 rounded-sm text-[11px]">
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
                          <Input type="number" step="0.5" min="0" value={t.min_kg} onChange={(e) => updateGlsTier(idx, "min_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" />
                        </td>
                        <td className="p-1.5">
                          <Input type="number" step="0.5" min="0.1" value={t.max_kg} onChange={(e) => updateGlsTier(idx, "max_kg", e.target.value)} className="h-8 rounded-sm font-mono text-xs" />
                        </td>
                        <td className="p-1.5">
                          <Input type="number" step="0.01" min="0" value={t.base_cost} onChange={(e) => updateGlsTier(idx, "base_cost", e.target.value)} className="h-8 rounded-sm font-mono text-xs font-bold" />
                        </td>
                        <td className="p-1.5">
                          <Input type="number" step="0.01" min="0" value={t.extra_cost ?? 0} onChange={(e) => updateGlsTier(idx, "extra_cost", e.target.value)} className="h-8 rounded-sm font-mono text-xs" />
                        </td>
                        <td className="p-1.5 text-center">
                          <button type="button" onClick={() => removeGlsTier(idx)} className="text-slate-400 hover:text-red-600 p-1">
                            <Trash size={14} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="lg:col-span-5 space-y-3 bg-slate-50 border border-slate-200 rounded-sm p-3.5">
                <div className="label-caps text-orange-700">Parametri & Supplementi Contrattuali</div>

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
                    <div className="text-[10px] text-slate-500 mt-0.5">250 = /4000 · 300 = /3333</div>
                  </div>
                  <div>
                    <Label className="label-caps text-[10px]">Eccedenza oltre max kg (€/kg)</Label>
                    <Input
                      type="number"
                      step="0.01"
                      min="0"
                      value={glsCardDraft.over_max_per_kg ?? 0}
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
                      value={glsCardDraft.fuel_percent ?? 0}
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
                      value={glsCardDraft.islands_surcharge ?? 0}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, islands_surcharge: parseFloat(e.target.value) || 0 })}
                      className="mt-1 h-8 rounded-sm bg-white font-mono text-xs"
                    />
                  </div>
                  <div className="col-span-2">
                    <Label className="label-caps text-[10px]">Eccezione Sardegna 1ª Fascia 0-5 kg (€, lascia vuoto se standard)</Label>
                    <Input
                      type="number"
                      step="0.1"
                      min="0"
                      placeholder=""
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
                      value={glsCardDraft.cod_fixed ?? 0}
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
                  <div className="col-span-2">
                    <Label className="label-caps text-[10px]">Costo Ritiro a Domicilio (€, 0 se incluso)</Label>
                    <Input
                      type="number"
                      step="0.5"
                      min="0"
                      value={glsCardDraft.pickup_fixed ?? 0}
                      onChange={(e) => setGlsCardDraft({ ...glsCardDraft, pickup_fixed: parseFloat(e.target.value) || 0 })}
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
    </div>
  );
}
