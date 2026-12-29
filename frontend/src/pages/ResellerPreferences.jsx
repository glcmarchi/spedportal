import React, { useState, useEffect } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import CarrierRoutingEditor, { normalizeRoutingForUi } from "@/components/CarrierRoutingEditor";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import { Sliders, Truck, Buildings, FloppyDisk, Signature, Trash, Sparkle } from "@phosphor-icons/react";

const FALLBACK_CARRIERS = [
  { id: "brt", name: "BRT / DPD" },
  { id: "gls", name: "GLS Italy" },
  { id: "dhl", name: "DHL Express" },
  { id: "ups", name: "UPS" },
  { id: "tnt", name: "FedEx" },
  { id: "poste", name: "Poste Italiane" },
];

export default function ResellerPreferences() {
  const { user, refresh } = useAuth();
  const [saving, setSaving] = useState(false);
  const [availableCarriers, setAvailableCarriers] = useState(FALLBACK_CARRIERS);

  const isSuper = user?.role === "super_admin";
  const pkgs = user?.packages || { ship_core: true };
  const feats = user?.features || {};

  const hasShipCore = isSuper || (pkgs.ship_core !== false && feats.shipment_creation !== false);
  const hasCustomsTools = isSuper || !!pkgs.customs_tools || !!feats.customs_tools;
  const hasAgencyB2B = isSuper || !!pkgs.agency_b2b || !!feats.sub_clients;

  const [form, setForm] = useState({
    company_name: "",
    notification_email: "",
    vat_number: "",
    phone: "",
    address: "",
    postal_code: "",
    city: "",
    province: "",
    country: "IT",
    auto_pickup_mode: "manual",
    default_pickup_ready: "10:00",
    default_pickup_close: "18:00",
    customs_signature_base64: "",
    carrier_routing: normalizeRoutingForUi(null, false),
  });

  useEffect(() => {
    if (!user) return;
    const ag = user.agency_address || user.reseller_address || {};
    setForm((prev) => ({
      ...prev,
      company_name: ag.company_name || user.reseller_name || user.company_name || "",
      notification_email: prev.notification_email || user.email || "",
      phone: ag.phone || user.phone || "",
      address: ag.address || "",
      postal_code: ag.postal_code || "",
      city: ag.city || "",
      province: ag.province || "",
      country: ag.country || "IT",
      auto_pickup_mode: user.auto_pickup_mode || "manual",
      default_pickup_ready: user.default_pickup_ready || "10:00",
      default_pickup_close: user.default_pickup_close || "18:00",
      customs_signature_base64: user.customs_signature_base64 || "",
      carrier_routing: normalizeRoutingForUi(user.carrier_routing, false),
    }));

    api.get("/reseller/profile")
      .then((r) => {
        const d = r.data || {};
        setForm({
          company_name: d.company_name || "",
          notification_email: d.notification_email || d.admin_email || "",
          vat_number: d.vat_number || "",
          phone: d.phone || "",
          address: d.address || "",
          postal_code: d.postal_code || "",
          city: d.city || "",
          province: d.province || "",
          country: d.country || "IT",
          auto_pickup_mode: d.auto_pickup_mode || "manual",
          default_pickup_ready: d.default_pickup_ready || "10:00",
          default_pickup_close: d.default_pickup_close || "18:00",
          customs_signature_base64: d.customs_signature_base64 || "",
          carrier_routing: normalizeRoutingForUi(d.carrier_routing, false),
        });
      })
      .catch(() => {});

    if (hasShipCore) {
      api.get("/reseller/carriers")
        .then((r) => {
          const catalog = r.data?.catalog || [];
          const policies = r.data?.policies || {};
          const enabled = catalog
            .filter((c) => (policies[c.id] || "admin_only") !== "disabled")
            .map((c) => ({ id: c.id, name: c.name }));
          if (enabled.length > 0) {
            setAvailableCarriers(enabled);
          }
        })
        .catch(() => {});
    }
  }, [user, hasShipCore]);

  const setField = (k) => (e) => setForm((prev) => ({ ...prev, [k]: e.target.value }));

  const handleSignatureUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 1024 * 1024) {
      toast.error("L'immagine deve essere inferiore a 1 MB");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      setForm((prev) => ({ ...prev, customs_signature_base64: String(reader.result || "") }));
    };
    reader.readAsDataURL(file);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.patch("/reseller/profile", form);
      await refresh();
      toast.success("Preferenze agenzia salvate con successo!");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante il salvataggio delle preferenze");
    } finally {
      setSaving(false);
    }
  };

  const pageSubtitle = [
    hasShipCore && "autoscelta corrieri e automazioni ritiri",
    hasCustomsTools && "firma documenti doganali",
    "anagrafica, email notifiche e sede agenzia",
  ]
    .filter(Boolean)
    .join(", ");

  return (
    <div className="space-y-6">
      <div>
        <div className="label-caps text-orange-600 mb-1 flex items-center gap-1.5">
          <Sliders size={14} weight="fill" /> Configurazione Agenzia
        </div>
        <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
          Le Mie Preferenze
        </h1>
        <p className="text-sm text-slate-500 mt-1">
          Personalizza le impostazioni della tua agenzia: {pageSubtitle}.
        </p>
      </div>

      <form onSubmit={handleSave} className="space-y-6">
        {/* Preferenza 1: Autoscelta & Workflow Corriere (solo se Ship Core attivo) */}
        {hasShipCore && (
          <div className="bg-white border-2 border-slate-200 rounded-sm p-6 space-y-5">
            <div className="flex items-center gap-2.5 border-b border-slate-100 pb-3">
              <Sparkle size={22} weight="fill" className="text-orange-600 shrink-0" />
              <div>
                <h2 className="text-lg font-bold text-slate-900" style={{ fontFamily: "Chivo" }}>
                  Autoscelta &amp; Regole di Routing Corriere
                </h2>
                <p className="text-xs text-slate-500">
                  Decidi quali corrieri mostrare nel preventivatore per le tue spedizioni
                  {hasAgencyB2B ? " (e come regola predefinita per i sub-clienti impostati su 'Eredita da Agenzia')" : ""}.
                </p>
              </div>
            </div>

            <CarrierRoutingEditor
              value={form.carrier_routing}
              onChange={(next) => setForm((prev) => ({ ...prev, carrier_routing: next }))}
              availableCarriers={availableCarriers}
              allowInherit={false}
              isSubclient={false}
            />
          </div>
        )}

        {/* Preferenza 2: Automazione Ritiri Corriere (solo se Ship Core attivo) */}
        {hasShipCore && (
          <div className="bg-white border-2 border-slate-200 rounded-sm p-6 space-y-5">
            <div className="flex items-center gap-2.5 border-b border-slate-100 pb-3">
              <Truck size={22} weight="fill" className="text-orange-600 shrink-0" />
              <div>
                <h2 className="text-lg font-bold text-slate-900" style={{ fontFamily: "Chivo" }}>
                  Prenotazione Ritiro Corriere (Pickup) in Preventivo
                </h2>
                <p className="text-xs text-slate-500">
                  Stabilisci se pre-selezionare automaticamente la richiesta di ritiro già nel preventivatore per includerne l&apos;eventuale costo e prenotarlo alla creazione dell&apos;etichetta.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
              <div className="md:col-span-6">
                <Label className="label-caps">Regola Ritiro Automatico</Label>
                <Select
                  value={form.auto_pickup_mode}
                  onValueChange={(v) => setForm((p) => ({ ...p, auto_pickup_mode: v }))}
                >
                  <SelectTrigger className="mt-1.5 rounded-sm h-10 bg-white">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="manual">Manuale (prenota solo dopo aver creato l&apos;etichetta)</SelectItem>
                    <SelectItem value="external_sender">Solo triangolazioni / mittente diverso dalla sede agenzia</SelectItem>
                    <SelectItem value="always">Automatico per tutte le spedizioni</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="md:col-span-3">
                <Label className="label-caps">Fascia Ritiro Dalle</Label>
                <Input
                  type="time"
                  value={form.default_pickup_ready}
                  onChange={setField("default_pickup_ready")}
                  className="mt-1.5 rounded-sm h-10"
                />
              </div>

              <div className="md:col-span-3">
                <Label className="label-caps">Fascia Ritiro Alle</Label>
                <Input
                  type="time"
                  value={form.default_pickup_close}
                  onChange={setField("default_pickup_close")}
                  className="mt-1.5 rounded-sm h-10"
                />
              </div>
            </div>

            {form.auto_pickup_mode === "external_sender" && (
              <div className="bg-amber-50 border border-amber-200 rounded-sm p-3 text-xs text-amber-950">
                <b>Come funziona:</b> quando il mittente della spedizione coincide con l&apos;indirizzo della tua sede agenzia impostato qui sotto, il ritiro resta disattivato (ideale se hai già il passaggio giornaliero fisso del corriere); quando invece il mittente è diverso (ritiro presso cliente o fornitore), il ritiro viene attivato automaticamente nel preventivo.
              </div>
            )}
          </div>
        )}

        {/* Preferenza 3: Timbro & Firma per Documenti Doganali (Trade & Dogana) */}
        {hasCustomsTools && (
          <div className="bg-white border-2 border-slate-200 rounded-sm p-6 space-y-4">
            <div className="flex items-center gap-2.5 border-b border-slate-100 pb-3">
              <Signature size={22} weight="fill" className="text-orange-600 shrink-0" />
              <div>
                <h2 className="text-lg font-bold text-slate-900" style={{ fontFamily: "Chivo" }}>
                  Timbro &amp; Firma Predefiniti (Trade &amp; Dogana)
                </h2>
                <p className="text-xs text-slate-500">
                  Carica una volta sola il timbro/firma della tua agenzia (PNG o JPG, max 1 MB). Verrà applicato automaticamente su Proforma, Commercial Invoice e Dichiarazioni Dual Use PDF.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-4">
              <label className="cursor-pointer inline-flex items-center gap-2 px-4 h-10 bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold rounded-sm">
                Carica Immagine Firma / Timbro
                <input type="file" accept="image/png,image/jpeg" className="hidden" onChange={handleSignatureUpload} />
              </label>

              {form.customs_signature_base64 && (
                <div className="flex items-center gap-3 border border-slate-200 bg-slate-50 rounded-sm px-3 py-2">
                  <img
                    src={form.customs_signature_base64}
                    alt="Anteprima firma/timbro"
                    className="h-12 max-w-[180px] object-contain"
                  />
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    title="Rimuovi firma/timbro"
                    onClick={() => setForm((prev) => ({ ...prev, customs_signature_base64: "" }))}
                  >
                    <Trash size={16} className="text-red-500" />
                  </Button>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Preferenza 4: Dati & Sede Agenzia */}
        <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-5">
          <div className="flex items-center gap-2.5 border-b border-slate-100 pb-3">
            <Buildings size={22} weight="fill" className="text-orange-600 shrink-0" />
            <div>
              <h2 className="text-lg font-bold text-slate-900" style={{ fontFamily: "Chivo" }}>
                {hasShipCore ? "Indirizzo Sede Agenzia (Mittente Predefinito)" : "Anagrafica & Sede Agenzia"}
              </h2>
              <p className="text-xs text-slate-500">
                {hasShipCore
                  ? "Utilizzato come indirizzo mittente predefinito nelle tue spedizioni, per la regola ritiri e per ricevere gli avvisi operativi."
                  : "Dati anagrafici della tua agenzia e indirizzo email utilizzato per ricevere notifiche e avvisi operativi."}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <Label className="label-caps">Ragione Sociale Agenzia*</Label>
              <Input value={form.company_name} onChange={setField("company_name")} className="mt-1.5 rounded-sm h-10" required />
            </div>
            <div>
              <Label className="label-caps">Email Ricezione Notifiche &amp; Alert</Label>
              <Input
                type="email"
                value={form.notification_email}
                onChange={setField("notification_email")}
                placeholder="notifiche@tuaagenzia.it"
                className="mt-1.5 rounded-sm h-10"
              />
            </div>
            <div>
              <Label className="label-caps">Partita IVA</Label>
              <Input value={form.vat_number} onChange={setField("vat_number")} className="mt-1.5 rounded-sm h-10" />
            </div>
            <div>
              <Label className="label-caps">Telefono Sede</Label>
              <Input value={form.phone} onChange={setField("phone")} className="mt-1.5 rounded-sm h-10" />
            </div>
            <div className="sm:col-span-2">
              <Label className="label-caps">Indirizzo Sede (Via e Civico){hasShipCore ? "*" : ""}</Label>
              <Input value={form.address} onChange={setField("address")} placeholder="es. Via Dante 10" className="mt-1.5 rounded-sm h-10" />
            </div>
            <div>
              <Label className="label-caps">CAP{hasShipCore ? "*" : ""}</Label>
              <Input value={form.postal_code} onChange={setField("postal_code")} placeholder="20121" className="mt-1.5 rounded-sm h-10" />
            </div>
            <div>
              <Label className="label-caps">Città{hasShipCore ? "*" : ""}</Label>
              <Input value={form.city} onChange={setField("city")} placeholder="Milano" className="mt-1.5 rounded-sm h-10" />
            </div>
            <div>
              <Label className="label-caps">Provincia (2 lettere)</Label>
              <Input
                value={form.province}
                maxLength={2}
                onChange={(e) => setForm((p) => ({ ...p, province: e.target.value.toUpperCase() }))}
                placeholder="MI"
                className="mt-1.5 rounded-sm h-10"
              />
            </div>
            <div>
              <Label className="label-caps">Nazione (ISO 2)</Label>
              <Input
                value={form.country}
                maxLength={2}
                onChange={(e) => setForm((p) => ({ ...p, country: e.target.value.toUpperCase() }))}
                placeholder="IT"
                className="mt-1.5 rounded-sm h-10"
              />
            </div>
          </div>

          <div className="flex justify-end pt-2">
            <Button type="submit" disabled={saving} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-10 px-6 font-bold">
              <FloppyDisk size={16} weight="fill" className="mr-2" />
              {saving ? "Salvataggio…" : "Salva Preferenze"}
            </Button>
          </div>
        </div>
      </form>
    </div>
  );
}
