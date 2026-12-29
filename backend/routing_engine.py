from typing import Any, Dict, List, Optional

VALID_CARRIER_IDS = ("brt", "gls", "dhl", "ups", "tnt", "poste")
VALID_AREA_KEYS = ("all", "domestic", "europe", "world")
VALID_FALLBACK_MODES = ("fallback_carrier", "cheapest", "show_all", "block_rfq")
VALID_OPTIMIZE_MODES = ("price", "reseller_cost")

CARRIER_LABELS = {
    "brt": "BRT / DPD",
    "gls": "GLS Italy",
    "dhl": "DHL Express",
    "ups": "UPS",
    "tnt": "FedEx",
    "poste": "Poste Italiane",
}

AREA_LABELS = {
    "all": "Tutte le aree",
    "domestic": "Italia",
    "europe": "Europa",
    "world": "Mondo (Extra-EU)",
}


def zone_macro_to_area(zone_macro: str) -> str:
    z = (zone_macro or "NAZ").strip().upper()
    if z == "NAZ":
        return "domestic"
    if z in ("UE", "EUR-EXTRA"):
        return "europe"
    return "world"


def default_carrier_routing(allow_inherit: bool = False) -> Dict[str, Any]:
    return {
        "mode": "inherit" if allow_inherit else "all",
        "cheapest_optimize_by": "price",
        "rules": [],
        "fallback_mode": "show_all",
        "fallback_carrier_id": "",
    }


