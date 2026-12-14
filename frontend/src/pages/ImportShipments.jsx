import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import {
  UploadSimple, DownloadSimple, FileXls, CheckCircle, WarningCircle,
  FloppyDisk, Trash, ArrowRight, ArrowsClockwise,
} from "@phosphor-icons/react";

const CARRIER_FALLBACKS = [
  { id: "brt", label: "BRT / DPD" },
  { id: "gls", label: "GLS Italy" },
  { id: "poste", label: "Poste Italiane" },
  { id: "dhl", label: "DHL Express" },
  { id: "ups", label: "UPS" },
  { id: "tnt", label: "FedEx" },
];

export default function ImportShipments() {
  const [profiles, setProfiles] = useState([]);
  const [targetFields, setTargetFields] = useState([]);
  const [selectedProfileId, setSelectedProfileId] = useState("auto");
  const [newProfileName, setNewProfileName] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);

  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [mapping, setMapping] = useState({});
  const [defaultCarrier, setDefaultCarrier] = useState("brt");
  const [defaultCountry, setDefaultCountry] = useState("IT");

  const [loadingPreview, setLoadingPreview] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState(null);

  const [usage, setUsage] = useState(null);
  const [history, setHistory] = useState([]);

  const loadMeta = async () => {
    try {
      const [profRes, subRes, histRes] = await Promise.all([
        api.get("/imports/profiles").catch(() => ({ data: { profiles: [], target_fields: [] } })),
        api.get("/reseller/subscription").catch(() => ({ data: null })),
        api.get("/imports/history").catch(() => ({ data: [] })),
      ]);
      setProfiles(profRes.data?.profiles || []);
      setTargetFields(profRes.data?.target_fields || []);
      if (subRes.data?.usage) setUsage(subRes.data.usage);
      setHistory(histRes.data || []);
    } catch {}
  };

  useEffect(() => {
    loadMeta();
  }, []);

  const downloadTemplate = async () => {
    try {
      const r = await api.get("/imports/template", { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = "template-import-spedizioni-spedportal.xlsx";
      a.click();
      URL.revokeObjectURL(url);
      toast.success("Template Excel scaricato");
    } catch {
      toast.error("Errore durante il download del template");
    }
  };

  const handleFileSelected = async (chosenFile) => {
    if (!chosenFile) return;
    setFile(chosenFile);
    setImportResult(null);
    setLoadingPreview(true);
    try {
      const fd = new FormData();
      fd.append("file", chosenFile);
      const r = await api.post("/imports/preview", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setPreview(r.data);
      if (r.data?.target_fields?.length) setTargetFields(r.data.target_fields);

      if (selectedProfileId !== "auto") {
        const prof = profiles.find((p) => p.id === selectedProfileId);
        if (prof) {
          setMapping({ ...(r.data?.suggested_mapping || {}), ...(prof.mapping || {}) });
          if (prof.default_carrier) setDefaultCarrier(prof.default_carrier);
        } else {
          setMapping(r.data?.suggested_mapping || {});
        }
      } else {
        setMapping(r.data?.suggested_mapping || {});
      }
      toast.success(`File analizzato: ${r.data?.total_rows || 0} righe rilevate (${r.data?.detected_format})`);
    } catch (err) {
      setPreview(null);
      toast.error(err?.response?.data?.detail || "Impossibile analizzare il file");
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleSelectProfile = (pid) => {
    setSelectedProfileId(pid);
    if (pid === "auto") {
      if (preview?.suggested_mapping) setMapping(preview.suggested_mapping);
      return;
    }
    const prof = profiles.find((p) => p.id === pid);
    if (prof) {
      setMapping({ ...(preview?.suggested_mapping || {}), ...(prof.mapping || {}) });
      if (prof.default_carrier) setDefaultCarrier(prof.default_carrier);
      toast.info(`Profilo "${prof.name}" applicato`);
    }
  };

  const handleSaveProfile = async () => {
    if (!newProfileName.trim()) {
      toast.error("Inserisci un nome per salvare il profilo di mappatura");
      return;
    }
    setSavingProfile(true);
    try {
      const r = await api.post("/imports/profiles", {
        name: newProfileName.trim(),
        mapping,
        default_carrier: defaultCarrier,
      });
      setProfiles((prev) => [r.data, ...prev]);
      setSelectedProfileId(r.data.id);
      setNewProfileName("");
      toast.success("Profilo di mappatura salvato!");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio profilo");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleDeleteProfile = async (pid) => {
    try {
      await api.delete(`/imports/profiles/${pid}`);
      setProfiles((prev) => prev.filter((p) => p.id !== pid));
      if (selectedProfileId === pid) setSelectedProfileId("auto");
      toast.success("Profilo eliminato");
    } catch {
      toast.error("Errore eliminazione profilo");
    }
  };

  const handleExecuteImport = async () => {
    if (!file || !preview) return;
    setImporting(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("mapping_json", JSON.stringify(mapping));
      fd.append("default_carrier", defaultCarrier);
      fd.append("default_country", defaultCountry.trim().toUpperCase() || "IT");

      const r = await api.post("/imports/execute", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setImportResult(r.data);
      if (r.data?.usage) setUsage(r.data.usage);
      toast.success(`Importate ${r.data?.imported_count || 0} spedizioni!`);
      loadMeta();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante l'importazione");
    } finally {
      setImporting(false);
    }
  };

  const pctUsed = usage && usage.included_imports_limit > 0
    ? Math.min(100, Math.round((usage.imported_this_month / usage.included_imports_limit) * 100))
    : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <div className="label-caps text-orange-600 mb-1 flex items-center gap-1.5">
            <FileXls size={14} weight="fill" /> Acquisizione Esterna
          </div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Importa Spedizioni
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Carica file Excel o CSV da ERP, Shopify o borderò corrieri per monitorare le consegne e riconciliare le fatture.
          </p>
        </div>

        <div className="flex gap-2 flex-wrap">
          <Button variant="outline" onClick={downloadTemplate} className="rounded-sm h-11">
            <DownloadSimple size={16} className="mr-2" /> Scarica Template Excel
          </Button>
          <Link
            to="/shipments"
            className="inline-flex items-center gap-2 bg-slate-900 hover:bg-slate-800 text-white px-4 h-11 rounded-sm text-sm font-semibold"
          >
            Vai a Spedizioni <ArrowRight size={15} />
          </Link>
        </div>
      </div>

      {/* Barra Plafond Mensile */}
      {usage && (
        <div className="bg-white border border-slate-200 rounded-sm p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1.5 flex-1">
            <div className="flex items-center justify-between text-xs">
              <span className="font-bold text-slate-800">
                Plafond Spedizioni Importate ({usage.month || "Mese corrente"})
              </span>
              <span className="font-mono font-bold text-slate-900">
                {usage.imported_this_month} / {usage.included_imports_limit} incluse
              </span>
            </div>
            <div className="w-full h-2.5 bg-slate-100 rounded-sm overflow-hidden">
              <div
                className={`h-full transition-all ${pctUsed >= 90 ? "bg-amber-500" : "bg-orange-600"}`}
                style={{ width: `${pctUsed}%` }}
              />
            </div>
            <div className="text-[11px] text-slate-500">
              {usage.overage_count > 0 ? (
                <span className="text-amber-800 font-semibold">
                  Sforamento attuale: +{usage.overage_count} spedizioni (tariffa extra € {Number(usage.extra_import_fee || 0).toFixed(2)}/cad)
                </span>
              ) : (
                <span>
                  Oltre le {usage.included_imports_limit} spedizioni mensili si applica una tariffa di € {Number(usage.extra_import_fee || 0).toFixed(2)} per spedizione.
                </span>
              )}
            </div>
          </div>
          <Link
            to="/admin/subscription"
            className="text-xs font-bold text-orange-600 hover:underline shrink-0"
          >
            Dettagli Abbonamento →
          </Link>
        </div>
      )}

      {/* Step 1: Caricamento File & Profilo Mapping */}
      <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-5">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-end">
          <div className="lg:col-span-5">
            <Label className="label-caps">1. Seleziona File Excel (.xlsx) o CSV (.csv)*</Label>
            <label className="mt-1.5 flex items-center justify-center gap-2 border-2 border-dashed border-slate-300 hover:border-orange-500 bg-slate-50 hover:bg-orange-50/40 rounded-sm h-12 px-4 cursor-pointer transition-colors text-xs font-semibold text-slate-700">
              <UploadSimple size={18} className="text-orange-600 shrink-0" />
              <span className="truncate">{file ? file.name : "Clicca per scegliere file .xlsx o .csv"}</span>
              <input
                type="file"
                accept=".xlsx,.xlsm,.csv,.txt"
                className="hidden"
                onChange={(e) => handleFileSelected(e.target.files?.[0])}
              />
            </label>
          </div>

          <div className="lg:col-span-3">
            <Label className="label-caps">Profilo Mappatura</Label>
            <Select value={selectedProfileId} onValueChange={handleSelectProfile}>
              <SelectTrigger className="mt-1.5 h-12 rounded-sm bg-white text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="auto">Auto-Detect (Shopify / Borderò / SpedPortal)</SelectItem>
                {profiles.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="lg:col-span-2">
            <Label className="label-caps">Corriere Default</Label>
            <Select value={defaultCarrier} onValueChange={setDefaultCarrier}>
              <SelectTrigger className="mt-1.5 h-12 rounded-sm bg-white text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {CARRIER_FALLBACKS.map((c) => (
                  <SelectItem key={c.id} value={c.id}>{c.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="lg:col-span-2">
            <Label className="label-caps">Nazione Default</Label>
            <Input
              maxLength={2}
              value={defaultCountry}
              onChange={(e) => setDefaultCountry(e.target.value.toUpperCase())}
              className="mt-1.5 h-12 rounded-sm font-mono text-xs text-center uppercase"
            />
          </div>
        </div>

        {profiles.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
            <span className="text-slate-500">Profili salvati:</span>
            {profiles.map((p) => (
              <span
                key={p.id}
                className="inline-flex items-center gap-1.5 bg-slate-100 border border-slate-200 px-2.5 py-1 rounded-sm font-semibold text-slate-700"
              >
                <button type="button" onClick={() => handleSelectProfile(p.id)} className="hover:text-orange-600">
                  {p.name}
                </button>
                <button
                  type="button"
                  onClick={() => handleDeleteProfile(p.id)}
                  title="Elimina profilo"
                  className="text-slate-400 hover:text-red-600"
                >
                  <Trash size={12} />
                </button>
              </span>
            ))}
          </div>
        )}

        {loadingPreview && (
          <div className="py-8 text-center text-sm text-slate-500 flex items-center justify-center gap-2">
            <ArrowsClockwise size={18} className="animate-spin text-orange-600" />
            Analisi intestazioni e anteprima dati in corso…
          </div>
        )}

        {/* Step 2: Mapper Colonne & Anteprima */}
        {preview && !loadingPreview && (
          <div className="border-t border-slate-200 pt-5 space-y-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 bg-slate-50 border border-slate-200 p-3.5 rounded-sm">
              <div className="text-xs space-y-0.5">
                <div className="font-bold text-slate-900">
                  Formato riconosciuto: <span className="text-orange-600">{preview.detected_format}</span>
                </div>
                <div className="text-slate-600">
                  Righe rilevate nel file: <b>{preview.total_rows}</b> · Verifica l&apos;abbinamento delle colonne qui sotto prima di importare.
                </div>
              </div>

              <div className="flex items-center gap-2">
                <Input
                  value={newProfileName}
                  onChange={(e) => setNewProfileName(e.target.value)}
                  placeholder="Nome profilo (es. Export ERP)"
                  className="h-9 w-48 rounded-sm bg-white text-xs"
                />
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={savingProfile}
                  onClick={handleSaveProfile}
                  className="h-9 rounded-sm text-xs"
                >
                  <FloppyDisk size={14} className="mr-1.5" /> Salva Mapping
                </Button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {targetFields.map((tf) => (
                <div key={tf.key} className="bg-slate-50/70 border border-slate-200 rounded-sm p-2.5">
                  <Label className="text-[11px] font-bold text-slate-800">
                    {tf.label} {tf.required && <span className="text-red-600">*</span>}
                  </Label>
                  <Select
                    value={mapping[tf.key] || "__none__"}
                    onValueChange={(v) =>
                      setMapping((prev) => ({
                        ...prev,
                        [tf.key]: v === "__none__" ? "" : v,
                      }))
                    }
                  >
                    <SelectTrigger className="mt-1 h-8 rounded-sm bg-white text-xs">
                      <SelectValue placeholder="-- Non mappato --" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="__none__">-- Non mappato --</SelectItem>
                      {(preview.headers || []).map((h) => (
                        <SelectItem key={h} value={h}>
                          {h}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              ))}
            </div>

            {/* Anteprima prime righe */}
            {preview.sample_rows?.length > 0 && (
              <div className="space-y-2">
                <div className="label-caps text-slate-700">Anteprima prime {preview.sample_rows.length} righe del file</div>
                <div className="overflow-x-auto border border-slate-200 rounded-sm">
                  <table className="w-full text-xs">
                    <thead className="bg-slate-100 border-b border-slate-200">
                      <tr>
                        {(preview.headers || []).slice(0, 8).map((h) => (
                          <th key={h} className="px-3 py-2 text-left font-bold text-slate-700 whitespace-nowrap">
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {preview.sample_rows.slice(0, 5).map((r, i) => (
                        <tr key={i} className="border-b border-slate-100">
                          {(preview.headers || []).slice(0, 8).map((h) => (
                            <td key={h} className="px-3 py-1.5 text-slate-600 whitespace-nowrap max-w-[180px] truncate">
                              {r[h] || "—"}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="flex justify-end pt-2">
              <Button
                onClick={handleExecuteImport}
                disabled={importing}
                className="bg-orange-600 hover:bg-orange-700 rounded-sm h-11 px-8 text-sm font-bold"
              >
                <UploadSimple size={17} weight="fill" className="mr-2" />
                {importing ? "Importazione in corso…" : `Importa ${preview.total_rows} Spedizioni Ora`}
              </Button>
            </div>
          </div>
        )}

        {/* Risultato Importazione */}
        {importResult && (
          <div className="bg-emerald-50 border-2 border-emerald-300 rounded-sm p-4 space-y-2 text-xs">
            <div className="flex items-center gap-2 font-bold text-sm text-emerald-950">
              <CheckCircle size={20} weight="fill" className="text-emerald-600" />
              Importazione Completata
            </div>
            <div className="flex flex-wrap gap-4 text-emerald-900">
              <span>Spedizioni importate: <b>{importResult.imported_count}</b></span>
              <span>Duplicati saltati: <b>{importResult.skipped_duplicates}</b></span>
              <span>Righe con errore: <b>{importResult.errors_count}</b></span>
            </div>
            {importResult.errors?.length > 0 && (
              <div className="bg-white border border-amber-200 rounded-sm p-2.5 text-amber-900 space-y-0.5 max-h-32 overflow-y-auto">
                {importResult.errors.map((err, i) => (
                  <div key={i} className="flex items-center gap-1.5">
                    <WarningCircle size={13} className="text-amber-600 shrink-0" />
                    <span>{err}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Storico Batch Importati */}
      {history.length > 0 && (
        <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50">
            <h3 className="text-sm font-bold text-slate-900">Ultime Importazioni Effettuate</h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-left label-caps">
                <tr>
                  <th className="px-4 py-2.5">Data / Ora</th>
                  <th className="px-4 py-2.5">File</th>
                  <th className="px-4 py-2.5 text-center">Importate</th>
                  <th className="px-4 py-2.5 text-center">Duplicati</th>
                  <th className="px-4 py-2.5 text-center">Errori</th>
                </tr>
              </thead>
              <tbody>
                {history.map((b) => (
                  <tr key={b.id} className="border-b border-slate-100">
                    <td className="px-4 py-2.5 font-mono text-slate-500">{(b.created_at || "").replace("T", " ").slice(0, 16)}</td>
                    <td className="px-4 py-2.5 font-semibold text-slate-900">{b.filename}</td>
                    <td className="px-4 py-2.5 text-center font-bold text-emerald-700">{b.imported_count}</td>
                    <td className="px-4 py-2.5 text-center text-slate-500">{b.skipped_duplicates}</td>
                    <td className="px-4 py-2.5 text-center text-amber-700">{b.errors_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
