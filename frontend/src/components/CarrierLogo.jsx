import React from "react";

export default function CarrierLogo({
  carrierId = "",
  carrierName = "",
  serviceType = "",
  size = "md",
  className = "",
}) {
  const rawId = (carrierId || "").toLowerCase().trim();
  const isDpd =
    rawId === "dpd" ||
    serviceType === "BRT_DPD_EUROPE" ||
    (carrierName || "").toLowerCase().includes("dpd");

  const id = isDpd ? "dpd" : rawId;
  const h = size === "sm" ? "h-5" : size === "lg" ? "h-9" : "h-7";

  if (id === "dpd") {
    return (
      <span
        className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-sm bg-white border border-red-200 ${h} ${className}`}
        title={carrierName || "DPD"}
      >
        <svg viewBox="0 0 24 24" className="h-4 w-4 shrink-0" aria-hidden="true">
          <polygon points="12,2 21,7 21,17 12,22 3,17 3,7" fill="#DC0032" />
          <polyline
            points="3,7 12,12 21,7"
            fill="none"
            stroke="#FFFFFF"
            strokeWidth="1.6"
          />
          <line
            x1="12"
            y1="12"
            x2="12"
            y2="22"
            stroke="#FFFFFF"
            strokeWidth="1.6"
          />
        </svg>
        <span
          className="font-black tracking-tight text-slate-900 text-xs leading-none"
          style={{ fontFamily: "Chivo, sans-serif" }}
        >
          dpd
        </span>
      </span>
    );
  }

  if (id === "brt") {
    return (
      <span
        className={`inline-flex items-center justify-center px-2 py-0.5 rounded-sm bg-[#C8102E] text-white font-black tracking-tighter italic text-xs ${h} ${className}`}
        style={{ fontFamily: "Chivo, sans-serif" }}
        title={carrierName || "BRT"}
      >
        BRT
      </span>
    );
  }

  if (id === "gls") {
    return (
      <span
        className={`inline-flex items-center justify-center px-2 py-0.5 rounded-sm bg-[#061B49] text-[#FDB913] font-black tracking-tight text-xs ${h} ${className}`}
        style={{ fontFamily: "Chivo, sans-serif" }}
        title={carrierName || "GLS"}
      >
        GLS<span className="text-white ml-0.5">.</span>
      </span>
    );
  }

  if (id === "dhl") {
    return (
      <span
        className={`inline-flex items-center justify-center px-2 py-0.5 rounded-sm bg-[#FFCC00] text-[#D40511] font-black italic tracking-tighter text-xs ${h} ${className}`}
        style={{ fontFamily: "Chivo, sans-serif" }}
        title={carrierName || "DHL Express"}
      >
        DHL
      </span>
    );
  }

  if (id === "ups") {
    return (
      <span
        className={`inline-flex items-center justify-center px-2 py-0.5 rounded-sm bg-[#351C15] text-[#FFB500] font-black tracking-tight text-xs border border-[#FFB500]/50 ${h} ${className}`}
        style={{ fontFamily: "Chivo, sans-serif" }}
        title={carrierName || "UPS"}
      >
        UPS
      </span>
    );
  }

  if (id === "tnt" || id === "fedex") {
    return (
      <span
        className={`inline-flex items-center justify-center px-2 py-0.5 rounded-sm bg-[#4D148C] font-black tracking-tight text-xs ${h} ${className}`}
        style={{ fontFamily: "Chivo, sans-serif" }}
        title={carrierName || "FedEx"}
      >
        <span className="text-white">Fed</span>
        <span className="text-[#FF6200]">Ex</span>
      </span>
    );
  }

  if (id === "poste") {
    return (
      <span
        className={`inline-flex items-center justify-center px-2 py-0.5 rounded-sm bg-[#EED000] text-[#003399] font-black tracking-tight text-xs ${h} ${className}`}
        style={{ fontFamily: "Chivo, sans-serif" }}
        title={carrierName || "Poste Italiane"}
      >
        PT
      </span>
    );
  }

  return (
    <span
      className={`inline-flex items-center justify-center px-2 py-0.5 rounded-sm bg-slate-800 text-white font-bold text-xs uppercase ${h} ${className}`}
    >
      {(carrierName || id || "CR").slice(0, 4)}
    </span>
  );
}
