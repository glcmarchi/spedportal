import React, { useEffect, useState, useRef, useMemo } from "react";
import { api } from "@/lib/api";
import CarrierLogo from "@/components/CarrierLogo";
import { COUNTRIES, CountryFlag } from "@/pages/NewShipment";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import { MapPin, MagnifyingGlass, Clock } from "@phosphor-icons/react";

const CARRIER_TABS = [
  { id: "all", label: "Tutti i corrieri" },
  { id: "poste", label: "Poste / Punto Poste / Locker" },
  { id: "brt", label: "BRT Fermopoint / PUDO" },
  { id: "dpd", label: "DPD Pickup" },
  { id: "dhl", label: "DHL ServicePoint / Locker" },
  { id: "ups", label: "UPS Access Point" },
  { id: "tnt", label: "FedEx Point / Locker" },
  { id: "gls", label: "GLS Fermo Deposito" },
];

const CARRIER_PIN_COLORS = {
  poste: "#003399",
  brt: "#C8102E",
  dpd: "#DC0032",
  dhl: "#D40511",
  ups: "#351C15",
  tnt: "#4D148C",
  gls: "#061B49",
};

function ensureLeafletCdn() {
  return new Promise((resolve, reject) => {
    if (typeof window !== "undefined" && window.L) {
      resolve(window.L);
      return;
    }
    if (!document.getElementById("leaflet-cdn-css")) {
      const link = document.createElement("link");
      link.id = "leaflet-cdn-css";
      link.rel = "stylesheet";
      link.href = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css";
      document.head.appendChild(link);
    }
    const existingScript = document.getElementById("leaflet-cdn-js");
    if (existingScript) {
      existingScript.addEventListener("load", () => resolve(window.L));
      existingScript.addEventListener("error", reject);
      return;
    }
    const script = document.createElement("script");
    script.id = "leaflet-cdn-js";
    script.src = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js";
    script.async = true;
    script.onload = () => resolve(window.L);
    script.onerror = reject;
    document.body.appendChild(script);
  });
}

