import os
import time
import logging
import httpx
from fastapi import APIRouter, Depends, HTTPException
from typing import Dict, Any
from server import get_current_user

logger = logging.getLogger("spedportal.health")

health_router = APIRouter(prefix="/api/health", tags=["Health & Diagnostics"])


def get_database():
    import server
    return getattr(server, "db", None)


def _detect_runtime_env() -> str:
    env_var = os.getenv("ENVIRONMENT", "").strip().lower()
    if env_var:
        return env_var
    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().lower()
    if "demo" in render_url:
        return "demo"
    if "dev" in render_url:
        return "dev"
    return "prod"


async def require_super_admin_health(user=Depends(get_current_user)):
    if user.get("role") != "super_admin":
        raise HTTPException(403, "Accesso riservato al Super Admin")
    return user


@health_router.api_route("", methods=["GET", "HEAD"], summary="Liveness Probe Rapido")
async def liveness_check():
    start_time = time.time()
    db_status = "down"
    db = get_database()
    if db is not None:
        try:
            await db.command("ping")
            db_status = "operational"
        except Exception as e:
            logger.warning("Liveness DB ping failed: %s", e)
            db_status = "unhealthy"
    else:
        db_status = "unhealthy"

    total_latency_ms = round((time.time() - start_time) * 1000, 2)
    overall_status = "operational" if db_status == "operational" else "degraded"

    return {
        "status": overall_status,
        "environment": _detect_runtime_env(),
        "latency_ms": total_latency_ms,
        "database": db_status,
    }


