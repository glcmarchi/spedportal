import React from "react";

export default function CarrierLogo({ carrierId, carrierName = "", size = "md" }) {
  const id = (carrierId || "").toLowerCase();
  const dims =
    size === "sm"
      ? "w-11 h-8 text-[10px]"
      : size === "lg"
        ? "w-16 h-16 text-sm"
        : "w-14 h-14 text-xs";

  if (id === "dhl") {
    return (
      <div
        className={`${dims} rounded-sm bg-[#FFCC00] border border-[#eab308] flex items-center justify-center shrink-0 select-none overflow-hidden px-1`}
        title="DHL Express"
      >
        <svg viewBox="0 0 120 40" className="w-full h-auto" aria-label="DHL">
          <path d="M2 15h14l-2 3H2zm0 5h12l-2 3H2zm0 5h10l-2 3H2z" fill="#D40511" />
          <path d="M104 15h14v3h-14zm2 5h12v3h-12zm2 5h10v3h-10z" fill="#D40511" />
          <text
            x="60"
            y="27"
            textAnchor="middle"
            fill="#D40511"
            fontFamily="Arial Black, Impact, sans-serif"
            fontWeight="900"
            fontStyle="italic"
            fontSize="24"
            letterSpacing="-1"
          >
            DHL
          </text>
        </svg>
      </div>
    );
  }

  if (id === "ups") {
    return (
      <div
        className={`${dims} rounded-sm bg-[#351C15] border border-[#4a281e] flex items-center justify-center shrink-0 select-none p-1`}
        title="UPS"
      >
        <svg viewBox="0 0 64 72" className="w-full h-full" aria-label="UPS">
          <path
            d="M8 6h48v34c0 16-24 26-24 26S8 56 8 40V6z"
            fill="#351C15"
            stroke="#FFB500"
            strokeWidth="4.5"
          />
          <path d="M11 16c14-5 28-5 42 0v-7H11v7z" fill="#FFB500" />
          <text
            x="32"
            y="43"
            textAnchor="middle"
            fill="#FFB500"
            fontFamily="Arial Black, sans-serif"
            fontWeight="900"
            fontSize="19"
            letterSpacing="-0.5"
          >
            ups
          </text>
        </svg>
      </div>
    );
  }

  if (id === "tnt" || id === "fedex") {
    return (
      <div
        className={`${dims} rounded-sm bg-white border border-slate-200 flex items-center justify-center shrink-0 select-none px-1`}
        title="FedEx"
      >
        <svg viewBox="0 0 120 40" className="w-full h-auto" aria-label="FedEx">
          <text
            x="60"
            y="27"
            textAnchor="middle"
            fontFamily="Arial Black, Helvetica, sans-serif"
            fontWeight="900"
            fontSize="23"
            letterSpacing="-1.2"
          >
            <tspan fill="#4D148C">Fed</tspan>
            <tspan fill="#FF6600">Ex</tspan>
          </text>
        </svg>
      </div>
    );
  }

  if (id === "gls") {
    return (
      <div
        className={`${dims} rounded-sm bg-[#061AB1] border border-[#05148a] flex items-center justify-center shrink-0 select-none px-1`}
        title="GLS Italy"
      >
        <svg viewBox="0 0 120 44" className="w-full h-auto" aria-label="GLS">
          <text
            x="56"
            y="29"
            textAnchor="middle"
            fill="#FFFFFF"
            fontFamily="Arial Black, sans-serif"
            fontWeight="900"
            fontSize="24"
            letterSpacing="-0.5"
          >
            GLS
          </text>
          <path d="M90 12l12 8-12 8z" fill="#FFCC00" />
        </svg>
      </div>
    );
  }

  if (id === "brt") {
    return (
      <div
        className={`${dims} rounded-sm bg-[#D4001A] border border-[#b00016] flex items-center justify-center shrink-0 select-none px-1`}
        title="BRT"
      >
        <svg viewBox="0 0 120 40" className="w-full h-auto" aria-label="BRT">
          <text
            x="60"
            y="27"
            textAnchor="middle"
            fill="#FFFFFF"
            fontFamily="Arial Black, sans-serif"
            fontWeight="900"
            fontStyle="italic"
            fontSize="24"
            letterSpacing="0.5"
          >
            BRT
          </text>
        </svg>
      </div>
    );
  }

  if (id === "poste") {
    return (
      <div
        className={`${dims} rounded-sm bg-[#EEDB00] border border-[#d6c500] flex items-center justify-center shrink-0 select-none px-1`}
        title="Poste Italiane"
      >
        <svg viewBox="0 0 120 40" className="w-full h-auto" aria-label="Poste Italiane">
          <rect x="6" y="8" width="108" height="24" rx="2" fill="#0047BB" />
          <text
            x="60"
            y="25"
            textAnchor="middle"
            fill="#EEDB00"
            fontFamily="Arial, sans-serif"
            fontWeight="800"
            fontSize="14"
          >
            PosteIT
          </text>
        </svg>
      </div>
    );
  }

  return (
    <div
      className={`${dims} rounded-sm bg-slate-900 text-white flex items-center justify-center font-black shrink-0 select-none`}
      style={{ fontFamily: "Chivo" }}
    >
      {(carrierName || id || "SP").slice(0, 3).toUpperCase()}
    </div>
  );
}
