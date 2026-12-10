import React, { useEffect, useState, useRef } from "react";
import { api } from "@/lib/api";
import CarrierLogo from "@/components/CarrierLogo";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { MapPin, MagnifyingGlass, Clock, CheckCircle, Storefront } from "@phosphor-icons/react";
import "leaflet/dist/leaflet.css";
import L from "leaflet";

const CARRIER_FILTERS = [
  { id: "all", label: "Tutti i corrieri" },
  { id: "brt", label: "BRT Fermopoint" },
  { id: "dpd", label: "DPD Pickup" },
  { id: "dhl", label: "DHL ServicePoint" },
  { id: "ups", label: "UPS Access Point" },
  { id: "tnt", label: "FedEx Point / Locker" },
  { id: "gls", label: "GLS Fermo Deposito" },
];

export default function PickupPointModal({ open, onOpenChange, initialAddress, onSelect }) {
  const [country, setCountry] = useState(initialAddress?.country || "IT");
  const [postalCode, setPostalCode] = useState(initialAddress?.postal_code || "");
  const [city, setCity] = useState(initialAddress?.city || "");
  const [street, setStreet] = useState(initialAddress?.address || "");
  const [carrierFilter, setCarrierFilter] = useState("all");
  const [locations, setLocations] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState(null);

  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const markersLayerRef = useRef(null);

  useEffect(() => {
    if (open && initialAddress) {
      setCountry((initialAddress.country || "IT").toUpperCase());
      setPostalCode(initialAddress.postal_code || "");
      setCity(initialAddress.city || "");
      setStreet(initialAddress.address || "");
    }
  }, [open, initialAddress]);

  const search = async (overrideFilter = carrierFilter) => {
    const cc = (country || "IT").toUpperCase().trim();
    const cap = (postalCode || "").trim();
    const cty = (city || "").trim();
    if (!cap && !cty) {
      toast.error("Inserisci almeno il CAP o la Città per cercare i punti di ritiro");
      return;
    }
    setLoading(true);
    try {
      const payload = {
        address: {
          company_name: "Ricerca Punto Ritiro",
          address: street.trim(),
          postal_code: cap,
          city: cty,
          province: initialAddress?.province || "",
          country: cc,
        },
        carrier_id: overrideFilter === "all" ? null : overrideFilter,
        radius_km: 20,
      };
      const r = await api.post("/shipments/locations", payload);
      const list = r.data?.locations || [];
      setLocations(list);
      if (list.length > 0) {
        setSelectedId(`${list[0].carrier_id}:${list[0].id}`);
      } else {
        setSelectedId(null);
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore ricerca punti di ritiro");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open && (initialAddress?.postal_code || initialAddress?.city)) {
      search("all");
    }
  }, [open]);

  // Inizializzazione e aggiornamento mappa Leaflet
  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(() => {
      if (!mapContainerRef.current) return;
      if (!mapInstanceRef.current) {
        const map = L.map(mapContainerRef.current, {
          center: [45.4642, 9.19],
          zoom: 12,
        });
        L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
          attribution: "&copy; OpenStreetMap",
        }).addTo(map);
        markersLayerRef.current = L.layerGroup().addTo(map);
        mapInstanceRef.current = map;
      }
      const map = mapInstanceRef.current;
      const layer = markersLayerRef.current;
      map.invalidateSize();
      layer.clearLayers();

      const coords = [];
      locations.forEach((loc) => {
        if (typeof loc.lat === "number" && typeof loc.lng === "number") {
          const key = `${loc.carrier_id}:${loc.id}`;
          const isSel = key === selectedId;
          coords.push([loc.lat, loc.lng]);
          const marker = L.circleMarker([loc.lat, loc.lng], {
            radius: isSel ? 10 : 7,
            color: isSel ? "#EA580C" : "#0F172A",
            fillColor: isSel ? "#EA580C" : "#F97316",
            fillOpacity: 0.9,
            weight: 2,
          });
          marker.bindPopup(
            `<div style="font-size:12px;"><b>${loc.name}</b><br/>${loc.address}, ${loc.postal_code} ${loc.city}<br/><small>${loc.carrier_name}</small></div>`
          );
          marker.on("click", () => setSelectedId(key));
          marker.addTo(layer);
        }
      });

      if (coords.length === 1) {
        map.setView(coords[0], 14);
      } else if (coords.length > 1) {
        map.fitBounds(coords, { padding: [30, 30] });
      }
    }, 120);

    return () => clearTimeout(timer);
  }, [open, locations, selectedId]);

  useEffect(() => {
    if (!open && mapInstanceRef.current) {
      mapInstanceRef.current.remove();
      mapInstanceRef.current = null;
      markersLayerRef.current = null;
    }
  }, [open]);

  const handleConfirm = (loc) => {
    onSelect({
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
    });
    onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-4xl max-h-[92vh] overflow-y-auto rounded-sm">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2" style={{ fontFamily: "Chivo" }}>
            <Storefront size={20} weight="fill" className="text-orange-600" />
            Seleziona Punto di Ritiro / Locker / Fermo Deposito
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-4 text-xs">
          {/* Barra ricerca */}
          <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 bg-slate-50 border border-slate-200 p-3 rounded-sm items-end">
            <div className="sm:col-span-2">
              <Label className="label-caps text-[10px]">Nazione</Label>
              <Input
                maxLength={2}
                value={country}
                onChange={(e) => setCountry(e.target.value.toUpperCase())}
                className="mt-1 h-9 rounded-sm bg-white font-mono text-xs"
              />
            </div>
            <div className="sm:col-span-2">
              <Label className="label-caps text-[10px]">CAP*</Label>
              <Input
                value={postalCode}
                onChange={(e) => setPostalCode(e.target.value)}
                placeholder="20121"
                className="mt-1 h-9 rounded-sm bg-white font-mono text-xs"
              />
            </div>
            <div className="sm:col-span-3">
              <Label className="label-caps text-[10px]">Città*</Label>
              <Input
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="Milano"
                className="mt-1 h-9 rounded-sm bg-white text-xs"
              />
            </div>
            <div className="sm:col-span-3">
              <Label className="label-caps text-[10px]">Via (opzionale)</Label>
              <Input
                value={street}
                onChange={(e) => setStreet(e.target.value)}
                placeholder="Via Roma 1"
                className="mt-1 h-9 rounded-sm bg-white text-xs"
              />
            </div>
            <div className="sm:col-span-2">
              <Button
                type="button"
                onClick={() => search(carrierFilter)}
                disabled={loading}
                className="w-full h-9 bg-orange-600 hover:bg-orange-700 rounded-sm text-xs"
              >
                <MagnifyingGlass size={14} className="mr-1" />
                {loading ? "Cerca…" : "Cerca"}
              </Button>
            </div>
          </div>

          {/* Filtri Corriere */}
          <div className="flex flex-wrap gap-1.5">
            {CARRIER_FILTERS.map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => {
                  setCarrierFilter(f.id);
                  search(f.id);
                }}
                className={`px-3 py-1.5 rounded-sm text-xs font-semibold border transition-colors ${
                  carrierFilter === f.id
                    ? "bg-slate-900 text-white border-slate-900"
                    : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          {/* Lista Risultati + Mappa */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-6 space-y-2 max-h-80 overflow-y-auto pr-1">
              {loading && (
                <div className="text-center py-10 text-slate-500">Ricerca punti di ritiro in corso…</div>
              )}
              {!loading && locations.length === 0 && (
                <div className="text-center py-10 text-slate-500 border border-dashed border-slate-200 rounded-sm p-4">
                  Nessun punto di ritiro trovato per questo CAP/filtro. Prova a rimuovere il filtro corriere o verifica il CAP.
                </div>
              )}
              {!loading &&
                locations.map((loc) => {
                  const key = `${loc.carrier_id}:${loc.id}`;
                  const isSel = key === selectedId;
                  return (
                    <div
                      key={key}
                      onClick={() => setSelectedId(key)}
                      className={`p-3 rounded-sm border cursor-pointer transition-colors ${
                        isSel
                          ? "border-orange-600 bg-orange-50/40"
                          : "border-slate-200 bg-white hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="space-y-1">
                          <div className="flex items-center gap-2 flex-wrap">
                            <CarrierLogo carrierId={loc.carrier_id} carrierName={loc.carrier_name} size="sm" />
                            <span className="font-bold text-slate-900 text-xs">{loc.name}</span>
                          </div>
                          <div className="text-slate-600 flex items-center gap-1">
                            <MapPin size={12} className="text-slate-400 shrink-0" />
                            <span>
                              {loc.address}, {loc.postal_code} {loc.city} ({loc.country})
                            </span>
                          </div>
                          {loc.hours && (
                            <div className="text-[11px] text-slate-500 flex items-center gap-1">
                              <Clock size={12} className="text-slate-400 shrink-0" />
                              <span>{loc.hours}</span>
                            </div>
                          )}
                        </div>
                        <div className="flex flex-col items-end gap-1.5 shrink-0">
                          {loc.distance_km != null && (
                            <span className="text-[11px] font-mono font-bold text-slate-600 bg-slate-100 px-1.5 py-0.5 rounded-sm">
                              {loc.distance_km} km
                            </span>
                          )}
                          <Button
                            type="button"
                            size="sm"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleConfirm(loc);
                            }}
                            className="h-7 px-2.5 bg-orange-600 hover:bg-orange-700 rounded-sm text-[11px]"
                          >
                            <CheckCircle size={13} className="mr-1" /> Scegli
                          </Button>
                        </div>
                      </div>
                    </div>
                  );
                })}
            </div>

            <div className="lg:col-span-6">
              <div
                ref={mapContainerRef}
                className="w-full h-80 rounded-sm border border-slate-200 bg-slate-100 z-0"
              />
            </div>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