export default function PickupPointModal({
  open,
  onOpenChange,
  initialAddress,
  selectedPoint,
  onSelect,
  onSelectPoint,
}) {
  const [country, setCountry] = useState("IT");
  const [postalCode, setPostalCode] = useState("");
  const [city, setCity] = useState("");
  const [cityOptions, setCityOptions] = useState([]);
  const [street, setStreet] = useState("");
  const [activeTab, setActiveTab] = useState("all");
  const [locations, setLocations] = useState([]);
  const [loading, setLoading] = useState(false);
  const [highlightedKey, setHighlightedKey] = useState(null);

  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const markersMapRef = useRef({});

  useEffect(() => {
    if (open && initialAddress) {
      setCountry((initialAddress.country || "IT").toUpperCase());
      setPostalCode(initialAddress.postal_code || "");
      setCity(initialAddress.city || "");
      setCityOptions([]);
      setStreet(initialAddress.address || "");
    }
  }, [open, initialAddress]);

  const lookupCap = async (rawCap, targetCountry = country) => {
    const cleanCap = (rawCap || "").trim();
    const cc = (targetCountry || "IT").toUpperCase().trim();
    if (!cleanCap) return;
    try {
      const r = await api.get(`/geo/lookup?country=${cc}&cap=${encodeURIComponent(cleanCap)}`);
      if (r.data?.valid === false) {
        toast.error(`Il CAP "${cleanCap}" non è valido per ${cc}.`);
        setCityOptions([]);
        setCity("");
        return;
      }
      const list = r.data?.cities || (r.data?.city ? [r.data.city] : []);
      setCityOptions(list);
      setPostalCode(r.data?.cap || cleanCap);
      if (r.data?.city) {
        setCity(r.data.city);
      }
    } catch {}
  };

  const search = async () => {
    const cc = (country || "IT").toUpperCase().trim();
    const cap = (postalCode || "").trim();
    const cty = (city || "").trim();
    if (!cap && !cty) {
      toast.error("Inserisci almeno il CAP o la Città per cercare i punti di ritiro");
      return;
    }

    if (cap) {
      try {
        const geoRes = await api.get(`/geo/lookup?country=${cc}&cap=${encodeURIComponent(cap)}`);
        if (geoRes.data?.valid === false) {
          toast.error(`Il CAP "${cap}" non appartiene a ${cc}. Correggilo prima di cercare.`);
          return;
        }
        const allowedCities = geoRes.data?.cities || [];
        if (allowedCities.length > 0 && cty) {
          const match = allowedCities.some(
            (c) =>
              c.toLowerCase() === cty.toLowerCase() ||
              cty.toLowerCase().includes(c.toLowerCase()) ||
              c.toLowerCase().includes(cty.toLowerCase())
          );
          if (!match) {
            toast.error(`La città "${cty}" non corrisponde al CAP ${cap} (${allowedCities.join(", ")}).`);
            return;
          }
        } else if (allowedCities.length > 0 && !cty) {
          setCity(allowedCities[0]);
        }
      } catch {}
    }

    setLoading(true);
    try {
      const r = await api.post("/shipments/locations", {
        address: {
          company_name: "Ricerca Punto Ritiro",
          address: street.trim(),
          postal_code: cap,
          city: cty,
          province: initialAddress?.province || "",
          country: cc,
        },
        carrier_id: null,
        radius_km: 20,
      });
      const list = r.data?.locations || [];
      setLocations(list);
      if (list.length > 0) {
        setHighlightedKey(`${list[0].carrier_id}:${list[0].id}`);
      } else {
        setHighlightedKey(null);
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore ricerca punti di ritiro");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open && (initialAddress?.postal_code || initialAddress?.city)) {
      search();
    }
  }, [open]);

  const countsByCarrier = useMemo(() => {
    const counts = { all: locations.length, poste: 0, brt: 0, dpd: 0, dhl: 0, ups: 0, tnt: 0, gls: 0 };
    locations.forEach((loc) => {
      const cid = (loc.carrier_id || "").toLowerCase();
      if (counts[cid] !== undefined) counts[cid] += 1;
    });
    return counts;
  }, [locations]);

  const filteredLocations = useMemo(() => {
    if (activeTab === "all") return locations;
    return locations.filter((l) => (l.carrier_id || "").toLowerCase() === activeTab);
  }, [locations, activeTab]);

  const geoLocations = useMemo(
    () => filteredLocations.filter((l) => typeof l.lat === "number" && typeof l.lng === "number"),
    [filteredLocations]
  );

  useEffect(() => {
    if (!open) return;
    let cancelled = false;

    const renderMap = async () => {
      try {
        const L = await ensureLeafletCdn();
        if (cancelled || !mapContainerRef.current || !L) return;

        if (!mapInstanceRef.current) {
          const map = L.map(mapContainerRef.current, {
            center: [45.4642, 9.19],
            zoom: 13,
          });
          L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            attribution: "&copy; OpenStreetMap",
          }).addTo(map);
          mapInstanceRef.current = map;
        }

        const map = mapInstanceRef.current;
        map.invalidateSize();

        Object.values(markersMapRef.current).forEach((m) => m.remove());
        markersMapRef.current = {};

        const bounds = [];
        filteredLocations.forEach((loc, idx) => {
          if (typeof loc.lat !== "number" || typeof loc.lng !== "number") return;
          const key = `${loc.carrier_id}:${loc.id}`;
          const isActive = key === highlightedKey;
          const bg = isActive ? "#EA580C" : CARRIER_PIN_COLORS[loc.carrier_id] || "#0F172A";
          const size = isActive ? 32 : 26;

          const icon = L.divIcon({
            className: "custom-pudo-pin",
            html: `<div style="width:${size}px;height:${size}px;border-radius:9999px;background:${bg};color:#fff;font-weight:800;font-size:11px;display:flex;align-items:center;justify-content:center;border:2.5px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.35);cursor:pointer;">${idx + 1}</div>`,
            iconSize: [size, size],
            iconAnchor: [size / 2, size / 2],
          });

          const marker = L.marker([loc.lat, loc.lng], { icon }).addTo(map);
          marker.bindPopup(
            `<div style="font-size:12px;line-height:1.35;"><b>${loc.carrier_name.toUpperCase()} · ${loc.name}</b><br/>${loc.address}, ${loc.city}</div>`
          );
          marker.on("click", () => {
            setHighlightedKey(key);
          });
          if (isActive) {
            marker.openPopup();
          }
          markersMapRef.current[key] = marker;
          bounds.push([loc.lat, loc.lng]);
        });

        if (bounds.length === 1) {
          map.setView(bounds[0], 15);
        } else if (bounds.length > 1) {
          map.fitBounds(bounds, { padding: [35, 35], maxZoom: 15 });
        }
      } catch {}
    };

    const timer = setTimeout(renderMap, 120);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [open, filteredLocations, highlightedKey]);

  useEffect(() => {
    if (!open && mapInstanceRef.current) {
      mapInstanceRef.current.remove();
      mapInstanceRef.current = null;
      markersMapRef.current = {};
    }
  }, [open]);

  const handleSelect = (loc) => {
    const normalized = {
      id: loc.id,
      carrier_id: loc.carrier_id === "dpd" ? "brt" : loc.carrier_id,
      carrier_name: loc.carrier_name,
      type: loc.type || "",
      name: loc.name,
      address: loc.address,
      postal_code: loc.postal_code,
      city: loc.city,
      province: loc.province || "",
      country: loc.country || country,
      hours: loc.hours || "",
      distance_km: loc.distance_km ?? null,
      lat: loc.lat ?? null,
      lng: loc.lng ?? null,
    };
    if (onSelectPoint) onSelectPoint(normalized);
    if (onSelect) onSelect(normalized);
    onOpenChange(false);
  };

  const activeLoc =
    filteredLocations.find((l) => `${l.carrier_id}:${l.id}` === highlightedKey) || filteredLocations[0] || null;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-5xl max-h-[92vh] overflow-y-auto rounded-sm">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-xl" style={{ fontFamily: "Chivo" }}>
            <MapPin size={22} weight="fill" className="text-orange-600" />
            Locator Punti di Ritiro, Locker & Fermo Deposito
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-4 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 bg-slate-50 border border-slate-200 p-3.5 rounded-sm items-end">
            <div className="sm:col-span-3">
              <Label className="label-caps text-[10px]">Nazione</Label>
              <div className="flex items-center gap-1.5 mt-1">
                <CountryFlag code={country} />
                <Select
                  value={country}
                  onValueChange={(v) => {
                    const up = v.toUpperCase();
                    setCountry(up);
                    setPostalCode("");
                    setCity("");
                    setCityOptions([]);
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
              <Label className="label-caps text-[10px]">CAP / ZIP</Label>
              <Input
                value={postalCode}
                onChange={(e) => setPostalCode(e.target.value)}
                onBlur={(e) => lookupCap(e.target.value, country)}
                placeholder="10121"
                className="mt-1 h-9 rounded-sm bg-white font-mono text-xs"
              />
            </div>
            <div className="sm:col-span-3">
              <Label className="label-caps text-[10px]">Città</Label>
              <Input
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="Torino"
                className="mt-1 h-9 rounded-sm bg-white text-xs"
              />
            </div>
            <div className="sm:col-span-2">
              <Label className="label-caps text-[10px]">Via (opz.)</Label>
              <Input
                value={street}
                onChange={(e) => setStreet(e.target.value)}
                placeholder="Via / Street"
                className="mt-1 h-9 rounded-sm bg-white text-xs"
              />
            </div>
            <div className="sm:col-span-2">
              <Button
                type="button"
                onClick={search}
                disabled={loading}
                className="w-full h-9 bg-orange-600 hover:bg-orange-700 rounded-sm text-xs font-bold"
              >
                <MagnifyingGlass size={14} className="mr-1" />
                {loading ? "Cerca…" : "Cerca"}
              </Button>
            </div>

            {cityOptions.length > 1 && (
              <div className="sm:col-span-12 flex flex-wrap items-center gap-1.5 pt-1">
                <span className="text-[11px] text-slate-500">Località per questo CAP:</span>
                {cityOptions.map((cName) => (
                  <button
                    type="button"
                    key={cName}
                    onClick={() => setCity(cName)}
                    className={`text-[11px] px-2 py-0.5 rounded-sm border font-semibold transition-colors ${
                      (city || "").toLowerCase() === cName.toLowerCase()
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

          <div className="flex flex-wrap gap-2">
            {CARRIER_TABS.map((t) => {
              const cnt = countsByCarrier[t.id] ?? 0;
              const isAct = activeTab === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setActiveTab(t.id)}
                  className={`px-3 py-1.5 rounded-sm text-xs font-semibold border transition-colors ${
                    isAct
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {t.label} ({cnt})
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-6 space-y-2.5 max-h-96 overflow-y-auto pr-1">
              {loading && (
                <div className="text-center py-12 text-slate-500">Ricerca punti di ritiro in corso…</div>
              )}
              {!loading && filteredLocations.length === 0 && (
                <div className="text-center py-10 text-slate-500 border border-dashed border-slate-200 rounded-sm p-4">
                  Nessun punto di ritiro disponibile per questo filtro.
                </div>
              )}
              {!loading &&
                filteredLocations.map((loc, idx) => {
                  const key = `${loc.carrier_id}:${loc.id}`;
                  const isSelected = key === highlightedKey || (selectedPoint && selectedPoint.id === loc.id);
                  return (
                    <div
                      key={key}
                      onClick={() => setHighlightedKey(key)}
                      className={`p-3.5 rounded-sm cursor-pointer transition-all ${
                        isSelected
                          ? "border-2 border-slate-900 bg-white shadow-sm"
                          : "border border-slate-200 bg-white hover:border-slate-400"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="space-y-1 min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="w-5 h-5 rounded-full bg-slate-900 text-white text-[10px] font-bold inline-flex items-center justify-center shrink-0">
                              {idx + 1}
                            </span>
                            <CarrierLogo carrierId={loc.carrier_id} carrierName={loc.carrier_name} size="sm" />
                            {loc.type && (
                              <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-sm bg-slate-900 text-white">
                                {loc.type}
                              </span>
                            )}
                            {loc.distance_km != null && (
                              <span className="text-[11px] font-bold text-orange-600">
                                ▼ {loc.distance_km} km
                              </span>
                            )}
                          </div>
                          <div className="font-bold text-sm text-slate-900 pt-0.5">{loc.name}</div>
                          <div className="text-slate-600">
                            {loc.address} · {loc.postal_code} {loc.city} {loc.province} ({loc.country})
                          </div>
                          {loc.hours && (
                            <div className="text-[11px] text-slate-500 flex items-center gap-1">
                              <Clock size={12} className="text-slate-400 shrink-0" />
                              <span>{loc.hours}</span>
                            </div>
                          )}
                        </div>
                        <Button
                          type="button"
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleSelect(loc);
                          }}
                          className="bg-orange-600 hover:bg-orange-700 rounded-sm h-8 px-3 text-xs font-bold shrink-0"
                        >
                          Scegli punto
                        </Button>
                      </div>
                    </div>
                  );
                })}
            </div>

            <div className="lg:col-span-6 space-y-2">
              <div
                ref={mapContainerRef}
                className="w-full h-80 rounded-sm border border-slate-200 bg-slate-100 z-0"
              />
              {activeLoc && (
                <div className="flex items-center justify-between text-xs px-1">
                  <div>
                    <div className="font-bold text-slate-900">{activeLoc.name}</div>
                    <div className="text-slate-500">
                      {activeLoc.address}, {activeLoc.city}
                    </div>
                  </div>
                  <span className="text-orange-600 font-bold">
                    {geoLocations.length} {geoLocations.length === 1 ? "punto" : "punti"} su mappa
                  </span>
                </div>
              )}
            </div>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
