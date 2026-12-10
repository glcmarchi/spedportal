import React, { useState, useEffect, useMemo, useRef } from "react";
import { api } from "@/lib/api";
import { COUNTRIES, CountryFlag } from "@/pages/NewShipment";
import CarrierLogo from "@/components/CarrierLogo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import { MapPin, MagnifyingGlass, Clock, CheckCircle, NavigationArrow } from "@phosphor-icons/react";

const CARRIER_FILTERS = [
  { id: "all", label: "Tutti i corrieri" },
  { id: "dhl", label: "DHL ServicePoint / Locker" },
  { id: "gls", label: "GLS Fermo Deposito" },
  { id: "tnt", label: "FedEx Point / Locker" },
  { id: "ups", label: "UPS Access Point" },
  { id: "brt", label: "BRT Fermopoint / PUDO" },
];

const CARRIER_BADGE_COLORS = {
  dhl: "bg-[#FFCC00] text-[#D40511] border border-[#eab308]",
  gls: "bg-blue-900 text-white",
  tnt: "bg-purple-900 text-white",
  ups: "bg-amber-900 text-white",
};

const CARRIER_PIN_HEX = {
  dhl: "#d40511",
  gls: "#1e3a8a",
  tnt: "#581c87",
  ups: "#92400e",
};

function ensureLeafletLoaded() {
  if (typeof window === "undefined") return Promise.resolve(null);
  if (window.L) return Promise.resolve(window.L);

  if (!document.getElementById("leaflet-css")) {
    const link = document.createElement("link");
    link.id = "leaflet-css";
    link.rel = "stylesheet";
    link.href = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css";
    document.head.appendChild(link);
  }

  return new Promise((resolve) => {
    const existing = document.getElementById("leaflet-js");
    if (existing) {
      existing.addEventListener("load", () => resolve(window.L));
      return;
    }
    const script = document.createElement("script");
    script.id = "leaflet-js";
    script.src = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js";
    script.async = true;
    script.onload = () => resolve(window.L);
    script.onerror = () => resolve(null);
    document.body.appendChild(script);
  });
}

