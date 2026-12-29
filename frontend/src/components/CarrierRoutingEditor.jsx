import React from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Sliders,
  Plus,
  Trash,
  CaretUp,
  CaretDown,
  Warning,
  CheckCircle,
  Scales,
  Truck,
  ShieldWarning,
  Sparkle,
} from "@phosphor-icons/react";

const DEFAULT_CARRIERS = [
  { id: "brt", name: "BRT / DPD" },
  { id: "gls", name: "GLS Italy" },
  { id: "dhl", name: "DHL Express" },
  { id: "ups", name: "UPS" },
  { id: "tnt", name: "FedEx" },
  { id: "poste", name: "Poste Italiane" },
];

const AREA_OPTIONS = [
  { value: "domestic", label: "Italia (NAZ)" },
  { value: "europe", label: "Europa (UE / Extra-UE)" },
  { value: "world", label: "Mondo (INT)" },
  { value: "all", label: "Tutte le aree" },
];

const FALLBACK_OPTIONS = [
  {
    value: "fallback_carrier",
    label: "Usa corriere di riserva",
    desc: "Se il corriere della regola non è quotabile, passa automaticamente al corriere di riserva.",
  },
  {
    value: "cheapest",
    label: "Passa al più economico disponibile",
    desc: "Seleziona automaticamente la tariffa più conveniente tra gli altri corrieri abilitati.",
  },
  {
    value: "show_all",
    label: "Mostra tutti i corrieri disponibili",
    desc: "Sblocca la scelta manuale tra tutti i corrieri quotabili sulla tratta.",
  },
  {
    value: "block_rfq",
    label: "Blocca e attiva Richiesta Quotazione",
    desc: "Impedisce l'emissione automatica e invita il cliente a richiedere una quotazione dedicata.",
  },
];

const NONE_VAL = "__none__";

export function normalizeRoutingForUi(raw, allowInherit = false, allowBlockRfq = allowInherit) {
  const validModes = allowInherit
    ? ["inherit", "all", "cheapest", "workflow"]
    : ["all", "cheapest", "workflow"];
  const validFallbacks = allowBlockRfq
    ? ["fallback_carrier", "cheapest", "show_all", "block_rfq"]
    : ["fallback_carrier", "cheapest", "show_all"];
  const fallbackMode = allowInherit ? "inherit" : "all";
  const src = raw && typeof raw === "object" ? raw : {};

  return {
    mode: validModes.includes(src.mode) ? src.mode : fallbackMode,
    cheapest_optimize_by: src.cheapest_optimize_by === "reseller_cost" ? "reseller_cost" : "price",
    rules: Array.isArray(src.rules)
      ? src.rules.map((r) => ({
          area: ["all", "domestic", "europe", "world"].includes(r?.area) ? r.area : "domestic",
          min_weight: Number(r?.min_weight || 0),
          max_weight: Number(r?.max_weight || 0),
          carrier_id: r?.carrier_id || "",
          fallback_carrier_id: r?.fallback_carrier_id || "",
        }))
      : [],
    fallback_mode: validFallbacks.includes(src.fallback_mode) ? src.fallback_mode : "show_all",
    fallback_carrier_id: src.fallback_carrier_id || "",
  };
}

