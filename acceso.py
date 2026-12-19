"""Llave de acceso de la API de JARVIS.

Con JARVIS_AUTH_TOKEN definida, toda petición debe traerla en la cabecera
`Authorization: Bearer <llave>`. Sin llave definida, la API solo atiende a la
propia máquina (127.0.0.1); en un servidor público queda cerrada.
"""
import hmac
import os

from fastapi import HTTPException, Request

_LOCALES = {"127.0.0.1", "::1", "localhost", "testclient-local"}


def _llave_configurada() -> str:
    return os.getenv("JARVIS_AUTH_TOKEN", "").strip()


def _es_local(request: Request) -> bool:
    if os.getenv("RAILWAY_PROJECT_ID") or os.getenv("RENDER"):
        return False
    # Detrás de un proxy (túnel, nginx) la conexión "local" es de otra persona.
    if any(h in request.headers for h in ("x-forwarded-for", "x-real-ip", "cf-connecting-ip", "forwarded")):
        return False
    return bool(request.client and request.client.host in _LOCALES)


def _verificar(request: Request, presentada: str) -> None:
    esperada = _llave_configurada()
    if not esperada:
        if _es_local(request):
            return
        raise HTTPException(status_code=503, detail="API cerrada: falta definir JARVIS_AUTH_TOKEN en el servidor.")
    if not presentada or not hmac.compare_digest(presentada.encode(), esperada.encode()):
        raise HTTPException(status_code=401, detail="Llave de acceso inválida.", headers={"WWW-Authenticate": "Bearer"})


def exigir_llave(request: Request) -> None:
    """Dependencia de FastAPI para las rutas de la API."""
    cabecera = request.headers.get("authorization", "")
    presentada = cabecera[7:].strip() if cabecera[:7].lower() == "bearer " else ""
    _verificar(request, presentada)
