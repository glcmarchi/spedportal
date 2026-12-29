import React, { useEffect, useState, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import CarrierLogo from "@/components/CarrierLogo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import {
  FileText,
  CheckCircle,
  Prohibit,
  PaperPlaneTilt,
  Sparkle,
  ArrowsClockwise,
  Truck,
  Package,
  Printer,
  ArrowRight,
  CreditCard,
  CurrencyEur,
  Buildings,
  MapPin,
  Cube,
  Info,
  MagnifyingGlass,
  Lightning,
  LockKey,
} from "@phosphor-icons/react";

const STATUS_BADGES = {
  pending: { label: "In attesa di offerta", cls: "bg-amber-100 text-amber-900 border-amber-300" },
  quoted: { label: "Offerta inviata", cls: "bg-blue-100 text-blue-900 border-blue-300" },
  accepted_manual: { label: "Accettata (Da affidare)", cls: "bg-purple-100 text-purple-900 border-purple-300" },
  converted: { label: "Convertita in Spedizione", cls: "bg-emerald-100 text-emerald-900 border-emerald-300" },
  completed_manual: { label: "Spedizione Confermata", cls: "bg-emerald-100 text-emerald-900 border-emerald-300" },
  rejected: { label: "Non evadibile", cls: "bg-red-100 text-red-900 border-red-200" },
  declined: { label: "Rifiutata dal cliente", cls: "bg-slate-200 text-slate-700 border-slate-300" },
};

function triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function getRateKey(q) {
  return `${q.carrier_id}:${q.service_type || ""}:${q.is_alternative ? "alt" : "std"}`;
}