export default function CarrierRoutingEditor({
  value,
  onChange,
  availableCarriers = [],
  allowInherit = false,
  isSubclient = false,
}) {
  const canBlockRfq = !!isSubclient;
  const cfg = normalizeRoutingForUi(value, allowInherit, canBlockRfq);
  const carriers = availableCarriers.length > 0 ? availableCarriers : DEFAULT_CARRIERS;
  const firstCarrierId = carriers[0]?.id || "brt";
  const visibleFallbackOptions = canBlockRfq
    ? FALLBACK_OPTIONS
    : FALLBACK_OPTIONS.filter((o) => o.value !== "block_rfq");

  const emit = (patch) => {
    onChange({ ...cfg, ...patch });
  };

  const addRule = () => {
    const nextRules = [
      ...cfg.rules,
      {
        area: "domestic",
        min_weight: 0,
        max_weight: 10,
        carrier_id: firstCarrierId,
        fallback_carrier_id: "",
      },
    ];
    emit({ rules: nextRules });
  };

  const updateRule = (idx, patch) => {
    const nextRules = cfg.rules.map((r, i) => {
      if (i !== idx) return r;
      const merged = { ...r, ...patch };
      if (merged.fallback_carrier_id === merged.carrier_id) {
        merged.fallback_carrier_id = "";
      }
      return merged;
    });
    emit({ rules: nextRules });
  };

  const removeRule = (idx) => {
    emit({ rules: cfg.rules.filter((_, i) => i !== idx) });
  };

  const moveRule = (idx, dir) => {
    const target = idx + dir;
    if (target < 0 || target >= cfg.rules.length) return;
    const next = [...cfg.rules];
    const tmp = next[idx];
    next[idx] = next[target];
    next[target] = tmp;
    emit({ rules: next });
  };

  const loadPresetRules = () => {
    const has = (cid) => carriers.some((c) => c.id === cid);
    const pick = (...cids) => cids.find((c) => has(c)) || firstCarrierId;
    const preset = [
      {
        area: "domestic",
        min_weight: 0,
        max_weight: 30,
        carrier_id: pick("gls", "brt", "poste"),
        fallback_carrier_id: pick("brt", "poste", "ups") === pick("gls", "brt", "poste") ? "" : pick("brt", "poste", "ups"),
      },
      {
        area: "europe",
        min_weight: 0,
        max_weight: 10,
        carrier_id: pick("dhl", "ups", "brt"),
        fallback_carrier_id: "",
      },
      {
        area: "europe",
        min_weight: 10.01,
        max_weight: 0,
        carrier_id: pick("ups", "tnt", "dhl"),
        fallback_carrier_id: "",
      },
      {
        area: "world",
        min_weight: 0,
        max_weight: 0,
        carrier_id: pick("dhl", "tnt", "ups"),
        fallback_carrier_id: "",
      },
    ];
    emit({ rules: preset });
  };

  const modeCards = [
    ...(allowInherit
      ? [
          {
            id: "inherit",
            title: "Eredita da Agenzia",
            desc: "Usa la stessa regola configurata nelle Preferenze Agenzia.",
            icon: Sliders,
          },
        ]
      : []),
    {
      id: "all",
      title: "A · Tutti i corrieri",
      desc: "Mostra in preventivo tutti i corrieri abilitati per la tratta.",
      icon: Truck,
    },
    {
      id: "cheapest",
      title: "B · Solo il più economico",
      desc: "Confronta nolo + tutti i supplementi e mostra solo la tariffa migliore.",
      icon: Scales,
    },
    {
      id: "workflow",
      title: "C · Workflow a regole",
      desc: "Assegna il corriere in base a Macroarea e Fascia Peso (con fallback).",
      icon: Sparkle,
    },
  ];

  const showOptimizeSelector =
    isSubclient &&
    (cfg.mode === "cheapest" || (cfg.mode === "workflow" && cfg.fallback_mode === "cheapest"));

  return (
    <div className="space-y-4">
      <div className={`grid grid-cols-1 sm:grid-cols-2 ${allowInherit ? "lg:grid-cols-4" : "lg:grid-cols-3"} gap-2.5`}>
        {modeCards.map((m) => {
          const Icon = m.icon;
          const active = cfg.mode === m.id;
          return (
            <button
              key={m.id}
              type="button"
              onClick={() => emit({ mode: m.id })}
              className={`text-left p-3 rounded-sm border-2 transition-all ${
                active
                  ? "border-orange-600 bg-orange-50/50"
                  : "border-slate-200 bg-white hover:border-slate-300"
              }`}
            >
              <div className="flex items-center gap-1.5 font-bold text-xs text-slate-900">
                <Icon size={15} weight="fill" className={active ? "text-orange-600" : "text-slate-500"} />
                <span>{m.title}</span>
              </div>
              <div className="text-[11px] text-slate-500 mt-1 leading-snug">{m.desc}</div>
            </button>
          );
        })}
      </div>

      {cfg.mode === "inherit" && (
        <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 text-xs text-slate-600">
          Questo sub-cliente seguirà automaticamente le regole di autoscelta corriere impostate in <b>Le Mie Preferenze</b>.
        </div>
      )}

      {showOptimizeSelector && (
        <div className="bg-amber-50/70 border border-amber-200 rounded-sm p-3.5 space-y-2">
          <Label className="label-caps text-[11px] text-amber-900">
            Criterio &quot;Più Economico&quot; per questo Sub-Cliente
          </Label>
          <Select
            value={cfg.cheapest_optimize_by}
            onValueChange={(v) => emit({ cheapest_optimize_by: v })}
          >
            <SelectTrigger className="h-9 rounded-sm bg-white text-xs font-semibold">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="price">Prezzo più basso pagato dal cliente (consigliato per listini a ricarico %)</SelectItem>
              <SelectItem value="reseller_cost">Costo più basso per la tua agenzia (massimizza il margine sui listini a prezzo fisso)</SelectItem>
            </SelectContent>
          </Select>
        </div>
      )}

      {cfg.mode === "workflow" && (
        <div className="space-y-4 border border-slate-200 rounded-sm p-4 bg-slate-50/50">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div>
              <div className="text-xs font-bold text-slate-900">
                Regole di Instradamento (valutate dall&apos;alto verso il basso)
              </div>
              <div className="text-[11px] text-slate-500">
                Imposta <b>Max kg = 0</b> per indicare &quot;nessun limite superiore&quot; (es. sopra i 10 kg).
              </div>
            </div>
            <div className="flex gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={loadPresetRules}
                className="h-8 rounded-sm text-xs bg-white"
              >
                Carica esempio
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={addRule}
                className="h-8 rounded-sm text-xs bg-slate-900 hover:bg-slate-800 text-white"
              >
                <Plus size={13} className="mr-1" /> Aggiungi regola
              </Button>
            </div>
          </div>

          {cfg.rules.length === 0 ? (
            <div className="bg-white border border-dashed border-slate-300 rounded-sm p-4 text-center text-xs text-slate-500">
              Nessuna regola configurata. Clicca <b>Aggiungi regola</b> oppure <b>Carica esempio</b> per iniziare.
            </div>
          ) : (
            <div className="space-y-2">
              {cfg.rules.map((r, idx) => (
                <div
                  key={idx}
                  className="bg-white border border-slate-200 rounded-sm p-3 grid grid-cols-1 md:grid-cols-12 gap-2.5 items-end"
                >
                  <div className="md:col-span-3">
                    <Label className="label-caps text-[10px]">Macroarea</Label>
                    <Select
                      value={r.area}
                      onValueChange={(v) => updateRule(idx, { area: v })}
                    >
                      <SelectTrigger className="mt-1 h-8 rounded-sm text-xs bg-white">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {AREA_OPTIONS.map((a) => (
                          <SelectItem key={a.value} value={a.value}>
                            {a.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="md:col-span-2">
                    <Label className="label-caps text-[10px]">Da (kg)</Label>
                    <Input
                      type="number"
                      min="0"
                      step="0.5"
                      value={r.min_weight}
                      onChange={(e) =>
                        updateRule(idx, { min_weight: Math.max(0, parseFloat(e.target.value) || 0) })
                      }
                      className="mt-1 h-8 rounded-sm font-mono text-right text-xs"
                    />
                  </div>

                  <div className="md:col-span-2">
                    <Label className="label-caps text-[10px]">A (kg · 0=oltre)</Label>
                    <Input
                      type="number"
                      min="0"
                      step="0.5"
                      value={r.max_weight}
                      onChange={(e) =>
                        updateRule(idx, { max_weight: Math.max(0, parseFloat(e.target.value) || 0) })
                      }
                      className="mt-1 h-8 rounded-sm font-mono text-right text-xs"
                    />
                  </div>

                  <div className="md:col-span-2">
                    <Label className="label-caps text-[10px] text-orange-700">Corriere</Label>
                    <Select
                      value={r.carrier_id || firstCarrierId}
                      onValueChange={(v) => updateRule(idx, { carrier_id: v })}
                    >
                      <SelectTrigger className="mt-1 h-8 rounded-sm text-xs font-bold bg-white">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {carriers.map((c) => (
                          <SelectItem key={c.id} value={c.id}>
                            {c.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="md:col-span-2">
                    <Label className="label-caps text-[10px] text-slate-500">Riserva riga</Label>
                    <Select
                      value={r.fallback_carrier_id || NONE_VAL}
                      onValueChange={(v) =>
                        updateRule(idx, { fallback_carrier_id: v === NONE_VAL ? "" : v })
                      }
                    >
                      <SelectTrigger className="mt-1 h-8 rounded-sm text-xs bg-white">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value={NONE_VAL}>Usa globale</SelectItem>
                        {carriers
                          .filter((c) => c.id !== r.carrier_id)
                          .map((c) => (
                            <SelectItem key={c.id} value={c.id}>
                              {c.name}
                            </SelectItem>
                          ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="md:col-span-1 flex items-center justify-end gap-1 pb-0.5">
                    <button
                      type="button"
                      onClick={() => moveRule(idx, -1)}
                      disabled={idx === 0}
                      className="p-1 text-slate-400 hover:text-slate-800 disabled:opacity-30"
                      title="Sposta su"
                    >
                      <CaretUp size={14} weight="bold" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveRule(idx, 1)}
                      disabled={idx === cfg.rules.length - 1}
                      className="p-1 text-slate-400 hover:text-slate-800 disabled:opacity-30"
                      title="Sposta giù"
                    >
                      <CaretDown size={14} weight="bold" />
                    </button>
                    <button
                      type="button"
                      onClick={() => removeRule(idx)}
                      className="p-1 text-slate-400 hover:text-red-600"
                      title="Elimina regola"
                    >
                      <Trash size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Gestione Fallback */}
          <div className="pt-3 border-t border-slate-200 space-y-2.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
              <Warning size={15} weight="fill" className="text-amber-600" />
              Comportamento di Fallback (se il corriere della regola non è disponibile o manca la regola)
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              <div>
                <Label className="label-caps text-[10px]">Azione di Fallback</Label>
                <Select
                  value={cfg.fallback_mode}
                  onValueChange={(v) => emit({ fallback_mode: v })}
                >
                  <SelectTrigger className="mt-1 h-9 rounded-sm bg-white text-xs font-semibold">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {visibleFallbackOptions.map((fb) => (
                      <SelectItem key={fb.value} value={fb.value}>
                        {fb.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <div className="text-[11px] text-slate-500 mt-1">
                  {visibleFallbackOptions.find((x) => x.value === cfg.fallback_mode)?.desc}
                </div>
              </div>

              {cfg.fallback_mode === "fallback_carrier" && (
                <div>
                  <Label className="label-caps text-[10px]">Corriere di Riserva Globale</Label>
                  <Select
                    value={cfg.fallback_carrier_id || NONE_VAL}
                    onValueChange={(v) =>
                      emit({ fallback_carrier_id: v === NONE_VAL ? "" : v })
                    }
                  >
                    <SelectTrigger className="mt-1 h-9 rounded-sm bg-white text-xs font-semibold">
                      <SelectValue placeholder="Seleziona corriere di riserva" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value={NONE_VAL}>Nessun corriere globale</SelectItem>
                      {carriers.map((c) => (
                        <SelectItem key={c.id} value={c.id}>
                          {c.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <div className="text-[11px] text-slate-500 mt-1">
                    Usato se la singola regola non ha una propria &quot;Riserva riga&quot; oppure se nessuna regola corrisponde.
                  </div>
                </div>
              )}

              {canBlockRfq && cfg.fallback_mode === "block_rfq" && (
                <div className="bg-rose-50 border border-rose-200 rounded-sm p-2.5 text-[11px] text-rose-900 flex items-start gap-2">
                  <ShieldWarning size={16} weight="fill" className="text-rose-600 shrink-0 mt-0.5" />
                  <span>
                    Se nessuna regola copre la tratta/peso (o il corriere designato non quota), il preventivatore blocca l&apos;emissione automatica e invita il cliente a richiedere una quotazione all&apos;agenzia.
                  </span>
                </div>
              )}

              {cfg.fallback_mode === "show_all" && (
                <div className="bg-green-50/70 border border-green-200 rounded-sm p-2.5 text-[11px] text-green-900 flex items-start gap-2">
                  <CheckCircle size={16} weight="fill" className="text-green-600 shrink-0 mt-0.5" />
                  <span>
                    {isSubclient
                      ? "Nessun blocco operativo: in caso di eccezione il cliente potrà comunque scegliere liberamente tra gli altri corrieri disponibili."
                      : "Nessun blocco operativo: in caso di eccezione verranno mostrati tutti i corrieri disponibili sulla tratta."}
                  </span>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
