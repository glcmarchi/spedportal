import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import { Percent, Plus, PencilSimple, Trash } from "@phosphor-icons/react";

const ALL_CARRIER_IDS = ["brt", "gls", "dhl", "ups", "tnt", "poste"];

const CARRIER_LABELS = {
  brt: "BRT / DPD",
  gls: "GLS Italy",
  dhl: "DHL Express",
  ups: "UPS",
  tnt: "FedEx",
  poste: "Poste Italiane",
};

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
  const [name, setName] = useState("");
  const [markups, setMarkups] = useState(buildDefaultMarkups(20, 0));
  const [bulkPct, setBulkPct] = useState("20");
  const [bulkSurchPct, setBulkSurchPct] = useState("0");

  const load = async () => {
    try {
      const r = await api.get("/admin/rate-tables");
      setTables(r.data);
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
    setMarkups(buildDefaultMarkups(20, 0));
    setBulkPct("20");
    setBulkSurchPct("0");
    setOpen(true);
  };

  const startEdit = (t) => {
    setEditing(t);
    setName(t.name || "");
    const base = buildDefaultMarkups(20, 0);
    const existing = t.carrier_markups || {};
    ALL_CARRIER_IDS.forEach((cid) => {
      if (existing[cid]) {
        const areas = getCarrierActiveAreas(cid, carrierRoutes);
        const areaCount = (areas.domestic ? 1 : 0) + (areas.europe ? 1 : 0) + (areas.world ? 1 : 0);
        const isSingleArea = areaCount <= 1;
        base[cid] = {
          ...emptyRule(20, 0),
          ...existing[cid],
          mode: isSingleArea ? "flat" : (existing[cid].mode || "flat"),
        };
      }
    });
    setMarkups(base);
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

  const save = async () => {
    if (!name.trim()) {
      toast.error("Inserisci il nome del profilo margini");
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
      const payload = { name: name.trim(), carrier_markups: cleanMarkups };
      if (editing) {
        await api.put(`/admin/rate-tables/${editing.id}`, payload);
      } else {
        await api.post("/admin/rate-tables", payload);
      }
      toast.success("Profilo margini salvato");
      setOpen(false);
      load();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio");
    }
  };

  const remove = async (id) => {
    if (!window.confirm("Eliminare questo profilo margini?")) return;
    await api.delete(`/admin/rate-tables/${id}`);
    toast.success("Profilo eliminato");
    load();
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

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <div className="label-caps text-orange-600 mb-1 flex items-center gap-2">
            <Percent size={14} weight="fill" /> Marginalità Clienti
          </div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Profili Margini Corrieri
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Configura separatamente il margine sul <b>Nolo Base</b> (solo sulle aree abilitate per ciascun corriere) e il margine unico sui <b>Supplementi</b>.
          </p>
        </div>
        <Button onClick={startNew} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-11">
          <Plus size={16} className="mr-2" /> Nuovo Profilo Margini
        </Button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {tables.map((t) => (
          <div key={t.id} className="bg-white border border-slate-200 rounded-sm p-5 space-y-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-xl font-bold text-slate-900" style={{ fontFamily: "Chivo" }}>{t.name}</h2>
                <div className="text-xs text-slate-400">Creato il {t.created_at?.slice(0, 10)}</div>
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
          </div>
        ))}
        {tables.length === 0 && (
          <div className="col-span-full bg-white border border-slate-200 rounded-sm p-10 text-center text-slate-500 text-sm">
            Nessun profilo margini configurato. Clicca su <b>Nuovo Profilo Margini</b> per crearne uno.
          </div>
        )}
      </div>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-3xl max-h-[90vh] overflow-y-auto rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              {editing ? "Modifica Profilo Margini" : "Nuovo Profilo Margini"}
            </DialogTitle>
          </DialogHeader>

          <div className="space-y-4 text-sm">
            <div>
              <Label className="label-caps">Nome Profilo (es. Listino Standard, Cliente Top)*</Label>
              <Input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="es. Listino Standard"
                className="mt-1 rounded-sm h-10"
              />
            </div>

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

            <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
              <Button variant="outline" onClick={() => setOpen(false)} className="rounded-sm">Annulla</Button>
              <Button onClick={save} className="bg-orange-600 hover:bg-orange-700 rounded-sm">Salva Profilo</Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
