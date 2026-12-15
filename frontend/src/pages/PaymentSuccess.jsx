import React, { useEffect, useState } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CheckCircle, Spinner, WarningCircle } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";

export default function PaymentSuccess() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const { refresh } = useAuth();
  const [state, setState] = useState("checking");
  const [data, setData] = useState(null);

  useEffect(() => {
    const sid = params.get("session_id");
    if (!sid) {
      setState("error");
      return;
    }
    let tries = 0;
    const poll = async () => {
      try {
        const r = await api.get(`/payments/status/${sid}`);
        setData(r.data);
        if (r.data.payment_status === "paid") {
          setState("paid");
          if (typeof refresh === "function") {
            await refresh();
          }
          return;
        }
      } catch {
        setState("error");
        return;
      }
      tries += 1;
      if (tries < 6) setTimeout(poll, 2000);
      else setState("pending");
    };
    poll();
  }, [params]);

  const kind = data?.kind || "wallet_topup";

  const targetRoute =
    kind === "package_upgrade"
      ? "/admin/subscription"
      : kind === "shipment_instant"
      ? "/shipments"
      : "/billing";

  const buttonLabel =
    kind === "package_upgrade"
      ? "Torna a Il Mio Abbonamento"
      : kind === "shipment_instant"
      ? "Vai alle Spedizioni"
      : "Torna a Fatturazione";

  const successTitle =
    kind === "package_upgrade"
      ? "Pagamento Confermato & Moduli Attivati!"
      : kind === "shipment_instant"
      ? "Pagamento Confermato & Spedizione Creata!"
      : "Pagamento Confermato!";

  const successSubtitle =
    kind === "package_upgrade"
      ? `Importo pagato: € ${Number(data?.amount || 0).toFixed(2)}. I nuovi moduli sono già attivi sul tuo profilo.`
      : kind === "shipment_instant"
      ? `Importo pagato: € ${Number(data?.amount || 0).toFixed(2)}. La lettera di vettura è pronta.`
      : `Ricarica di € ${Number(data?.amount || 0).toFixed(2)} accreditata sul tuo saldo.`;

  return (
    <div className="max-w-md mx-auto mt-16 bg-white border border-slate-200 rounded-sm p-8 text-center space-y-4">
      {state === "checking" && (
        <>
          <Spinner size={40} className="mx-auto text-orange-600 animate-spin" />
          <div className="font-bold">Verifica pagamento con Stripe in corso...</div>
        </>
      )}
      {state === "paid" && (
        <>
          <CheckCircle size={48} weight="fill" className="mx-auto text-green-600" />
          <h2 className="text-2xl font-black" style={{ fontFamily: "Chivo" }}>
            {successTitle}
          </h2>
          <p className="text-sm text-slate-600">{successSubtitle}</p>
          <Button
            onClick={() => nav(targetRoute)}
            className="bg-orange-600 hover:bg-orange-700 rounded-sm"
          >
            {buttonLabel}
          </Button>
        </>
      )}
      {state === "pending" && (
        <>
          <WarningCircle size={48} className="mx-auto text-amber-500" />
          <div className="font-bold">Pagamento in elaborazione</div>
          <p className="text-sm text-slate-600">
            Controlla tra qualche istante nella tua area dedicata.
          </p>
          <Button onClick={() => nav(targetRoute)} variant="outline" className="rounded-sm">
            {buttonLabel}
          </Button>
        </>
      )}
      {state === "error" && (
        <>
          <WarningCircle size={48} className="mx-auto text-red-600" />
          <div className="font-bold">Impossibile verificare la sessione</div>
          <Button onClick={() => nav(targetRoute)} variant="outline" className="rounded-sm">
            {buttonLabel}
          </Button>
        </>
      )}
    </div>
  );
}
