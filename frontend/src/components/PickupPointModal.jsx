import React, { useState, useEffect, useMemo } from "react";
import { api } from "@/lib/api";
import { COUNTRIES, CountryFlag } from "@/pages/NewShipment";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import { MapPin, MagnifyingGlass, Clock, CheckCircle, NavigationArrow } from "@phosphor-icons/react";

const CARRIER_FILTERS = [
  { id: "all", label: "Tutti i corrieri" },
  { id: "gls", label: "GLS Fermo Deposito" },
  { id: "tnt", label: "FedEx Point / Locker" },
  { id: "ups", label: "UPS Access Point" },
];

const CARRIER_BADGE_COLORS = {
  gls: "bg-blue-900 text-white",
  tnt: "bg-purple-900 text-white",
  ups: "bg-amber-900 text-white",
};

export default function PickupPointModal({
  open,
  onOpenChange,
  initialAddress,
  selectedPoint,
  onSelectPoint,
}) {
  const [country, setCountry] = useState((initialAddress?.country || "IT").toUpperCase());
  const [postalCode, setPostalCode] = useState(initialAddress?.postal_code || "");
  const [city, setCity] = useState(initialAddress?.city || "");
  const [cityOptions, setCityOptions] = useState([]);
  const [street, setStreet] = useState(initialAddress?.address || "");
  const [province, setProvince] = useState(initialAddress?.province || "");

  const [carrierFilter, setCarrierFilter] = useState("all");
  const [locations, setLocations] = useState([]);
  const [loading, setLoading] = useState(false);
  const [activeLoc, setActiveLoc] = useState(null);

  useEffect(() => {
    if (!open) return;
    const cap = initialAddress?.postal_code || "";
    const cty = initialAddress?.city || "";
    const str = initialAddress?.address || "";
    const prv = initialAddress?.province || "";
    const cc = (initialAddress?.country || "IT").toUpperCase();
    setCountry(cc);
    setPostalCode(cap);
    setCity(cty);
    setCityOptions([]);
    setStreet(str);
    setProvince(prv);
    if (cap || cty) {
      runSearch({ postal_code: cap, city: cty, address: str, province: prv, country: cc });
    }
  }, [open]);

  const lookupCap = async (rawCap, overrideCountry = null) => {
    const cleanCap = (rawCap || "").trim();
    const cc = (overrideCountry || country || "IT").toUpperCase();
    if (!cleanCap) return null;
    try {
      const r = await api.get(`/geo/lookup?country=${cc}&cap=${encodeURIComponent(cleanCap)}`);
      if (r.data?.valid === false) {
        toast.error(`Il CAP "${cleanCap}" non è valido per ${cc}`);
        setCityOptions([]);
        return null;
      }
      const list = r.data?.cities || (r.data?.city ? [r.data.city] : []);
      setCityOptions(list);
      if (r.data?.cap) setPostalCode(r.data.cap);
      if (r.data?.city) setCity(r.data.city);
      if (r.data?.province) setProvince(r.data.province);
      return {
        cap: r.data?.cap || cleanCap,
        city: r.data?.city || "",
        province: r.data?.province || "",
      };
    } catch {
      return null;
    }
  };

  const runSearch = async (overrideAddr = null) => {
    const cc = ((overrideAddr?.country || country || "IT")).toUpperCase();
    let cap = (overrideAddr?.postal_code ?? postalCode).trim();
    let cty = (overrideAddr?.city ?? city).trim();
    let prv = (overrideAddr?.province ?? province).trim();
    const str = (overrideAddr?.address ?? street).trim();

    if (!cap && !cty) {
      toast.error("Inserisci almeno un CAP o una città per cercare i punti di ritiro");
      return;
    }

    setLoading(true);
    try {
      if (cap && (!cty || !prv)) {
        const resolved = await lookupCap(cap, cc);
        if (resolved) {
          cap = resolved.cap || cap;
          if (!cty && resolved.city) cty = resolved.city;
          if (!prv && resolved.province) prv = resolved.province;
        }
      }

      const r = await api.post("/shipments/locations", {
        address: {
          company_name: "Destinatario",
          address: str,
          postal_code: cap,
          city: cty,
          province: prv,
          country: cc,
        },
        radius_km: 25,
      });
      const list = r.data?.locations || [];
      setLocations(list);
      setActiveLoc(list[0] || null);
    } catch (err) {
      const status = err?.response?.status;
      if (status === 405 || status === 404) {
        toast.error("Endpoint Locator non ancora attivo sul backend (verifica il deploy su Render).");
      } else {
        toast.error(err?.response?.data?.detail || "Errore durante la ricerca dei punti di ritiro");
      }
      setLocations([]);
    } finally {
      setLoading(false);
    }
  };

  const filteredLocations = useMemo(() => {
    if (carrierFilter === "all") return locations;
    return locations.filter((l) => l.carrier_id === carrierFilter);
  }, [locations, carrierFilter]);

  useEffect(() => {
    if (filteredLocations.length > 0 && (!activeLoc || !filteredLocations.some((x) => x.id === activeLoc.id && x.carrier_id === activeLoc.carrier_id))) {
      setActiveLoc(filteredLocations[0]);
    }
  }, [filteredLocations]);

  const mapEmbedUrl = useMemo(() => {
    if (!activeLoc || activeLoc.lat == null || activeLoc.lng == null) return null;
    const lat = Number(activeLoc.lat);
    const lng = Number(activeLoc.lng);
    const d = 0.012;
    const bbox = `${(lng - d).toFixed(5)},${(lat - d).toFixed(5)},${(lng + d).toFixed(5)},${(lat + d).toFixed(5)}`;
    return `https://www.openstreetmap.org/export/embed.html?bbox=${bbox}&layer=mapnik&marker=${lat.toFixed(5)},${lng.toFixed(5)}`;
  }, [activeLoc]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-4xl rounded-sm max-h-[90vh] overflow-y-auto p-0">
        <DialogHeader className="px-6 pt-6 pb-3 border-b border-slate-200">
          <DialogTitle className="flex items-center gap-2 text-xl font-black" style={{ fontFamily: "Chivo" }}>
            <MapPin size={22} weight="fill" className="text-orange-600" />
            Locator Punti di Ritiro, Locker & Fermo Deposito
          </DialogTitle>
        </DialogHeader>

        <div className="p-6 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 bg-slate-50 border border-slate-200 rounded-sm p-3.5">
            <div className="sm:col-span-3">
              <Label className="label-caps">Nazione</Label>
              <div className="flex items-center gap-1.5 mt-1">
                <CountryFlag code={country} />
                <Select
                  value={country}
                  onValueChange={(v) => {
                    const up = v.toUpperCase();
                    setCountry(up);
                    setCityOptions([]);
                    setPostalCode("");
                    setCity("");
                    setProvince("");
                  }}
                >
                  <SelectTrigger className="h-9 rounded-sm bg-white text-xs flex-1">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent className="max-h-64">
                    {COUNTRIES.map((c) => (
                      <SelectItem key={c.code} value={c.code}>
                        {c.name} ({c.code})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="sm:col-span-2">
              <Label className="label-caps">CAP / ZIP</Label>
              <Input
                value={postalCode}
                onChange={(e) => {
                  const v = e.target.value;
                  setPostalCode(v);
                  if ((country === "IT" || country === "US") && v.replace(/\D/g, "").length === 5) {
                    lookupCap(v, country);
                  }
                }}
                onBlur={(e) => lookupCap(e.target.value)}
                placeholder={country === "US" ? "30328" : "20121"}
                className="mt-1 h-9 rounded-sm bg-white"
              />
            </div>
            <div className="sm:col-span-3">
              <Label className="label-caps">Città</Label>
              <Input
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder={country === "US" ? "Atlanta" : "Milano"}
                className="mt-1 h-9 rounded-sm bg-white"
              />
              {cityOptions.length > 1 && (
                <div className="mt-1 flex flex-wrap gap-1">
                  {cityOptions.map((cName) => (
                    <button
                      type="button"
                      key={cName}
                      onClick={() => setCity(cName)}
                      className={`text-[10px] px-1.5 py-0.5 rounded-sm border font-semibold ${
                        city.toLowerCase() === cName.toLowerCase()
                          ? "bg-orange-600 text-white border-orange-600"
                          : "bg-white text-slate-700 border-slate-200 hover:bg-orange-50"
                      }`}
                    >
                      {cName}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="sm:col-span-2">
              <Label className="label-caps">Via (opz.)</Label>
              <Input
                value={street}
                onChange={(e) => setStreet(e.target.value)}
                placeholder="Via / Street"
                className="mt-1 h-9 rounded-sm bg-white"
              />
            </div>
            <div className="sm:col-span-2 flex items-end">
              <Button
                type="button"
                disabled={loading}
                onClick={() => runSearch()}
                className="w-full h-9 bg-orange-600 hover:bg-orange-700 rounded-sm text-xs font-bold"
              >
                <MagnifyingGlass size={14} className="mr-1.5" />
                {loading ? "Cerca…" : "Cerca"}
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            {CARRIER_FILTERS.map((f) => {
              const count = f.id === "all" ? locations.length : locations.filter((l) => l.carrier_id === f.id).length;
              return (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setCarrierFilter(f.id)}
                  className={`text-xs px-3 py-1.5 rounded-sm border font-semibold transition-colors ${
                    carrierFilter === f.id
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {f.label} ({count})
                </button>
              );
            })}
          </div>

          {loading ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Ricerca punti di ritiro disponibili presso i corrieri attivi…
            </div>
          ) : filteredLocations.length === 0 ? (
            <div className="py-10 px-4 text-center text-sm text-slate-500 bg-slate-50 border border-slate-200 rounded-sm">
              Nessun punto di ritiro trovato per questi parametri. Verifica Nazione, CAP o città.
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div className="lg:col-span-7 space-y-2.5 max-h-[380px] overflow-y-auto pr-1">
                {filteredLocations.map((loc) => {
                  const isChosen =
                    selectedPoint &&
                    selectedPoint.id === loc.id &&
                    selectedPoint.carrier_id === loc.carrier_id;
                  const isFocused =
                    activeLoc &&
                    activeLoc.id === loc.id &&
                    activeLoc.carrier_id === loc.carrier_id;

                  return (
                    <div
                      key={`${loc.carrier_id}:${loc.id}`}
                      onClick={() => setActiveLoc(loc)}
                      className={`border rounded-sm p-3.5 cursor-pointer transition-all ${
                        isChosen
                          ? "border-2 border-orange-600 bg-orange-50/40"
                          : isFocused
                            ? "border-slate-400 bg-slate-50"
                            : "border-slate-200 bg-white hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="space-y-1 min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span
                              className={`text-[10px] font-black uppercase px-2 py-0.5 rounded-sm ${
                                CARRIER_BADGE_COLORS[loc.carrier_id] || "bg-slate-800 text-white"
                              }`}
                            >
                              {loc.carrier_name}
                            </span>
                            <span className="text-[11px] font-semibold text-slate-500">{loc.type}</span>
                            {loc.distance_km != null && (
                              <span className="inline-flex items-center gap-1 text-[11px] font-bold text-orange-700">
                                <NavigationArrow size={11} weight="fill" /> {loc.distance_km} km
                              </span>
                            )}
                          </div>
                          <div className="font-bold text-sm text-slate-900 truncate">{loc.name}</div>
                          <div className="text-xs text-slate-600">
                            {loc.address} · {loc.postal_code} {loc.city} {loc.province} ({loc.country})
                          </div>
                          {loc.hours && (
                            <div className="text-[11px] text-slate-500 flex items-center gap-1">
                              <Clock size={12} /> {loc.hours}
                            </div>
                          )}
                        </div>

                        <Button
                          type="button"
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectPoint(loc);
                            onOpenChange(false);
                          }}
                          className={`rounded-sm h-8 text-xs shrink-0 ${
                            isChosen
                              ? "bg-green-700 hover:bg-green-800"
                              : "bg-orange-600 hover:bg-orange-700"
                          }`}
                        >
                          {isChosen ? (
                            <>
                              <CheckCircle size={13} weight="fill" className="mr-1" /> Selezionato
                            </>
                          ) : (
                            "Scegli punto"
                          )}
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="lg:col-span-5">
                {mapEmbedUrl ? (
                  <div className="border border-slate-200 rounded-sm overflow-hidden bg-slate-100 h-[380px] flex flex-col">
                    <iframe
                      title="Mappa Punto di Ritiro"
                      src={mapEmbedUrl}
                      className="w-full flex-1 border-0"
                    />
                    {activeLoc && (
                      <div className="p-2.5 bg-white border-t border-slate-200 text-xs">
                        <div className="font-bold text-slate-900">{activeLoc.name}</div>
                        <div className="text-slate-500">{activeLoc.address}, {activeLoc.city}</div>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="border border-slate-200 rounded-sm bg-slate-50 h-[380px] flex flex-col items-center justify-center p-6 text-center text-xs text-slate-500 space-y-2">
                    <MapPin size={28} className="text-slate-400" />
                    <div className="font-bold text-slate-700">{activeLoc?.name || "Dettaglio Punto"}</div>
                    <div>
                      {activeLoc?.address} · {activeLoc?.postal_code} {activeLoc?.city}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      Coordinate GPS non fornite dal corriere per questa sede.
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
