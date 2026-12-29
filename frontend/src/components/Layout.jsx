import React, { useEffect, useState } from "react";
import { NavLink, useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import {
  Package, Truck, AddressBook, Cube, ClipboardText, Receipt,
  Lifebuoy, Users, CurrencyEur, Megaphone, SignOut, List, X, House, Key, Lightning, LockKey, Sliders,
  UploadSimple, Crown, Globe, Warning, Storefront, FileText,
} from "@phosphor-icons/react";

const NavItem = ({ to, icon: Icon, label, end, badge, onClick }) => (
  <NavLink
    to={to}
    end={end}
    onClick={onClick}
    className={({ isActive }) =>
      `flex items-center justify-between gap-2 px-4 py-2.5 text-sm font-medium rounded-sm transition-colors ${
        isActive
          ? "bg-orange-600 text-white"
          : "text-slate-300 hover:bg-slate-800 hover:text-white"
      }`
    }
  >
    {({ isActive }) => (
      <>
        <span className="flex items-center gap-3 min-w-0">
          <Icon size={18} weight="fill" className="shrink-0" />
          <span className="truncate">{label}</span>
        </span>
        {Number(badge) > 0 && (
          <span
            className={`px-1.5 py-0.5 text-[10px] font-black font-mono rounded-sm leading-none shrink-0 ${
              isActive
                ? "bg-white text-orange-700"
                : "bg-orange-600 text-white"
            }`}
          >
            {badge}
          </span>
        )}
      </>
    )}
  </NavLink>
);

export default function Layout({ children }) {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);

  const [pwOpen, setPwOpen] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [savingPw, setSavingPw] = useState(false);

  // Contatore live Quotazioni (RFQ)
  const [rfqBadge, setRfqBadge] = useState(0);

  // Ticker Avvisi Operativi Corrieri
  const [carrierAlerts, setCarrierAlerts] = useState([]);
  const [tickerOpen, setTickerOpen] = useState(() => {
    try {
      return localStorage.getItem("sp_alerts_ticker_open") !== "0";
    } catch {
      return true;
    }
  });

  const hostname = typeof window !== "undefined" ? window.location.hostname.toLowerCase() : "";
  const isDemoEnv = hostname.includes("demo");
  const envBadge = isDemoEnv
    ? { label: "AMBIENTE DEMO", cls: "bg-amber-500/20 text-amber-300 border-amber-500/40" }
    : hostname.includes("dev") || hostname.includes("localhost")
    ? { label: "AMBIENTE DEV", cls: "bg-sky-500/20 text-sky-300 border-sky-500/40" }
    : null;

  const isSuper = user?.role === "super_admin";
  const isReseller = user?.role === "reseller_admin";
  const f = user?.features || {};
  const pkgs = user?.packages || { ship_core: true };

  const hasShipCore = isSuper || (pkgs.ship_core !== false && f.shipment_creation !== false);
  const hasAgencyB2B = isSuper || !!pkgs.agency_b2b || !!f.sub_clients;
  const hasEcommerceSync = isSuper || (hasShipCore && (!!pkgs.ecommerce_sync || !!f.ecommerce_sync));
  const hasTrackAlert = isSuper || !!pkgs.track_alert || !!f.tracking_control;
  const hasImportAccess = isSuper || ((isReseller || user?.role === "admin") && (pkgs.track_alert || pkgs.audit_invoices || f.tracking_control || f.invoice_reconciliation));
  const hasCustomsTools = isSuper || !!pkgs.customs_tools || !!f.customs_tools;
  const show = (k) => isSuper || f[k] !== false;

  const showRfqInUserNav = !isReseller && !isSuper && hasShipCore;
  const showRfqInAdminNav = isSuper || (isReseller && hasShipCore && hasAgencyB2B);
  const canUseRfq = showRfqInUserNav || showRfqInAdminNav;

  useEffect(() => {
    if (!user || !hasCustomsTools) {
      setCarrierAlerts([]);
      return;
    }
    api.get("/customs-tools/alerts")
      .then((r) => setCarrierAlerts(Array.isArray(r.data) ? r.data : []))
      .catch(() => {});
  }, [user, hasCustomsTools]);

  useEffect(() => {
    if (!user || !canUseRfq) {
      setRfqBadge(0);
      return;
    }
    api.get("/rfq/badge")
      .then((r) => setRfqBadge(Number(r.data?.count || 0)))
      .catch(() => {});
  }, [user, canUseRfq, location.pathname]);

  const toggleTicker = (next) => {
    setTickerOpen(next);
    try {
      localStorage.setItem("sp_alerts_ticker_open", next ? "1" : "0");
    } catch {}
  };

  const userNav = [
    { to: "/dashboard", icon: House, label: "Dashboard", ok: true },
    { to: "/shipments/new", icon: Package, label: "Nuova Spedizione", ok: hasShipCore },
    { to: "/quote", icon: Lightning, label: "Preventivo Rapido", ok: hasShipCore },
    { to: "/quotes-requests", icon: FileText, label: "Quotazioni", badge: rfqBadge, ok: showRfqInUserNav },
    { to: "/store-orders", icon: Storefront, label: "Ordini Store", ok: hasEcommerceSync },
    { to: "/shipments", icon: Truck, label: "Spedizioni", end: true, ok: hasShipCore || hasImportAccess },
    { to: "/control-tower", icon: Warning, label: "Control Tower", ok: hasTrackAlert },
    { to: "/shipments/import", icon: UploadSimple, label: "Importa Spedizioni", ok: hasImportAccess },
    { to: "/customs-tools", icon: Globe, label: "Trade & Dogana", ok: hasCustomsTools },
    { to: "/address-book", icon: AddressBook, label: "Rubrica", ok: hasShipCore && show("address_book") },
    { to: "/parcels", icon: Cube, label: "I miei pacchi", ok: hasShipCore && show("parcels") },
    { to: "/manifests", icon: ClipboardText, label: "Manifest", ok: hasShipCore && show("manifests") },
    { to: "/billing", icon: Receipt, label: "Fatturazione", ok: true },
    { to: "/support", icon: Lifebuoy, label: "Assistenza", ok: true },
  ].filter((x) => x.ok);

  const adminNav = [
    { to: "/admin/subscription", icon: Crown, label: "Il Mio Abbonamento", ok: isReseller },
    { to: "/admin/users", icon: Users, label: "Sub-Clienti & Contabilità", ok: show("sub_clients") },
    { to: "/quotes-requests", icon: FileText, label: "Quotazioni Clienti", badge: rfqBadge, ok: showRfqInAdminNav },
    { to: "/admin/rates", icon: CurrencyEur, label: "Listini Clienti", ok: show("rate_tables") },
    { to: "/admin/carriers", icon: Key, label: "I Miei Corrieri", ok: hasShipCore && (isReseller || !!user?.can_manage_own_carriers) },
    { to: "/admin/preferences", icon: Sliders, label: "Le Mie Preferenze", ok: isReseller },
    { to: "/admin/broadcasts", icon: Megaphone, label: "Comunicazioni", ok: show("broadcasts") },
  ].filter((x) => x.ok);

  const handleLogout = () => {
    logout();
    nav("/login");
  };

  const submitChangePassword = async () => {
    if (!currentPassword || !newPassword) {
      toast.error("Compila tutti i campi password");
      return;
    }
    if (newPassword.length < 8) {
      toast.error("La nuova password deve contenere almeno 8 caratteri");
      return;
    }
    if (newPassword !== confirmPassword) {
      toast.error("La conferma password non coincide");
      return;
    }
    setSavingPw(true);
    try {
      await api.post("/auth/change-password", {
        current_password: currentPassword,
        new_password: newPassword,
      });
      toast.success("Password aggiornata con successo!");
      setPwOpen(false);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore durante il cambio password");
    } finally {
      setSavingPw(false);
    }
  };

  const sidebar = (
    <div className="flex flex-col h-full bg-slate-900 text-white w-64 select-none">
      <div className="p-6 border-b border-slate-800">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 bg-orange-600 rounded-sm flex items-center justify-center font-black tracking-tighter">
            {(user?.reseller_name || "SP").slice(0, 2).toUpperCase()}
          </div>
          <div>
            <div className="font-black text-lg tracking-tight truncate max-w-[165px]" style={{ fontFamily: "Chivo" }}>
              {user?.reseller_name || "SpedPortal"}
            </div>
            <div className="text-[10px] uppercase tracking-widest text-slate-400">
              {isReseller ? "Console Reseller" : "Area Clienti"}
            </div>
          </div>
        </div>
        {envBadge && (
          <div className={`mt-3 px-2.5 py-1 text-[10px] font-bold uppercase tracking-widest border rounded-sm text-center ${envBadge.cls}`}>
            {envBadge.label}
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-1">
        <div className="px-4 py-1 text-[10px] font-bold uppercase tracking-widest text-slate-500">Operatività</div>
        {userNav.map((n) => (
          <NavItem key={n.to} {...n} onClick={() => setOpen(false)} />
        ))}
        {(isReseller || isSuper) && adminNav.length > 0 && (
          <>
            <div className="px-4 pt-5 pb-1 text-[10px] font-bold uppercase tracking-widest text-slate-500">Gestione Agenzia</div>
            {adminNav.map((n) => (
              <NavItem key={n.to} {...n} onClick={() => setOpen(false)} />
            ))}
          </>
        )}
      </div>

      <div className="p-4 border-t border-slate-800 space-y-2.5">
        <div className="text-xs text-slate-400 truncate">
          <div className="font-semibold text-white truncate">{user?.company_name}</div>
          <div className="truncate">{user?.email}</div>
        </div>
        {user?.billing_type === "prepaid" && (
          <div className="bg-slate-800 px-3 py-2 rounded-sm flex items-center justify-between">
            <span className="text-[11px] uppercase tracking-wider text-slate-400">Credito</span>
            <span className="text-sm font-bold text-orange-400">€ {(user?.credit_balance ?? 0).toFixed(2)}</span>
          </div>
        )}
        {!isDemoEnv && (
          <button
            onClick={() => {
              setOpen(false);
              setPwOpen(true);
            }}
            className="w-full flex items-center gap-2 px-3 py-2 text-xs font-semibold text-slate-300 hover:text-white hover:bg-slate-800 rounded-sm"
          >
            <LockKey size={16} />
            Cambia Password
          </button>
        )}
        <button
          onClick={handleLogout}
          className="w-full flex items-center gap-2 px-3 py-2 text-xs font-semibold text-slate-300 hover:text-white hover:bg-slate-800 rounded-sm"
        >
          <SignOut size={16} />
          Esci
        </button>
      </div>
    </div>
  );

  const renderTickerItems = (keyPrefix) =>
    carrierAlerts.map((a, idx) => {
      const label = `${a.carrier ? `[${String(a.carrier).toUpperCase()}] ` : ""}${a.title || ""}${a.message ? ` — ${a.message}` : ""}`;
      return (
        <span key={`${keyPrefix}-${a.id || idx}`} className="inline-flex items-center pr-10">
          {a.source_url ? (
            <a
              href={a.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="hover:underline text-amber-100 hover:text-white inline-flex items-center gap-1.5"
            >
              <span>{label}</span>
              <span className="text-amber-300 font-bold underline">Leggi tutto ↗</span>
            </a>
          ) : (
            <span>{label}</span>
          )}
          <span className="pl-10 text-amber-500">•</span>
        </span>
      );
    });

  return (
    <div className="min-h-screen flex bg-slate-50">
      <style>{`
        @keyframes spTickerScroll {
          0% { transform: translateX(0%); }
          100% { transform: translateX(-50%); }
        }
        .sp-ticker-track {
          display: inline-flex;
          white-space: nowrap;
          animation: spTickerScroll 42s linear infinite;
        }
        .sp-ticker-track:hover {
          animation-play-state: paused;
        }
      `}</style>

      <aside className="hidden lg:block shrink-0">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="relative z-10">{sidebar}</div>
          <div className="flex-1 bg-black/50" onClick={() => setOpen(false)} />
        </div>
      )}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="lg:hidden bg-slate-900 text-white px-4 h-14 flex items-center justify-between">
          <button onClick={() => setOpen(true)} className="p-2">
            {open ? <X size={22} /> : <List size={22} />}
          </button>
          <div className="flex items-center gap-2">
            <span className="font-black tracking-tight" style={{ fontFamily: "Chivo" }}>
              {user?.reseller_name || "SpedPortal"}
            </span>
            {envBadge && (
              <span className={`px-1.5 py-0.5 text-[9px] font-bold uppercase border rounded-sm ${envBadge.cls}`}>
                {envBadge.label.replace("AMBIENTE ", "")}
              </span>
            )}
          </div>
          <span className="text-xs text-orange-400 font-bold">
            {user?.billing_type === "prepaid" ? `€${(user?.credit_balance ?? 0).toFixed(0)}` : ""}
          </span>
        </header>

        {/* TICKER SCORREVOLE AVVISI CORRIERI (cliccabile + richiudibile) */}
        {carrierAlerts.length > 0 && tickerOpen && (
          <div className="bg-amber-950 text-amber-100 border-b border-amber-700/60 h-9 flex items-center px-3 gap-3 overflow-hidden select-none">
            <div className="flex items-center gap-1.5 text-[10px] font-black uppercase tracking-wider text-amber-300 shrink-0">
              <Megaphone size={14} weight="fill" />
              Avvisi Live
            </div>
            <div className="flex-1 overflow-hidden relative">
              <div className="sp-ticker-track text-xs font-medium">
                {renderTickerItems("a")}
                {renderTickerItems("b")}
              </div>
            </div>
            <button
              onClick={() => toggleTicker(false)}
              title="Nascondi ticker avvisi"
              className="text-amber-300 hover:text-white p-1 shrink-0"
            >
              <X size={14} />
            </button>
          </div>
        )}
        {carrierAlerts.length > 0 && !tickerOpen && (
          <div className="flex justify-end px-6 pt-3">
            <button
              onClick={() => toggleTicker(true)}
              className="inline-flex items-center gap-1.5 text-[11px] font-bold bg-amber-50 hover:bg-amber-100 text-amber-900 border border-amber-300 px-2.5 py-1 rounded-sm transition-colors"
            >
              <Megaphone size={13} weight="fill" className="text-amber-600" />
              Mostra avvisi corrieri ({carrierAlerts.length})
            </button>
          </div>
        )}

        <main className="flex-1 p-6 lg:p-10 max-w-7xl w-full mx-auto">{children}</main>
      </div>

      <Dialog open={pwOpen} onOpenChange={setPwOpen}>
        <DialogContent className="max-w-md rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Cambia Password Account</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-sm">
            <div>
              <Label className="label-caps">Password Attuale*</Label>
              <Input
                type="password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="mt-1 rounded-sm h-10"
              />
            </div>
            <div>
              <Label className="label-caps">Nuova Password (min. 8 caratteri)*</Label>
              <Input
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="mt-1 rounded-sm h-10"
              />
            </div>
            <div>
              <Label className="label-caps">Conferma Nuova Password*</Label>
              <Input
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="mt-1 rounded-sm h-10"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="outline" onClick={() => setPwOpen(false)} className="rounded-sm">
                Annulla
              </Button>
              <Button onClick={submitChangePassword} disabled={savingPw} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {savingPw ? "Salvataggio…" : "Aggiorna Password"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
