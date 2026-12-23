import React, { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "sonner";
import { Package, CheckCircle, Warning, MapPin, Clock, UserPlus } from "@phosphor-icons/react";

export default function PublicTracking() {
  const { token } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);

  const [form, setForm] = useState({
    delivery_choice: "redeliver",
    corrected_address: "",
    corrected_postal_code: "",
    corrected_city: "",
    phone: "",
    intercom_name: "",
    preferred_date: "",
    notes: "",
  });

  // Stato autoregistrazione occasionale (solo se can_register_as_subclient === true)
  const [regOpen, setRegOpen] = useState(false);
  const [regPassword, setRegPassword] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regLoading, setRegLoading] = useState(false);
  const [regDone, setRegDone] = useState(false);

  useEffect(() => {
    api.get(`/control-tower/public/track/${token}`)
      .then((r) => {
        setData(r.data);
        setSent(!!r.data.instructions_already_sent);
        const pf = r.data.recipient_prefill || {};
        setForm((f) => ({
          ...f,
          corrected_address: pf.address || "",
          corrected_postal_code: pf.postal_code || "",
          corrected_city: pf.city || "",
          phone: pf.phone || "",
        }));
        setRegEmail(pf.email || "");
      })
      .catch(() => setError("Link di tracking non valido o scaduto."));
  }, [token]);

  const submitInstructions = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await api.post(`/control-tower/public/track/${token}/instructions`, form);
      setSent(true);
      toast.success("Istruzioni inviate con successo!");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore invio istruzioni");
    } finally {
      setSubmitting(false);
    }
  };

  const submitRegister = async (e) => {
    e.preventDefault();
    if (regPassword.length < 8) {
      toast.error("La password deve avere almeno 8 caratteri");
      return;
    }
    setRegLoading(true);
    try {
      await api.post(`/control-tower/public/track/${token}/register`, {
        password: regPassword,
        email: regEmail,
      });
      setRegDone(true);
      toast.success("Account attivato! Ora puoi accedere e spedire.");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante la registrazione");
    } finally {
      setRegLoading(false);
    }
  };

  if (error) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
        <div className="bg-white border border-slate-200 rounded-sm p-8 max-w-md w-full text-center space-y-3">
          <Warning size={36} weight="fill" className="mx-auto text-amber-500" />
          <h1 className="text-xl font-bold text-slate-900">{error}</h1>
          <p className="text-sm text-slate-500">Controlla il link ricevuto nell&apos;email di aggiornamento spedizione.</p>
        </div>
      </div>
    );
  }

  if (!data) {
    return <div className="min-h-screen bg-slate-50 flex items-center justify-center text-slate-500">Caricamento tracking…</div>;
  }

  return (
    <div className="min-h-screen bg-slate-50 py-10 px-4">
      <div className="max-w-2xl mx-auto space-y-6">
        <div className="bg-slate-900 text-white rounded-sm p-6 border-l-4 border-orange-600">
          <div className="text-xs uppercase tracking-widest text-slate-400">{data.brand_name}</div>
          <div className="flex items-center justify-between flex-wrap gap-2 mt-2">
            <h1 className="text-2xl sm:text-3xl font-black font-mono tracking-tight" style={{ fontFamily: "Chivo" }}>
              {data.tracking_number}
            </h1>
            <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase bg-white/10 px-3 py-1 rounded-sm">
              <Package size={15} /> {data.carrier_name}
            </span>
          </div>
          <div className="mt-3 text-sm text-slate-200">
            Stato attuale: <b className="text-white">{data.status_label}</b>
            {data.recipient_city && <span className="text-slate-400"> · Destinazione: {data.recipient_city}</span>}
          </div>
        </div>

        {/* Modulo sblocco anomalia */}
        {data.needs_action && (
          <div className="bg-white border-2 border-red-300 rounded-sm p-6 space-y-4">
            {sent ? (
              <div className="flex items-start gap-3 text-emerald-900 bg-emerald-50 border border-emerald-200 p-4 rounded-sm">
                <CheckCircle size={22} weight="fill" className="text-emerald-600 shrink-0 mt-0.5" />
                <div className="text-sm">
                  <div className="font-bold">Istruzioni ricevute!</div>
                  <p className="text-xs mt-0.5">
                    {data.brand_name} ha preso in carico le tue indicazioni e le trasmetterà al corriere il prima possibile.
                  </p>
                </div>
              </div>
            ) : (
              <form onSubmit={submitInstructions} className="space-y-4">
                <div className="flex items-start gap-2.5 text-red-900">
                  <Warning size={22} weight="fill" className="text-red-600 shrink-0 mt-0.5" />
                  <div>
                    <h2 className="font-bold text-lg" style={{ fontFamily: "Chivo" }}>Azione richiesta per la consegna</h2>
                    <p className="text-xs text-slate-600">
                      Conferma o aggiorna i dati qui sotto per sbloccare rapidamente la consegna con il corriere.
                    </p>
                  </div>
                </div>

                <div>
                  <Label className="label-caps">Cosa desideri fare?</Label>
                  <select
                    value={form.delivery_choice}
                    onChange={(e) => setForm({ ...form, delivery_choice: e.target.value })}
                    className="w-full h-10 mt-1 border border-slate-300 rounded-sm px-3 text-sm bg-white"
                  >
                    <option value="redeliver">Riconsegna allo stesso indirizzo</option>
                    <option value="update_address">Aggiorna indirizzo / numero civico</option>
                    <option value="pickup_point">Ritiro in filiale / Punto di ritiro</option>
                  </select>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="sm:col-span-2">
                    <Label className="label-caps">Indirizzo e Civico</Label>
                    <Input value={form.corrected_address} onChange={(e) => setForm({ ...form, corrected_address: e.target.value })} className="mt-1 rounded-sm h-10" />
                  </div>
                  <div>
                    <Label className="label-caps">CAP</Label>
                    <Input value={form.corrected_postal_code} onChange={(e) => setForm({ ...form, corrected_postal_code: e.target.value })} className="mt-1 rounded-sm h-10" />
                  </div>
                  <div>
                    <Label className="label-caps">Città</Label>
                    <Input value={form.corrected_city} onChange={(e) => setForm({ ...form, corrected_city: e.target.value })} className="mt-1 rounded-sm h-10" />
                  </div>
                  <div>
                    <Label className="label-caps">Telefono per l&apos;autista</Label>
                    <Input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} className="mt-1 rounded-sm h-10" />
                  </div>
                  <div>
                    <Label className="label-caps">Nome su citofono / presso</Label>
                    <Input value={form.intercom_name} onChange={(e) => setForm({ ...form, intercom_name: e.target.value })} className="mt-1 rounded-sm h-10" />
                  </div>
                </div>

                <div>
                  <Label className="label-caps">Note aggiuntive / Giorno preferito</Label>
                  <Textarea value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} rows={2} className="mt-1 rounded-sm" />
                </div>

                <Button type="submit" disabled={submitting} className="w-full bg-red-600 hover:bg-red-700 rounded-sm h-11 font-bold">
                  {submitting ? "Invio in corso…" : "Invia Istruzioni di Consegna"}
                </Button>
              </form>
            )}
          </div>
        )}

        {/* Cronologia Tracking */}
        <div className="bg-white border border-slate-200 rounded-sm p-6">
          <h3 className="text-lg font-bold tracking-tight mb-4" style={{ fontFamily: "Chivo" }}>Cronologia Spedizione</h3>
          {(!data.events || data.events.length === 0) ? (
            <div className="text-sm text-slate-500">Nessun evento disponibile al momento.</div>
          ) : (
            <div className="space-y-3">
              {data.events.map((ev, idx) => (
                <div key={idx} className="flex items-start gap-3 pb-3 border-b border-slate-100 last:border-none last:pb-0">
                  <div className={`w-2.5 h-2.5 rounded-full mt-1.5 shrink-0 ${idx === 0 ? "bg-orange-600" : "bg-slate-300"}`} />
                  <div>
                    <div className="text-sm font-semibold text-slate-900">{ev.label}</div>
                    <div className="flex items-center gap-3 text-xs text-slate-500 mt-0.5 flex-wrap">
                      {ev.ts && <span className="inline-flex items-center gap-1"><Clock size={12} /> {ev.ts.replace("T", " ").slice(0, 16)}</span>}
                      {ev.location && <span className="inline-flex items-center gap-1"><MapPin size={12} /> {ev.location}</span>}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Box Autoregistrazione Occasionale — visibile SOLO se il Reseller ha attivo agency_b2b */}
        {data.can_register_as_subclient && (
          <div className="bg-white border border-orange-200 rounded-sm p-5 space-y-3">
            {regDone ? (
              <div className="text-sm text-emerald-800 space-y-2">
                <div className="font-bold flex items-center gap-1.5">
                  <CheckCircle size={18} weight="fill" /> Account cliente attivato!
                </div>
                <p className="text-xs">Ora puoi accedere al portale di <b>{data.brand_name}</b> con la tua email <b>{regEmail}</b>.</p>
                <Link to="/login">
                  <Button size="sm" className="bg-slate-900 hover:bg-slate-800 rounded-sm mt-1">Vai al Login</Button>
                </Link>
              </div>
            ) : !regOpen ? (
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <div className="font-bold text-slate-900 text-sm">Devi spedire anche tu?</div>
                  <div className="text-xs text-slate-600">
                    Attiva il tuo account gratuito con <b>{data.brand_name}</b> in 30 secondi e paga comodamente per singola spedizione.
                  </div>
                </div>
                <Button size="sm" onClick={() => setRegOpen(true)} className="bg-orange-600 hover:bg-orange-700 rounded-sm shrink-0">
                  <UserPlus size={15} className="mr-1.5" /> Registrati Ora
                </Button>
              </div>
            ) : (
              <form onSubmit={submitRegister} className="space-y-3 text-sm">
                <div className="font-bold text-slate-900">Attiva il tuo account cliente con {data.brand_name}</div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <Label className="label-caps">Email</Label>
                    <Input type="email" required value={regEmail} onChange={(e) => setRegEmail(e.target.value)} className="mt-1 rounded-sm h-10" />
                  </div>
                  <div>
                    <Label className="label-caps">Scegli una Password (min. 8 caratteri)</Label>
                    <Input type="password" required minLength={8} value={regPassword} onChange={(e) => setRegPassword(e.target.value)} className="mt-1 rounded-sm h-10" />
                  </div>
                </div>
                <div className="flex justify-end gap-2">
                  <Button type="button" variant="outline" size="sm" onClick={() => setRegOpen(false)} className="rounded-sm">Annulla</Button>
                  <Button type="submit" size="sm" disabled={regLoading} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                    {regLoading ? "Attivazione…" : "Conferma & Attiva"}
                  </Button>
                </div>
              </form>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
