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
        "environment": os.getenv("ENVIRONMENT", "prod"),
        "latency_ms": total_latency_ms,
        "database": db_status,
    }


@health_router.get("/deep", summary="Diagnostica Approfondita Fonti Esterne (Solo Super Admin)")
async def deep_diagnostic_check(_=Depends(require_super_admin_health)):
    results: Dict[str, Any] = {}
    is_degraded = False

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

    # 3. Lookup CAP (Zippopotam)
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

    # 4. Validazione Vie & Civici (OpenStreetMap Nominatim)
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

    # 5. Asset Bandierine Nazioni (FlagCDN)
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

    # 6. Servizio Email (Resend)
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
        "environment": os.getenv("ENVIRONMENT", "prod"),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "services": results,
    }
