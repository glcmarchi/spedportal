import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { toast } from "sonner";
import {
  Crown, CheckCircle, Calendar, ArrowUpRight, Info, Receipt, Sparkle, Clock, CreditCard,
} from "@phosphor-icons/react";

const PACKAGE_ORDER = [
  "ship_core",
  "ecommerce_sync",
  "track_alert",
  "customs_tools",
  "agency_b2b",
  "audit_invoices",
  "analytics_kpi",
];

export default function MySubscription() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [selectedUpgrade, setSelectedUpgrade] = useState([]);
  const [upgradeNotes, setUpgradeNotes] = useState("");
  const [submittingUpgrade, setSubmittingUpgrade] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const r = await api.get("/reseller/subscription");
      setData(r.data);
    } catch {
      toast.error("Impossibile caricare i dati dell'abbonamento");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) return <div className="text-slate-500">Caricamento abbonamento…</div>;
  if (!data) return <div className="text-slate-500">Dati abbonamento non disponibili.</div>;

  const pkgs = data.packages || {};
  const policies = data.carrier_policies || {};
  const pkgFees = data.package_fees || {};
  const catalog = data.modular_packages || {};
  const usage = data.usage || {};
  const invoices = data.platform_invoices || [];
  const upgradeReqs = data.upgrade_requests || [];

  const availableKeys = PACKAGE_ORDER.filter((k) => !catalog[k]?.coming_soon);
  const activeCount = availableKeys.filter((k) => !!pkgs[k]).length;
  const isFullBundle = activeCount === availableKeys.length;

  const hasShipCore = !!pkgs.ship_core;
  const hasShipCoreAvailable = hasShipCore || selectedUpgrade.includes("ship_core");
  const hasTrackAlert = !!pkgs.track_alert;
  const hasAgencyModule = !!pkgs.agency_b2b;

  const policyValues = Object.values(policies);
  const hasMasterCarriers = policyValues.includes("admin_only");
  const hasOwnCarriers = policyValues.includes("reseller_only");
  const showFeeCard = hasShipCore && (hasMasterCarriers || hasOwnCarriers);

  const isInstantPackages = (data.subscription_billing_type || "instant") === "instant";
  const discPct = Number(data.bundle_discount_percent || 0);

  const selectedNetTotal = (() => {
    const gross = selectedUpgrade.reduce(
      (acc, k) => acc + Number(pkgFees[k] ?? catalog[k]?.default_monthly_fee ?? 0),
      0
    );
    return Math.round(gross * (1 - discPct / 100) * 100) / 100;
  })();
  const selectedVatTotal = Math.round(selectedNetTotal * 0.22 * 100) / 100;
  const selectedGrandTotal = Math.round((selectedNetTotal + selectedVatTotal) * 100) / 100;

  const pctImports = usage.included_imports_limit > 0
    ? Math.min(100, Math.round((usage.imported_this_month / usage.included_imports_limit) * 100))
    : 0;

  const toggleUpgradePkg = (k) => {
    if (catalog[k]?.coming_soon) return;
    if ((k === "agency_b2b" || k === "ecommerce_sync") && !selectedUpgrade.includes(k) && !hasShipCoreAvailable) {
      toast.error(
        k === "ecommerce_sync"
          ? "Attiva o seleziona prima Ship Core per abilitare E-commerce & Marketplace."
          : "Attiva o seleziona prima Ship Core per abilitare Agency B2B2B · Rete Clienti."
      );
      return;
    }
    setSelectedUpgrade((prev) => {
      if (prev.includes(k)) {
        const next = prev.filter((x) => x !== k);
        if (k === "ship_core" && !hasShipCore) {
          return next.filter((x) => x !== "agency_b2b" && x !== "ecommerce_sync");
        }
        return next;
      }
      return [...prev, k];
    });
  };

  const handleActivatePackages = async () => {
    if (selectedUpgrade.length === 0) {
      toast.error("Seleziona almeno un modulo da attivare");
      return;
    }
    if (selectedUpgrade.includes("agency_b2b") && !hasShipCore && !selectedUpgrade.includes("ship_core")) {
      toast.error("Il modulo Agency B2B2B richiede l'attivazione di Ship Core.");
      return;
    }
    if (selectedUpgrade.includes("ecommerce_sync") && !hasShipCore && !selectedUpgrade.includes("ship_core")) {
      toast.error("Il modulo E-commerce & Marketplace richiede l'attivazione di Ship Core.");
      return;
    }
    setSubmittingUpgrade(true);
    try {
      if (isInstantPackages) {
        const r = await api.post("/reseller/subscription/upgrade-checkout", {
          requested_packages: selectedUpgrade,
          notes: upgradeNotes,
        });
        if (r.data?.activated_immediately) {
          toast.success("Moduli attivati immediatamente!");
          setSelectedUpgrade([]);
          load();
          return;
        }
        if (r.data?.checkout_url) {
          window.location.href = r.data.checkout_url;
          return;
        }
      } else {
        await api.post("/reseller/subscription/upgrade-request", {
          requested_packages: selectedUpgrade,
          notes: upgradeNotes,
        });
        toast.success("Richiesta inviata all'amministratore! Riceverai conferma appena attivata.");
        setSelectedUpgrade([]);
        setUpgradeNotes("");
        load();
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante l'attivazione dei moduli");
    } finally {
      setSubmittingUpgrade(false);
    }
  };

  const shipmentBillingLabel =
    data.billing_type === "prepaid"
      ? `Wallet Prepagato (Saldo € ${Number(data.credit_balance || 0).toFixed(2)})`
      : data.billing_type === "postpaid"
      ? "Fatturazione Fine Mese"
      : "Pagamento Istantaneo per LdV";

  const packageBillingLabel = isInstantPackages
    ? "Pagamento Istantaneo (Attivazione Immediata)"
    : "Fatturazione Fine Mese (Previa Approvazione Admin)";

  return (
    <div className="space-y-6">
      <div>
        <div className="label-caps text-orange-600 mb-1 flex items-center gap-1.5">
          <Crown size={14} weight="fill" /> Piano & Condizioni Contrattuali
        </div>
        <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
          Il Mio Abbonamento
        </h1>
        <p className="text-sm text-slate-600 mt-1">
          Consulta i moduli attivi sulla tua agenzia, i consumi inclusi, la prossima data di rinnovo e i termini di recesso.
        </p>
      </div>

      {/* Hero Card Riepilogo Contratto */}
      <div className="bg-slate-900 text-white rounded-sm p-6 grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
        <div className="lg:col-span-5 space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider px-2.5 py-1 rounded-sm bg-orange-600 text-white">
            <Sparkle size={13} weight="fill" />
            {isFullBundle ? "Suite Completa Attiva" : `${activeCount} ${activeCount === 1 ? "Modulo Attivo" : "Moduli Attivi"}`}
          </div>
          <div className="text-4xl sm:text-5xl font-black tracking-tighter text-white pt-1" style={{ fontFamily: "Chivo" }}>
            € {Number(data.monthly_fee || 0).toFixed(2)}
            <span className="text-sm font-normal text-slate-400"> / mese + IVA</span>
          </div>
          {discPct > 0 && (
            <div className="text-xs text-emerald-400 font-semibold">
              Sconto Bundle applicato: -{discPct.toFixed(0)}% sul canone cumulativo
            </div>
          )}
          <div className="text-xs text-slate-300 pt-1 space-y-0.5">
            <div>Pagamento Pacchetti: <b>{packageBillingLabel}</b></div>
            {hasShipCore && (
              <div>Pagamento Spedizioni: <b>{shipmentBillingLabel}</b></div>
            )}
          </div>
        </div>

        <div className={`lg:col-span-7 grid grid-cols-1 ${showFeeCard ? "sm:grid-cols-3" : "sm:grid-cols-2"} gap-3`}>
          <div className="bg-slate-800/90 border border-slate-700 rounded-sm p-4 space-y-1">
            <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
              <Calendar size={13} className="text-orange-400" /> Prossimo Rinnovo
            </div>
            <div className="text-lg font-black font-mono text-white">
              {data.next_renewal_date || "1° del mese"}
            </div>
            <div className="text-[11px] text-slate-400">Rinnovo automatico mensile</div>
          </div>

          <div className="bg-slate-800/90 border border-slate-700 rounded-sm p-4 space-y-1">
            <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
              <Clock size={13} className="text-orange-400" /> Preavviso Recesso
            </div>
            <div className="text-lg font-black font-mono text-white">
              {data.cancellation_notice_days ?? 15} giorni
            </div>
            <div className="text-[11px] text-slate-400">Prima della data di rinnovo</div>
          </div>

          {showFeeCard && (
            <div className="bg-slate-800/90 border border-slate-700 rounded-sm p-4 space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-slate-400">Fee LdV (Ship Core)</div>
              {hasMasterCarriers && (
                <div className="text-sm font-bold text-white pt-0.5">
                  € {Number(data.fee_on_admin_codes || 0).toFixed(2)}{" "}
                  <span className="text-xs font-normal text-slate-400">Codici Piattaforma</span>
                </div>
              )}
              {hasOwnCarriers && (
                <div className="text-sm font-bold text-white pt-0.5">
                  € {Number(data.per_shipment_fee || 0).toFixed(2)}{" "}
                  <span className="text-xs font-normal text-slate-400">Codici Propri</span>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Plafond & Consumi del Mese (visibili solo se Track & Alert o Agency B2B2B sono attivi) */}
      {(hasTrackAlert || hasAgencyModule) && (
        <div className={`grid grid-cols-1 ${hasTrackAlert && hasAgencyModule ? "md:grid-cols-2" : ""} gap-4`}>
          {hasTrackAlert && (
            <div className="bg-white border border-slate-200 rounded-sm p-5 space-y-3">
              <div className="flex items-center justify-between">
                <div className="label-caps text-slate-800">Consumo Importazioni ({usage.month})</div>
                <span className="font-mono text-xs font-bold text-slate-900">
                  {usage.imported_this_month ?? 0} / {usage.included_imports_limit ?? 0} incluse
                </span>
              </div>
              <div className="w-full h-3 bg-slate-100 rounded-sm overflow-hidden">
                <div
                  className={`h-full transition-all ${pctImports >= 90 ? "bg-amber-500" : "bg-orange-600"}`}
                  style={{ width: `${pctImports}%` }}
                />
              </div>
              <div className="text-xs text-slate-600">
                Oltre il plafond mensile si applica la tariffa a consumo di{" "}
                <b>€ {Number(usage.extra_import_fee || 0).toFixed(2)}</b> per spedizione importata.
                {usage.overage_count > 0 && (
                  <span className="block text-amber-800 font-bold mt-1">
                    Extra maturati nel mese: +{usage.overage_count} spedizioni (€ {Number(usage.overage_estimated_cost || 0).toFixed(2)})
                  </span>
                )}
              </div>
            </div>
          )}

          {hasAgencyModule && (
            <div className="bg-white border border-slate-200 rounded-sm p-5 space-y-3">
              <div className="flex items-center justify-between">
                <div className="label-caps text-slate-800">Capacità Rete Sub-Clienti (B2B2B)</div>
                <span className="font-mono text-xs font-bold text-slate-900">
                  {usage.subclients_count ?? 0} / {usage.agency_max_subclients ?? 25} attivi
                </span>
              </div>
              <div className="w-full h-3 bg-slate-100 rounded-sm overflow-hidden">
                <div
                  className="h-full bg-slate-900 transition-all"
                  style={{
                    width: `${
                      usage.agency_max_subclients > 0
                        ? Math.min(100, Math.round(((usage.subclients_count || 0) / usage.agency_max_subclients) * 100))
                        : 0
                    }%`,
                  }}
                />
              </div>
              <div className="text-xs text-slate-600">
                Puoi gestire fino a <b>{usage.agency_max_subclients ?? 25} sub-clienti</b> con listini margini personalizzati e fatturazione dedicata.
              </div>
            </div>
          )}
        </div>
      )}

      {/* Griglia Pacchetti Modulari & Upgrade */}
      <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div>
            <h3 className="text-lg font-bold tracking-tight" style={{ fontFamily: "Chivo" }}>
              Moduli della Piattaforma
            </h3>
            <p className="text-xs text-slate-500">
              {isInstantPackages
                ? "Seleziona i moduli aggiuntivi da attivare subito con pagamento istantaneo."
                : "Seleziona i moduli aggiuntivi da richiedere per l'attivazione sul tuo piano."}
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {PACKAGE_ORDER.map((k) => {
            const meta = catalog[k] || {};
            const isComingSoon = !!meta.coming_soon;
            const isActive = !isComingSoon && !!pkgs[k];
            const lockedByShipCore = (k === "agency_b2b" || k === "ecommerce_sync") && !isActive && !hasShipCoreAvailable;
            const feeVal = Number(pkgFees[k] ?? meta.default_monthly_fee ?? 0);
            const isCheckedForUpgrade = !isComingSoon && !lockedByShipCore && selectedUpgrade.includes(k);

            return (
              <div
                key={k}
                className={`border rounded-sm p-4 flex flex-col justify-between gap-3 transition-all ${
                  isComingSoon || lockedByShipCore
                    ? "border-slate-200 bg-slate-50/80 opacity-75"
                    : isActive
                    ? "border-emerald-300 bg-emerald-50/40"
                    : isCheckedForUpgrade
                    ? "border-orange-500 bg-orange-50/40"
                    : "border-slate-200 bg-white"
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-sm text-slate-900">{meta.name || k}</span>
                    {isComingSoon ? (
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-amber-100 text-amber-800 border border-amber-200 shrink-0">
                        In arrivo
                      </span>
                    ) : isActive ? (
                      <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-emerald-100 text-emerald-800 shrink-0">
                        <CheckCircle size={12} weight="fill" /> Attivo
                      </span>
                    ) : lockedByShipCore ? (
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-red-100 text-red-800 border border-red-200 shrink-0">
                        Richiede Ship Core
                      </span>
                    ) : (
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-slate-100 text-slate-600 shrink-0">
                        Disponibile
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-600 leading-relaxed">{meta.description}</p>
                </div>

                <div className="pt-2 border-t border-slate-200/70 flex items-center justify-between">
                  <div className="font-mono text-sm font-black text-slate-900">
                    {feeVal === 0 ? "A consumo" : `€ ${feeVal.toFixed(2)} / mese`}
                  </div>
                  {!isComingSoon && !isActive && (
                    <label
                      className={`inline-flex items-center gap-1.5 text-xs font-bold ${
                        lockedByShipCore
                          ? "text-slate-400 cursor-not-allowed"
                          : "text-orange-700 cursor-pointer"
                      }`}
                    >
                      <Checkbox
                        checked={isCheckedForUpgrade}
                        disabled={lockedByShipCore}
                        onCheckedChange={() => toggleUpgradePkg(k)}
                      />
                      <span>Seleziona</span>
                    </label>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {selectedUpgrade.length > 0 && (
          <div className="bg-orange-50 border border-orange-200 rounded-sm p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="space-y-1.5 flex-1">
              <div className="text-xs font-bold text-orange-950">
                {isInstantPackages
                  ? `Attivazione immediata di ${selectedUpgrade.length} ${selectedUpgrade.length === 1 ? "modulo" : "moduli"} · Totale € ${selectedGrandTotal.toFixed(2)} (IVA 22% incl.)`
                  : `Richiesta attivazione di ${selectedUpgrade.length} ${selectedUpgrade.length === 1 ? "nuovo modulo" : "nuovi moduli"} · Canone aggiuntivo € ${selectedNetTotal.toFixed(2)}/mese + IVA`}
              </div>
              {!isInstantPackages && (
                <Input
                  value={upgradeNotes}
                  onChange={(e) => setUpgradeNotes(e.target.value)}
                  placeholder="Note opzionali per l'amministrazione (es. decorrenza desiderata)"
                  className="h-9 rounded-sm bg-white text-xs"
                />
              )}
            </div>
            <Button
              onClick={handleActivatePackages}
              disabled={submittingUpgrade}
              className="bg-orange-600 hover:bg-orange-700 rounded-sm h-10 text-xs font-bold shrink-0"
            >
              {isInstantPackages ? (
                <>
                  <CreditCard size={15} className="mr-1.5" />
                  {submittingUpgrade ? "Reindirizzamento…" : `Attiva e Paga Ora (€ ${selectedGrandTotal.toFixed(2)})`}
                </>
              ) : (
                <>
                  <ArrowUpRight size={15} className="mr-1.5" />
                  {submittingUpgrade ? "Invio…" : "Invia Richiesta all'Admin"}
                </>
              )}
            </Button>
          </div>
        )}

        {upgradeReqs.length > 0 && (
          <div className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-sm p-3 space-y-1">
            <div className="font-bold text-slate-800">Ultime richieste di attivazione moduli (Fine Mese):</div>
            {upgradeReqs.slice(0, 3).map((rq) => (
              <div key={rq.id} className="flex items-center justify-between">
                <span>
                  {(rq.created_at || "").slice(0, 10)} · Moduli:{" "}
                  <b>{(rq.requested_packages || []).map((k) => catalog[k]?.name || k).join(", ")}</b>
                </span>
                <span className={`uppercase font-bold text-[10px] px-2 py-0.5 rounded-sm ${
                  rq.status === "approved"
                    ? "bg-emerald-100 text-emerald-800"
                    : rq.status === "rejected"
                    ? "bg-red-100 text-red-800"
                    : "bg-amber-100 text-amber-800"
                }`}>
                  {rq.status === "approved" ? "Approvata" : rq.status === "rejected" ? "Rifiutata" : "In attesa"}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Termini di Recesso & Condizioni */}
      <div className="bg-slate-50 border border-slate-200 rounded-sm p-5 space-y-2 text-xs text-slate-600">
        <div className="font-bold text-slate-900 flex items-center gap-1.5">
          <Info size={16} className="text-orange-600" /> Termini di Rinnovo, Disdetta e Recesso
        </div>
        <ul className="list-disc pl-5 space-y-1 leading-relaxed">
          <li>
            L&apos;abbonamento ha durata mensile con rinnovo tacito alla data indicata nel riquadro superiore (<b>{data.next_renewal_date}</b>). Il Wallet prepagato è riservato esclusivamente al consumo delle spedizioni e non viene mai utilizzato per i canoni dei pacchetti.
          </li>
          <li>
            Puoi richiedere il recesso o la disattivazione di singoli moduli in qualsiasi momento con un preavviso di almeno{" "}
            <b>{data.cancellation_notice_days ?? 15} giorni</b> prima della data di rinnovo successivo, senza penali.
          </li>
          <li>
            Gli eventuali importi maturati a consumo{hasTrackAlert ? " (lettere di vettura emesse o importazioni oltre il plafond mensile)" : " (lettere di vettura emesse)"} restano dovuti fino alla data di effettiva cessazione del servizio.
          </li>
          {data.contract_notes && (
            <li className="text-slate-900 font-semibold">Note contrattuali specifiche: {data.contract_notes}</li>
          )}
        </ul>
      </div>

      {/* Fatture Piattaforma */}
      {invoices.length > 0 && (
        <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center gap-2">
            <Receipt size={16} className="text-orange-600" />
            <h3 className="text-sm font-bold text-slate-900">Fatture Abbonamento & Piattaforma</h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-left label-caps">
                <tr>
                  <th className="px-4 py-2.5">Numero</th>
                  <th className="px-4 py-2.5">Data</th>
                  <th className="px-4 py-2.5 text-right">Canone (€)</th>
                  <th className="px-4 py-2.5 text-right">Trasporto / Fee (€)</th>
                  <th className="px-4 py-2.5 text-right">Totale IVATO (€)</th>
                </tr>
              </thead>
              <tbody>
                {invoices.map((inv) => (
                  <tr key={inv.id} className="border-b border-slate-100">
                    <td className="px-4 py-2.5 font-mono font-bold">{inv.invoice_number}</td>
                    <td className="px-4 py-2.5 text-slate-500">{(inv.created_at || "").slice(0, 10)}</td>
                    <td className="px-4 py-2.5 text-right font-mono">€ {Number(inv.subscription_amount || 0).toFixed(2)}</td>
                    <td className="px-4 py-2.5 text-right font-mono">
                      € {(Number(inv.master_transport_amount || 0) + Number(inv.fees_amount || 0)).toFixed(2)}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono font-bold text-slate-900">
                      € {Number(inv.grand_total || 0).toFixed(2)}
                    </td>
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
