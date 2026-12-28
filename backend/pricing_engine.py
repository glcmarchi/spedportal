import math
from typing import Any, Dict, List, Optional

ALL_CARRIER_IDS = ["brt", "gls", "dhl", "ups", "tnt", "poste"]
AREA_KEYS = ("domestic", "europe", "world")

FUEL_TYPE_EXACT = {"FUEL", "FUEL_OTHER", "FUEL_SURCHARGE", "375", "FSC"}
FUEL_KEYWORDS = ("fuel", "carburant", "gasolio", "fsc")


def zone_macro_to_area(zone_macro: str) -> str:
    z = (zone_macro or "NAZ").strip().upper()
    if z == "NAZ":
        return "domestic"
    if z in ("UE", "EUR-EXTRA"):
        return "europe"
    return "world"


def normalize_markup_rule(
    raw: Any,
    fallback_flat: float = 20.0,
    fallback_surcharge: float = 0.0,
) -> Dict[str, Any]:
    if isinstance(raw, (int, float)):
        v = round(max(0.0, float(raw)), 2)
        return {
            "mode": "flat",
            "flat": v,
            "domestic": v,
            "europe": v,
            "world": v,
            "surcharge_percent": round(max(0.0, float(fallback_surcharge)), 2),
        }
    if isinstance(raw, dict):
        mode = "area" if raw.get("mode") == "area" else "flat"
        flat = round(max(0.0, float(raw.get("flat", fallback_flat) or 0.0)), 2)
        return {
            "mode": mode,
            "flat": flat,
            "domestic": round(max(0.0, float(raw.get("domestic", flat) or 0.0)), 2),
            "europe": round(max(0.0, float(raw.get("europe", flat) or 0.0)), 2),
            "world": round(max(0.0, float(raw.get("world", flat) or 0.0)), 2),
            "surcharge_percent": round(max(0.0, float(raw.get("surcharge_percent", fallback_surcharge) or 0.0)), 2),
        }
    v = round(max(0.0, float(fallback_flat)), 2)
    return {
        "mode": "flat",
        "flat": v,
        "domestic": v,
        "europe": v,
        "world": v,
        "surcharge_percent": round(max(0.0, float(fallback_surcharge)), 2),
    }


def eval_markup_pair(rule: Any, zone_macro: str, fallback_surcharge: float = 0.0) -> Dict[str, float]:
    norm = normalize_markup_rule(rule, 0.0, fallback_surcharge)
    if norm["mode"] == "flat":
        freight_pct = norm["flat"]
    else:
        area = zone_macro_to_area(zone_macro)
        freight_pct = norm.get(area, norm["flat"])
    return {
        "freight_pct": round(float(freight_pct), 2),
        "surcharge_pct": round(float(norm.get("surcharge_percent", 0.0)), 2),
    }


def normalize_surcharge_policy(
    raw: Any,
    *,
    default_apply: bool = True,
    default_markup: float = 0.0,
) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {"apply": bool(default_apply), "markup_percent": round(float(default_markup), 2)}
    return {
        "apply": bool(raw.get("apply", default_apply)),
        "markup_percent": round(max(0.0, float(raw.get("markup_percent", default_markup) or 0.0)), 2),
    }