@health_router.get("/deep", summary="Diagnostica Approfondita Fonti Esterne (Solo Super Admin)")
async def deep_diagnostic_check(_=Depends(require_super_admin_health)):
    results: Dict[str, Any] = {}
    is_degraded = False
    runtime_env = _detect_runtime_env()

    # 1. MongoDB Atlas
    t0 = time.time()
    db = get_database()
    if db is not None:
        try:
            await db.command("ping")
            results["database"] = {
                "status": "operational",
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }
        except Exception as e:
            logger.error("Deep health DB error: %s", e)
            is_degraded = True
            results["database"] = {
                "status": "down",
                "error": "Errore di connessione al database",
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }
    else:
        is_degraded = True
        results["database"] = {
            "status": "down",
            "error": "Database non inizializzato",
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 2. Connettore FedEx API
    t0 = time.time()
    fedex_base_url = os.getenv("FEDEX_BASE_URL", "https://apis-sandbox.fedex.com").rstrip("/")
    fedex_mode = "production" if ("apis.fedex.com" in fedex_base_url and "sandbox" not in fedex_base_url) else "sandbox"
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.post(
                f"{fedex_base_url}/oauth/token",
                data={"grant_type": "client_credentials"},
            )
            if resp.status_code in [200, 400, 401]:
                results["fedex_carrier"] = {
                    "status": "operational",
                    "mode": fedex_mode,
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                    "http_status": resp.status_code,
                }
            else:
                is_degraded = True
                results["fedex_carrier"] = {
                    "status": "degraded",
                    "mode": fedex_mode,
                    "http_status": resp.status_code,
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                }
    except Exception as e:
        logger.warning("Deep health FedEx error: %s", e)
        is_degraded = True
        results["fedex_carrier"] = {
            "status": "unreachable",
            "mode": fedex_mode,
            "error": "Endpoint corriere non raggiungibile",
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 3. Connettore DHL Express (MyDHL API)
    t0 = time.time()
    dhl_base_url = os.getenv("DHL_BASE_URL", "https://express.api.dhl.com/mydhlapi/test").rstrip("/")
    dhl_api_key = os.getenv("DHL_API_KEY", "").strip()
    dhl_api_secret = os.getenv("DHL_API_SECRET", "").strip()
    dhl_mode = "sandbox" if "test" in dhl_base_url else "production"
    if not (dhl_api_key and dhl_api_secret):
        results["dhl_carrier"] = {
            "status": "not_configured",
            "mode": dhl_mode,
            "message": "DHL_API_KEY / DHL_API_SECRET non impostate",
        }
    else:
        try:
            async with httpx.AsyncClient(timeout=4.5) as client:
                resp = await client.get(
                    f"{dhl_base_url}/servicepoints",
                    auth=(dhl_api_key, dhl_api_secret),
                    params={"countryCode": "IT", "postalCode": "20121", "limit": 1},
                    headers={"Accept": "application/json"},
                )
                if resp.status_code in [200, 400, 404]:
                    results["dhl_carrier"] = {
                        "status": "operational",
                        "mode": dhl_mode,
                        "latency_ms": round((time.time() - t0) * 1000, 2),
                        "http_status": resp.status_code,
                    }
                elif resp.status_code in [401, 403]:
                    is_degraded = True
                    results["dhl_carrier"] = {
                        "status": "degraded",
                        "mode": dhl_mode,
                        "error": "Credenziali API DHL non valide o non autorizzate",
                        "http_status": resp.status_code,
                        "latency_ms": round((time.time() - t0) * 1000, 2),
                    }
                else:
                    is_degraded = True
                    results["dhl_carrier"] = {
                        "status": "degraded",
                        "mode": dhl_mode,
                        "http_status": resp.status_code,
                        "latency_ms": round((time.time() - t0) * 1000, 2),
                    }
        except Exception as e:
            logger.warning("Deep health DHL error: %s", e)
            is_degraded = True
            results["dhl_carrier"] = {
                "status": "unreachable",
                "mode": dhl_mode,
                "error": "Endpoint MyDHL API non raggiungibile",
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }

    # 4. Connettore BRT / DPD REST API
    t0 = time.time()
    brt_base_url = os.getenv("BRT_BASE_URL", "https://api.brt.it/rest/v1").rstrip("/")
    brt_mode = "sandbox" if ("test" in brt_base_url or "sandbox" in brt_base_url) else "production"
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.post(
                f"{brt_base_url}/shipments/shipment",
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json={},
            )
            if resp.status_code in [200, 400, 401, 403, 405, 415, 422]:
                results["brt_carrier"] = {
                    "status": "operational",
                    "mode": brt_mode,
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                    "http_status": resp.status_code,
                }
            else:
                is_degraded = True
                results["brt_carrier"] = {
                    "status": "degraded",
                    "mode": brt_mode,
                    "http_status": resp.status_code,
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                }
    except Exception as e:
        logger.warning("Deep health BRT error: %s", e)
        is_degraded = True
        results["brt_carrier"] = {
            "status": "unreachable",
            "mode": brt_mode,
            "error": "Endpoint BRT REST API non raggiungibile",
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 5. Connettore Poste Italiane (Poste Delivery Business API)
    t0 = time.time()
    poste_custom_url = os.getenv("POSTE_BASE_URL", "").strip().rstrip("/")
    poste_env = os.getenv("POSTE_ENV", "collaudo").strip().lower()
    is_poste_prod = poste_env in ("production", "prod") or ("apiw.gp.posteitaliane.it" in poste_custom_url)
    poste_base = poste_custom_url or (
        "https://apiw.gp.posteitaliane.it/gp/internet"
        if is_poste_prod
        else "https://apid.gp.posteitaliane.it/dev/kindergarden"
    )
    poste_url = f"{poste_base}/user/sessions"
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.post(poste_url, json={})
            if resp.status_code in [200, 400, 401, 403, 405, 415]:
                results["poste_carrier"] = {
                    "status": "operational",
                    "mode": "production" if is_poste_prod else "sandbox",
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                    "http_status": resp.status_code,
                }
            else:
                results["poste_carrier"] = {
                    "status": "degraded",
                    "mode": "production" if is_poste_prod else "sandbox",
                    "http_status": resp.status_code,
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                }
    except Exception as e:
        logger.warning("Deep health Poste error: %s", e)
        results["poste_carrier"] = {
            "status": "unreachable",
            "mode": "production" if is_poste_prod else "sandbox",
            "error": "Endpoint Poste Delivery Business non raggiungibile",
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 6. Lookup CAP (Zippopotam)
    t0 = time.time()
    try:
        async with httpx.AsyncClient(timeout=3.5) as client:
            resp = await client.get("https://api.zippopotam.us/it/20121")
            results["geo_service"] = {
                "status": "operational" if resp.status_code == 200 else "degraded",
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }
    except Exception as e:
        logger.warning("Deep health Zippopotam error: %s", e)
        results["geo_service"] = {
            "status": "down",
            "error": "Servizio lookup CAP non raggiungibile",
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 7. Validazione Vie & Civici (OpenStreetMap Nominatim)
    t0 = time.time()
    try:
        async with httpx.AsyncClient(timeout=4.0, headers={"User-Agent": "SpedPortal-Diagnostics/1.0"}) as client:
            resp = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": "Via Roma 1, 20121 Milano, Italia", "format": "json", "limit": 1},
            )
            results["address_validator"] = {
                "status": "operational" if resp.status_code == 200 else "degraded",
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }
    except Exception as e:
        logger.warning("Deep health Nominatim error: %s", e)
        results["address_validator"] = {
            "status": "down",
            "error": "Stradario Nominatim non raggiungibile",
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 8. Mappe Interattive & Tile Server (OpenStreetMap Tiles)
    t0 = time.time()
    try:
        async with httpx.AsyncClient(timeout=4.0, headers={"User-Agent": "SpedPortal-Diagnostics/1.0"}) as client:
            resp = await client.get("https://tile.openstreetmap.org/12/2149/1463.png")
            results["maps_service"] = {
                "status": "operational" if resp.status_code == 200 else "degraded",
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }
    except Exception as e:
        logger.warning("Deep health Map Tiles error: %s", e)
        results["maps_service"] = {
            "status": "down",
            "error": "Server mappe OpenStreetMap non raggiungibile",
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 9. Asset Bandierine Nazioni (FlagCDN)
    t0 = time.time()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.head("https://flagcdn.com/w20/it.png")
            results["flag_cdn"] = {
                "status": "operational" if resp.status_code in (200, 304) else "degraded",
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }
    except Exception as e:
        logger.warning("Deep health FlagCDN error: %s", e)
        results["flag_cdn"] = {
            "status": "down",
            "error": "CDN bandierine non raggiungibile",
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 10. Servizio Email (Resend)
    t0 = time.time()
    resend_api_key = os.getenv("RESEND_API_KEY", "")
    if not resend_api_key:
        results["email_service"] = {
            "status": "not_configured",
            "message": "RESEND_API_KEY non impostata",
        }
    else:
        try:
            async with httpx.AsyncClient(timeout=3.5) as client:
                resp = await client.get(
                    "https://api.resend.com/domains",
                    headers={"Authorization": f"Bearer {resend_api_key}"},
                )
                results["email_service"] = {
                    "status": "operational" if resp.status_code in [200, 401, 403] else "degraded",
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                    "http_status": resp.status_code,
                }
        except Exception as e:
            logger.warning("Deep health Resend error: %s", e)
            results["email_service"] = {
                "status": "unreachable",
                "error": "API Resend non raggiungibile",
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }

    return {
        "status": "operational" if not is_degraded else "degraded",
        "environment": runtime_env,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "services": results,
    }
