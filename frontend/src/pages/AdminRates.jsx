import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import {
  Percent,
  Plus,
  PencilSimple,
  Trash,
  Scales,
  Package,
  Warning,
} from "@phosphor-icons/react";

const ALL_CARRIER_IDS = ["brt", "gls", "dhl", "ups", "tnt", "poste"];

const CARRIER_LABELS = {
  brt: "BRT / DPD",
  gls: "GLS Italy",
  dhl: "DHL Express",
  ups: "UPS",
  tnt: "FedEx",
  poste: "Poste Italiane",
};

const AREA_META = [
  { key: "domestic", label: "Italia (NAZ)" },
  { key: "europe", label: "Europa (UE / Extra-UE)" },
  { key: "world", label: "Mondo (INT)" },
];

const emptyRule = (val = 20, surch = 0) => ({
  mode: "flat",
  flat: val,
  domestic: val,
  europe: val,
  world: val,
  surcharge_percent: surch,
});

function buildDefaultMarkups(val = 20, surch = 0) {
  const out = {};
  ALL_CARRIER_IDS.forEach((cid) => {
    out[cid] = emptyRule(val, surch);
  });
  return out;
}

function emptyAreaBands() {
  return {
    domestic: { bands: [], extra_kg_price: 0 },
    europe: { bands: [], extra_kg_price: 0 },
    world: { bands: [], extra_kg_price: 0 },
  };
}

function buildEmptyByCarrier() {
  const out = {};
  ALL_CARRIER_IDS.forEach((cid) => {
    out[cid] = emptyAreaBands();
  });
  return out;
}

function presetBandsForArea(areaKey) {
  if (areaKey === "domestic") {
    return {
      bands: [
        { min_weight: 0, max_weight: 3, price: 6.5 },
        { min_weight: 3, max_weight: 10, price: 8.0 },
        { min_weight: 10, max_weight: 20, price: 10.5 },
        { min_weight: 20, max_weight: 30, price: 13.5 },
      ],
      extra_kg_price: 0.45,
    };
  }
  if (areaKey === "europe") {
    return {
      bands: [
        { min_weight: 0, max_weight: 5, price: 16.0 },
        { min_weight: 5, max_weight: 10, price: 22.0 },
        { min_weight: 10, max_weight: 20, price: 32.0 },
      ],
      extra_kg_price: 1.5,
    };
  }
  return {
    bands: [
      { min_weight: 0, max_weight: 2, price: 29.0 },
      { min_weight: 2, max_weight: 5, price: 42.0 },
      { min_weight: 5, max_weight: 10, price: 65.0 },
    ],
    extra_kg_price: 5.0,
  };
}

function getCarrierActiveAreas(cid, carrierRoutesMap) {
  const rt = carrierRoutesMap?.[cid];
  if (!rt || typeof rt !== "object") {
    if (cid === "gls") return { domestic: true, europe: false, world: false };
    if (cid === "brt") return { domestic: true, europe: true, world: false };
    return { domestic: true, europe: true, world: true };
  }
  return {
    domestic: !!rt.domestic,
    europe: !!(rt.europe_export || rt.europe_import || rt.europe_cross),
    world: !!(rt.world_export || rt.world_import || rt.world_cross),
  };
}