function InteractiveLocationsMap({ locations, activeLoc, onSelectActive }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const markersRef = useRef({});
  const [leafletReady, setLeafletReady] = useState(typeof window !== "undefined" && !!window.L);

  const geoPoints = useMemo(
    () => locations.filter((l) => l.lat != null && l.lng != null && !Number.isNaN(Number(l.lat)) && !Number.isNaN(Number(l.lng))),
    [locations]
  );

  useEffect(() => {
    let mounted = true;
    ensureLeafletLoaded().then((L) => {
      if (mounted && L) setLeafletReady(true);
    });
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    if (!leafletReady || !containerRef.current || geoPoints.length === 0) return;
    const L = window.L;

    if (!mapRef.current) {
      const first = geoPoints[0];
      const map = L.map(containerRef.current, { zoomControl: true }).setView([Number(first.lat), Number(first.lng)], 13);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap",
        maxZoom: 19,
      }).addTo(map);
      mapRef.current = map;
    }

    const map = mapRef.current;
    Object.values(markersRef.current).forEach((m) => m.remove());
    markersRef.current = {};

    const bounds = [];
    geoPoints.forEach((loc, idx) => {
      const lat = Number(loc.lat);
      const lng = Number(loc.lng);
      bounds.push([lat, lng]);
      const key = `${loc.carrier_id}:${loc.id}`;
      const isSelected = activeLoc && activeLoc.id === loc.id && activeLoc.carrier_id === loc.carrier_id;
      const bg = isSelected ? "#ea580c" : (CARRIER_PIN_HEX[loc.carrier_id] || "#0f172a");

      const icon = L.divIcon({
        className: "sp-custom-pin",
        html: `<div style="background:${bg};color:#fff;width:${isSelected ? 30 : 24}px;height:${isSelected ? 30 : 24}px;border-radius:9999px;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:${isSelected ? 12 : 11}px;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.35);cursor:pointer;">${idx + 1}</div>`,
        iconSize: [isSelected ? 30 : 24, isSelected ? 30 : 24],
        iconAnchor: [isSelected ? 15 : 12, isSelected ? 15 : 12],
      });

      const marker = L.marker([lat, lng], { icon, zIndexOffset: isSelected ? 1000 : idx }).addTo(map);
      marker.bindPopup(
        `<div style="font-size:12px;line-height:1.35;"><strong>${loc.carrier_name} · ${loc.name}</strong><br/>${loc.address}, ${loc.city}</div>`
      );
      marker.on("click", () => {
        onSelectActive(loc);
      });
      markersRef.current[key] = marker;
    });

    if (bounds.length > 1) {
      map.fitBounds(bounds, { padding: [30, 30], maxZoom: 14 });
    } else if (bounds.length === 1) {
      map.setView(bounds[0], 14);
    }
    setTimeout(() => map.invalidateSize(), 120);
  }, [leafletReady, geoPoints]);

  useEffect(() => {
    if (!leafletReady || !mapRef.current || !activeLoc) return;
    const L = window.L;
    const activeKey = `${activeLoc.carrier_id}:${activeLoc.id}`;

    geoPoints.forEach((loc, idx) => {
      const key = `${loc.carrier_id}:${loc.id}`;
      const marker = markersRef.current[key];
      if (!marker) return;
      const isSelected = key === activeKey;
      const bg = isSelected ? "#ea580c" : (CARRIER_PIN_HEX[loc.carrier_id] || "#0f172a");
      marker.setIcon(
        L.divIcon({
          className: "sp-custom-pin",
          html: `<div style="background:${bg};color:#fff;width:${isSelected ? 32 : 24}px;height:${isSelected ? 32 : 24}px;border-radius:9999px;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:${isSelected ? 13 : 11}px;border:2.5px solid #fff;box-shadow:0 3px 8px rgba(0,0,0,0.45);cursor:pointer;">${idx + 1}</div>`,
          iconSize: [isSelected ? 32 : 24, isSelected ? 32 : 24],
          iconAnchor: [isSelected ? 16 : 12, isSelected ? 16 : 12],
        })
      );
      marker.setZIndexOffset(isSelected ? 1000 : idx);
      if (isSelected) {
        marker.openPopup();
        mapRef.current.panTo([Number(loc.lat), Number(loc.lng)], { animate: true });
      }
    });
  }, [activeLoc, leafletReady, geoPoints]);

  useEffect(() => {
    return () => {
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
  }, []);

  if (geoPoints.length === 0) {
    return (
      <div className="border border-slate-200 rounded-sm bg-slate-50 h-[400px] flex flex-col items-center justify-center p-6 text-center text-xs text-slate-500 space-y-2">
        <MapPin size={28} className="text-slate-400" />
        <div className="font-bold text-slate-700">{activeLoc?.name || "Dettaglio Punto"}</div>
        <div>
          {activeLoc?.address} · {activeLoc?.postal_code} {activeLoc?.city}
        </div>
        <div className="text-[11px] text-slate-400">
          Coordinate GPS non fornite dal corriere per questi punti.
        </div>
      </div>
    );
  }

  return (
    <div className="border border-slate-200 rounded-sm overflow-hidden bg-slate-100 h-[400px] flex flex-col">
      <div ref={containerRef} className="w-full flex-1 z-0" />
      {activeLoc && (
        <div className="p-2.5 bg-white border-t border-slate-200 text-xs flex items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="font-bold text-slate-900 truncate">{activeLoc.name}</div>
            <div className="text-slate-500 truncate">{activeLoc.address}, {activeLoc.city}</div>
          </div>
          <span className="text-[10px] font-bold text-orange-600 shrink-0">
            {geoPoints.length} punti su mappa
          </span>
        </div>
      )}
    </div>
  );
}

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
  const itemRefs = useRef({});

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
      if (list.length > 0 || r.data?.city) {
        setCityOptions(list);
        if (r.data?.cap) setPostalCode(r.data.cap);
        if (r.data?.city) setCity(r.data.city);
        if (r.data?.province) setProvince(r.data.province);
        return {
          cap: r.data?.cap || cleanCap,
          city: r.data?.city || list[0] || "",
          province: r.data?.province || "",
        };
      }
    } catch {
      // fallback diretto Zippopotam
    }

    try {
      const zipCodeQuery = cc === "US" ? cleanCap.slice(0, 5) : cleanCap;
      const resp = await fetch(`https://api.zippopotam.us/${cc.toLowerCase()}/${encodeURIComponent(zipCodeQuery)}`);
      if (resp.ok) {
        const data = await resp.json();
        const places = data.places || [];
        if (places.length > 0) {
          const names = [...new Set(places.map((p) => p["place name"]).filter(Boolean))];
          const stCode = places[0]["state abbreviation"] || "";
          setCityOptions(names);
          setCity(names[0] || "");
          if (stCode) setProvince(stCode.toUpperCase());
          return {
            cap: cleanCap,
            city: names[0] || "",
            province: stCode.toUpperCase(),
          };
        }
      }
    } catch {
      // ignora
    }
    return null;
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

  const handleMapPinClick = (loc) => {
    setActiveLoc(loc);
    const key = `${loc.carrier_id}:${loc.id}`;
    const el = itemRefs.current[key];
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  };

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
              <div className="lg:col-span-7 space-y-2.5 max-h-[400px] overflow-y-auto pr-1">
                {filteredLocations.map((loc, idx) => {
                  const key = `${loc.carrier_id}:${loc.id}`;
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
                      key={key}
                      ref={(el) => {
                        itemRefs.current[key] = el;
                      }}
                      onClick={() => setActiveLoc(loc)}
                      className={`border rounded-sm p-3.5 cursor-pointer transition-all ${
                        isChosen
                          ? "border-2 border-orange-600 bg-orange-50/40"
                          : isFocused
                            ? "border-2 border-slate-900 bg-slate-50"
                            : "border-slate-200 bg-white hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="space-y-1 min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-slate-800 text-white text-[10px] font-bold">
                              {idx + 1}
                            </span>
                            <CarrierLogo carrierId={loc.carrier_id} carrierName={loc.carrier_name} size="sm" />
                            <span
                              className={`text-[10px] font-black uppercase px-2 py-0.5 rounded-sm ${
                                CARRIER_BADGE_COLORS[loc.carrier_id] || "bg-slate-800 text-white"
                              }`}
                            >
                              {loc.type}
                            </span>
                            {loc.distance_km != null && (
                              <span className="inline-flex items-center gap-1 text-[11px] font-bold text-orange-700" title="Distanza dal centro del CAP/indirizzo cercato">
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
                <InteractiveLocationsMap
                  locations={filteredLocations}
                  activeLoc={activeLoc}
                  onSelectActive={handleMapPinClick}
                />
              </div>
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
