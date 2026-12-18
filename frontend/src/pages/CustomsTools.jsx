import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { toast } from "sonner";
import {
  Globe,
  ShieldCheck,
  MagnifyingGlass,
  FilePdf,
  UploadSimple,
  CheckCircle,
  WarningCircle,
  Calculator,
  Info,
  Plus,
  Trash,
  Megaphone,
  Printer,
  ArrowRight,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const Badge = ({ children, className = "", variant }) => (
  <span
    className={`inline-flex items-center px-2 py-0.5 text-xs font-semibold rounded-sm ${
      variant === "outline"
        ? "border border-slate-300 text-slate-700 bg-white"
        : "bg-slate-100 text-slate-800"
    } ${className}`}
  >
    {children}
  </span>
);

const TABS = [
  { id: "controller", label: "Controllore Tratte & Avvisi", icon: Globe },
  { id: "address", label: "Validatore Indirizzi", icon: MagnifyingGlass },
  { id: "tax", label: "VIES & EORI", icon: ShieldCheck },
  { id: "duties", label: "HS & Stima Dazi", icon: Calculator },
  { id: "proforma", label: "Proforma PDF", icon: FilePdf },
  { id: "mrn", label: "Registro CDE / MRN", icon: UploadSimple },
];

const COUNTRIES = [
  { code: "SA", label: "🇸🇦 Arabia Saudita (SA)" },
  { code: "AR", label: "🇦🇷 Argentina (AR)" },
  { code: "AU", label: "🇦🇺 Australia (AU)" },
  { code: "BR", label: "🇧🇷 Brasile (BR)" },
  { code: "CA", label: "🇨🇦 Canada (CA)" },
  { code: "CL", label: "🇨🇱 Cile (CL)" },
  { code: "CN", label: "🇨🇳 Cina (CN)" },
  { code: "CO", label: "🇨🇴 Colombia (CO)" },
  { code: "KR", label: "🇰🇷 Corea del Sud (KR)" },
  { code: "AE", label: "🇦🇪 Emirati Arabi Uniti (AE)" },
  { code: "JP", label: "🇯🇵 Giappone (JP)" },
  { code: "HK", label: "🇭🇰 Hong Kong (HK)" },
  { code: "IN", label: "🇮🇳 India (IN)" },
  { code: "MX", label: "🇲🇽 Messico (MX)" },
  { code: "NO", label: "🇳🇴 Norvegia (NO)" },
  { code: "PE", label: "🇵🇪 Perù (PE)" },
  { code: "GB", label: "🇬🇧 Regno Unito (GB)" },
  { code: "SG", label: "🇸🇬 Singapore (SG)" },
  { code: "US", label: "🇺🇸 Stati Uniti (US)" },
  { code: "ZA", label: "🇿🇦 Sudafrica (ZA)" },
  { code: "CH", label: "🇨🇭 Svizzera (CH)" },
  { code: "TR", label: "🇹🇷 Turchia (TR)" },
];

export default function CustomsTools() {
  const { user } = useAuth();
  const [tab, setTab] = useState("controller");

  // 1. Controllore Corrieri & Bacheca Avvisi
  const [ruleCountry, setRuleCountry] = useState("BR");
  const [ruleData, setRuleData] = useState(null);
  const [ruleLoading, setRuleLoading] = useState(false);
  const [alerts, setAlerts] = useState([]);

  // 2. Validatore Indirizzi
  const [addrForm, setAddrForm] = useState({
    company_name: "",
    address: "",
    postal_code: "",
    city: "",
    province: "",
    country: "IT",
  });
  const [addrResult, setAddrResult] = useState(null);
  const [addrLoading, setAddrLoading] = useState(false);

  // 3. VIES & EORI
  const [taxCode, setTaxCode] = useState("");
  const [taxKind, setTaxKind] = useState("vat");
  const [taxResult, setTaxResult] = useState(null);
  const [taxLoading, setTaxLoading] = useState(false);

  // 4. HS & Dazi
  const [hsQuery, setHsQuery] = useState("");
  const [hsItems, setHsItems] = useState([]);
  const [hsFallback, setHsFallback] = useState(false);
  const [selectedHs, setSelectedHs] = useState(null);
  const [dutyForm, setDutyForm] = useState({
    destination_country: "US",
    goods_value_eur: 250,
    shipping_cost_eur: 45,
    duty_percent: 5,
    incoterms: "DAP",
  });
  const [dutyResult, setDutyResult] = useState(null);

  // 5. Proforma PDF
  const [signatureB64, setSignatureB64] = useState("");
  const [prof, setProf] = useState({
    doc_type: "PROFORMA INVOICE",
    invoice_number: `PRF-${new Date().toISOString().slice(0, 10).replace(/-/g, "")}`,
    invoice_date: new Date().toISOString().slice(0, 10),
    currency: "EUR",
    incoterms: "DAP",
    export_reason: "Commercial Sale",
    include_truth_declaration: true,
    sender_name: user?.reseller_address?.company_name || user?.company_name || "",
    sender_vat: "",
    sender_eori: "",
    sender_address: user?.reseller_address?.address || "",
    sender_city_zip: `${user?.reseller_address?.postal_code || ""} ${user?.reseller_address?.city || ""}`.trim(),
    sender_country: user?.reseller_address?.country || "IT",
    recipient_name: "",
    recipient_vat: "",
    recipient_address: "",
    recipient_city_zip: "",
    recipient_country: "US",
    recipient_phone: "",
    shipping_cost: 0,
    notes: "",
    items: [
      {
        description: "",
        hs_code: "",
        origin_country: "IT",
        quantity: 1,
        unit_weight_kg: 1,
        unit_value: 50,
        merchant_pid: "",
        standard_pid: "",
        non_standard_pid: "",
        eudr_applicable: false,
        eudr_cy_code: "C716",
        eudr_dds_ref: "",
      },
    ],
  });

  // 6. MRN / CDE
  const [mrnRecords, setMrnRecords] = useState([]);
  const [mrnUploading, setMrnUploading] = useState(false);

  const loadRules = async (cc) => {
    setRuleLoading(true);
    try {
      const r = await api.get(`/customs-tools/country-rules/${cc}`);
      setRuleData(r.data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Errore caricamento regole");
    } finally {
      setRuleLoading(false);
    }
  };

  useEffect(() => {
    loadRules(ruleCountry);
  }, [ruleCountry]);

  useEffect(() => {
    api.get("/customs-tools/alerts").then((r) => setAlerts(r.data || [])).catch(() => {});
  }, []);

  useEffect(() => {
    if (tab === "duties" && hsItems.length === 0) {
      api.get("/customs-tools/hs-search?q=").then((r) => {
        setHsItems(r.data.items || []);
        setHsFallback(!!r.data.fallback);
      }).catch(() => {});
    }
    if (tab === "mrn") {
      api.get("/customs-tools/mrn/records").then((r) => setMrnRecords(r.data || [])).catch(() => {});
    }
  }, [tab]);

  const handleValidateAddress = async (e) => {
    e.preventDefault();
    setAddrLoading(true);
    setAddrResult(null);
    try {
      const r = await api.post("/customs-tools/validate-address", { address: addrForm, carrier_id: "auto" });
      setAddrResult(r.data);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore validazione indirizzo");
    } finally {
      setAddrLoading(false);
    }
  };

  const handleVerifyTax = async (e) => {
    e.preventDefault();
    setTaxLoading(true);
    setTaxResult(null);
    try {
      const r = await api.post("/customs-tools/verify-tax-id", { code: taxCode, kind: taxKind });
      setTaxResult(r.data);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore verifica codice");
    } finally {
      setTaxLoading(false);
    }
  };

  const applyTaxToProforma = (target) => {
    if (!taxResult) return;
    if (target === "sender") {
      setProf((p) => ({
        ...p,
        sender_name: taxResult.company_name || p.sender_name,
        sender_vat: taxResult.kind === "vat" ? taxResult.code : p.sender_vat,
        sender_eori: taxResult.kind === "eori" ? taxResult.code : p.sender_eori,
        sender_address: taxResult.address || p.sender_address,
        sender_country: taxResult.country_code || p.sender_country,
      }));
      toast.success("Dati copiati nel Mittente della Proforma!");
    } else {
      setProf((p) => ({
        ...p,
        recipient_name: taxResult.company_name || p.recipient_name,
        recipient_vat: taxResult.code,
        recipient_address: taxResult.address || p.recipient_address,
        recipient_country: taxResult.country_code || p.recipient_country,
      }));
      toast.success("Dati copiati nel Destinatario della Proforma!");
    }
    setTab("proforma");
  };

  const printTaxReceipt = () => {
    if (!taxResult) return;
    const w = window.open("", "_blank", "width=640,height=520");
    if (!w) return;
    w.document.write(`
      <html><head><title>Ricevuta Verifica ${taxResult.code}</title></head>
      <body style="font-family: sans-serif; padding: 32px; color: #0f172a;">
        <h2 style="margin:0 0 8px 0;">Ricevuta Verifica ${taxResult.kind === "eori" ? "EORI UE" : "P.IVA VIES UE"}</h2>
        <p style="font-size:12px; color:#64748b; margin-top:0;">Data/Ora consultazione: ${taxResult.request_date || new Date().toISOString()}</p>
        <hr style="margin:16px 0; border:none; border-top:1px solid #cbd5e1;" />
        <p><strong>Codice:</strong> ${taxResult.code}</p>
        <p><strong>Esito:</strong> ${taxResult.valid ? "VALIDO" : "NON VALIDO"}</p>
        <p><strong>Ragione Sociale:</strong> ${taxResult.company_name || "-"}</p>
        <p><strong>Indirizzo:</strong> ${taxResult.address || "-"}</p>
        <p><strong>Note:</strong> ${taxResult.note || ""}</p>
        <button onclick="window.print()" style="margin-top:24px; padding:8px 16px;">Stampa / Salva PDF</button>
      </body></html>
    `);
    w.document.close();
  };

  const handleHsSearch = async () => {
    try {
      const r = await api.get(`/customs-tools/hs-search?q=${encodeURIComponent(hsQuery)}`);
      setHsItems(r.data.items || []);
      setHsFallback(!!r.data.fallback);
    } catch {
      toast.error("Errore ricerca HS Code");
    }
  };

  const handleEstimateDuties = async () => {
    try {
      const r = await api.post("/customs-tools/estimate-duties", dutyForm);
      setDutyResult(r.data);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore calcolo dazi");
    }
  };

  const handleSignatureUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setSignatureB64(reader.result || "");
    reader.readAsDataURL(file);
  };

  const handleGenerateProforma = async () => {
    try {
      const payload = { ...prof, signature_base64: signatureB64 };
      const r = await api.post("/customs-tools/generate-proforma-pdf", payload, { responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([r.data], { type: "application/pdf" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `${prof.invoice_number || "PROFORMA"}.pdf`;
      a.click();
      window.URL.revokeObjectURL(url);
      toast.success("PDF generato e scaricato!");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore generazione PDF");
    }
  };

  const handleUploadCde = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setMrnUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const r = await api.post("/customs-tools/mrn/upload-cde", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      toast.success(`CDE acquisita! MRN: ${r.data.mrn || "N/D"}`);
      setMrnRecords((prev) => [r.data, ...prev]);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Impossibile leggere la CDE");
    } finally {
      setMrnUploading(false);
    }
  };

  const updateItem = (idx, key, val) => {
    setProf((p) => {
      const next = [...p.items];
      next[idx] = { ...next[idx], [key]: val };
      return { ...p, items: next };
    });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-black tracking-tight" style={{ fontFamily: "Chivo" }}>
          Trade & Dogana Tools
        </h1>
        <p className="text-sm text-slate-600 mt-1">
          Controllore tratte, avvisi operativi corrieri, validazione indirizzi, verifica VIES/EORI, stima dazi, Proforma PDF (EUDR/PID) e Registro CDE/MRN.
        </p>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
        {TABS.map(({ id, label, icon: Icon }) => (
          <Button
            key={id}
            variant={tab === id ? "default" : "outline"}
            onClick={() => setTab(id)}
            className={`rounded-sm ${tab === id ? "bg-orange-600 hover:bg-orange-700" : ""}`}
          >
            <Icon size={16} className="mr-2" />
            {label}
          </Button>
        ))}
      </div>

      {/* TAB 1: CONTROLLORE TRATTE & BACHECA AVVISI */}
      {tab === "controller" && (
        <div className="space-y-6">
          <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
            <div className="flex flex-wrap items-end gap-4">
              <div className="w-72">
                <Label>Paese di destinazione</Label>
                <select
                  className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-3 text-sm bg-white"
                  value={ruleCountry}
                  onChange={(e) => setRuleCountry(e.target.value)}
                >
                  {COUNTRIES.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>
              {ruleLoading && <span className="text-sm text-slate-500">Caricamento...</span>}
            </div>

            {ruleData && (
              <div className="space-y-4 pt-2">
                <div className="bg-slate-50 border border-slate-200 rounded-sm p-4 text-sm space-y-1.5">
                  <div className="font-bold flex items-center gap-2 text-slate-900">
                    <Info size={18} className="text-orange-600 shrink-0" />
                    <span>Codice fiscale destinatario: {ruleData.tax_id_label}</span>
                  </div>
                  <p className="text-slate-700 text-xs leading-relaxed">{ruleData.tax_id_help}</p>
                  <div className="pt-2 flex flex-wrap gap-3 text-xs">
                    <Badge variant="outline">
                      De Minimis: {ruleData.de_minimis_eur >= 99999 ? "Porto Franco" : `€ ${ruleData.de_minimis_eur}`}
                    </Badge>
                    <Badge variant="outline">
                      {ruleData.vat_name}: {ruleData.vat_pct}%
                    </Badge>
                    <Badge variant="outline">Oneri sdoganamento medi: € {ruleData.clearance_fee_eur}</Badge>
                  </div>
                </div>

                {(ruleData.general_alerts || []).map((a, i) => (
                  <div key={i} className="flex items-start gap-2 text-sm bg-amber-50 border border-amber-200 text-amber-900 p-3 rounded-sm">
                    <WarningCircle size={18} className="shrink-0 mt-0.5" />
                    <span>{a}</span>
                  </div>
                ))}

                <div className="grid md:grid-cols-2 gap-3">
                  {Object.entries(ruleData.carriers || {}).map(([cid, info]) => (
                    <div key={cid} className="border border-slate-200 rounded-sm p-4 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-black uppercase">{cid === "tnt" ? "FedEx" : cid}</span>
                        <Badge
                          className={
                            info.status === "green"
                              ? "bg-green-100 text-green-800"
                              : info.status === "red"
                              ? "bg-red-100 text-red-800"
                              : "bg-amber-100 text-amber-800"
                          }
                        >
                          {info.paperless ? "Paperless OK" : "Copie Cartacee"}
                        </Badge>
                      </div>
                      <p className="text-xs text-slate-600">{info.note}</p>
                      <div className="text-xs text-slate-500 pt-1">
                        Max {info.max_kg} kg · Resa DDP: {info.ddp_allowed ? "Ammessa" : "Non ammessa"}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Bacheca Interna Avvisi Corrieri */}
          <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-3">
            <div className="flex items-center gap-2 font-bold text-slate-900">
              <Megaphone size={18} className="text-orange-600" />
              Avvisi Operativi & Scioperi Corrieri
            </div>
            {alerts.length === 0 ? (
              <p className="text-xs text-slate-500">
                Nessun avviso straordinario o blocco attivo al momento. Tutte le reti corrieri risultano regolari.
              </p>
            ) : (
              <div className="space-y-2">
                {alerts.map((al) => (
                  <div key={al.id} className="border border-amber-200 bg-amber-50/70 rounded-sm p-3 text-sm">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-amber-900">{al.title}</span>
                      {al.carrier && <Badge variant="outline">{al.carrier.toUpperCase()}</Badge>}
                    </div>
                    <p className="text-xs text-amber-800 mt-1">{al.message}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: VALIDATORE INDIRIZZI */}
      {tab === "address" && (
        <form onSubmit={handleValidateAddress} className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
          <div className="grid md:grid-cols-3 gap-4">
            <div className="md:col-span-2">
              <Label>Via e numero civico</Label>
              <Input
                value={addrForm.address}
                onChange={(e) => setAddrForm({ ...addrForm, address: e.target.value })}
                placeholder="es. Via Roma 10"
                required
              />
            </div>
            <div>
              <Label>CAP</Label>
              <Input
                value={addrForm.postal_code}
                onChange={(e) => setAddrForm({ ...addrForm, postal_code: e.target.value })}
                placeholder="20121"
                required
              />
            </div>
            <div>
              <Label>Città</Label>
              <Input
                value={addrForm.city}
                onChange={(e) => setAddrForm({ ...addrForm, city: e.target.value })}
                placeholder="Milano"
                required
              />
            </div>
            <div>
              <Label>Provincia / Stato</Label>
              <Input
                value={addrForm.province}
                onChange={(e) => setAddrForm({ ...addrForm, province: e.target.value })}
                placeholder="MI"
              />
            </div>
            <div>
              <Label>Paese (ISO 2 lettere)</Label>
              <Input
                value={addrForm.country}
                onChange={(e) => setAddrForm({ ...addrForm, country: e.target.value.toUpperCase() })}
                maxLength={2}
                required
              />
            </div>
          </div>
          <Button type="submit" disabled={addrLoading} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
            {addrLoading ? "Verifica in corso..." : "Verifica Indirizzo"}
          </Button>
          {addrResult && (
            <div className="border border-slate-200 bg-slate-50 rounded-sm p-4 space-y-2 text-sm">
              <div className="flex flex-wrap items-center gap-2 font-bold">
                {addrResult.resolved ? (
                  <CheckCircle size={20} className="text-green-600" />
                ) : (
                  <WarningCircle size={20} className="text-amber-600" />
                )}
                <span>{addrResult.resolved ? "Indirizzo valido" : "Indirizzo da ricontrollare"}</span>
                <Badge variant="outline">{addrResult.is_residential ? "Residenziale" : addrResult.classification}</Badge>
                <span className="text-xs text-slate-500 ml-auto">Fonte: {addrResult.source}</span>
              </div>
              {(addrResult.messages || []).map((m, i) => (
                <div key={i} className="text-xs text-amber-800">{m}</div>
              ))}
            </div>
          )}
        </form>
      )}

      {/* TAB 3: VIES & EORI */}
      {tab === "tax" && (
        <form onSubmit={handleVerifyTax} className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
          <p className="text-xs text-slate-600">
            <strong>VIES:</strong> verifica Partite IVA intra-UE per fatturazione non imponibile.{" "}
            <strong>EORI:</strong> codice doganale obbligatorio per spedizioni Extra-UE (da riportare in Proforma).
          </p>
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-40">
              <Label>Tipo verifica</Label>
              <select
                className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-3 text-sm bg-white"
                value={taxKind}
                onChange={(e) => setTaxKind(e.target.value)}
              >
                <option value="vat">P.IVA UE (VIES)</option>
                <option value="eori">Codice EORI</option>
              </select>
            </div>
            <div className="flex-1 min-w-[220px]">
              <Label>Codice (con prefisso Paese)</Label>
              <Input
                value={taxCode}
                onChange={(e) => setTaxCode(e.target.value)}
                placeholder="es. IT01234567890 oppure DE123456789"
                required
              />
            </div>
            <Button type="submit" disabled={taxLoading} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
              {taxLoading ? "Controllo..." : "Verifica"}
            </Button>
          </div>
          {taxResult && (
            <div className="border border-slate-200 bg-slate-50 rounded-sm p-4 space-y-3 text-sm">
              <div className="space-y-1">
                <div className="font-bold flex items-center gap-2">
                  {taxResult.valid ? (
                    <CheckCircle size={20} className="text-green-600" />
                  ) : (
                    <WarningCircle size={20} className="text-red-600" />
                  )}
                  <span>{taxResult.code} — {taxResult.valid ? "VALIDO" : "NON VALIDO"}</span>
                </div>
                {taxResult.company_name && <div><strong>Ragione sociale:</strong> {taxResult.company_name}</div>}
                {taxResult.address && <div><strong>Indirizzo:</strong> {taxResult.address}</div>}
                <div className="text-xs text-slate-600 pt-1">{taxResult.note}</div>
              </div>
              <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-200">
                <Button type="button" size="sm" variant="outline" onClick={() => applyTaxToProforma("sender")} className="rounded-sm">
                  <ArrowRight size={14} className="mr-1.5" /> Usa nella Proforma (Mittente)
                </Button>
                <Button type="button" size="sm" variant="outline" onClick={() => applyTaxToProforma("recipient")} className="rounded-sm">
                  <ArrowRight size={14} className="mr-1.5" /> Usa nella Proforma (Destinatario)
                </Button>
                <Button type="button" size="sm" variant="outline" onClick={printTaxReceipt} className="rounded-sm">
                  <Printer size={14} className="mr-1.5" /> Stampa / Salva Ricevuta
                </Button>
              </div>
            </div>
          )}
        </form>
      )}

      {/* TAB 4: HS & STIMA DAZI */}
      {tab === "duties" && (
        <div className="grid lg:grid-cols-2 gap-6">
          <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
            <h3 className="font-bold">Ricerca Codice Doganale (HS Code)</h3>
            <div className="flex gap-2">
              <Input
                value={hsQuery}
                onChange={(e) => setHsQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleHsSearch()}
                placeholder="es. sciarpa, bulloni, scarpe, vino, caffè..."
              />
              <Button onClick={handleHsSearch} variant="outline" className="rounded-sm">Cerca</Button>
            </div>
            {hsFallback && (
              <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 p-2 rounded-sm">
                Nessuna corrispondenza esatta: ti mostriamo le macro-categorie più comuni tra cui scegliere.
              </div>
            )}
            <div className="max-h-80 overflow-y-auto divide-y divide-slate-100 border border-slate-200 rounded-sm">
              {hsItems.map((it) => {
                const isSelected = selectedHs?.hs === it.hs;
                return (
                  <div
                    key={it.hs}
                    className={`p-3 text-sm cursor-pointer flex items-center justify-between gap-2 transition-colors ${
                      isSelected
                        ? "bg-orange-50 border-l-4 border-orange-600"
                        : "hover:bg-slate-50 border-l-4 border-transparent"
                    }`}
                    onClick={() => {
                      setSelectedHs(it);
                      setDutyForm((f) => ({ ...f, duty_percent: it.duty_pct }));
                    }}
                  >
                    <div>
                      <div className="font-bold flex flex-wrap items-center gap-1.5">
                        <span>{it.hs} · {it.category}</span>
                        {it.eudr && <Badge className="bg-amber-100 text-amber-800 text-[10px]">EUDR</Badge>}
                        {isSelected && <Badge className="bg-orange-600 text-white text-[10px]">Selezionato</Badge>}
                      </div>
                      <div className="text-xs text-slate-600">{it.desc}</div>
                    </div>
                    <Badge variant="outline">~{it.duty_pct}%</Badge>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
            <h3 className="font-bold">Stima Dazi & IVA Import (Costo zero)</h3>
            {selectedHs && (
              <div className="text-xs bg-orange-50 border border-orange-200 text-orange-900 p-2.5 rounded-sm">
                <strong>HS Selezionato:</strong> {selectedHs.hs} — {selectedHs.desc} (dazio medio ~{selectedHs.duty_pct}%)
              </div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <Label>Paese Destinazione</Label>
                <select
                  className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-3 text-sm bg-white"
                  value={dutyForm.destination_country}
                  onChange={(e) => setDutyForm({ ...dutyForm, destination_country: e.target.value })}
                >
                  {COUNTRIES.map((c) => <option key={c.code} value={c.code}>{c.label}</option>)}
                </select>
              </div>
              <div>
                <Label>Incoterms</Label>
                <select
                  className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-3 text-sm bg-white"
                  value={dutyForm.incoterms}
                  onChange={(e) => setDutyForm({ ...dutyForm, incoterms: e.target.value })}
                >
                  <option value="DAP">DAP (Paga destinatario)</option>
                  <option value="DDP">DDP (Paga mittente)</option>
                </select>
              </div>
              <div>
                <Label>Valore merce (€)</Label>
                <Input type="number" value={dutyForm.goods_value_eur} onChange={(e) => setDutyForm({ ...dutyForm, goods_value_eur: Number(e.target.value) })} />
              </div>
              <div>
                <Label>Costo trasporto (€)</Label>
                <Input type="number" value={dutyForm.shipping_cost_eur} onChange={(e) => setDutyForm({ ...dutyForm, shipping_cost_eur: Number(e.target.value) })} />
              </div>
              <div className="col-span-2">
                <Label>Dazio stimato (%) — auto-compilato cliccando un HS Code a sinistra</Label>
                <Input type="number" step="0.1" value={dutyForm.duty_percent} onChange={(e) => setDutyForm({ ...dutyForm, duty_percent: Number(e.target.value) })} />
              </div>
            </div>
            <Button onClick={handleEstimateDuties} className="bg-orange-600 hover:bg-orange-700 rounded-sm w-full">
              Calcola Stima Doganale
            </Button>
            {dutyResult && (
              <div className="bg-slate-50 border border-slate-200 rounded-sm p-4 text-sm space-y-1">
                <div className="font-bold text-orange-700 text-base">
                  Totale oneri stimati: € {dutyResult.total_customs_estimate_eur.toFixed(2)} ({dutyResult.payer})
                </div>
                <div>Dazi ({dutyResult.duty_percent}%): € {dutyResult.estimated_duty_eur.toFixed(2)}</div>
                <div>{dutyResult.vat_name} ({dutyResult.vat_percent}%): € {dutyResult.estimated_vat_eur.toFixed(2)}</div>
                <div>Sdoganamento corriere: € {dutyResult.carrier_clearance_eur.toFixed(2)}</div>
                {dutyResult.ddp_advancement_eur > 0 && (
                  <div className="text-slate-700 font-medium">
                    Diritto anticipo dazi (Resa DDP): € {dutyResult.ddp_advancement_eur.toFixed(2)}
                  </div>
                )}
                {dutyResult.below_de_minimis && (
                  <div className="text-green-700 font-semibold text-xs pt-1">
                    Sotto la soglia De Minimis (€ {dutyResult.de_minimis_eur}) — probabile esenzione dazi/IVA.
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 5: PROFORMA PDF */}
      {tab === "proforma" && (
        <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-5">
          <div className="grid md:grid-cols-4 gap-3">
            <div>
              <Label>Tipo Documento</Label>
              <select className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-2 text-sm bg-white" value={prof.doc_type} onChange={(e) => setProf({ ...prof, doc_type: e.target.value })}>
                <option value="PROFORMA INVOICE">Proforma Invoice</option>
                <option value="COMMERCIAL INVOICE">Commercial Invoice</option>
              </select>
            </div>
            <div>
              <Label>Numero Doc.</Label>
              <Input value={prof.invoice_number} onChange={(e) => setProf({ ...prof, invoice_number: e.target.value })} />
            </div>
            <div>
              <Label title="DAP: dazi a carico destinatario. DDP: a carico mittente. EXW/FCA: ritiro organizzato dal compratore.">
                Incoterms
              </Label>
              <select className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-2 text-sm bg-white" value={prof.incoterms} onChange={(e) => setProf({ ...prof, incoterms: e.target.value })}>
                <option value="DAP">DAP (Consigliato)</option>
                <option value="DDP">DDP</option>
                <option value="EXW">EXW (Franco Fabbrica)</option>
                <option value="FCA">FCA (Franco Vettore)</option>
              </select>
            </div>
            <div>
              <Label>Valuta</Label>
              <select className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-2 text-sm bg-white" value={prof.currency} onChange={(e) => setProf({ ...prof, currency: e.target.value })}>
                <option value="EUR">EUR</option>
                <option value="USD">USD</option>
                <option value="GBP">GBP</option>
                <option value="CHF">CHF</option>
              </select>
            </div>
          </div>

          <div className="grid md:grid-cols-2 gap-4">
            <div className="space-y-2 border border-slate-200 p-4 rounded-sm">
              <div className="font-bold text-sm">Mittente / Esportatore</div>
              <Input placeholder="Ragione Sociale" value={prof.sender_name} onChange={(e) => setProf({ ...prof, sender_name: e.target.value })} />
              <div className="grid grid-cols-2 gap-2">
                <Input placeholder="P.IVA" value={prof.sender_vat} onChange={(e) => setProf({ ...prof, sender_vat: e.target.value })} />
                <Input placeholder="Codice EORI" value={prof.sender_eori} onChange={(e) => setProf({ ...prof, sender_eori: e.target.value })} />
              </div>
              <Input placeholder="Indirizzo" value={prof.sender_address} onChange={(e) => setProf({ ...prof, sender_address: e.target.value })} />
              <div className="grid grid-cols-3 gap-2">
                <Input className="col-span-2" placeholder="CAP e Città" value={prof.sender_city_zip} onChange={(e) => setProf({ ...prof, sender_city_zip: e.target.value })} />
                <Input placeholder="IT" value={prof.sender_country} onChange={(e) => setProf({ ...prof, sender_country: e.target.value.toUpperCase() })} />
              </div>
            </div>

            <div className="space-y-2 border border-slate-200 p-4 rounded-sm">
              <div className="font-bold text-sm">Destinatario / Importatore</div>
              <Input placeholder="Ragione Sociale / Nome" value={prof.recipient_name} onChange={(e) => setProf({ ...prof, recipient_name: e.target.value })} />
              <div className="grid grid-cols-2 gap-2">
                <Input placeholder="Tax ID (es. CPF/CNPJ/EIN)" value={prof.recipient_vat} onChange={(e) => setProf({ ...prof, recipient_vat: e.target.value })} />
                <Input placeholder="Telefono" value={prof.recipient_phone} onChange={(e) => setProf({ ...prof, recipient_phone: e.target.value })} />
              </div>
              <Input placeholder="Indirizzo" value={prof.recipient_address} onChange={(e) => setProf({ ...prof, recipient_address: e.target.value })} />
              <div className="grid grid-cols-3 gap-2">
                <Input className="col-span-2" placeholder="CAP e Città" value={prof.recipient_city_zip} onChange={(e) => setProf({ ...prof, recipient_city_zip: e.target.value })} />
                <Input placeholder="US" value={prof.recipient_country} onChange={(e) => setProf({ ...prof, recipient_country: e.target.value.toUpperCase() })} />
              </div>
            </div>
          </div>

          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="font-bold text-sm">Articoli (con campi opzionali EUDR & PID)</span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() =>
                  setProf((p) => ({
                    ...p,
                    items: [...p.items, { description: "", hs_code: "", origin_country: "IT", quantity: 1, unit_weight_kg: 1, unit_value: 10, merchant_pid: "", standard_pid: "", non_standard_pid: "", eudr_applicable: false, eudr_cy_code: "C716", eudr_dds_ref: "" }],
                  }))
                }
              >
                <Plus size={14} className="mr-1" /> Aggiungi riga
              </Button>
            </div>
            {prof.items.map((it, idx) => (
              <div key={idx} className="border border-slate-200 rounded-sm p-3 space-y-2 bg-slate-50/50">
                <div className="grid md:grid-cols-6 gap-2">
                  <Input className="md:col-span-2" placeholder="Descrizione merce" value={it.description} onChange={(e) => updateItem(idx, "description", e.target.value)} />
                  <Input placeholder="HS Code" value={it.hs_code} onChange={(e) => updateItem(idx, "hs_code", e.target.value)} />
                  <Input placeholder="Origine (IT)" value={it.origin_country} onChange={(e) => updateItem(idx, "origin_country", e.target.value.toUpperCase())} />
                  <Input type="number" placeholder="Q.tà" value={it.quantity} onChange={(e) => updateItem(idx, "quantity", Number(e.target.value))} />
                  <div className="flex gap-1">
                    <Input type="number" step="0.01" placeholder="Val. Unit." value={it.unit_value} onChange={(e) => updateItem(idx, "unit_value", Number(e.target.value))} />
                    {prof.items.length > 1 && (
                      <Button variant="ghost" size="icon" onClick={() => setProf((p) => ({ ...p, items: p.items.filter((_, i) => i !== idx) }))}>
                        <Trash size={14} className="text-red-500" />
                      </Button>
                    )}
                  </div>
                </div>
                <div className="grid md:grid-cols-4 gap-2 pt-1">
                  <Input className="text-xs h-8" placeholder="SKU / M-PID (opz.)" value={it.merchant_pid} onChange={(e) => updateItem(idx, "merchant_pid", e.target.value)} />
                  <Input className="text-xs h-8" placeholder="EAN / S-PID (opz.)" value={it.standard_pid} onChange={(e) => updateItem(idx, "standard_pid", e.target.value)} />
                  <Input className="text-xs h-8" placeholder="NS-PID Produttore (opz.)" value={it.non_standard_pid} onChange={(e) => updateItem(idx, "non_standard_pid", e.target.value)} />
                  <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                    <input type="checkbox" checked={it.eudr_applicable} onChange={(e) => updateItem(idx, "eudr_applicable", e.target.checked)} />
                    Soggetto EUDR
                  </label>
                </div>
                {it.eudr_applicable && (
                  <div className="grid grid-cols-2 gap-2 pt-1">
                    <Input className="text-xs h-8" placeholder="cyCode (es. C716 / C717)" value={it.eudr_cy_code} onChange={(e) => updateItem(idx, "eudr_cy_code", e.target.value)} />
                    <Input className="text-xs h-8" placeholder="Rif. Due Diligence Statement (DDS)" value={it.eudr_dds_ref} onChange={(e) => updateItem(idx, "eudr_dds_ref", e.target.value)} />
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 pt-4">
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={prof.include_truth_declaration}
                  onChange={(e) => setProf({ ...prof, include_truth_declaration: e.target.checked })}
                />
                Includi Dichiarazione di Veridicità in inglese
              </label>
              <div className="text-xs text-slate-600">
                Carica timbro/firma (PNG/JPG, opz.):{" "}
                <input type="file" accept="image/png,image/jpeg" onChange={handleSignatureUpload} className="ml-1" />
              </div>
            </div>
            <Button onClick={handleGenerateProforma} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
              <FilePdf size={18} className="mr-2" />
              Genera & Scarica PDF
            </Button>
          </div>
        </div>
      )}

      {/* TAB 6: REGISTRO CDE / MRN */}
      {tab === "mrn" && (
        <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4 border border-dashed border-slate-300 bg-slate-50 rounded-sm p-5">
            <div>
              <div className="font-bold">Carica PDF CDE / Notifica MRN (es. DHL CDE_*.pdf)</div>
              <p className="text-xs text-slate-600">
                Il sistema estrae automaticamente MRN (18 caratteri), AWB, Valore, Destinazione e Data di uscita per monitorare la scadenza IVA dei 90 giorni.
              </p>
            </div>
            <label className="cursor-pointer bg-orange-600 hover:bg-orange-700 text-white text-sm font-medium px-4 py-2 rounded-sm flex items-center gap-2">
              <UploadSimple size={16} />
              {mrnUploading ? "Lettura PDF..." : "Carica PDF CDE"}
              <input type="file" accept="application/pdf" className="hidden" onChange={handleUploadCde} />
            </label>
          </div>

          <div className="overflow-x-auto border border-slate-200 rounded-sm">
            <table className="w-full text-sm">
              <thead className="bg-slate-100 text-left text-xs uppercase text-slate-600">
                <tr>
                  <th className="p-3">MRN</th>
                  <th className="p-3">AWB</th>
                  <th className="p-3">Rif. Fattura</th>
                  <th className="p-3">Dest.</th>
                  <th className="p-3">Valore (€)</th>
                  <th className="p-3">Data Uscita</th>
                  <th className="p-3">Stato</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {mrnRecords.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="p-6 text-center text-slate-500 text-xs">
                      Nessuna CDE/MRN registrata. Carica un PDF per estrarre automaticamente i dati.
                    </td>
                  </tr>
                ) : (
                  mrnRecords.map((rec) => (
                    <tr key={rec.id}>
                      <td className="p-3 font-mono font-bold">{rec.mrn || "-"}</td>
                      <td className="p-3 font-mono">{rec.awb || "-"}</td>
                      <td className="p-3">{rec.invoice_ref || "-"}</td>
                      <td className="p-3">{rec.destination_country || "-"}</td>
                      <td className="p-3">{rec.value_eur || "-"}</td>
                      <td className="p-3">{rec.exit_date || "-"}</td>
                      <td className="p-3">
                        <Badge className={rec.status === "exit_confirmed" ? "bg-green-100 text-green-800" : "bg-amber-100 text-amber-800"}>
                          {rec.status === "exit_confirmed" ? "Visto Uscire OK" : "In attesa uscita"}
                        </Badge>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