export default function AdminRates() {
  const { user } = useAuth();
  const [tables, setTables] = useState([]);
  const [enabledCarriers, setEnabledCarriers] = useState([]);
  const [carrierRoutes, setCarrierRoutes] = useState({});
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(null);

  // Campi comuni
  const [name, setName] = useState("");
  const [pricingMode, setPricingMode] = useState("markup"); // markup | weight_bands
  const [carrierScope, setCarrierScope] = useState("unified"); // unified | per_carrier
  const [volumetricDivisor, setVolumetricDivisor] = useState(5000);

  // Policy Fuel e Altri Supplementi (usate per listini a fascia peso)
  const [fuelPolicy, setFuelPolicy] = useState({ apply: false, markup_percent: 0 });
  const [otherSurchargesPolicy, setOtherSurchargesPolicy] = useState({ apply: true, markup_percent: 0 });

  // Ricarico % (modalità markup e riserva per pesi fuori fascia)
  const [markups, setMarkups] = useState(buildDefaultMarkups(20, 0));
  const [bulkPct, setBulkPct] = useState("20");
  const [bulkSurchPct, setBulkSurchPct] = useState("0");

  // Fasce peso
  const [weightUnified, setWeightUnified] = useState(emptyAreaBands());
  const [weightByCarrier, setWeightByCarrier] = useState(buildEmptyByCarrier());
  const [activeAreaTab, setActiveAreaTab] = useState("domestic");
  const [activeCarrierTab, setActiveCarrierTab] = useState("brt");

  const load = async () => {
    try {
      const r = await api.get("/admin/rate-tables");
      setTables(r.data || []);
    } catch {}
    if (user?.role === "reseller_admin") {
      try {
        const rc = await api.get("/reseller/carriers");
        const catalog = rc.data?.catalog || [];
        const policies = rc.data?.policies || {};
        setCarrierRoutes(rc.data?.carrier_routes || {});
        const activeList = catalog
          .filter((c) => (policies[c.id] || "admin_only") !== "disabled")
          .map((c) => ({ carrier_id: c.id, name: c.name }));
        setEnabledCarriers(activeList);
      } catch {
        setEnabledCarriers(ALL_CARRIER_IDS.map((cid) => ({ carrier_id: cid, name: CARRIER_LABELS[cid] })));
      }
    } else {
      setCarrierRoutes(user?.carrier_routes || {});
      setEnabledCarriers(ALL_CARRIER_IDS.map((cid) => ({ carrier_id: cid, name: CARRIER_LABELS[cid] })));
    }
  };

  useEffect(() => {
    load();
  }, [user]);

  const visibleCarrierIds = enabledCarriers.length > 0
    ? enabledCarriers.map((c) => c.carrier_id)
    : ALL_CARRIER_IDS;

  const startNew = () => {
    setEditing(null);
    setName("");
    setPricingMode("markup");
    setCarrierScope("unified");
    setVolumetricDivisor(5000);
    setFuelPolicy({ apply: false, markup_percent: 0 });
    setOtherSurchargesPolicy({ apply: true, markup_percent: 0 });
    setMarkups(buildDefaultMarkups(20, 0));
    setWeightUnified(emptyAreaBands());
    setWeightByCarrier(buildEmptyByCarrier());
    setActiveAreaTab("domestic");
    setActiveCarrierTab(visibleCarrierIds[0] || "brt");
    setBulkPct("20");
    setBulkSurchPct("0");
    setOpen(true);
  };

  const startEdit = (t) => {
    setEditing(t);
    setName(t.name || "");
    setPricingMode(t.pricing_mode === "weight_bands" ? "weight_bands" : "markup");
    setCarrierScope(t.carrier_scope === "per_carrier" ? "per_carrier" : "unified");
    setVolumetricDivisor(
      t.volumetric_divisor !== undefined && t.volumetric_divisor !== null
        ? Number(t.volumetric_divisor)
        : 5000
    );
    setFuelPolicy({
      apply: !!t.fuel_policy?.apply,
      markup_percent: Number(t.fuel_policy?.markup_percent || 0),
    });
    setOtherSurchargesPolicy({
      apply: t.other_surcharges_policy ? !!t.other_surcharges_policy.apply : true,
      markup_percent: Number(t.other_surcharges_policy?.markup_percent || 0),
    });

    const base = buildDefaultMarkups(20, 0);
    const existing = t.carrier_markups || {};
    ALL_CARRIER_IDS.forEach((cid) => {
      if (existing[cid]) {
        const areas = getCarrierActiveAreas(cid, carrierRoutes);
        const areaCount = (areas.domestic ? 1 : 0) + (areas.europe ? 1 : 0) + (areas.world ? 1 : 0);
        base[cid] = {
          ...emptyRule(20, 0),
          ...existing[cid],
          mode: areaCount <= 1 ? "flat" : (existing[cid].mode || "flat"),
        };
      }
    });
    setMarkups(base);

    const wUni = emptyAreaBands();
    AREA_META.forEach(({ key }) => {
      const src = t.weight_bands_unified?.[key];
      if (src) {
        wUni[key] = {
          bands: (src.bands || []).map((b) => ({
            min_weight: Number(b.min_weight || 0),
            max_weight: Number(b.max_weight || 0),
            price: Number(b.price || 0),
          })),
          extra_kg_price: Number(src.extra_kg_price || 0),
        };
      }
    });
    setWeightUnified(wUni);

    const wByC = buildEmptyByCarrier();
    ALL_CARRIER_IDS.forEach((cid) => {
      AREA_META.forEach(({ key }) => {
        const src = t.weight_bands_by_carrier?.[cid]?.[key];
        if (src) {
          wByC[cid][key] = {
            bands: (src.bands || []).map((b) => ({
              min_weight: Number(b.min_weight || 0),
              max_weight: Number(b.max_weight || 0),
              price: Number(b.price || 0),
            })),
            extra_kg_price: Number(src.extra_kg_price || 0),
          };
        }
      });
    });
    setWeightByCarrier(wByC);

    setActiveAreaTab("domestic");
    setActiveCarrierTab(visibleCarrierIds[0] || "brt");
    setOpen(true);
  };

  const updateRule = (cid, patch) => {
    setMarkups((prev) => ({
      ...prev,
      [cid]: { ...prev[cid], ...patch },
    }));
  };

  const applyAllFlat = () => {
    const val = Math.max(0, parseFloat(bulkPct) || 0);
    const surch = Math.max(0, parseFloat(bulkSurchPct) || 0);
    setMarkups(buildDefaultMarkups(val, surch));
    toast.success(`Applicato Nolo +${val}% e Supplementi +${surch}% a tutti i corrieri`);
  };

  // Helpers modifica fasce peso (unico o per corriere)
  const getCurrentAreaConfig = () => {
    if (carrierScope === "per_carrier") {
      return weightByCarrier[activeCarrierTab]?.[activeAreaTab] || { bands: [], extra_kg_price: 0 };
    }
    return weightUnified[activeAreaTab] || { bands: [], extra_kg_price: 0 };
  };

  const setCurrentAreaConfig = (updater) => {
    if (carrierScope === "per_carrier") {
      setWeightByCarrier((prev) => {
        const curC = prev[activeCarrierTab] || emptyAreaBands();
        const curA = curC[activeAreaTab] || { bands: [], extra_kg_price: 0 };
        const nextA = typeof updater === "function" ? updater(curA) : updater;
        return {
          ...prev,
          [activeCarrierTab]: { ...curC, [activeAreaTab]: nextA },
        };
      });
    } else {
      setWeightUnified((prev) => {
        const curA = prev[activeAreaTab] || { bands: [], extra_kg_price: 0 };
        const nextA = typeof updater === "function" ? updater(curA) : updater;
        return { ...prev, [activeAreaTab]: nextA };
      });
    }
  };

  const addWeightBand = () => {
    setCurrentAreaConfig((cur) => {
      const last = cur.bands[cur.bands.length - 1];
      const nextMin = last ? Number(last.max_weight || 0) : 0;
      const nextMax = last ? nextMin + 10 : 10;
      const nextPrice = last ? Math.round((Number(last.price || 8) + 2.5) * 100) / 100 : 8.0;
      return {
        ...cur,
        bands: [...cur.bands, { min_weight: nextMin, max_weight: nextMax, price: nextPrice }],
      };
    });
  };

  const updateWeightBand = (idx, field, val) => {
    const num = Math.max(0, parseFloat(val) || 0);
    setCurrentAreaConfig((cur) => ({
      ...cur,
      bands: cur.bands.map((b, i) => (i === idx ? { ...b, [field]: num } : b)),
    }));
  };

  const removeWeightBand = (idx) => {
    setCurrentAreaConfig((cur) => ({
      ...cur,
      bands: cur.bands.filter((_, i) => i !== idx),
    }));
  };

  const loadPresetBands = () => {
    setCurrentAreaConfig(presetBandsForArea(activeAreaTab));
    toast.success("Fasce di esempio caricate: modifica liberamente pesi e prezzi");
  };

  const save = async () => {
    if (!name.trim()) {
      toast.error("Inserisci il nome del listino");
      return;
    }
    try {
      const cleanMarkups = { ...markups };
      ALL_CARRIER_IDS.forEach((cid) => {
        const areas = getCarrierActiveAreas(cid, carrierRoutes);
        const areaCount = (areas.domestic ? 1 : 0) + (areas.europe ? 1 : 0) + (areas.world ? 1 : 0);
        if (areaCount <= 1 && cleanMarkups[cid]) {
          cleanMarkups[cid] = { ...cleanMarkups[cid], mode: "flat" };
        }
      });

      const payload = {
        name: name.trim(),
        pricing_mode: pricingMode,
        carrier_scope: carrierScope,
        volumetric_divisor: Math.max(0, parseInt(volumetricDivisor, 10) || 0),
        carrier_markups: cleanMarkups,
        weight_bands_unified: weightUnified,
        weight_bands_by_carrier: weightByCarrier,
        fuel_policy: {
          apply: !!fuelPolicy.apply,
          markup_percent: Math.max(0, parseFloat(fuelPolicy.markup_percent) || 0),
        },
        other_surcharges_policy: {
          apply: !!otherSurchargesPolicy.apply,
          markup_percent: Math.max(0, parseFloat(otherSurchargesPolicy.markup_percent) || 0),
        },
      };

      if (editing) {
        await api.put(`/admin/rate-tables/${editing.id}`, payload);
      } else {
        await api.post("/admin/rate-tables", payload);
      }
      toast.success("Listino salvato");
      setOpen(false);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio");
    }
  };

  const remove = async (id) => {
    if (!window.confirm("Eliminare questo listino?")) return;
    try {
      await api.delete(`/admin/rate-tables/${id}`);
      toast.success("Listino eliminato");
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Impossibile eliminare il listino");
    }
  };

  const formatRuleBadge = (r, cid) => {
    const areas = getCarrierActiveAreas(cid, carrierRoutes);
    const areaCount = (areas.domestic ? 1 : 0) + (areas.europe ? 1 : 0) + (areas.world ? 1 : 0);
    const isSingleArea = areaCount <= 1;

    if (!r) return `Nolo +20% · Suppl +0%`;
    const surch = Number(r.surcharge_percent || 0);
    if (isSingleArea || r.mode !== "area") {
      return `Nolo +${r.flat}% · Suppl +${surch}%`;
    }
    const parts = [];
    if (areas.domestic) parts.push(`IT +${r.domestic}%`);
    if (areas.europe) parts.push(`UE +${r.europe}%`);
    if (areas.world) parts.push(`Mondo +${r.world}%`);
    return `Nolo ${parts.join(" · ")} · Suppl +${surch}%`;
  };

  const formatAreaBandsSummary = (areaObj) => {
    const bands = areaObj?.bands || [];
    if (bands.length === 0) return "Usa ricarico % di riserva";
    const first = bands[0];
    const last = bands[bands.length - 1];
    const extra = Number(areaObj?.extra_kg_price || 0);
    return `${bands.length} fasce (fino a ${last.max_weight} kg · da € ${Number(first.price).toFixed(2)})${extra > 0 ? ` + € ${extra.toFixed(2)}/kg` : ""}`;
  };

  const activeCarrierAreas = carrierScope === "per_carrier"
    ? getCarrierActiveAreas(activeCarrierTab, carrierRoutes)
    : { domestic: true, europe: true, world: true };

  const curAreaCfg = getCurrentAreaConfig();

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <div className="label-caps text-orange-600 mb-1 flex items-center gap-2">
            <Percent size={14} weight="fill" /> Listini &amp; Marginalità Clienti
          </div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Listini Sub-Clienti
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Crea profili a <b>Ricarico % sui costi</b> oppure a <b>Fascia Peso fissa (€)</b> (unico o per corriere), con divisore volumetrico e gestione separata di Fuel e supplementi.
          </p>
        </div>
        <Button onClick={startNew} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-11">
          <Plus size={16} className="mr-2" /> Nuovo Listino
        </Button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {tables.map((t) => {
          const isWeight = t.pricing_mode === "weight_bands";
          const divVal = t.volumetric_divisor !== undefined && t.volumetric_divisor !== null ? Number(t.volumetric_divisor) : 5000;
          const fp = t.fuel_policy || { apply: false, markup_percent: 0 };
          const op = t.other_surcharges_policy || { apply: true, markup_percent: 0 };

          return (
            <div key={t.id} className="bg-white border border-slate-200 rounded-sm p-5 space-y-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <h2 className="text-xl font-bold text-slate-900" style={{ fontFamily: "Chivo" }}>{t.name}</h2>
                    {isWeight ? (
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-emerald-100 text-emerald-800 border border-emerald-200">
                        Fascia Peso · {t.carrier_scope === "per_carrier" ? "Per Corriere" : "Unico"}
                      </span>
                    ) : (
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-slate-100 text-slate-700 border border-slate-200">
                        Ricarico %
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-400 mt-0.5">
                    Creato il {t.created_at?.slice(0, 10)}
                    {isWeight && (
                      <>
                        {" · "}
                        <span className="text-slate-600 font-medium">
                          {divVal > 0 ? `Volumetrico /${divVal}` : "Solo peso reale"}
                        </span>
                      </>
                    )}
                  </div>
                </div>
                <div className="flex gap-1.5">
                  <Button size="sm" variant="outline" onClick={() => startEdit(t)} className="rounded-sm h-8">
                    <PencilSimple size={14} className="mr-1" /> Modifica
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => remove(t.id)} className="rounded-sm h-8 text-red-600 hover:text-red-700">
                    <Trash size={14} />
                  </Button>
                </div>
              </div>

              {isWeight ? (
                <div className="border-t border-slate-100 pt-3 space-y-2.5 text-xs">
                  <div className="flex flex-wrap gap-1.5">
                    <span className={`px-2 py-0.5 rounded-sm border font-semibold ${
                      fp.apply ? "bg-amber-50 text-amber-800 border-amber-200" : "bg-slate-50 text-slate-600 border-slate-200"
                    }`}>
                      Fuel: {fp.apply ? `Addebitato (+${fp.markup_percent}%)` : "Incluso / Non applicato"}
                    </span>
                    <span className={`px-2 py-0.5 rounded-sm border font-semibold ${
                      op.apply ? "bg-orange-50 text-orange-800 border-orange-200" : "bg-slate-50 text-slate-600 border-slate-200"
                    }`}>
                      Altri Suppl.: {op.apply ? `Addebitati (+${op.markup_percent}%)` : "Non applicati"}
                    </span>
                  </div>

                  {t.carrier_scope === "per_carrier" ? (
                    <div className="space-y-1.5">
                      {visibleCarrierIds.map((cid) => {
                        const cMap = t.weight_bands_by_carrier?.[cid] || {};
                        const totalBands = AREA_META.reduce((acc, a) => acc + (cMap[a.key]?.bands?.length || 0), 0);
                        return (
                          <div key={cid} className="flex items-center justify-between py-1 border-b border-slate-50 last:border-0 gap-2">
                            <span className="font-semibold text-slate-800">{CARRIER_LABELS[cid] || cid.toUpperCase()}</span>
                            <span className="font-mono text-[11px] font-bold text-emerald-800 bg-emerald-50 px-2 py-0.5 rounded-sm">
                              {totalBands > 0 ? `${totalBands} fasce configurate` : "Usa ricarico % riserva"}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="space-y-1.5">
                      {AREA_META.map(({ key, label }) => (
                        <div key={key} className="flex items-center justify-between py-1 border-b border-slate-50 last:border-0 gap-2">
                          <span className="font-semibold text-slate-800">{label}</span>
                          <span className="font-mono text-[11px] font-bold text-emerald-800 bg-emerald-50 px-2 py-0.5 rounded-sm text-right">
                            {formatAreaBandsSummary(t.weight_bands_unified?.[key])}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <div className="border-t border-slate-100 pt-3 space-y-2 text-xs">
                  {visibleCarrierIds.map((cid) => (
                    <div key={cid} className="flex items-center justify-between py-1 border-b border-slate-50 last:border-0 gap-2">
                      <span className="font-semibold text-slate-800">{CARRIER_LABELS[cid] || cid.toUpperCase()}</span>
                      <span className="font-mono font-bold text-orange-700 bg-orange-50 px-2 py-0.5 rounded-sm text-right">
                        {formatRuleBadge(t.carrier_markups?.[cid], cid)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
        {tables.length === 0 && (
          <div className="col-span-full bg-white border border-slate-200 rounded-sm p-10 text-center text-slate-500 text-sm">
            Nessun listino configurato. Clicca su <b>Nuovo Listino</b> per crearne uno.
          </div>
        )}
      </div>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              {editing ? "Modifica Listino Sub-Clienti" : "Nuovo Listino Sub-Clienti"}
            </DialogTitle>
          </DialogHeader>

          <div className="space-y-5 text-sm">
            <div>
              <Label className="label-caps">Nome Listino (es. Listino Standard, E-commerce 0-10kg, Cliente Top)*</Label>
              <Input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="es. Listino Fascia Peso Italia"
                className="mt-1 rounded-sm h-10"
              />
            </div>

            {/* Selettore Modalità di Pricing */}
            <div className="space-y-2">
              <Label className="label-caps">Logica di Calcolo Prezzo</Label>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <button
                  type="button"
                  onClick={() => setPricingMode("markup")}
                  className={`text-left p-3 rounded-sm border-2 transition-all ${
                    pricingMode === "markup"
                      ? "border-orange-500 bg-orange-50/50"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-center gap-2 font-bold text-slate-900 text-xs">
                    <Percent size={16} weight="fill" className="text-orange-600" />
                    Ricarico % sui Costi
                  </div>
                  <div className="text-[11px] text-slate-500 mt-1">
                    Applica una marginalità percentuale sul nolo e sui supplementi del corriere.
                  </div>
                </button>

                <button
                  type="button"
                  onClick={() => setPricingMode("weight_bands")}
                  className={`text-left p-3 rounded-sm border-2 transition-all ${
                    pricingMode === "weight_bands"
                      ? "border-emerald-600 bg-emerald-50/50"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-center gap-2 font-bold text-slate-900 text-xs">
                    <Scales size={16} weight="fill" className="text-emerald-700" />
                    Prezzo Fisso a Fascia Peso (€)
                  </div>
                  <div className="text-[11px] text-slate-500 mt-1">
                    Scaglioni di peso (es. 0-10 kg = € 8) con divisore volumetrico personalizzato.
                  </div>
                </button>

                <div className="text-left p-3 rounded-sm border border-dashed border-slate-300 bg-slate-50/70 opacity-75">
                  <div className="flex items-center justify-between gap-1">
                    <span className="flex items-center gap-1.5 font-bold text-slate-700 text-xs">
                      <Package size={15} />
                      Listino a Collo (€)
                    </span>
                    <span className="text-[9px] font-bold uppercase bg-slate-200 text-slate-600 px-1.5 py-0.5 rounded-sm">
                      Prossimamente
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-500 mt-1">
                    Motore già predisposto per tariffe a numero colli (es. 1 collo € 3, 2 colli € 5).
                  </div>
                </div>
              </div>
            </div>

            {/* ===== MODALITÀ FASCIA PESO ===== */}
            {pricingMode === "weight_bands" && (
              <div className="space-y-4">
                {/* Impostazioni strutturali: Unico/Per corriere + Divisore Volumetrico */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 bg-slate-50 border border-slate-200 rounded-sm p-3.5">
                  <div>
                    <Label className="label-caps text-[11px]">Applicazione ai Corrieri</Label>
                    <Select
                      value={carrierScope}
                      onValueChange={(v) => {
                        setCarrierScope(v);
                        setActiveAreaTab("domestic");
                      }}
                    >
                      <SelectTrigger className="mt-1 h-9 rounded-sm bg-white text-xs font-semibold">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="unified">Listino Unico (valido per tutti i corrieri abilitati)</SelectItem>
                        <SelectItem value="per_carrier">Listino Differenziato per singolo Corriere</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  <div>
                    <Label className="label-caps text-[11px]">Divisore Peso Volumetrico (cm³ / div)</Label>
                    <div className="flex items-center gap-2 mt-1">
                      <Select
                        value={
                          [5000, 4000, 3000, 0].includes(Number(volumetricDivisor))
                            ? String(volumetricDivisor)
                            : "custom"
                        }
                        onValueChange={(v) => {
                          if (v !== "custom") setVolumetricDivisor(Number(v));
                        }}
                      >
                        <SelectTrigger className="h-9 rounded-sm bg-white text-xs font-semibold flex-1">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="5000">5000 — Standard Express (200 kg/m³)</SelectItem>
                          <SelectItem value="4000">4000 — Gomma / Nazionale (250 kg/m³)</SelectItem>
                          <SelectItem value="3000">3000 — Voluminoso (333 kg/m³)</SelectItem>
                          <SelectItem value="0">0 — Solo peso reale (ignora volume)</SelectItem>
                          <SelectItem value="custom">Personalizzato…</SelectItem>
                        </SelectContent>
                      </Select>
                      <Input
                        type="number"
                        min="0"
                        step="100"
                        value={volumetricDivisor}
                        onChange={(e) => setVolumetricDivisor(Math.max(0, parseInt(e.target.value, 10) || 0))}
                        className="w-24 h-9 rounded-sm bg-white font-mono text-right text-xs"
                        title="Divisore volumetrico (0 = solo peso reale)"
                      />
                    </div>
                  </div>
                </div>

                {/* Policy Fuel vs Altri Supplementi */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="border border-slate-200 rounded-sm p-3.5 bg-white space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-xs text-slate-900">Carburante (Fuel Surcharge)</span>
                      <label className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-700 cursor-pointer select-none">
                        <input
                          type="checkbox"
                          checked={!fuelPolicy.apply}
                          onChange={(e) =>
                            setFuelPolicy((p) => ({ ...p, apply: !e.target.checked }))
                          }
                          className="rounded-sm"
                        />
                        Non applicare il costo
                      </label>
                    </div>
                    {fuelPolicy.apply ? (
                      <div className="flex items-center gap-2 text-xs">
                        <span className="text-slate-600">Addebita al cliente con ricarico:</span>
                        <Input
                          type="number"
                          min="0"
                          step="0.5"
                          value={fuelPolicy.markup_percent}
                          onChange={(e) =>
                            setFuelPolicy((p) => ({ ...p, markup_percent: Math.max(0, parseFloat(e.target.value) || 0) }))
                          }
                          className="w-20 h-8 rounded-sm font-mono text-right text-xs"
                        />
                        <span className="font-bold text-slate-600">%</span>
                      </div>
                    ) : (
                      <div className="text-[11px] text-slate-500">
                        Il supplemento carburante del corriere è incluso nella fascia peso (non sommato al prezzo cliente).
                      </div>
                    )}
                  </div>

                  <div className="border border-slate-200 rounded-sm p-3.5 bg-white space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-xs text-slate-900">Altri Supplementi (COD, Assic., Sabato, ecc.)</span>
                      <label className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-700 cursor-pointer select-none">
                        <input
                          type="checkbox"
                          checked={!otherSurchargesPolicy.apply}
                          onChange={(e) =>
                            setOtherSurchargesPolicy((p) => ({ ...p, apply: !e.target.checked }))
                          }
                          className="rounded-sm"
                        />
                        Non applicare il costo
                      </label>
                    </div>
                    {otherSurchargesPolicy.apply ? (
                      <div className="flex items-center gap-2 text-xs">
                        <span className="text-slate-600">Addebita al cliente con ricarico:</span>
                        <Input
                          type="number"
                          min="0"
                          step="0.5"
                          value={otherSurchargesPolicy.markup_percent}
                          onChange={(e) =>
                            setOtherSurchargesPolicy((p) => ({ ...p, markup_percent: Math.max(0, parseFloat(e.target.value) || 0) }))
                          }
                          className="w-20 h-8 rounded-sm font-mono text-right text-xs"
                        />
                        <span className="font-bold text-slate-600">%</span>
                      </div>
                    ) : (
                      <div className="text-[11px] text-amber-700">
                        Attenzione: i servizi accessori (contrassegno, assicurazione, sabato, località disagiate) non verranno addebitati al sub-cliente.
                      </div>
                    )}
                  </div>
                </div>

                {/* Editor Griglia Fasce Peso */}
                <div className="border border-slate-200 rounded-sm p-4 bg-white space-y-3">
                  {carrierScope === "per_carrier" && (
                    <div className="flex items-center gap-1.5 flex-wrap pb-2 border-b border-slate-100">
                      <span className="label-caps text-[10px] mr-1">Corriere:</span>
                      {visibleCarrierIds.map((cid) => (
                        <button
                          key={cid}
                          type="button"
                          onClick={() => {
                            setActiveCarrierTab(cid);
                            const areas = getCarrierActiveAreas(cid, carrierRoutes);
                            if (!areas[activeAreaTab]) {
                              setActiveAreaTab(areas.domestic ? "domestic" : areas.europe ? "europe" : "world");
                            }
                          }}
                          className={`px-2.5 h-8 rounded-sm text-xs font-bold border transition-colors ${
                            activeCarrierTab === cid
                              ? "bg-slate-900 text-white border-slate-900"
                              : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                          }`}
                        >
                          {CARRIER_LABELS[cid] || cid.toUpperCase()}
                        </button>
                      ))}
                    </div>
                  )}

                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {AREA_META.filter(({ key }) => activeCarrierAreas[key]).map(({ key, label }) => {
                        const count = (
                          carrierScope === "per_carrier"
                            ? weightByCarrier[activeCarrierTab]?.[key]?.bands?.length
                            : weightUnified[key]?.bands?.length
                        ) || 0;
                        return (
                          <button
                            key={key}
                            type="button"
                            onClick={() => setActiveAreaTab(key)}
                            className={`px-3 h-8 rounded-sm text-xs font-semibold border transition-colors ${
                              activeAreaTab === key
                                ? "bg-emerald-700 text-white border-emerald-700"
                                : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                            }`}
                          >
                            {label} ({count})
                          </button>
                        );
                      })}
                    </div>
                    <div className="flex items-center gap-2">
                      <Button type="button" size="sm" variant="outline" onClick={loadPresetBands} className="h-8 rounded-sm text-xs">
                        Carica esempio
                      </Button>
                      <Button type="button" size="sm" onClick={addWeightBand} className="h-8 rounded-sm text-xs bg-slate-900 hover:bg-slate-800 text-white">
                        <Plus size={13} className="mr-1" /> Aggiungi fascia
                      </Button>
                    </div>
                  </div>

                  {curAreaCfg.bands.length === 0 ? (
                    <div className="bg-slate-50 border border-dashed border-slate-300 rounded-sm p-5 text-center text-xs text-slate-500">
                      Nessuna fascia peso configurata per quest&apos;area. Per le spedizioni in quest&apos;area verrà usato il <b>ricarico % di riserva</b>.
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs">
                        <thead className="bg-slate-50 border-y border-slate-200 text-left label-caps">
                          <tr>
                            <th className="px-3 py-2">Da (kg)</th>
                            <th className="px-3 py-2">Fino a (kg)</th>
                            <th className="px-3 py-2">Prezzo Cliente (€ IVA escl.)</th>
                            <th className="px-3 py-2 w-10"></th>
                          </tr>
                        </thead>
                        <tbody>
                          {curAreaCfg.bands.map((b, idx) => (
                            <tr key={idx} className="border-b border-slate-100">
                              <td className="px-3 py-1.5">
                                <Input
                                  type="number"
                                  min="0"
                                  step="0.5"
                                  value={b.min_weight}
                                  onChange={(e) => updateWeightBand(idx, "min_weight", e.target.value)}
                                  className="h-8 w-24 rounded-sm font-mono text-right text-xs"
                                />
                              </td>
                              <td className="px-3 py-1.5">
                                <Input
                                  type="number"
                                  min="0.1"
                                  step="0.5"
                                  value={b.max_weight}
                                  onChange={(e) => updateWeightBand(idx, "max_weight", e.target.value)}
                                  className="h-8 w-24 rounded-sm font-mono text-right text-xs"
                                />
                              </td>
                              <td className="px-3 py-1.5">
                                <div className="flex items-center gap-1">
                                  <span className="font-bold text-slate-500">€</span>
                                  <Input
                                    type="number"
                                    min="0"
                                    step="0.1"
                                    value={b.price}
                                    onChange={(e) => updateWeightBand(idx, "price", e.target.value)}
                                    className="h-8 w-28 rounded-sm font-mono text-right text-xs font-bold text-emerald-800"
                                  />
                                </div>
                              </td>
                              <td className="px-3 py-1.5 text-right">
                                <button
                                  type="button"
                                  onClick={() => removeWeightBand(idx)}
                                  className="text-slate-400 hover:text-red-600"
                                  title="Rimuovi fascia"
                                >
                                  <Trash size={15} />
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pt-2 border-t border-slate-100 text-xs">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-700">Oltre l&apos;ultima fascia (€ / kg aggiuntivo):</span>
                      <Input
                        type="number"
                        min="0"
                        step="0.05"
                        value={curAreaCfg.extra_kg_price ?? 0}
                        onChange={(e) => {
                          const v = Math.max(0, parseFloat(e.target.value) || 0);
                          setCurrentAreaConfig((cur) => ({ ...cur, extra_kg_price: v }));
                        }}
                        className="w-24 h-8 rounded-sm font-mono text-right text-xs"
                      />
                      <span className="text-slate-500">€/kg</span>
                    </div>
                    <span className="text-[11px] text-slate-500 flex items-center gap-1">
                      <Warning size={13} className="text-amber-600 shrink-0" />
                      Se 0, per pesi oltre l&apos;ultima fascia applica il ricarico % di riserva.
                    </span>
                  </div>
                </div>

                {/* Ricarico % di riserva compatto */}
                <details className="border border-slate-200 rounded-sm bg-slate-50/70 p-3">
                  <summary className="cursor-pointer text-xs font-bold text-slate-700 select-none">
                    Ricarico % di riserva (usato solo per aree/corrieri senza fasce o pesi fuori scala)
                  </summary>
                  <div className="mt-3 space-y-2">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span>Applica a tutti: Nolo</span>
                      <Input
                        type="number"
                        min="0"
                        step="0.5"
                        value={bulkPct}
                        onChange={(e) => setBulkPct(e.target.value)}
                        className="w-20 h-8 rounded-sm bg-white text-right font-mono text-xs"
                      />
                      <span>% · Suppl.</span>
                      <Input
                        type="number"
                        min="0"
                        step="0.5"
                        value={bulkSurchPct}
                        onChange={(e) => setBulkSurchPct(e.target.value)}
                        className="w-20 h-8 rounded-sm bg-white text-right font-mono text-xs"
                      />
                      <span>%</span>
                      <Button type="button" size="sm" variant="outline" onClick={applyAllFlat} className="h-8 rounded-sm text-xs">
                        Applica
                      </Button>
                    </div>
                  </div>
                </details>
              </div>
            )}

            {/* ===== MODALITÀ RICARICO % (esistente) ===== */}
            {pricingMode === "markup" && (
              <>
                <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs text-slate-700">
                    <b>Impostazione rapida globale:</b>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs text-slate-600">Nolo:</span>
                    <Input
                      type="number"
                      min="0"
                      step="0.5"
                      value={bulkPct}
                      onChange={(e) => setBulkPct(e.target.value)}
                      className="w-20 h-9 rounded-sm bg-white text-right font-mono"
                    />
                    <span className="text-xs font-bold">%</span>
                    <span className="text-xs text-slate-600 ml-1">Supplementi:</span>
                    <Input
                      type="number"
                      min="0"
                      step="0.5"
                      value={bulkSurchPct}
                      onChange={(e) => setBulkSurchPct(e.target.value)}
                      className="w-20 h-9 rounded-sm bg-white text-right font-mono"
                    />
                    <span className="text-xs font-bold">%</span>
                    <Button type="button" size="sm" variant="outline" onClick={applyAllFlat} className="h-9 rounded-sm">
                      Applica a tutti
                    </Button>
                  </div>
                </div>

                <div className="space-y-3">
                  {visibleCarrierIds.map((cid) => {
                    const areas = getCarrierActiveAreas(cid, carrierRoutes);
                    const areaCount = (areas.domestic ? 1 : 0) + (areas.europe ? 1 : 0) + (areas.world ? 1 : 0);
                    const isSingleArea = areaCount <= 1;
                    const rule = markups[cid] || emptyRule(20, 0);

                    return (
                      <div key={cid} className="border border-slate-200 rounded-sm p-3.5 bg-white space-y-3">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="font-bold text-slate-900">{CARRIER_LABELS[cid] || cid.toUpperCase()}</span>
                            <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-sm bg-slate-100 text-slate-600">
                              {[
                                areas.domestic && "Italia",
                                areas.europe && "Europa",
                                areas.world && "Mondo",
                              ].filter(Boolean).join(" · ") || "Italia"}
                            </span>
                          </div>
                          {!isSingleArea && (
                            <Select
                              value={rule.mode}
                              onValueChange={(m) => updateRule(cid, { mode: m })}
                            >
                              <SelectTrigger className="w-60 h-8 rounded-sm text-xs">
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="flat">Nolo: Margine unico (tutte le aree)</SelectItem>
                                <SelectItem value="area">Nolo: Differenziato per Area Attiva</SelectItem>
                              </SelectContent>
                            </Select>
                          )}
                        </div>

                        <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
                          <div className="md:col-span-8">
                            {isSingleArea || rule.mode === "flat" ? (
                              <div className="flex items-center gap-2 max-w-xs">
                                <Label className="label-caps text-[11px] shrink-0">
                                  Margine Nolo Base %:
                                </Label>
                                <Input
                                  type="number"
                                  min="0"
                                  step="0.5"
                                  value={rule.flat}
                                  onChange={(e) => {
                                    const v = Math.max(0, parseFloat(e.target.value) || 0);
                                    updateRule(cid, { mode: "flat", flat: v, domestic: v, europe: v, world: v });
                                  }}
                                  className="h-9 rounded-sm font-mono text-right"
                                />
                                <span className="text-xs font-bold text-slate-500">%</span>
                              </div>
                            ) : (
                              <div className="flex flex-wrap gap-2">
                                {areas.domestic && (
                                  <div>
                                    <Label className="label-caps text-[10px]">Nolo Italia %</Label>
                                    <Input
                                      type="number"
                                      min="0"
                                      step="0.5"
                                      value={rule.domestic}
                                      onChange={(e) => updateRule(cid, { domestic: Math.max(0, parseFloat(e.target.value) || 0) })}
                                      className="mt-1 h-9 w-24 rounded-sm font-mono text-right"
                                    />
                                  </div>
                                )}
                                {areas.europe && (
                                  <div>
                                    <Label className="label-caps text-[10px]">Nolo Europa %</Label>
                                    <Input
                                      type="number"
                                      min="0"
                                      step="0.5"
                                      value={rule.europe}
                                      onChange={(e) => updateRule(cid, { europe: Math.max(0, parseFloat(e.target.value) || 0) })}
                                      className="mt-1 h-9 w-24 rounded-sm font-mono text-right"
                                    />
                                  </div>
                                )}
                                {areas.world && (
                                  <div>
                                    <Label className="label-caps text-[10px]">Nolo Mondo %</Label>
                                    <Input
                                      type="number"
                                      min="0"
                                      step="0.5"
                                      value={rule.world}
                                      onChange={(e) => updateRule(cid, { world: Math.max(0, parseFloat(e.target.value) || 0) })}
                                      className="mt-1 h-9 w-24 rounded-sm font-mono text-right"
                                    />
                                  </div>
                                )}
                              </div>
                            )}
                          </div>

                          <div className="md:col-span-4 bg-slate-50 border border-slate-200 rounded-sm p-2">
                            <Label className="label-caps text-[10px] text-orange-700">Margine Supplementi % (Unico)</Label>
                            <div className="flex items-center gap-1 mt-1">
                              <Input
                                type="number"
                                min="0"
                                step="0.5"
                                value={rule.surcharge_percent ?? 0}
                                onChange={(e) => updateRule(cid, { surcharge_percent: Math.max(0, parseFloat(e.target.value) || 0) })}
                                className="h-8 rounded-sm font-mono text-right bg-white text-xs"
                              />
                              <span className="text-xs font-bold text-slate-600">%</span>
                            </div>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </>
            )}

            <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
              <Button variant="outline" onClick={() => setOpen(false)} className="rounded-sm">Annulla</Button>
              <Button onClick={save} className="bg-orange-600 hover:bg-orange-700 rounded-sm">Salva Listino</Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