export default function QuoteRequests() {
  const nav = useNavigate();
  const { user, refresh } = useAuth();
  const isAgency = ["reseller_admin", "super_admin", "admin"].includes(user?.role);
  const isInstantBilling = (user?.billing_type || "instant") === "instant" && user?.role !== "super_admin";

  const [items, setItems] = useState([]);
  const [counters, setCounters] = useState({
    total: 0,
    pending: 0,
    quoted: 0,
    accepted_manual: 0,
    converted: 0,
    closed: 0,
  });
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");

  // Modale Dettaglio Richiesta
  const [detailTarget, setDetailTarget] = useState(null);

  // Modale Prepara / Invia Offerta (Agenzia)
  const [offerTarget, setOfferTarget] = useState(null);
  const [offerForm, setOfferForm] = useState({
    offer_mode: "portal_carrier",
    carrier_id: "",
    carrier_name: "",
    service_type: "",
    quoted_price: "",
    estimated_agency_cost: "",
    transit_days: 2,
    valid_days: 7,
    agency_notes: "",
  });
  const [selectedRateKey, setSelectedRateKey] = useState("");
  const [agencyRates, setAgencyRates] = useState(null);
  const [calcLoading, setCalcLoading] = useState(false);
  const [sendingOffer, setSendingOffer] = useState(false);

  // Modale Rifiuta (Agenzia o Cliente)
  const [rejectTarget, setRejectTarget] = useState(null);
  const [rejectReason, setRejectReason] = useState("");
  const [rejecting, setRejecting] = useState(false);

  // Modale Conferma Accettazione (Cliente)
  const [acceptTarget, setAcceptTarget] = useState(null);
  const [accepting, setAccepting] = useState(false);

  // Modale Completa Spedizione Dedicata / Manuale (Agenzia)
  const [manualTarget, setManualTarget] = useState(null);
  const [manualForm, setManualForm] = useState({
    carrier_name: "",
    tracking_number: "",
    agency_notes: "",
  });
  const [completingManual, setCompletingManual] = useState(false);

  const load = async (st = statusFilter) => {
    setLoading(true);
    try {
      const qs = st && st !== "all" ? `?status=${encodeURIComponent(st)}` : "";
      const r = await api.get(`/rfq${qs}`);
      setItems(r.data?.items || []);
      if (r.data?.counters) setCounters(r.data.counters);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore caricamento quotazioni");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(statusFilter);
  }, [statusFilter]);

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter((it) => {
      const snd = it.quote_payload?.sender || {};
      const rec = it.quote_payload?.recipient || {};
      const hay = [
        it.code,
        it.client_company_name,
        snd.city,
        snd.country,
        rec.city,
        rec.country,
        rec.company_name,
        it.quote_payload?.goods_description,
        it.tracking_number,
        it.offer?.carrier_name,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });
  }, [items, search]);

  const allAgencyRateOptions = useMemo(() => {
    if (!agencyRates) return [];
    return [...(agencyRates.quotes || []), ...(agencyRates.alternative_quotes || [])];
  }, [agencyRates]);

  const calculateAgencyRates = async (rfqId, existingOffer = null) => {
    if (!rfqId) return;
    setCalcLoading(true);
    try {
      const r = await api.post(`/rfq/${rfqId}/calculate-agency-rates`);
      setAgencyRates(r.data);
      const list = [...(r.data?.quotes || []), ...(r.data?.alternative_quotes || [])];

      if (list.length === 0) {
        if (!existingOffer || existingOffer.offer_mode !== "portal_carrier") {
          setOfferForm((f) => ({
            ...f,
            offer_mode: "manual_custom",
            carrier_id: "custom",
            carrier_name: f.carrier_name || "Trasporto Dedicato / Pallet",
          }));
        }
        return;
      }

      if (existingOffer && existingOffer.offer_mode === "portal_carrier" && existingOffer.carrier_id) {
        const matched =
          list.find(
            (q) =>
              q.carrier_id === existingOffer.carrier_id &&
              (q.service_type || "") === (existingOffer.service_type || "")
          ) || list.find((q) => q.carrier_id === existingOffer.carrier_id);
        if (matched) {
          const cost = Number(matched.reseller_cost ?? matched.cost ?? matched.price ?? 0);
          setSelectedRateKey(getRateKey(matched));
          setOfferForm((f) => ({
            ...f,
            offer_mode: "portal_carrier",
            carrier_id: matched.carrier_id,
            carrier_name: matched.carrier_name,
            service_type: matched.service_type || "",
            estimated_agency_cost: cost > 0 ? cost.toFixed(2) : "",
            transit_days: matched.transit_days || 2,
          }));
        }
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore calcolo tariffe corrieri");
    } finally {
      setCalcLoading(false);
    }
  };

  // --- Agenzia: Apertura modale offerta + calcolo automatico tariffe ---
  const openOfferModal = (rfq) => {
    setOfferTarget(rfq);
    setAgencyRates(null);
    setSelectedRateKey("");
    const existing = rfq.offer;
    if (existing) {
      setOfferForm({
        offer_mode: existing.offer_mode || "portal_carrier",
        carrier_id: existing.carrier_id && existing.carrier_id !== "custom" ? existing.carrier_id : "",
        carrier_name: existing.carrier_name || "",
        service_type: existing.service_type || "",
        quoted_price: existing.quoted_price != null ? String(existing.quoted_price) : "",
        estimated_agency_cost: existing.estimated_agency_cost != null ? String(existing.estimated_agency_cost) : "",
        transit_days: existing.transit_days || 2,
        valid_days: existing.valid_days || 7,
        agency_notes: existing.agency_notes || "",
      });
    } else {
      setOfferForm({
        offer_mode: "portal_carrier",
        carrier_id: "",
        carrier_name: "",
        service_type: "",
        quoted_price: "",
        estimated_agency_cost: "",
        transit_days: 2,
        valid_days: 7,
        agency_notes: "",
      });
    }
    calculateAgencyRates(rfq.id, existing || null);
  };

  const pickAgencyRate = (q) => {
    const cost = Number(q.reseller_cost ?? q.cost ?? q.price ?? 0);
    const suggested = Math.round(cost * 1.2 * 100) / 100;
    setSelectedRateKey(getRateKey(q));
    setOfferForm((f) => ({
      ...f,
      offer_mode: "portal_carrier",
      carrier_id: q.carrier_id,
      carrier_name: q.carrier_name,
      service_type: q.service_type || "",
      estimated_agency_cost: cost > 0 ? cost.toFixed(2) : "",
      quoted_price: f.quoted_price ? f.quoted_price : suggested > 0 ? suggested.toFixed(2) : "",
      transit_days: q.transit_days || 2,
    }));
  };

  const submitOffer = async () => {
    if (!offerTarget) return;
    if (offerForm.offer_mode === "portal_carrier" && !offerForm.carrier_id) {
      toast.error("Seleziona prima un corriere dalle tariffe calcolate");
      return;
    }
    const priceNum = parseFloat(offerForm.quoted_price);
    if (!priceNum || priceNum <= 0) {
      toast.error("Inserisci un prezzo offerto valido (> 0 €)");
      return;
    }
    if (offerForm.offer_mode === "manual_custom" && !offerForm.carrier_name.trim()) {
      toast.error("Indica il nome del corriere o del servizio dedicato");
      return;
    }
    setSendingOffer(true);
    try {
      await api.post(`/rfq/${offerTarget.id}/offer`, {
        offer_mode: offerForm.offer_mode,
        carrier_id: offerForm.offer_mode === "portal_carrier" ? offerForm.carrier_id : "custom",
        carrier_name: offerForm.carrier_name.trim() || offerForm.carrier_id.toUpperCase(),
        service_type: offerForm.offer_mode === "portal_carrier" ? offerForm.service_type : "",
        quoted_price: priceNum,
        estimated_agency_cost: offerForm.estimated_agency_cost !== "" ? parseFloat(offerForm.estimated_agency_cost) : null,
        transit_days: parseInt(offerForm.transit_days, 10) || 2,
        valid_days: parseInt(offerForm.valid_days, 10) || 7,
        agency_notes: offerForm.agency_notes.trim(),
      });
      toast.success(`Offerta inviata a ${offerTarget.client_company_name}!`);
      setOfferTarget(null);
      load(statusFilter);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore invio offerta");
    } finally {
      setSendingOffer(false);
    }
  };

  // --- Rifiuta (Agenzia -> /reject, Cliente -> /decline) ---
  const submitReject = async () => {
    if (!rejectTarget) return;
    setRejecting(true);
    try {
      const endpoint = isAgency ? `/rfq/${rejectTarget.id}/reject` : `/rfq/${rejectTarget.id}/decline`;
      await api.post(endpoint, { reason: rejectReason.trim() });
      toast.success(isAgency ? "Richiesta marcata come non evadibile" : "Offerta rifiutata");
      setRejectTarget(null);
      setRejectReason("");
      load(statusFilter);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore operazione");
    } finally {
      setRejecting(false);
    }
  };

  // --- Cliente: Accetta Offerta & Converti in Spedizione ---
  const submitAccept = async () => {
    if (!acceptTarget) return;
    setAccepting(true);
    try {
      const r = await api.post(`/rfq/${acceptTarget.id}/accept`);
      if (r.data?.requires_payment && r.data?.checkout_url) {
        window.location.href = r.data.checkout_url;
        return;
      }
      if (r.data?.manual_accepted) {
        toast.success("Offerta dedicata accettata! L'agenzia ha ricevuto la conferma e procederà all'affidamento.");
        setAcceptTarget(null);
        load(statusFilter);
        return;
      }
      await refresh();
      toast.success(`Spedizione creata! Tracking: ${r.data?.shipment?.tracking_number || ""}`);
      setAcceptTarget(null);
      load(statusFilter);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante l'accettazione dell'offerta");
    } finally {
      setAccepting(false);
    }
  };

  // --- Agenzia: Completa Offerta Manuale / Dedicata ---
  const openManualCompleteModal = (rfq) => {
    setManualTarget(rfq);
    setManualForm({
      carrier_name: rfq.offer?.carrier_name || "",
      tracking_number: "",
      agency_notes: "",
    });
  };

  const submitManualComplete = async () => {
    if (!manualTarget) return;
    setCompletingManual(true);
    try {
      await api.post(`/rfq/${manualTarget.id}/complete-manual`, manualForm);
      toast.success("Affidamento dedicato confermato e notificato al cliente!");
      setManualTarget(null);
      load(statusFilter);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore conferma affidamento");
    } finally {
      setCompletingManual(false);
    }
  };

  const downloadLabel = async (rfq) => {
    if (!rfq.shipment_id) return;
    try {
      const r = await api.get(`/shipments/${rfq.shipment_id}/label`, { responseType: "blob" });
      triggerBlobDownload(r.data, `label-${rfq.tracking_number || rfq.code}.pdf`);
    } catch {
      toast.error("Impossibile scaricare l'etichetta PDF");
    }
  };

  // Calcolo margine live dentro modale Offerta Agenzia
  const liveMargin = useMemo(() => {
    const p = parseFloat(offerForm.quoted_price);
    const c = parseFloat(offerForm.estimated_agency_cost);
    if (!p || isNaN(p) || isNaN(c) || offerForm.estimated_agency_cost === "") return null;
    const diff = p - c;
    const pct = c > 0 ? (diff / c) * 100 : 0;
    return { diff, pct };
  }, [offerForm.quoted_price, offerForm.estimated_agency_cost]);

  const renderServicesTags = (qp) => {
    const svc = qp?.services || {};
    const tags = [];
    if (qp?.shipment_category === "documents") tags.push("Documenti");
    if (svc.pickup_requested) tags.push(`Ritiro ${svc.pickup_date || ""}`.trim());
    if (svc.cod && svc.cod_amount > 0) tags.push(`COD €${Number(svc.cod_amount).toFixed(2)}`);
    if (svc.insurance && svc.insurance_value > 0) tags.push(`Assic. €${Number(svc.insurance_value).toFixed(0)}`);
    if (svc.saturday_delivery) tags.push("Sabato");
    if (svc.residential_delivery) tags.push("Privato");
    if (svc.neutral_delivery) tags.push("Neutra");
    if (qp?.customs?.required) tags.push(`Extra-UE ${qp.customs.incoterms || "DAP"}`);
    return tags;
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <div className="label-caps text-orange-600 mb-1 flex items-center gap-1.5">
            <FileText size={14} weight="fill" /> {isAgency ? "Gestione Offerte Agenzia" : "Offerte Dedicate"}
          </div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Quotazioni (RFQ)
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            {isAgency
              ? "Gestisci le richieste di quotazione dei tuoi sub-clienti, verifica i costi reali corrieri e invia offerte convertibili in etichetta con 1 clic."
              : "Monitora le richieste di quotazione inviate alla tua agenzia, confronta le offerte ricevute e convertile subito in spedizione."}
          </p>
        </div>

        <div className="flex gap-2">
          <Button variant="outline" onClick={() => load(statusFilter)} disabled={loading} className="rounded-sm h-10 bg-white">
            <ArrowsClockwise size={15} className={`mr-1.5 ${loading ? "animate-spin" : ""}`} /> Aggiorna
          </Button>
          {!isAgency && (
            <Button onClick={() => nav("/shipments/new")} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-10">
              <Package size={15} className="mr-1.5" /> Nuova Spedizione
            </Button>
          )}
        </div>
      </div>

      {/* KPI Cliccabili */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <button
          type="button"
          onClick={() => setStatusFilter("pending")}
          className={`text-left p-4 rounded-sm border bg-white transition-all ${
            statusFilter === "pending" ? "border-amber-500 ring-1 ring-amber-500/20" : "border-slate-200 hover:border-slate-300"
          }`}
        >
          <div className="label-caps text-amber-800">{isAgency ? "Da Quotare" : "In Attesa Risposta"}</div>
          <div className="text-3xl font-black font-mono text-amber-700 mt-1">{counters.pending}</div>
        </button>

        <button
          type="button"
          onClick={() => setStatusFilter("quoted")}
          className={`text-left p-4 rounded-sm border bg-white transition-all ${
            statusFilter === "quoted" ? "border-blue-600 ring-1 ring-blue-600/20" : "border-slate-200 hover:border-slate-300"
          }`}
        >
          <div className="label-caps text-blue-800">{isAgency ? "Offerte Inviate" : "Offerte da Valutare"}</div>
          <div className="text-3xl font-black font-mono text-blue-700 mt-1">{counters.quoted}</div>
        </button>

        <button
          type="button"
          onClick={() => setStatusFilter("accepted_manual")}
          className={`text-left p-4 rounded-sm border bg-white transition-all ${
            statusFilter === "accepted_manual" ? "border-purple-600 ring-1 ring-purple-600/20" : "border-slate-200 hover:border-slate-300"
          }`}
        >
          <div className="label-caps text-purple-800">Dedicati Accettati</div>
          <div className="text-3xl font-black font-mono text-purple-700 mt-1">{counters.accepted_manual}</div>
        </button>

        <button
          type="button"
          onClick={() => setStatusFilter("converted")}
          className={`text-left p-4 rounded-sm border bg-white transition-all ${
            statusFilter === "converted" ? "border-emerald-600 ring-1 ring-emerald-600/20" : "border-slate-200 hover:border-slate-300"
          }`}
        >
          <div className="label-caps text-emerald-800">Convertite / Spedite</div>
          <div className="text-3xl font-black font-mono text-emerald-700 mt-1">{counters.converted}</div>
        </button>
      </div>

      {/* Barra Filtri */}
      <div className="bg-white border border-slate-200 rounded-sm p-3.5 flex flex-wrap items-center gap-3 text-xs">
        <div className="flex items-center gap-1.5 flex-1 min-w-[220px]">
          <MagnifyingGlass size={15} className="text-slate-400 shrink-0" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Cerca codice RFQ, cliente, città, merce o tracking…"
            className="h-9 rounded-sm text-xs"
          />
        </div>
        <Select value={statusFilter} onValueChange={setStatusFilter}>
          <SelectTrigger className="h-9 w-52 rounded-sm text-xs bg-white">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Tutti gli stati ({counters.total})</SelectItem>
            <SelectItem value="pending">In attesa di offerta ({counters.pending})</SelectItem>
            <SelectItem value="quoted">Offerta inviata ({counters.quoted})</SelectItem>
            <SelectItem value="accepted_manual">Dedicati da affidare ({counters.accepted_manual})</SelectItem>
            <SelectItem value="converted">Convertite / Confermate ({counters.converted})</SelectItem>
            <SelectItem value="closed">Rifiutate / Chiuse ({counters.closed})</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {/* Elenco Quotazioni */}
      {loading ? (
        <div className="bg-white border border-slate-200 rounded-sm p-10 text-center text-slate-400 text-sm">
          Caricamento richieste di quotazione…
        </div>
      ) : filteredItems.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-sm p-12 text-center space-y-2">
          <div className="text-slate-600 font-semibold">Nessuna richiesta di quotazione trovata.</div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            {isAgency
              ? "Quando un sub-cliente richiede una quotazione dedicata dal preventivatore, la richiesta apparirà qui pronta per essere quotata."
              : "Quando una spedizione richiede una quotazione dedicata dal Wizard, potrai inviarla direttamente alla tua agenzia e gestirla qui."}
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {filteredItems.map((rfq) => {
            const qp = rfq.quote_payload || {};
            const snd = qp.sender || {};
            const rec = qp.recipient || {};
            const parcels = qp.parcels || [];
            const badge = STATUS_BADGES[rfq.status] || { label: rfq.status, cls: "bg-slate-100 text-slate-700 border-slate-200" };
            const offer = rfq.offer;
            const tags = renderServicesTags(qp);
            const isExpired = rfq.status === "quoted" && !!rfq.is_expired;
            const offerMargin =
              isAgency && offer && offer.estimated_agency_cost != null
                ? Number(offer.quoted_price || 0) - Number(offer.estimated_agency_cost || 0)
                : null;

            return (
              <div key={rfq.id} className="bg-white border border-slate-200 rounded-sm p-5 space-y-4">
                {/* Riga intestazione card */}
                <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-3">
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-mono font-black text-base text-slate-900">{rfq.code}</span>
                      <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm border ${badge.cls}`}>
                        {badge.label}
                      </span>
                      {isExpired && (
                        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-red-100 text-red-800 border border-red-200">
                          Offerta scaduta
                        </span>
                      )}
                      {isAgency && (
                        <span className="inline-flex items-center gap-1 text-xs font-bold text-slate-800 bg-slate-100 px-2 py-0.5 rounded-sm">
                          <Buildings size={12} weight="fill" className="text-orange-600" />
                          {rfq.client_company_name}
                        </span>
                      )}
                      <span className="text-xs font-mono text-slate-400">
                        {(rfq.created_at || "").slice(0, 16).replace("T", " ")}
                      </span>
                    </div>

                    <div className="text-sm text-slate-800 flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="inline-flex items-center gap-1 font-bold">
                        <MapPin size={14} weight="fill" className="text-orange-600" />
                        {snd.city} ({snd.country || "IT"}) → {rec.city} ({rec.country || "IT"})
                      </span>
                      <span className="text-slate-300">|</span>
                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600">
                        <Cube size={14} className="text-slate-500" />
                        {parcels.length} {parcels.length === 1 ? "collo" : "colli"} · Peso tassato{" "}
                        <b className="text-slate-900">{rfq.billed_weight} kg</b> · Zona <b>{rfq.zone}</b>
                      </span>
                    </div>

                    {qp.goods_description && (
                      <div className="text-xs text-slate-600">
                        Merce: <b className="text-slate-800">{qp.goods_description}</b>
                      </div>
                    )}

                    {tags.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-0.5">
                        {tags.map((t, i) => (
                          <span key={i} className="text-[10px] font-semibold px-2 py-0.5 rounded-sm bg-slate-100 text-slate-700 border border-slate-200">
                            {t}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Azioni rapide destra */}
                  <div className="flex items-center gap-2 flex-wrap shrink-0">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setDetailTarget(rfq)}
                      className="rounded-sm h-9 text-xs"
                    >
                      <Info size={14} className="mr-1" /> Dettagli
                    </Button>

                    {isAgency && (rfq.status === "pending" || rfq.status === "quoted") && (
                      <>
                        <Button
                          size="sm"
                          onClick={() => openOfferModal(rfq)}
                          className="bg-orange-600 hover:bg-orange-700 rounded-sm h-9 text-xs font-bold"
                        >
                          <PaperPlaneTilt size={14} className="mr-1.5" />
                          {rfq.status === "quoted" ? "Modifica Offerta" : "Prepara Offerta"}
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => { setRejectTarget(rfq); setRejectReason(""); }}
                          className="rounded-sm h-9 text-xs border-red-200 text-red-700 hover:bg-red-50"
                        >
                          <Prohibit size={14} className="mr-1" /> Rifiuta
                        </Button>
                      </>
                    )}

                    {isAgency && rfq.status === "accepted_manual" && (
                      <Button
                        size="sm"
                        onClick={() => openManualCompleteModal(rfq)}
                        className="bg-purple-700 hover:bg-purple-800 text-white rounded-sm h-9 text-xs font-bold"
                      >
                        <CheckCircle size={14} className="mr-1.5" /> Registra Affidamento / Tracking
                      </Button>
                    )}

                    {!isAgency && rfq.status === "quoted" && !isExpired && (
                      <>
                        <Button
                          size="sm"
                          onClick={() => setAcceptTarget(rfq)}
                          className="bg-emerald-600 hover:bg-emerald-700 text-white rounded-sm h-9 text-xs font-bold"
                        >
                          {offer?.offer_mode === "manual_custom" ? (
                            <>
                              <CheckCircle size={14} weight="fill" className="mr-1.5" /> Accetta Offerta Dedicata
                            </>
                          ) : isInstantBilling ? (
                            <>
                              <CreditCard size={14} weight="fill" className="mr-1.5" /> Accetta &amp; Paga (€ {Number(offer?.quoted_price || 0).toFixed(2)})
                            </>
                          ) : (
                            <>
                              <Truck size={14} weight="fill" className="mr-1.5" /> Accetta &amp; Spedisci (€ {Number(offer?.quoted_price || 0).toFixed(2)})
                            </>
                          )}
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => { setRejectTarget(rfq); setRejectReason(""); }}
                          className="rounded-sm h-9 text-xs border-slate-300 text-slate-700"
                        >
                          Rifiuta
                        </Button>
                      </>
                    )}

                    {rfq.status === "converted" && rfq.shipment_id && (
                      <>
                        <Button
                          size="sm"
                          onClick={() => downloadLabel(rfq)}
                          className="bg-orange-600 hover:bg-orange-700 rounded-sm h-9 text-xs font-bold"
                        >
                          <Printer size={14} className="mr-1.5" /> Etichetta
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => nav(`/shipments/${rfq.shipment_id}`)}
                          className="rounded-sm h-9 text-xs"
                        >
                          Vai alla Spedizione <ArrowRight size={13} className="ml-1" />
                        </Button>
                      </>
                    )}
                  </div>
                </div>

                {/* Dettaglio routing (solo Agenzia) + Note cliente */}
                {((isAgency && rfq.block_reason) || rfq.client_notes) && (
                  <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 text-xs space-y-1">
                    {isAgency && rfq.block_reason && (
                      <div className="text-slate-600">
                        <b>Origine richiesta (uso interno):</b> {rfq.block_reason}
                      </div>
                    )}
                    {rfq.client_notes && (
                      <div className="text-slate-800">
                        <b>Note cliente:</b> {rfq.client_notes}
                      </div>
                    )}
                  </div>
                )}

                {/* Box Offerta Agenzia */}
                {offer && (
                  <div className="bg-emerald-50/60 border border-emerald-200 rounded-sm p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
                    <div className="flex items-start gap-3">
                      {offer.offer_mode === "portal_carrier" && offer.carrier_id !== "custom" ? (
                        <CarrierLogo carrierId={offer.carrier_id} carrierName={offer.carrier_name} serviceType={offer.service_type} size="sm" />
                      ) : (
                        <div className="w-10 h-10 rounded-sm bg-slate-900 text-white flex items-center justify-center shrink-0">
                          <Truck size={18} weight="fill" />
                        </div>
                      )}
                      <div className="space-y-0.5 text-xs">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-bold text-sm text-slate-900">{offer.carrier_name}</span>
                          {offer.offer_mode === "manual_custom" ? (
                            <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-sm bg-purple-100 text-purple-900">
                              Trasporto Dedicato Agenzia
                            </span>
                          ) : (
                            <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-sm bg-emerald-100 text-emerald-900">
                              Emissione Etichetta 1-Click
                            </span>
                          )}
                        </div>
                        <div className="text-slate-600">
                          Transito stimato: <b>{offer.transit_days} gg lav.</b> · Valida fino al:{" "}
                          <b className="font-mono">{(offer.valid_until || "").slice(0, 10)}</b>
                        </div>
                        {offer.agency_notes && (
                          <div className="text-slate-700 pt-0.5">
                            <b>Note agenzia:</b> {offer.agency_notes}
                          </div>
                        )}
                        {isAgency && offer.estimated_agency_cost != null && (
                          <div className="text-[11px] text-slate-600 pt-1">
                            Costo netto agenzia: <b className="font-mono">€ {Number(offer.estimated_agency_cost).toFixed(2)}</b> ·{" "}
                            Margine:{" "}
                            <b className={`font-mono ${offerMargin >= 0 ? "text-emerald-700" : "text-red-700"}`}>
                              {offerMargin >= 0 ? "+" : ""}€ {offerMargin.toFixed(2)}
                            </b>
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="text-left md:text-right shrink-0">
                      <div className="label-caps text-emerald-800">Prezzo Offerto</div>
                      <div className="text-2xl font-black font-mono text-slate-900">
                        € {Number(offer.quoted_price || 0).toFixed(2)}
                      </div>
                      <div className="text-[10px] text-slate-500">IVA esclusa</div>
                    </div>
                  </div>
                )}

                {/* Esito conversione / tracking / rifiuto */}
                {(rfq.tracking_number || rfq.manual_completion_notes) && (
                  <div className="bg-slate-900 text-white rounded-sm px-4 py-2.5 text-xs flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="text-slate-400">Tracking associato: </span>
                      <span className="font-mono font-bold text-orange-400">{rfq.tracking_number || "Affidato"}</span>
                      {rfq.manual_carrier_name && <span className="text-slate-300"> · {rfq.manual_carrier_name}</span>}
                    </div>
                    {rfq.manual_completion_notes && (
                      <span className="text-slate-300">{rfq.manual_completion_notes}</span>
                    )}
                  </div>
                )}

                {(rfq.rejection_reason || rfq.decline_reason) && (
                  <div className="bg-red-50 border border-red-200 rounded-sm px-3.5 py-2.5 text-xs text-red-900">
                    <b>Motivazione chiusura:</b> {rfq.rejection_reason || rfq.decline_reason}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* ===================== MODALE DETTAGLIO RICHIESTA ===================== */}
      <Dialog open={!!detailTarget} onOpenChange={(v) => !v && setDetailTarget(null)}>
        <DialogContent className="max-w-2xl max-h-[88vh] overflow-y-auto rounded-sm">
          {detailTarget && (
            <>
              <DialogHeader>
                <DialogTitle style={{ fontFamily: "Chivo" }}>
                  Dettaglio Richiesta · {detailTarget.code}
                </DialogTitle>
              </DialogHeader>
              <div className="space-y-4 text-xs">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 space-y-1">
                    <div className="label-caps text-orange-600">Mittente</div>
                    <div className="font-bold text-slate-900">{detailTarget.quote_payload?.sender?.company_name}</div>
                    <div>{detailTarget.quote_payload?.sender?.address}</div>
                    <div>
                      {detailTarget.quote_payload?.sender?.postal_code} {detailTarget.quote_payload?.sender?.city}{" "}
                      {detailTarget.quote_payload?.sender?.province} ({detailTarget.quote_payload?.sender?.country})
                    </div>
                    {detailTarget.quote_payload?.sender?.phone && <div>Tel: {detailTarget.quote_payload.sender.phone}</div>}
                  </div>
                  <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 space-y-1">
                    <div className="label-caps text-orange-600">Destinatario</div>
                    <div className="font-bold text-slate-900">{detailTarget.quote_payload?.recipient?.company_name}</div>
                    <div>{detailTarget.quote_payload?.recipient?.address}</div>
                    <div>
                      {detailTarget.quote_payload?.recipient?.postal_code} {detailTarget.quote_payload?.recipient?.city}{" "}
                      {detailTarget.quote_payload?.recipient?.province} ({detailTarget.quote_payload?.recipient?.country})
                    </div>
                    {detailTarget.quote_payload?.recipient?.phone && <div>Tel: {detailTarget.quote_payload.recipient.phone}</div>}
                  </div>
                </div>

                <div className="border border-slate-200 rounded-sm overflow-hidden">
                  <div className="bg-slate-50 px-3 py-2 border-b border-slate-200 label-caps">
                    Colli ({detailTarget.quote_payload?.parcels?.length || 0}) · Peso Tassato: {detailTarget.billed_weight} kg
                  </div>
                  <table className="w-full text-left">
                    <thead className="bg-slate-50/70 border-b border-slate-200 text-[10px] uppercase text-slate-500">
                      <tr>
                        <th className="p-2">#</th>
                        <th className="p-2">Dimensioni (cm)</th>
                        <th className="p-2 text-right">Peso Reale (kg)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(detailTarget.quote_payload?.parcels || []).map((p, idx) => (
                        <tr key={idx} className="border-t border-slate-100">
                          <td className="p-2 font-mono">#{idx + 1}</td>
                          <td className="p-2 font-mono">{p.length} × {p.width} × {p.height} cm</td>
                          <td className="p-2 text-right font-mono font-bold">{p.weight} kg</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {detailTarget.quote_payload?.goods_description && (
                  <div className="bg-slate-50 border border-slate-200 rounded-sm p-3">
                    <div className="label-caps text-slate-500">Contenuto / Merce</div>
                    <div className="font-semibold text-slate-900 mt-0.5">{detailTarget.quote_payload.goods_description}</div>
                  </div>
                )}

                {detailTarget.quote_payload?.customs?.required && (
                  <div className="bg-amber-50 border border-amber-200 rounded-sm p-3 space-y-1 text-amber-950">
                    <div className="label-caps text-amber-800">Dati Doganali Extra-UE</div>
                    <div>
                      Incoterms: <b>{detailTarget.quote_payload.customs.incoterms}</b> · Valore:{" "}
                      <b>{detailTarget.quote_payload.customs.customs_currency} {detailTarget.quote_payload.customs.customs_value}</b>
                      {detailTarget.quote_payload.customs.hs_code && <> · HS: <b className="font-mono">{detailTarget.quote_payload.customs.hs_code}</b></>}
                    </div>
                    <div>
                      Documenti allegati: {detailTarget.quote_payload.customs.has_proforma ? "Proforma ✓ " : ""}
                      {detailTarget.quote_payload.customs.has_dae ? "DAE ✓ " : ""}
                      {detailTarget.quote_payload.customs.has_dual_use ? "Dual Use ✓" : ""}
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* ===================== MODALE PREPARA OFFERTA (AGENZIA) ===================== */}
      <Dialog open={!!offerTarget} onOpenChange={(v) => !v && setOfferTarget(null)}>
        <DialogContent className="max-w-3xl max-h-[92vh] overflow-y-auto rounded-sm">
          {offerTarget && (
            <>
              <DialogHeader>
                <DialogTitle style={{ fontFamily: "Chivo" }}>
                  Prepara Offerta · {offerTarget.code} ({offerTarget.client_company_name})
                </DialogTitle>
              </DialogHeader>

              <div className="space-y-4 text-xs">
                {/* Riepilogo tratta */}
                <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <b>{offerTarget.quote_payload?.sender?.city} ({offerTarget.quote_payload?.sender?.country})</b> →{" "}
                    <b>{offerTarget.quote_payload?.recipient?.city} ({offerTarget.quote_payload?.recipient?.country})</b> ·{" "}
                    {offerTarget.quote_payload?.parcels?.length || 1} colli · Peso tassato <b>{offerTarget.billed_weight} kg</b>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => calculateAgencyRates(offerTarget.id, offerTarget.offer || null)}
                    disabled={calcLoading}
                    className="bg-white rounded-sm h-8 text-xs font-bold"
                  >
                    <Lightning size={14} weight="fill" className={`mr-1.5 text-orange-600 ${calcLoading ? "animate-pulse" : ""}`} />
                    {calcLoading ? "Calcolo tariffe…" : "Ricalcola Tariffe"}
                  </Button>
                </div>

                {/* Modalità Offerta */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    onClick={() => setOfferForm((f) => ({ ...f, offer_mode: "portal_carrier" }))}
                    className={`text-left p-3 rounded-sm border-2 transition-all ${
                      offerForm.offer_mode === "portal_carrier"
                        ? "border-orange-600 bg-orange-50/40"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <div className="font-bold text-slate-900 flex items-center gap-1.5">
                      <Sparkle size={14} weight="fill" className="text-orange-600" /> Corriere Integrato (Etichetta 1-Click)
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      Seleziona una tariffa reale: costo agenzia e giorni di transito vengono presi dal corriere.
                    </div>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setSelectedRateKey("");
                      setOfferForm((f) => ({
                        ...f,
                        offer_mode: "manual_custom",
                        carrier_id: "custom",
                        carrier_name: f.offer_mode === "manual_custom" ? f.carrier_name : "Trasporto Dedicato / Pallet",
                        service_type: "",
                      }));
                    }}
                    className={`text-left p-3 rounded-sm border-2 transition-all ${
                      offerForm.offer_mode === "manual_custom"
                        ? "border-purple-600 bg-purple-50/40"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <div className="font-bold text-slate-900 flex items-center gap-1.5">
                      <Truck size={14} weight="fill" className="text-purple-700" /> Offerta Manuale / Corriere Dedicato
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      Per bancali, bilici o vettori fuori portale. Compili manualmente servizio, costo stimato e transito.
                    </div>
                  </button>
                </div>

                {/* Selezione Corriere Integrato */}
                {offerForm.offer_mode === "portal_carrier" && (
                  <div className="border border-slate-200 rounded-sm p-3.5 bg-slate-50/70 space-y-2.5">
                    <div className="label-caps text-slate-700">
                      1. Seleziona il servizio corriere (Costo Netto Agenzia + Transito Reale)
                    </div>

                    {calcLoading ? (
                      <div className="py-6 text-center text-slate-500">
                        Interrogazione corrieri in corso…
                      </div>
                    ) : allAgencyRateOptions.length === 0 ? (
                      <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded-sm p-3 text-xs">
                        Nessun corriere integrato ha restituito tariffe per questi colli/tratta. Passa alla modalità{" "}
                        <button
                          type="button"
                          onClick={() =>
                            setOfferForm((f) => ({
                              ...f,
                              offer_mode: "manual_custom",
                              carrier_id: "custom",
                              carrier_name: "Trasporto Dedicato / Pallet",
                            }))
                          }
                          className="underline font-bold"
                        >
                          Offerta Manuale / Corriere Dedicato
                        </button>
                        .
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-60 overflow-y-auto">
                        {allAgencyRateOptions.map((q) => {
                          const rKey = getRateKey(q);
                          const selected = selectedRateKey === rKey;
                          return (
                            <button
                              type="button"
                              key={rKey}
                              onClick={() => pickAgencyRate(q)}
                              className={`text-left p-2.5 rounded-sm border transition-all flex items-center justify-between gap-2.5 ${
                                selected
                                  ? "border-orange-600 bg-orange-50/70 ring-1 ring-orange-600/20"
                                  : "border-slate-200 bg-white hover:border-slate-400"
                              }`}
                            >
                              <div className="flex items-center gap-2.5 min-w-0">
                                <CarrierLogo carrierId={q.carrier_id} carrierName={q.carrier_name} serviceType={q.service_type} size="sm" />
                                <div className="min-w-0">
                                  <div className="font-bold text-slate-900 truncate">{q.carrier_name}</div>
                                  <div className="text-[11px] text-slate-500">
                                    {q.transit_days} {q.transit_days === 1 ? "gg" : "gg lav."} ·{" "}
                                    {q.contract_owner === "admin" ? "Master" : "Proprio"}
                                    {q.is_alternative ? " · Alt." : ""}
                                  </div>
                                </div>
                              </div>
                              <div className="text-right shrink-0">
                                <div className="font-mono font-black text-sm text-slate-900">
                                  € {Number(q.reseller_cost ?? q.price ?? 0).toFixed(2)}
                                </div>
                                <div className="text-[10px] text-slate-400">costo agenzia</div>
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    )}

                    {agencyRates?.warnings?.length > 0 && (
                      <div className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 p-2 rounded-sm">
                        {agencyRates.warnings.join(" · ")}
                      </div>
                    )}
                  </div>
                )}

                {/* Riepilogo dati bloccati dal corriere (modalità portal_carrier) */}
                {offerForm.offer_mode === "portal_carrier" && offerForm.carrier_id && (
                  <div className="bg-slate-900 text-white rounded-sm p-3.5 grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                        <LockKey size={11} /> Servizio Corriere
                      </div>
                      <div className="font-bold text-sm mt-0.5">{offerForm.carrier_name}</div>
                    </div>
                    <div>
                      <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                        <LockKey size={11} /> Costo Netto Agenzia
                      </div>
                      <div className="font-mono font-black text-sm text-orange-400 mt-0.5">
                        € {Number(offerForm.estimated_agency_cost || 0).toFixed(2)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                        <LockKey size={11} /> Transito Corriere
                      </div>
                      <div className="font-bold text-sm mt-0.5">
                        {offerForm.transit_days} {Number(offerForm.transit_days) === 1 ? "giorno lav." : "giorni lav."}
                      </div>
                    </div>
                  </div>
                )}

                {/* Campi Offerta */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {offerForm.offer_mode === "manual_custom" && (
                    <div className="sm:col-span-2">
                      <Label className="label-caps">Corriere / Servizio Dedicato*</Label>
                      <Input
                        value={offerForm.carrier_name}
                        onChange={(e) => setOfferForm((f) => ({ ...f, carrier_name: e.target.value }))}
                        placeholder="es. Trasporto Pallet Dedicato / Furgone Espresso"
                        className="mt-1 h-9 rounded-sm text-xs"
                      />
                    </div>
                  )}

                  <div>
                    <Label className="label-caps text-orange-700">Prezzo Offerto al Cliente (€ IVA escl.)*</Label>
                    <Input
                      type="number"
                      step="0.01"
                      min="0.01"
                      value={offerForm.quoted_price}
                      onChange={(e) => setOfferForm((f) => ({ ...f, quoted_price: e.target.value }))}
                      placeholder="es. 48.00"
                      className="mt-1 h-10 rounded-sm font-mono font-bold text-sm"
                    />
                  </div>

                  <div>
                    <Label className="label-caps">Validità Offerta (giorni)</Label>
                    <Input
                      type="number"
                      min="1"
                      max="60"
                      value={offerForm.valid_days}
                      onChange={(e) => setOfferForm((f) => ({ ...f, valid_days: e.target.value }))}
                      className="mt-1 h-10 rounded-sm font-mono text-xs"
                    />
                  </div>

                  {offerForm.offer_mode === "manual_custom" && (
                    <>
                      <div>
                        <Label className="label-caps">Costo Stimato Agenzia (€ — uso interno)</Label>
                        <Input
                          type="number"
                          step="0.01"
                          min="0"
                          value={offerForm.estimated_agency_cost}
                          onChange={(e) => setOfferForm((f) => ({ ...f, estimated_agency_cost: e.target.value }))}
                          placeholder="Opzionale (calcola il margine)"
                          className="mt-1 h-9 rounded-sm font-mono text-xs"
                        />
                      </div>
                      <div>
                        <Label className="label-caps">Giorni di Transito Stimati</Label>
                        <Input
                          type="number"
                          min="1"
                          max="30"
                          value={offerForm.transit_days}
                          onChange={(e) => setOfferForm((f) => ({ ...f, transit_days: e.target.value }))}
                          className="mt-1 h-9 rounded-sm font-mono text-xs"
                        />
                      </div>
                    </>
                  )}

                  <div className="sm:col-span-2">
                    <Label className="label-caps">Note / Condizioni per il Cliente (opzionale)</Label>
                    <Textarea
                      rows={2}
                      value={offerForm.agency_notes}
                      onChange={(e) => setOfferForm((f) => ({ ...f, agency_notes: e.target.value }))}
                      placeholder="es. Tariffa valida per merce imballata su bancale 80x120 / Ritiro incluso"
                      className="mt-1 rounded-sm text-xs"
                    />
                  </div>
                </div>

                {liveMargin && (
                  <div
                    className={`rounded-sm p-3 border text-xs flex items-center justify-between ${
                      liveMargin.diff >= 0
                        ? "bg-emerald-50 border-emerald-200 text-emerald-950"
                        : "bg-red-50 border-red-200 text-red-900"
                    }`}
                  >
                    <span className="font-semibold flex items-center gap-1.5">
                      <CurrencyEur size={15} weight="fill" /> Margine Netto Stimato Agenzia:
                    </span>
                    <span className="font-mono font-black text-sm">
                      {liveMargin.diff >= 0 ? "+" : ""}€ {liveMargin.diff.toFixed(2)} ({liveMargin.pct >= 0 ? "+" : ""}
                      {liveMargin.pct.toFixed(1)}%)
                    </span>
                  </div>
                )}

                <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
                  <Button variant="outline" onClick={() => setOfferTarget(null)} className="rounded-sm">
                    Annulla
                  </Button>
                  <Button
                    onClick={submitOffer}
                    disabled={sendingOffer || (offerForm.offer_mode === "portal_carrier" && !offerForm.carrier_id)}
                    className="bg-orange-600 hover:bg-orange-700 rounded-sm font-bold"
                  >
                    <PaperPlaneTilt size={15} className="mr-1.5" />
                    {sendingOffer ? "Invio in corso…" : "Invia Offerta al Cliente"}
                  </Button>
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* ===================== MODALE ACCETTA OFFERTA (CLIENTE) ===================== */}
      <Dialog open={!!acceptTarget} onOpenChange={(v) => !v && setAcceptTarget(null)}>
        <DialogContent className="max-w-md rounded-sm">
          {acceptTarget && (
            <>
              <DialogHeader>
                <DialogTitle style={{ fontFamily: "Chivo" }}>
                  Conferma Offerta · {acceptTarget.code}
                </DialogTitle>
              </DialogHeader>
              <div className="space-y-4 text-xs">
                <div className="bg-emerald-50 border border-emerald-200 rounded-sm p-3.5 space-y-1.5">
                  <div className="font-bold text-sm text-slate-900">{acceptTarget.offer?.carrier_name}</div>
                  <div className="text-slate-600">
                    Tratta: <b>{acceptTarget.quote_payload?.sender?.city}</b> → <b>{acceptTarget.quote_payload?.recipient?.city}</b>
                  </div>
                  <div className="text-slate-600">
                    Transito stimato: <b>{acceptTarget.offer?.transit_days} gg lav.</b>
                  </div>
                  <div className="pt-1 text-lg font-black font-mono text-emerald-800">
                    Totale concordato: € {Number(acceptTarget.offer?.quoted_price || 0).toFixed(2)} + IVA
                  </div>
                </div>

                {acceptTarget.offer?.offer_mode === "manual_custom" ? (
                  <p className="text-slate-600 leading-relaxed">
                    Accettando questa offerta dedicata, la tua agenzia riceverà conferma immediata per organizzare il ritiro e ti comunicherà il tracking direttamente in questa schermata.
                  </p>
                ) : isInstantBilling ? (
                  <p className="text-slate-600 leading-relaxed">
                    Verrai reindirizzato al pagamento sicuro (Stripe) per <b>€ {Number(acceptTarget.offer?.quoted_price || 0).toFixed(2)}</b>. Al completamento del pagamento la lettera di vettura verrà emessa automaticamente.
                  </p>
                ) : (
                  <p className="text-slate-600 leading-relaxed">
                    Cliccando su <b>Conferma</b> la spedizione verrà emessa immediatamente con <b>{acceptTarget.offer?.carrier_name}</b> al prezzo concordato di <b>€ {Number(acceptTarget.offer?.quoted_price || 0).toFixed(2)}</b> e potrai subito stampare l&apos;etichetta.
                  </p>
                )}

                <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
                  <Button variant="outline" onClick={() => setAcceptTarget(null)} className="rounded-sm">
                    Annulla
                  </Button>
                  <Button onClick={submitAccept} disabled={accepting} className="bg-emerald-600 hover:bg-emerald-700 text-white rounded-sm font-bold">
                    {accepting
                      ? "Elaborazione…"
                      : acceptTarget.offer?.offer_mode === "manual_custom"
                      ? "Conferma Offerta Dedicata"
                      : isInstantBilling
                      ? "Procedi al Pagamento"
                      : "Conferma & Emetti Etichetta"}
                  </Button>
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* ===================== MODALE RIFIUTA (AGENZIA / CLIENTE) ===================== */}
      <Dialog open={!!rejectTarget} onOpenChange={(v) => !v && setRejectTarget(null)}>
        <DialogContent className="max-w-md rounded-sm">
          {rejectTarget && (
            <>
              <DialogHeader>
                <DialogTitle style={{ fontFamily: "Chivo" }}>
                  {isAgency ? `Rifiuta Richiesta · ${rejectTarget.code}` : `Rifiuta Offerta · ${rejectTarget.code}`}
                </DialogTitle>
              </DialogHeader>
              <div className="space-y-4 text-xs">
                <div>
                  <Label className="label-caps">Motivazione (opzionale)</Label>
                  <Textarea
                    rows={3}
                    value={rejectReason}
                    onChange={(e) => setRejectReason(e.target.value)}
                    placeholder={
                      isAgency
                        ? "es. Destinazione o tipologia merce non trasportabile"
                        : "es. Tariffa oltre budget / spedizione annullata"
                    }
                    className="mt-1 rounded-sm text-xs"
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <Button variant="outline" onClick={() => setRejectTarget(null)} className="rounded-sm">
                    Annulla
                  </Button>
                  <Button onClick={submitReject} disabled={rejecting} className="bg-red-600 hover:bg-red-700 text-white rounded-sm">
                    {rejecting ? "Salvataggio…" : "Conferma Rifiuto"}
                  </Button>
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* ===================== MODALE REGISTRA AFFIDAMENTO DEDICATO (AGENZIA) ===================== */}
      <Dialog open={!!manualTarget} onOpenChange={(v) => !v && setManualTarget(null)}>
        <DialogContent className="max-w-md rounded-sm">
          {manualTarget && (
            <>
              <DialogHeader>
                <DialogTitle style={{ fontFamily: "Chivo" }}>
                  Conferma Affidamento Dedicato · {manualTarget.code}
                </DialogTitle>
              </DialogHeader>
              <div className="space-y-3 text-xs">
                <div>
                  <Label className="label-caps">Vettore / Corriere</Label>
                  <Input
                    value={manualForm.carrier_name}
                    onChange={(e) => setManualForm((f) => ({ ...f, carrier_name: e.target.value }))}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
                <div>
                  <Label className="label-caps">Numero Tracking / Riferimento Ritiro</Label>
                  <Input
                    value={manualForm.tracking_number}
                    onChange={(e) => setManualForm((f) => ({ ...f, tracking_number: e.target.value }))}
                    placeholder="es. DDT-2026-0045"
                    className="mt-1 h-9 rounded-sm font-mono"
                  />
                </div>
                <div>
                  <Label className="label-caps">Note per il cliente (opzionale)</Label>
                  <Textarea
                    rows={2}
                    value={manualForm.agency_notes}
                    onChange={(e) => setManualForm((f) => ({ ...f, agency_notes: e.target.value }))}
                    placeholder="es. Ritiro confermato domani mattina 09:00-12:00"
                    className="mt-1 rounded-sm text-xs"
                  />
                </div>
                <div className="flex justify-end gap-2 pt-2">
                  <Button variant="outline" onClick={() => setManualTarget(null)} className="rounded-sm">
                    Annulla
                  </Button>
                  <Button onClick={submitManualComplete} disabled={completingManual} className="bg-purple-700 hover:bg-purple-800 text-white rounded-sm">
                    {completingManual ? "Salvataggio…" : "Conferma & Notifica Cliente"}
                  </Button>
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