def normalize_area_weight_bands(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {"bands": [], "extra_kg_price": 0.0}
    clean_bands: List[Dict[str, float]] = []
    for item in (raw.get("bands") or []):
        if not isinstance(item, dict):
            continue
        try:
            min_w = max(0.0, round(float(item.get("min_weight", 0.0) or 0.0), 3))
            max_w = max(0.0, round(float(item.get("max_weight", 0.0) or 0.0), 3))
            price = max(0.0, round(float(item.get("price", 0.0) or 0.0), 2))
        except Exception:
            continue
        if max_w > 0:
            clean_bands.append({"min_weight": min_w, "max_weight": max_w, "price": price})
    clean_bands.sort(key=lambda b: (b["max_weight"], b["min_weight"]))
    try:
        extra_kg = max(0.0, round(float(raw.get("extra_kg_price", 0.0) or 0.0), 2))
    except Exception:
        extra_kg = 0.0
    return {"bands": clean_bands, "extra_kg_price": extra_kg}


def normalize_area_parcel_bands(raw: Any) -> Dict[str, Any]:
    """Schema predisposto per futuri listini a collo (es. 1 collo = 3€, 2 colli = 5€)."""
    if not isinstance(raw, dict):
        return {"bands": [], "extra_parcel_price": 0.0}
    clean_bands: List[Dict[str, Any]] = []
    for item in (raw.get("bands") or []):
        if not isinstance(item, dict):
            continue
        try:
            min_p = max(1, int(item.get("min_parcels", 1) or 1))
            max_p = max(min_p, int(item.get("max_parcels", min_p) or min_p))
            price = max(0.0, round(float(item.get("price", 0.0) or 0.0), 2))
            max_w_per_parcel = max(0.0, round(float(item.get("max_weight_per_parcel", 0.0) or 0.0), 2))
        except Exception:
            continue
        clean_bands.append({
            "min_parcels": min_p,
            "max_parcels": max_p,
            "price": price,
            "max_weight_per_parcel": max_w_per_parcel,
        })
    clean_bands.sort(key=lambda b: (b["max_parcels"], b["min_parcels"]))
    try:
        extra_p = max(0.0, round(float(raw.get("extra_parcel_price", 0.0) or 0.0), 2))
    except Exception:
        extra_p = 0.0
    return {"bands": clean_bands, "extra_parcel_price": extra_p}


def _empty_area_map(kind: str = "weight") -> Dict[str, Dict[str, Any]]:
    fn = normalize_area_parcel_bands if kind == "parcel" else normalize_area_weight_bands
    return {ak: fn(None) for ak in AREA_KEYS}


def normalize_rate_table_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    raw_cm = doc.get("carrier_markups") or {}
    norm_cm: Dict[str, Dict[str, Any]] = {}
    for cid in ALL_CARRIER_IDS:
        if cid in raw_cm and raw_cm[cid] is not None:
            norm_cm[cid] = normalize_markup_rule(raw_cm[cid], 20.0, 0.0)
        else:
            bands = doc.get("bands") or []
            if bands:
                by_z = {b.get("zone"): float(b.get("markup_percent", 20.0)) for b in bands}
                dom = by_z.get("NAZ", 20.0)
                eur = by_z.get("UE", dom)
                wld = by_z.get("WORLD", eur)
                norm_cm[cid] = {
                    "mode": "flat" if (dom == eur == wld) else "area",
                    "flat": dom,
                    "domestic": dom,
                    "europe": eur,
                    "world": wld,
                    "surcharge_percent": 0.0,
                }
            else:
                norm_cm[cid] = normalize_markup_rule(20.0, 20.0, 0.0)

    mode = str(doc.get("pricing_mode") or "markup").strip().lower()
    if mode not in ("markup", "weight_bands", "parcel_bands"):
        mode = "markup"

    scope = str(doc.get("carrier_scope") or "unified").strip().lower()
    if scope not in ("unified", "per_carrier"):
        scope = "unified"

    try:
        raw_div = doc.get("volumetric_divisor", 5000)
        vol_div = 0 if raw_div is None else max(0, int(raw_div))
    except Exception:
        vol_div = 5000

    raw_w_uni = doc.get("weight_bands_unified") or {}
    w_uni = {ak: normalize_area_weight_bands(raw_w_uni.get(ak)) for ak in AREA_KEYS}

    raw_w_by_c = doc.get("weight_bands_by_carrier") or {}
    w_by_c: Dict[str, Dict[str, Any]] = {}
    for cid in ALL_CARRIER_IDS:
        c_raw = raw_w_by_c.get(cid) or {}
        w_by_c[cid] = {ak: normalize_area_weight_bands(c_raw.get(ak)) for ak in AREA_KEYS}

    raw_p_uni = doc.get("parcel_bands_unified") or {}
    p_uni = {ak: normalize_area_parcel_bands(raw_p_uni.get(ak)) for ak in AREA_KEYS}

    raw_p_by_c = doc.get("parcel_bands_by_carrier") or {}
    p_by_c: Dict[str, Dict[str, Any]] = {}
    for cid in ALL_CARRIER_IDS:
        c_raw = raw_p_by_c.get(cid) or {}
        p_by_c[cid] = {ak: normalize_area_parcel_bands(c_raw.get(ak)) for ak in AREA_KEYS}

    doc["pricing_mode"] = mode
    doc["carrier_scope"] = scope
    doc["volumetric_divisor"] = vol_div
    doc["carrier_markups"] = norm_cm
    doc["weight_bands_unified"] = w_uni
    doc["weight_bands_by_carrier"] = w_by_c
    doc["parcel_bands_unified"] = p_uni
    doc["parcel_bands_by_carrier"] = p_by_c
    doc["fuel_policy"] = normalize_surcharge_policy(doc.get("fuel_policy"), default_apply=False, default_markup=0.0)
    doc["other_surcharges_policy"] = normalize_surcharge_policy(
        doc.get("other_surcharges_policy"), default_apply=True, default_markup=0.0
    )
    return doc


def build_rate_table_doc_fields(inp_dict: Dict[str, Any]) -> Dict[str, Any]:
    norm = normalize_rate_table_doc(dict(inp_dict))
    return {
        "name": (inp_dict.get("name") or "").strip(),
        "pricing_mode": norm["pricing_mode"],
        "carrier_scope": norm["carrier_scope"],
        "volumetric_divisor": norm["volumetric_divisor"],
        "carrier_markups": norm["carrier_markups"],
        "weight_bands_unified": norm["weight_bands_unified"],
        "weight_bands_by_carrier": norm["weight_bands_by_carrier"],
        "parcel_bands_unified": norm["parcel_bands_unified"],
        "parcel_bands_by_carrier": norm["parcel_bands_by_carrier"],
        "fuel_policy": norm["fuel_policy"],
        "other_surcharges_policy": norm["other_surcharges_policy"],
    }


def compute_billed_weight_for_divisor(parcels: List[Dict[str, Any]], volumetric_divisor: int = 5000) -> float:
    actual = sum(max(0.0, float(p.get("weight") or 0.0)) for p in (parcels or []))
    if volumetric_divisor and volumetric_divisor > 0:
        vol = sum(
            (
                max(0.0, float(p.get("length") or 0.0))
                * max(0.0, float(p.get("width") or 0.0))
                * max(0.0, float(p.get("height") or 0.0))
            )
            / float(volumetric_divisor)
            for p in (parcels or [])
        )
        return round(max(actual, vol), 2)
    return round(actual, 2)


def is_fuel_surcharge(item: Dict[str, Any]) -> bool:
    t_raw = str(item.get("type") or "").strip().upper()
    l_raw = str(item.get("label") or "").strip().lower()
    if t_raw in FUEL_TYPE_EXACT:
        return True
    t_low = t_raw.lower()
    return any(k in t_low or k in l_raw for k in FUEL_KEYWORDS)


def _split_fuel_and_other(
    reseller_surcharge_items: List[Dict[str, Any]],
    reseller_surcharges_total: float,
) -> Dict[str, float]:
    if reseller_surcharge_items:
        fuel_amt = round(
            sum(float(x.get("amount") or 0.0) for x in reseller_surcharge_items if is_fuel_surcharge(x)),
            2,
        )
        other_amt = round(
            sum(float(x.get("amount") or 0.0) for x in reseller_surcharge_items if not is_fuel_surcharge(x)),
            2,
        )
        return {"fuel": fuel_amt, "other": other_amt}
    return {"fuel": 0.0, "other": round(float(reseller_surcharges_total or 0.0), 2)}


def compute_client_pricing(
    *,
    rate_table: Optional[Dict[str, Any]],
    carrier_id: str,
    zone_macro: str,
    parcels: Optional[List[Dict[str, Any]]],
    default_billed_weight: float,
    reseller_base_freight: float,
    reseller_surcharge_items: List[Dict[str, Any]],
    reseller_surcharges_total: float,
    platform_fee: float,
    reseller_cost: float,
) -> Dict[str, Any]:
    """
    Calcola prezzo cliente, peso tassato cliente e metadati di pricing per:
    - Reseller diretto (rate_table=None -> paga reseller_cost)
    - Sub-cliente con listino 'markup' (% nolo + % supplementi)
    - Sub-cliente con listino 'weight_bands' (prezzo fisso per fascia peso + divisore volumetrico + policy fuel/supplementi)
    - Sub-cliente con listino 'parcel_bands' (predisposto per listini a collo)
    """
    if not rate_table:
        return {
            "client_price": round(reseller_cost, 2),
            "reseller_markup_percent": 0.0,
            "reseller_surcharge_markup_percent": 0.0,
            "client_billed_weight": round(float(default_billed_weight or 0.0), 2),
            "volumetric_divisor": 5000,
            "pricing_mode": "reseller_direct",
            "pricing_source": "reseller_direct",
        }

    rt = normalize_rate_table_doc(dict(rate_table))
    mode = rt["pricing_mode"]
    area = zone_macro_to_area(zone_macro)
    rule = (rt.get("carrier_markups") or {}).get(carrier_id)
    mk_pair = eval_markup_pair(rule, zone_macro, 0.0) if rule else {"freight_pct": 20.0, "surcharge_pct": 0.0}

    def _markup_result(
        *,
        client_bw: float,
        divisor: int,
        source_tag: str,
    ) -> Dict[str, Any]:
        c_freight = reseller_base_freight * (1.0 + mk_pair["freight_pct"] / 100.0)
        c_surch = reseller_surcharges_total * (1.0 + mk_pair["surcharge_pct"] / 100.0)
        c_price = round(c_freight + c_surch + platform_fee, 2)
        return {
            "client_price": c_price,
            "reseller_markup_percent": mk_pair["freight_pct"],
            "reseller_surcharge_markup_percent": mk_pair["surcharge_pct"],
            "client_billed_weight": round(client_bw, 2),
            "volumetric_divisor": divisor,
            "pricing_mode": mode,
            "pricing_source": source_tag,
        }

    if mode == "weight_bands":
        divisor = int(rt.get("volumetric_divisor", 5000))
        client_bw = (
            compute_billed_weight_for_divisor(parcels, divisor)
            if parcels
            else round(float(default_billed_weight or 0.0), 2)
        )
        if rt["carrier_scope"] == "per_carrier":
            area_cfg = ((rt.get("weight_bands_by_carrier") or {}).get(carrier_id) or {}).get(area) or {}
        else:
            area_cfg = (rt.get("weight_bands_unified") or {}).get(area) or {}

        bands = area_cfg.get("bands") or []
        extra_kg_price = float(area_cfg.get("extra_kg_price") or 0.0)

        matched_base: Optional[float] = None
        source_tag = "weight_band"
        for b in bands:
            if client_bw <= float(b["max_weight"]) + 1e-6:
                matched_base = float(b["price"])
                break

        if matched_base is None and bands and extra_kg_price > 0:
            last_band = bands[-1]
            excess_kg = max(0.0, client_bw - float(last_band["max_weight"]))
            matched_base = round(float(last_band["price"]) + math.ceil(excess_kg) * extra_kg_price, 2)
            source_tag = "weight_band_extra_kg"

        if matched_base is None:
            return _markup_result(client_bw=client_bw, divisor=divisor, source_tag="markup_fallback")

        split = _split_fuel_and_other(reseller_surcharge_items, reseller_surcharges_total)
        fp = rt["fuel_policy"]
        op = rt["other_surcharges_policy"]

        client_fuel = (
            round(split["fuel"] * (1.0 + fp["markup_percent"] / 100.0), 2)
            if fp["apply"]
            else 0.0
        )
        client_other = (
            round(split["other"] * (1.0 + op["markup_percent"] / 100.0), 2)
            if op["apply"]
            else 0.0
        )
        client_price = round(matched_base + client_fuel + client_other, 2)

        return {
            "client_price": client_price,
            "reseller_markup_percent": 0.0,
            "reseller_surcharge_markup_percent": op["markup_percent"] if op["apply"] else 0.0,
            "client_billed_weight": round(client_bw, 2),
            "volumetric_divisor": divisor,
            "pricing_mode": "weight_bands",
            "pricing_source": source_tag,
            "client_base_price": round(matched_base, 2),
            "client_fuel_amount": client_fuel,
            "client_other_surcharges_amount": client_other,
        }

    if mode == "parcel_bands":
        divisor = int(rt.get("volumetric_divisor", 5000))
        client_bw = (
            compute_billed_weight_for_divisor(parcels, divisor)
            if parcels
            else round(float(default_billed_weight or 0.0), 2)
        )
        n_parcels = max(1, len(parcels or []))
        if rt["carrier_scope"] == "per_carrier":
            area_cfg = ((rt.get("parcel_bands_by_carrier") or {}).get(carrier_id) or {}).get(area) or {}
        else:
            area_cfg = (rt.get("parcel_bands_unified") or {}).get(area) or {}

        bands = area_cfg.get("bands") or []
        extra_parcel_price = float(area_cfg.get("extra_parcel_price") or 0.0)

        matched_base = None
        source_tag = "parcel_band"
        for b in bands:
            if n_parcels <= int(b["max_parcels"]):
                max_w_p = float(b.get("max_weight_per_parcel") or 0.0)
                if max_w_p > 0 and parcels:
                    heaviest = max(compute_billed_weight_for_divisor([p], divisor) for p in parcels)
                    if heaviest > max_w_p + 1e-6:
                        continue
                matched_base = float(b["price"])
                break

        if matched_base is None and bands and extra_parcel_price > 0:
            last_band = bands[-1]
            excess_p = max(0, n_parcels - int(last_band["max_parcels"]))
            matched_base = round(float(last_band["price"]) + excess_p * extra_parcel_price, 2)
            source_tag = "parcel_band_extra"

        if matched_base is None:
            return _markup_result(client_bw=client_bw, divisor=divisor, source_tag="markup_fallback")

        split = _split_fuel_and_other(reseller_surcharge_items, reseller_surcharges_total)
        fp = rt["fuel_policy"]
        op = rt["other_surcharges_policy"]
        client_fuel = round(split["fuel"] * (1.0 + fp["markup_percent"] / 100.0), 2) if fp["apply"] else 0.0
        client_other = round(split["other"] * (1.0 + op["markup_percent"] / 100.0), 2) if op["apply"] else 0.0
        client_price = round(matched_base + client_fuel + client_other, 2)

        return {
            "client_price": client_price,
            "reseller_markup_percent": 0.0,
            "reseller_surcharge_markup_percent": op["markup_percent"] if op["apply"] else 0.0,
            "client_billed_weight": round(client_bw, 2),
            "volumetric_divisor": divisor,
            "pricing_mode": "parcel_bands",
            "pricing_source": source_tag,
            "client_base_price": round(matched_base, 2),
            "client_fuel_amount": client_fuel,
            "client_other_surcharges_amount": client_other,
        }

    return _markup_result(client_bw=float(default_billed_weight or 0.0), divisor=5000, source_tag="markup")
