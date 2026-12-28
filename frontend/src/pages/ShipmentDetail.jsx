import React, { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import CarrierLogo from "@/components/CarrierLogo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { StatusBadge } from "@/pages/Dashboard";
import { toast } from "sonner";
import {
  ArrowLeft, ArrowRight, Printer, ArrowsClockwise, MapPin, Clock, XCircle, Truck,
  CheckCircle, Warning, FilePdf, DownloadSimple, Globe, ShieldWarning,
  ArrowSquareOut,
} from "@phosphor-icons/react";

const OFFICIAL_POD_CARRIERS = new Set(["ups", "dhl", "tnt"]);
const POD_CARRIER_SHORT = {
  ups: "UPS",
  dhl: "DHL",
  tnt: "FedEx",
  brt: "BRT",
  gls: "GLS",
  poste: "Poste",
};

function getPodButtonMeta(carrierId, carrierName) {
  const cid = (carrierId || "").toLowerCase();
  const shortName = POD_CARRIER_SHORT[cid] || carrierName || "Corriere";
  const isOfficial = OFFICIAL_POD_CARRIERS.has(cid);
  return {
    isOfficial,
    shortName,
    label: isOfficial ? `POD ufficiale ${shortName}` : `Attestazione POD ${shortName}`,
    filePrefix: isOfficial ? `POD-ufficiale-${shortName}` : `Attestazione-POD-${shortName}`,
  };
}

async function extractBlobErrorDetail(err, fallback) {
  try {
    const data = err?.response?.data;
    if (data instanceof Blob) {
      const txt = await data.text();
      const parsed = JSON.parse(txt);
      if (parsed?.detail) return parsed.detail;
    } else if (data?.detail) {
      return data.detail;
    }
  } catch {
    // fallback
  }
  return fallback;
}

function getCarrierTrackingUrl(carrierId, trackingNumber, carrierShipmentId = null) {
  const tn = (trackingNumber || "").trim();
  const csid = (carrierShipmentId || "").trim();
  if (!tn && !csid) return null;
  const enc = encodeURIComponent(tn);
  switch ((carrierId || "").toLowerCase()) {
    case "brt": {
      const shipDigits = csid.replace(/\D/g, "");
      if (shipDigits.length >= 10 && shipDigits.length <= 14) {
        return `https://vas.brt.it/vas/sped_det_show.hsm?referer=sped_numspe_par.htm&Nspediz=${encodeURIComponent(shipDigits)}`;
      }
      const digits = tn.replace(/\D/g, "");
      if (digits.length === 12) {
        return `https://vas.brt.it/vas/sped_det_show.hsm?referer=sped_numspe_par.htm&Nspediz=${encodeURIComponent(digits)}`;
      }
      return `https://vas.brt.it/vas/sped_numspe_par.htm?lang=it`;
    }
    case "gls":
      return `https://www.gls-italy.com/?option=com_gls&view=track_e_trace&mode=search&numero_spedizione=${enc}&tipo_codice=nazionale`;
    case "poste":
      return `https://www.poste.it/cerca/index.html#/risultati-spedizioni/${enc}`;
    case "dhl":
      return `https://www.dhl.com/it-it/home/tracking.html?tracking-id=${enc}&submit=1`;
    case "ups":
      return `https://www.ups.com/track?loc=it_IT&tracknum=${enc}`;
    case "tnt":
    case "fedex":
      return `https://www.fedex.com/fedextrack/?trknbr=${enc}`;
    default:
      return null;
  }
}

export default function ShipmentDetail() {
  const { id } = useParams();
  const { user, refresh } = useAuth();
  const isResellerOrAdmin = ["reseller_admin", "super_admin", "admin"].includes(user?.role);
  const hasTrackAlert =
    user?.role === "super_admin" ||
    !!user?.packages?.track_alert ||
    !!user?.features?.tracking_control;
  const hasShipCore =
    user?.role === "super_admin" ||
    (user?.packages?.ship_core !== false && user?.features?.shipment_creation !== false);
  const hasAgencyB2B =
    user?.role === "super_admin" ||
    !!user?.packages?.agency_b2b ||
    !!user?.features?.sub_clients;
  const canDownloadPod = isResellerOrAdmin
    ? hasTrackAlert
    : (hasTrackAlert && hasShipCore && hasAgencyB2B);

  const [s, setS] = useState(null);
  const [syncing, setSyncing] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [pickupOpen, setPickupOpen] = useState(false);
  const [pickupLoading, setPickupLoading] = useState(false);
  const [downloadingDoc, setDownloadingDoc] = useState("");
  const [downloadingPod, setDownloadingPod] = useState(false);

  const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
  const [pickupForm, setPickupForm] = useState({
    pickup_date: tomorrow,
    ready_time: "10:00",
    close_time: "18:00",
    remarks: "",
  });

  useEffect(() => {
    setS(null);
    api.get(`/shipments/${id}`).then(r => setS(r.data));
  }, [id]);

  if (!s) return <div className="text-slate-500">Caricamento…</div>;

  const isImported = s.source_channel === "imported";
  const isReturn = s.direction === "return";
  const carrierTrackUrl = getCarrierTrackingUrl(s.carrier_id, s.tracking_number, s.carrier_shipment_id);
  const podMeta = getPodButtonMeta(s.carrier_id, s.carrier_name);

  const label = async () => {
    const r = await api.get(`/shipments/${id}/label`, { responseType: "blob" });
    const url = URL.createObjectURL(r.data);
    const a = document.createElement("a");
    a.href = url;
    a.download = `label-${s.tracking_number}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const downloadPod = async () => {
    setDownloadingPod(true);
    try {
      const r = await api.get(`/control-tower/shipments/${id}/pod`, { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${podMeta.filePrefix}-${s.tracking_number}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success(`${podMeta.label} scaricato`);
    } catch (err) {
      const msg = await extractBlobErrorDetail(err, `${podMeta.label} non disponibile per questa spedizione`);
      toast.error(msg);
    } finally {
      setDownloadingPod(false);
    }
  };

  const downloadCustomsDoc = async (docKind, fallbackName) => {
    setDownloadingDoc(docKind);
    try {
      const r = await api.get(`/shipments/${id}/customs-doc/${docKind}`, { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = fallbackName || `${docKind}-${s.tracking_number}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      const msg = await extractBlobErrorDetail(err, "Documento doganale non disponibile");
      toast.error(msg);
    } finally {
      setDownloadingDoc("");
    }
  };

  const refreshTracking = async () => {
    setSyncing(true);
    try {
      const r = await api.post(`/shipments/${id}/track/refresh`);
      setS(r.data);
      toast.success("Tracking aggiornato");
    } catch {
      toast.error("Errore aggiornamento tracking");
    } finally {
      setSyncing(false);
    }
  };

  const cancelShipment = async () => {
    if (!window.confirm("Confermi di voler annullare questa spedizione prima del ritiro?")) return;
    setCancelling(true);
    try {
      const r = await api.post(`/shipments/${id}/cancel`);
      setS(r.data);
      await refresh();
      if (r.data?.cancel_warning) {
        toast.warning(`Spedizione annullata su SpedPortal. Leggi l'avviso operativo ${s.carrier_name}.`, { duration: 8000 });
      } else {
        toast.success("Spedizione annullata con successo");
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante l'annullamento");
    } finally {
      setCancelling(false);
    }
  };

  const bookPickup = async () => {
    setPickupLoading(true);
    try {
      const r = await api.post(`/shipments/${id}/pickup`, pickupForm);
      setS(r.data);
      setPickupOpen(false);
      toast.success(`Ritiro prenotato! Codice: ${r.data.pickup?.confirmation_code}`);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore prenotazione ritiro");
    } finally {
      setPickupLoading(false);
    }
  };

  const cancelPickup = async () => {
    if (!window.confirm("Vuoi annullare la prenotazione del ritiro?")) return;
    setPickupLoading(true);
    try {
      const r = await api.post(`/shipments/${id}/pickup/cancel`);
      setS(r.data);
      toast.success("Ritiro annullato");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore annullamento ritiro");
    } finally {
      setPickupLoading(false);
    }
  };

  const events = s.tracking_events || [];
  const hasActivePickup = s.pickup?.status === "scheduled";
  const isTerminalOrDelivered = ["cancelled", "delivered", "out_for_delivery", "failed", "dispatch_failed"].includes(s.status);
  const canBookPickup = !isImported && !isTerminalOrDelivered && !hasActivePickup;
  const canCancelShipment = !isImported && s.status === "created";
  const isClientShip = s.created_by_role === "user";
  const resellerCost = Number(s.reseller_cost ?? s.cost ?? 0);
  const platformFee = Number(s.platform_fee ?? s.applied_fee ?? 0);
  const clientPrice = Number(s.price ?? 0);
  const marginEarned = Math.round((clientPrice - resellerCost) * 100) / 100;

  const customs = s.customs || {};
  const hasAnyCustomsDoc = !!(customs.has_proforma || customs.has_dae || customs.has_dual_use);
  const showCustomsSection = !!customs.required || hasAnyCustomsDoc;

  return (
    <div className="space-y-6">
      <Link to="/shipments" className="inline-flex items-center gap-2 text-sm text-slate-600 hover:text-slate-900">
        <ArrowLeft size={16} /> Torna alle spedizioni
      </Link>

      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="flex items-start gap-3.5">
          <CarrierLogo carrierId={s.carrier_id} carrierName={s.carrier_name} serviceType={s.service_type} size="md" />
          <div>
            <div className="label-caps text-orange-600 mb-1 flex items-center gap-2 flex-wrap">
              <span>{s.carrier_name}</span>
              {isReturn ? (
                <span className="bg-rose-100 text-rose-800 border border-rose-200 px-1.5 py-0.5 rounded-sm text-[10px] font-bold">
                  RESO AL MITTENTE
                </span>
              ) : isImported ? (
                <span className="bg-indigo-100 text-indigo-800 border border-indigo-200 px-1.5 py-0.5 rounded-sm text-[10px] font-bold">
                  IMPORTATA
                </span>
              ) : (
                <span className="bg-slate-100 text-slate-700 px-1.5 py-0.5 rounded-sm text-[10px] font-bold">
                  PORTALE
                </span>
              )}
              {!isImported && s.is_live && (
                <span className="bg-green-100 text-green-800 px-1.5 py-0.5 rounded-sm text-[10px]">API LIVE</span>
              )}
              {isResellerOrAdmin && !isImported && (
                <span className={`px-2 py-0.5 rounded-sm text-[10px] font-bold ${isClientShip ? "bg-blue-100 text-blue-800" : "bg-slate-200 text-slate-800"}`}>
                  {isClientShip ? `Cliente: ${s.user_company_name || "Sub-cliente"}` : "Reseller"}
                </span>
              )}
            </div>
            <h1 className="text-3xl sm:text-4xl font-black tracking-tighter text-slate-900 font-mono" style={{ fontFamily: "Chivo" }}>
              {s.tracking_number}
            </h1>
            <div className="mt-2 flex items-center gap-3 flex-wrap">
              <StatusBadge status={s.status} />
              {s.cancelled_but_shipped && (
                <span className="inline-flex items-center gap-1 text-xs font-black uppercase bg-red-600 text-white px-2.5 py-0.5 rounded-sm">
                  <ShieldWarning size={14} weight="fill" /> Anomalia Annullamento
                </span>
              )}
              {s.status === "cancelled" && s.cancelled_by_role && (
                <span className={`text-xs font-bold px-2 py-0.5 rounded-sm ${
                  s.cancelled_by_role === "reseller_admin"
                    ? "bg-orange-100 text-orange-800"
                    : "bg-slate-100 text-slate-700"
                }`}>
                  {s.cancelled_by_role === "reseller_admin"
                    ? "Annullata dall'Agenzia (Reseller)"
                    : s.cancelled_by_role === "super_admin"
                    ? "Annullata dall'Amministratore"
                    : "Annullata dal Cliente"}
                </span>
              )}
              {s.estimated_delivery && !["delivered", "cancelled", "return_to_sender"].includes(s.status) && (
                <span className="text-xs text-slate-600">
                  Consegna prevista: <b className="text-slate-900">{String(s.estimated_delivery).slice(0, 10)}</b>
                </span>
              )}
              {s.actual_delivery && s.status === "delivered" && (
                <span className="text-xs text-emerald-700 font-semibold">
                  Consegnata il: {String(s.actual_delivery).replace("T", " ").slice(0, 16)}
                </span>
              )}
              {s.signed_by && (
                <span className="text-xs text-green-700 font-semibold">Firmato da: {s.signed_by}</span>
              )}
            </div>
          </div>
        </div>
        <div className="flex gap-2 flex-wrap">
          {isResellerOrAdmin && carrierTrackUrl && (
            <a
              href={carrierTrackUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center justify-center gap-1.5 px-3.5 h-11 rounded-sm border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium transition-colors"
            >
              <ArrowSquareOut size={16} />
              Sito Corriere
            </a>
          )}
          {canBookPickup && (
            <Button variant="outline" onClick={() => setPickupOpen(true)} className="rounded-sm h-11">
              <Truck size={16} className="mr-2" /> Prenota Ritiro
            </Button>
          )}
          {canCancelShipment && (
            <Button variant="outline" onClick={cancelShipment} disabled={cancelling}
              className="border-red-200 text-red-600 hover:bg-red-50 hover:text-red-700 rounded-sm h-11">
              <XCircle size={16} className="mr-2" />
              {cancelling ? "Annullamento…" : "Annulla Spedizione"}
            </Button>
          )}
          {s.status !== "cancelled" && (
            <>
              <Button variant="outline" onClick={refreshTracking} disabled={syncing} className="rounded-sm h-11">
                <ArrowsClockwise size={16} className={`mr-2 ${syncing ? "animate-spin" : ""}`} />
                {syncing ? "Aggiornamento…" : "Aggiorna Tracking"}
              </Button>
              {s.status === "delivered" && canDownloadPod && (
                <Button
                  variant="outline"
                  onClick={downloadPod}
                  disabled={downloadingPod}
                  className={
                    podMeta.isOfficial
                      ? "rounded-sm h-11 border-emerald-400 bg-emerald-50/50 text-emerald-800 hover:bg-emerald-100 font-semibold"
                      : "rounded-sm h-11 border-slate-300 text-slate-800 hover:bg-slate-50 font-semibold"
                  }
                >
                  <FilePdf size={16} className={`mr-2 ${podMeta.isOfficial ? "text-emerald-700" : "text-orange-600"}`} />
                  {downloadingPod ? "Generazione…" : podMeta.label}
                </Button>
              )}
              {!isImported && (
                <Button onClick={label} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-11">
                  <Printer size={16} className="mr-2" /> Stampa Etichetta
                </Button>
              )}
            </>
          )}
        </div>
      </div>

      {/* Banner collegamento Reso -> Spedizione Originale */}
      {isReturn && s.parent_shipment_id && (
        <div className="bg-rose-50 border border-rose-200 rounded-sm p-3.5 text-xs text-rose-950 flex items-center justify-between flex-wrap gap-2">
          <span>
            <b>Spedizione di rientro (Reso al mittente)</b> collegata alla spedizione originale{" "}
            <span className="font-mono font-bold">{s.parent_tracking_number}</span>.
          </span>
          <Link
            to={`/shipments/${s.parent_shipment_id}`}
            className="inline-flex items-center gap-1 font-bold text-rose-700 hover:text-rose-900 underline"
          >
            Apri spedizione originale <ArrowRight size={13} />
          </Link>
        </div>
      )}

      {/* Banner collegamento Spedizione Originale -> Reso */}
      {!isReturn && s.return_tracking_number && (
        <div className="bg-rose-50 border border-rose-200 rounded-sm p-3.5 text-xs text-rose-950 flex items-center justify-between flex-wrap gap-2">
          <span>
            <b>Reso al mittente rilevato:</b> codice spedizione di rientro{" "}
            <span className="font-mono font-bold">{s.return_tracking_number}</span>.
          </span>
          {s.return_shipment_id ? (
            <Link
              to={`/shipments/${s.return_shipment_id}`}
              className="inline-flex items-center gap-1 font-bold text-rose-700 hover:text-rose-900 underline"
            >
              Apri spedizione di reso <ArrowRight size={13} />
            </Link>
          ) : (
            <Link
              to="/control-tower"
              className="inline-flex items-center gap-1 font-bold text-rose-700 hover:text-rose-900 underline"
            >
              Monitora reso da Control Tower <ArrowRight size={13} />
            </Link>
          )}
        </div>
      )}

      {/* Avviso informativo se importata */}
      {isImported && !isReturn && (
        <div className="bg-indigo-50 border border-indigo-200 rounded-sm p-3.5 text-xs text-indigo-950 flex items-center justify-between flex-wrap gap-2">
          <span>
            <b>Spedizione importata da file esterno</b>
            {s.import_filename ? ` (${s.import_filename})` : ""}. Monitoraggio tracking e POD disponibili; etichetta e ritiro gestiti esternamente.
          </span>
          {s.external_reference && (
            <span className="font-mono font-bold bg-white px-2 py-0.5 rounded-sm border border-indigo-200">
              Rif: {s.external_reference}
            </span>
          )}
        </div>
      )}

      {/* Banner Rosso Anti-Frode: Spedizione partita nonostante annullamento */}
      {s.cancelled_but_shipped && (
        <div className="bg-red-50 border-2 border-red-400 rounded-sm p-4 flex items-start gap-3 text-red-950">
          <ShieldWarning size={24} weight="fill" className="text-red-600 shrink-0 mt-0.5" />
          <div className="text-xs space-y-1">
            <div className="font-bold text-sm text-red-900">
              Anomalia Rilevata: Spedizione affidata al corriere nonostante annullamento
            </div>
            <p className="leading-relaxed">
              Il controllo tracking ha rilevato uno stato attivo (<b>{s.fraud_detected_status || s.status}</b>)
              {s.fraud_detected_at ? <> il <b>{s.fraud_detected_at.replace("T", " ").slice(0, 16)}</b></> : null}.
              La spedizione è stata ripristinata in contabilità (o riaddebitata sul Wallet prepagato dell&apos;agenzia).
            </p>
          </div>
        </div>
      )}

      {/* Avviso Operativo Cancellazione Corriere */}
      {s.cancel_warning && (
        <div className="bg-amber-50 border-2 border-amber-300 rounded-sm p-4 flex items-start gap-3 text-amber-950">
          <Warning size={22} weight="fill" className="text-amber-600 shrink-0 mt-0.5" />
          <div className="text-xs space-y-1">
            <div className="font-bold text-sm text-amber-900">
              Avviso Operativo Corriere (Annullamento {s.carrier_name})
            </div>
            <p className="leading-relaxed">{s.cancel_warning}</p>
          </div>
        </div>
      )}

      {!isImported && hasActivePickup && (
        <div className="bg-green-50 border border-green-200 rounded-sm p-4 flex items-center justify-between gap-4 flex-wrap">
          <div className="flex items-center gap-3">
            <CheckCircle size={22} weight="fill" className="text-green-600 shrink-0" />
            <div className="text-sm">
              <div className="font-bold text-green-900">
                Ritiro prenotato per il {s.pickup.scheduled_date} ({s.pickup.ready_time} – {s.pickup.close_time})
              </div>
              <div className="text-xs text-green-800">
                Codice conferma corriere: <span className="font-mono font-bold">{s.pickup.confirmation_code}</span>
                {s.pickup.remarks && ` · Note: ${s.pickup.remarks}`}
              </div>
            </div>
          </div>
          {!isTerminalOrDelivered && (
            <Button size="sm" variant="outline" onClick={cancelPickup} disabled={pickupLoading}
              className="border-red-200 text-red-600 hover:bg-red-50 rounded-sm">
              Annulla Ritiro
            </Button>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card title="Mittente" data={s.sender} />
        <Card title="Destinatario" data={s.recipient} />
      </div>

      {/* Documenti Doganali Trasmessi (visibile per spedizioni Extra-UE / con allegati) */}
      {showCustomsSection && (
        <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="flex items-center gap-2">
              <Globe size={18} className="text-orange-600" />
              <h3 className="text-lg font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>
                Documenti Doganali Trasmessi
              </h3>
            </div>
            {customs.paperless_ok ? (
              <span className="inline-flex items-center gap-1 text-xs font-bold bg-green-100 text-green-800 px-2.5 py-1 rounded-sm">
                <CheckCircle size={14} weight="fill" /> Paperless / ETD Inviato al Corriere
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 text-xs font-bold bg-amber-100 text-amber-900 px-2.5 py-1 rounded-sm">
                <Warning size={14} weight="fill" /> Allegare copie cartacee firmate al collo
              </span>
            )}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-sm bg-slate-50 border border-slate-200 rounded-sm p-3">
            <Kv k="Resa (Incoterms)" v={customs.incoterms || "DAP"} />
            <Kv k="Valore Doganale" v={`${customs.customs_currency || "EUR"} ${Number(customs.customs_value || 0).toFixed(2)}`} />
            <Kv k="HS Code" v={customs.hs_code || "—"} />
            <Kv k="EORI Mittente" v={customs.eori_number || "—"} />
            <Kv k="Tax ID Dest." v={customs.recipient_tax_id || "—"} />
          </div>

          {hasAnyCustomsDoc ? (
            <div className="flex flex-wrap gap-2">
              {customs.has_proforma && (
                <Button
                  variant="outline"
                  onClick={() => downloadCustomsDoc("proforma", customs.proforma_name || `proforma-${s.tracking_number}.pdf`)}
                  disabled={downloadingDoc === "proforma"}
                  className="rounded-sm border-slate-300"
                >
                  <FilePdf size={16} className="mr-2 text-red-600" />
                  {downloadingDoc === "proforma" ? "Download…" : "Scarica Proforma / Commerciale"}
                  <DownloadSimple size={14} className="ml-2 text-slate-500" />
                </Button>
              )}
              {customs.has_dual_use && (
                <Button
                  variant="outline"
                  onClick={() => downloadCustomsDoc("dual_use", customs.dual_use_name || `dual-use-${s.tracking_number}.pdf`)}
                  disabled={downloadingDoc === "dual_use"}
                  className="rounded-sm border-slate-300"
                >
                  <FilePdf size={16} className="mr-2 text-orange-600" />
                  {downloadingDoc === "dual_use" ? "Download…" : "Scarica Dichiarazione Dual Use"}
                  <DownloadSimple size={14} className="ml-2 text-slate-500" />
                </Button>
              )}
              {customs.has_dae && (
                <Button
                  variant="outline"
                  onClick={() => downloadCustomsDoc("dae", customs.dae_name || `dae-${s.tracking_number}.pdf`)}
                  disabled={downloadingDoc === "dae"}
                  className="rounded-sm border-slate-300"
                >
                  <FilePdf size={16} className="mr-2 text-blue-600" />
                  {downloadingDoc === "dae" ? "Download…" : "Scarica DAE / Altri Allegati"}
                  <DownloadSimple size={14} className="ml-2 text-slate-500" />
                </Button>
              )}
            </div>
          ) : (
            <div className="text-xs text-slate-500">
              Nessun PDF doganale risulta archiviato per questa spedizione.
            </div>
          )}
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-sm p-6">
        <div className="flex items-center justify-between gap-2 flex-wrap mb-4">
          <h3 className="text-lg font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>Cronologia Tracking</h3>
          {s.tracking_last_sync && (
            <span className="text-xs text-slate-500 inline-flex items-center gap-1">
              <Clock size={13} /> Ultimo agg.: {String(s.tracking_last_sync).replace("T", " ").slice(0, 16)}
            </span>
          )}
        </div>
        {events.length === 0 ? (
          <div className="text-sm text-slate-500">Nessun evento disponibile al momento.</div>
        ) : (
          <div className="space-y-3">
            {events.map((ev, idx) => (
              <div key={idx} className="flex items-start gap-3 pb-3 border-b border-slate-100 last:border-none last:pb-0">
                <div className={`w-2.5 h-2.5 rounded-full mt-1.5 shrink-0 ${idx === 0 ? "bg-orange-600" : "bg-slate-300"}`} />
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-semibold text-slate-900">{ev.label}</div>
                  <div className="flex items-center gap-3 text-xs text-slate-500 mt-0.5 flex-wrap">
                    {ev.ts && (
                      <span className="inline-flex items-center gap-1">
                        <Clock size={12} /> {ev.ts.replace("T", " ").slice(0, 16)}
                      </span>
                    )}
                    {ev.location && (
                      <span className="inline-flex items-center gap-1">
                        <MapPin size={12} /> {ev.location}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="bg-white border border-slate-200 rounded-sm p-6">
        <h3 className="text-lg font-bold tracking-tight mb-4" style={{ fontFamily: "Chivo" }}>Colli &amp; Dettaglio Costi</h3>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-sm">
          <Kv k="Imballaggio" v={s.parcel_type} />
          <Kv k="Peso tassato" v={`${s.billed_weight} kg`} />
          <Kv k="Zona" v={s.zone} />
          <Kv k={isImported ? "Costo Stimato Import" : (isResellerOrAdmin && isClientShip ? "Prezzo Cliente" : "Prezzo Totale")} v={`€ ${(isImported ? resellerCost : clientPrice).toFixed(2)}`} />
        </div>

        {isResellerOrAdmin && !isImported && isClientShip && (
          <div className="mt-4 bg-orange-50/60 border border-orange-200 rounded-sm p-4 space-y-2">
            <div className="label-caps text-orange-800">Riepilogo Economico Reseller (Sub-Cliente: {s.user_company_name})</div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm pt-1">
              <div className="bg-white border border-slate-200 rounded-sm p-3">
                <div className="label-caps text-slate-500">Costo Totale Reseller</div>
                <div className="text-xl font-black font-mono text-slate-900 mt-0.5">€ {resellerCost.toFixed(2)}</div>
                {s.reseller_base_freight !== undefined && (
                  <div className="text-[11px] text-slate-500 mt-0.5">
                    Nolo € {Number(s.reseller_base_freight).toFixed(2)} + Suppl. € {Number(s.reseller_surcharges_total || 0).toFixed(2)} + Comm. Piatt. € {platformFee.toFixed(2)}
                  </div>
                )}
              </div>
              <div className="bg-white border border-slate-200 rounded-sm p-3">
                <div className="label-caps text-slate-500">Prezzo Applicato al Cliente</div>
                <div className="text-xl font-black font-mono text-slate-900 mt-0.5">€ {clientPrice.toFixed(2)}</div>
                {s.reseller_markup_percent !== undefined && (
                  <div className="text-[11px] text-slate-500 mt-0.5">Ricarico trasporto: +{Number(s.reseller_markup_percent).toFixed(1)}%</div>
                )}
              </div>
              <div className="bg-white border border-green-200 rounded-sm p-3">
                <div className="label-caps text-green-800">Margine Totale Maturato</div>
                <div className={`text-xl font-black font-mono mt-0.5 ${marginEarned >= 0 ? "text-green-700" : "text-red-600"}`}>
                  {marginEarned >= 0 ? `+ € ${marginEarned.toFixed(2)}` : `- € ${Math.abs(marginEarned).toFixed(2)}`}
                </div>
                <div className="text-[11px] text-slate-500 mt-0.5">Netto Commissione Piattaforma · IVA escl.</div>
              </div>
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600 pt-1">
              {s.reseller_surcharge_items?.map((sc, idx) => (
                <span key={idx}>• {sc.label}: € {Number(sc.amount).toFixed(2)}</span>
              ))}
              <span className="font-semibold text-orange-800">• Commissione Piattaforma: € {platformFee.toFixed(2)}</span>
            </div>
          </div>
        )}

        {isResellerOrAdmin && !isImported && !isClientShip && s.reseller_base_freight !== undefined && (
          <div className="mt-4 bg-slate-50 border border-slate-200 rounded-sm p-3.5 text-xs space-y-1.5">
            <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
              <span>Nolo base: <b className="text-slate-900">€ {Number(s.reseller_base_freight).toFixed(2)}</b></span>
              <span>Supplementi corriere: <b className="text-slate-900">€ {Number(s.reseller_surcharges_total || 0).toFixed(2)}</b></span>
              <span>Commissione Piattaforma: <b className="text-orange-700">€ {platformFee.toFixed(2)}</b></span>
              <span>Totale Spedizione: <b className="text-orange-600">€ {clientPrice.toFixed(2)}</b></span>
            </div>
            {(s.reseller_surcharge_items?.length > 0 || platformFee > 0) && (
              <div className="flex flex-wrap gap-x-4 gap-y-1 text-slate-500 pt-1 border-t border-slate-200">
                {s.reseller_surcharge_items?.map((sc, idx) => (
                  <span key={idx}>• {sc.label}: € {Number(sc.amount).toFixed(2)}</span>
                ))}
                <span className="text-orange-800 font-semibold">• Commissione Piattaforma: € {platformFee.toFixed(2)}</span>
              </div>
            )}
          </div>
        )}

        <div className="mt-4 border-t border-slate-100 pt-4">
          <table className="w-full text-sm">
            <thead className="text-left label-caps">
              <tr><th>Collo</th><th>Lung.</th><th>Larg.</th><th>Prof.</th><th>Peso</th></tr>
            </thead>
            <tbody>
              {s.parcels.map((p, i) => (
                <tr key={i} className="border-t border-slate-100">
                  <td className="py-2">#{i + 1}</td>
                  <td>{p.length} cm</td>
                  <td>{p.width} cm</td>
                  <td>{p.height} cm</td>
                  <td>{p.weight} kg</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {s.goods_description && <div className="mt-4 text-sm"><span className="label-caps">Contenuto: </span>{s.goods_description}</div>}
      </div>

      <Dialog open={pickupOpen} onOpenChange={setPickupOpen}>
        <DialogContent className="rounded-sm max-w-md">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Prenota Ritiro Corriere</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-sm">
            <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 text-xs text-slate-600">
              Indirizzo ritiro: <b>{s.sender?.company_name}</b> — {s.sender?.address}, {s.sender?.postal_code} {s.sender?.city}
            </div>
            <div>
              <Label className="label-caps">Data Ritiro</Label>
              <Input type="date" value={pickupForm.pickup_date}
                onChange={(e) => setPickupForm({ ...pickupForm, pickup_date: e.target.value })}
                className="mt-1 rounded-sm h-10" />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <Label className="label-caps">Merce pronta dalle</Label>
                <Input type="time" value={pickupForm.ready_time}
                  onChange={(e) => setPickupForm({ ...pickupForm, ready_time: e.target.value })}
                  className="mt-1 rounded-sm h-10" />
              </div>
              <div>
                <Label className="label-caps">Chiusura sede alle</Label>
                <Input type="time" value={pickupForm.close_time}
                  onChange={(e) => setPickupForm({ ...pickupForm, close_time: e.target.value })}
                  className="mt-1 rounded-sm h-10" />
              </div>
            </div>
            <div>
              <Label className="label-caps">Note per l&apos;autista (opzionale)</Label>
              <Input maxLength={60} placeholder="Es. Citofonare magazzino sul retro"
                value={pickupForm.remarks}
                onChange={(e) => setPickupForm({ ...pickupForm, remarks: e.target.value })}
                className="mt-1 rounded-sm h-10" />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="outline" onClick={() => setPickupOpen(false)} className="rounded-sm">Annulla</Button>
              <Button onClick={bookPickup} disabled={pickupLoading} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {pickupLoading ? "Prenotazione…" : "Conferma Ritiro"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Card({ title, data }) {
  return (
    <div className="bg-white border border-slate-200 rounded-sm p-6">
      <div className="label-caps mb-3">{title}</div>
      <div className="font-bold text-slate-900">{data.company_name}</div>
      <div className="text-sm text-slate-700 mt-1">{data.address}</div>
      <div className="text-sm text-slate-700">{data.postal_code} {data.city} {data.province ? `(${data.province})` : ""} · {data.country}</div>
    </div>
  );
}

function Kv({ k, v }) {
  return (
    <div>
      <div className="label-caps">{k}</div>
      <div className="font-semibold text-slate-900">{v}</div>
    </div>
  );
}