def normalize_routing_rule(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    cid = str(raw.get("carrier_id") or "").strip().lower()
    if cid not in VALID_CARRIER_IDS:
        return None
    area = str(raw.get("area") or "all").strip().lower()
    if area not in VALID_AREA_KEYS:
        area = "all"
    try:
        min_w = max(0.0, round(float(raw.get("min_weight", 0.0) or 0.0), 3))
    except Exception:
        min_w = 0.0
    try:
        raw_max = raw.get("max_weight")
        max_w = 0.0 if raw_max in (None, "") else max(0.0, round(float(raw_max), 3))
    except Exception:
        max_w = 0.0
    if max_w > 0 and max_w < min_w:
        max_w = min_w

    fb_cid = str(raw.get("fallback_carrier_id") or "").strip().lower()
    if fb_cid not in VALID_CARRIER_IDS or fb_cid == cid:
        fb_cid = ""

    return {
        "area": area,
        "min_weight": min_w,
        "max_weight": max_w,  # 0 = nessun limite superiore
        "carrier_id": cid,
        "fallback_carrier_id": fb_cid,
    }


def normalize_carrier_routing(
    raw: Any,
    *,
    allow_inherit: bool = False,
    allow_block_rfq: Optional[bool] = None,
) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return default_carrier_routing(allow_inherit=allow_inherit)

    can_block = allow_inherit if allow_block_rfq is None else bool(allow_block_rfq)
    valid_modes = ("inherit", "all", "cheapest", "workflow") if allow_inherit else ("all", "cheapest", "workflow")
    mode = str(raw.get("mode") or ("inherit" if allow_inherit else "all")).strip().lower()
    if mode not in valid_modes:
        mode = "inherit" if allow_inherit else "all"

    opt_by = str(raw.get("cheapest_optimize_by") or "price").strip().lower()
    if opt_by not in VALID_OPTIMIZE_MODES:
        opt_by = "price"

    fb_mode = str(raw.get("fallback_mode") or "show_all").strip().lower()
    if fb_mode not in VALID_FALLBACK_MODES or (fb_mode == "block_rfq" and not can_block):
        fb_mode = "show_all"

    fb_cid = str(raw.get("fallback_carrier_id") or "").strip().lower()
    if fb_cid not in VALID_CARRIER_IDS:
        fb_cid = ""

    clean_rules: List[Dict[str, Any]] = []
    for item in (raw.get("rules") or []):
        nr = normalize_routing_rule(item)
        if nr:
            clean_rules.append(nr)

    return {
        "mode": mode,
        "cheapest_optimize_by": opt_by,
        "rules": clean_rules,
        "fallback_mode": fb_mode,
        "fallback_carrier_id": fb_cid,
    }


def resolve_effective_routing(
    user: Dict[str, Any],
    reseller_doc: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    role = user.get("role")
    if role == "super_admin":
        return default_carrier_routing(allow_inherit=False)

    reseller_cfg = normalize_carrier_routing(
        (reseller_doc or {}).get("carrier_routing"),
        allow_inherit=False,
        allow_block_rfq=False,
    )
    if role in ("reseller_admin", "admin"):
        return reseller_cfg

    raw_user_cfg = user.get("carrier_routing")
    if not isinstance(raw_user_cfg, dict):
        return default_carrier_routing(allow_inherit=False)

    user_cfg = normalize_carrier_routing(
        raw_user_cfg,
        allow_inherit=True,
        allow_block_rfq=True,
    )
    if user_cfg["mode"] == "inherit":
        return reseller_cfg
    return user_cfg


def _pick_cheapest(
    items: List[Dict[str, Any]],
    optimize_by: str = "price",
    is_subclient: bool = False,
) -> List[Dict[str, Any]]:
    if not items:
        return []
    if is_subclient and optimize_by == "reseller_cost":
        ordered = sorted(
            items,
            key=lambda x: (float(x.get("reseller_cost", x.get("price", 0.0))), float(x.get("price", 0.0))),
        )
    else:
        ordered = sorted(
            items,
            key=lambda x: (float(x.get("price", 0.0)), float(x.get("reseller_cost", 0.0))),
        )
    return [ordered[0]]


def _match_workflow_rule(
    rules: List[Dict[str, Any]],
    area: str,
    weight: float,
) -> Optional[Dict[str, Any]]:
    for r in rules:
        r_area = r.get("area", "all")
        if r_area != "all" and r_area != area:
            continue
        min_w = float(r.get("min_weight", 0.0) or 0.0)
        max_w = float(r.get("max_weight", 0.0) or 0.0)
        if weight + 1e-6 < min_w:
            continue
        if max_w > 0 and weight > max_w + 1e-6:
            continue
        return r
    return None


def apply_carrier_routing(
    *,
    quotes: List[Dict[str, Any]],
    alternative_quotes: List[Dict[str, Any]],
    routing_config: Optional[Dict[str, Any]],
    zone_macro: str,
    billed_weight: float,
    user_role: str = "user",
) -> Dict[str, Any]:
    is_subclient = user_role == "user"
    cfg = normalize_carrier_routing(
        routing_config,
        allow_inherit=False,
        allow_block_rfq=is_subclient,
    )
    mode = cfg["mode"]
    area = zone_macro_to_area(zone_macro)
    opt_by = cfg["cheapest_optimize_by"]

    # Modalità A — Tutti i corrieri abilitati
    if mode == "all":
        return {
            "quotes": quotes,
            "alternative_quotes": alternative_quotes,
            "routing_meta": {
                "applied_mode": "all",
                "matched_rule": None,
                "fallback_used": None,
                "blocked_for_rfq": False,
                "block_reason": "",
                "summary": "",
                "auto_select_single": False,
            },
        }

    # Modalità B — Solo il più economico (nolo + tutti i supplementi)
    if mode == "cheapest":
        if quotes:
            best = _pick_cheapest(quotes, optimize_by=opt_by, is_subclient=is_subclient)
            return {
                "quotes": best,
                "alternative_quotes": [],
                "routing_meta": {
                    "applied_mode": "cheapest",
                    "matched_rule": None,
                    "fallback_used": None,
                    "blocked_for_rfq": False,
                    "block_reason": "",
                    "summary": f"Autoscelta attiva: selezionata la tariffa più conveniente ({best[0].get('carrier_name', '')}).",
                    "auto_select_single": True,
                },
            }
        if alternative_quotes:
            best_alt = _pick_cheapest(alternative_quotes, optimize_by=opt_by, is_subclient=is_subclient)
            return {
                "quotes": [],
                "alternative_quotes": best_alt,
                "routing_meta": {
                    "applied_mode": "cheapest",
                    "matched_rule": None,
                    "fallback_used": None,
                    "blocked_for_rfq": False,
                    "block_reason": "",
                    "summary": f"Autoscelta attiva: selezionata l'alternativa più conveniente ({best_alt[0].get('carrier_name', '')}).",
                    "auto_select_single": True,
                },
            }
        return {
            "quotes": [],
            "alternative_quotes": [],
            "routing_meta": {
                "applied_mode": "cheapest",
                "matched_rule": None,
                "fallback_used": None,
                "blocked_for_rfq": False,
                "block_reason": "",
                "summary": "",
                "auto_select_single": False,
            },
        }

    # Modalità C — Workflow a regole (Macroarea + Fascia Peso)
    matched = _match_workflow_rule(cfg["rules"], area, float(billed_weight or 0.0))
    if matched:
        target_cid = matched["carrier_id"]
        target_name = CARRIER_LABELS.get(target_cid, target_cid.upper())
        q_match = [q for q in quotes if q.get("carrier_id") == target_cid]
        alt_match = [q for q in alternative_quotes if q.get("carrier_id") == target_cid]

        if q_match or alt_match:
            max_lbl = f"{matched['max_weight']:g} kg" if matched["max_weight"] > 0 else "oltre"
            rule_desc = f"{AREA_LABELS.get(matched['area'], matched['area'])} ({matched['min_weight']:g}–{max_lbl}) → {target_name}"
            return {
                "quotes": q_match,
                "alternative_quotes": [] if q_match else alt_match,
                "routing_meta": {
                    "applied_mode": "workflow",
                    "matched_rule": matched,
                    "fallback_used": None,
                    "blocked_for_rfq": False,
                    "block_reason": "",
                    "summary": f"Regola applicata: {rule_desc}.",
                    "auto_select_single": (len(q_match) == 1) or (not q_match and len(alt_match) == 1),
                },
            }

    # Regola mancante oppure corriere designato non disponibile -> applica Fallback
    fb_mode = cfg["fallback_mode"]
    area_lbl = AREA_LABELS.get(area, area)
    miss_prefix = (
        f"Il corriere assegnato dalla regola ({CARRIER_LABELS.get(matched['carrier_id'], matched['carrier_id'].upper())}) non è disponibile per questa spedizione"
        if matched
        else f"Nessuna regola automatica configurata per {area_lbl} ({billed_weight:g} kg)"
    )

    if fb_mode == "fallback_carrier":
        fb_cid = (matched.get("fallback_carrier_id") if matched else "") or cfg.get("fallback_carrier_id") or ""
        fb_name = CARRIER_LABELS.get(fb_cid, fb_cid.upper()) if fb_cid else ""
        if fb_cid:
            q_fb = [q for q in quotes if q.get("carrier_id") == fb_cid]
            alt_fb = [q for q in alternative_quotes if q.get("carrier_id") == fb_cid]
            if q_fb or alt_fb:
                return {
                    "quotes": q_fb,
                    "alternative_quotes": [] if q_fb else alt_fb,
                    "routing_meta": {
                        "applied_mode": "workflow",
                        "matched_rule": matched,
                        "fallback_used": "fallback_carrier",
                        "blocked_for_rfq": False,
                        "block_reason": "",
                        "summary": f"{miss_prefix}: attivato corriere di riserva ({fb_name}).",
                        "auto_select_single": (len(q_fb) == 1) or (not q_fb and len(alt_fb) == 1),
                    },
                }

        # Reseller/Admin non si auto-bloccano mai: mostrano tutti i corrieri disponibili
        if not is_subclient:
            return {
                "quotes": quotes,
                "alternative_quotes": alternative_quotes,
                "routing_meta": {
                    "applied_mode": "workflow",
                    "matched_rule": matched,
                    "fallback_used": "show_all",
                    "blocked_for_rfq": False,
                    "block_reason": "",
                    "summary": (
                        f"{miss_prefix} e neppure il corriere di riserva"
                        + (f" ({fb_name})" if fb_name else "")
                        + " è disponibile: mostrati tutti i corrieri quotabili."
                    ) if (quotes or alternative_quotes) else "",
                    "auto_select_single": False,
                },
            }

        return {
            "quotes": [],
            "alternative_quotes": [],
            "routing_meta": {
                "applied_mode": "workflow",
                "matched_rule": matched,
                "fallback_used": "fallback_carrier_unavailable",
                "blocked_for_rfq": True,
                "block_reason": (
                    f"{miss_prefix} e neppure il corriere di riserva"
                    + (f" ({fb_name})" if fb_name else "")
                    + " è disponibile su questa tratta. Contatta la tua agenzia per una quotazione dedicata."
                ),
                "summary": "",
                "auto_select_single": False,
            },
        }

    if fb_mode == "cheapest":
        if quotes:
            best = _pick_cheapest(quotes, optimize_by=opt_by, is_subclient=is_subclient)
            return {
                "quotes": best,
                "alternative_quotes": [],
                "routing_meta": {
                    "applied_mode": "workflow",
                    "matched_rule": matched,
                    "fallback_used": "cheapest",
                    "blocked_for_rfq": False,
                    "block_reason": "",
                    "summary": f"{miss_prefix}: selezionato automaticamente il più economico disponibile ({best[0].get('carrier_name', '')}).",
                    "auto_select_single": True,
                },
            }
        if alternative_quotes:
            best_alt = _pick_cheapest(alternative_quotes, optimize_by=opt_by, is_subclient=is_subclient)
            return {
                "quotes": [],
                "alternative_quotes": best_alt,
                "routing_meta": {
                    "applied_mode": "workflow",
                    "matched_rule": matched,
                    "fallback_used": "cheapest",
                    "blocked_for_rfq": False,
                    "block_reason": "",
                    "summary": f"{miss_prefix}: selezionata l'alternativa più economica ({best_alt[0].get('carrier_name', '')}).",
                    "auto_select_single": True,
                },
            }

    if fb_mode == "show_all" or not is_subclient:
        return {
            "quotes": quotes,
            "alternative_quotes": alternative_quotes,
            "routing_meta": {
                "applied_mode": "workflow",
                "matched_rule": matched,
                "fallback_used": "show_all",
                "blocked_for_rfq": False,
                "block_reason": "",
                "summary": f"{miss_prefix}: mostrati tutti i corrieri disponibili." if (quotes or alternative_quotes) else "",
                "auto_select_single": False,
            },
        }

    # Fallback 4 (solo Sub-Clienti): block_rfq -> blocca emissione automatica e invita alla richiesta quotazione
    return {
        "quotes": [],
        "alternative_quotes": [],
        "routing_meta": {
            "applied_mode": "workflow",
            "matched_rule": matched,
            "fallback_used": "block_rfq",
            "blocked_for_rfq": True,
            "block_reason": f"{miss_prefix}. Richiedi una quotazione dedicata alla tua agenzia.",
            "summary": "",
            "auto_select_single": False,
        },
    }
