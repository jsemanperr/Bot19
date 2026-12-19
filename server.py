"""Servidor FastAPI mínimo de JARVIS-LITE."""

import asyncio
import logging
import html
import os
import secrets
import threading
from datetime import datetime

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

import command_router
from acceso import exigir_llave
import heartbeat
import memory
from neurochemistry import estado_global
from skills import spotify_skill
from skills.discord_bot import iniciar_bot_discord
from skills.telegram_bot import iniciar_bot_telegram

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("jarvis-lite.server")
app = FastAPI(title="JARVIS-LITE", docs_url=None, redoc_url=None, openapi_url=None)
_ESTADOS_SPOTIFY: set[str] = set()
inicio = datetime.utcnow()


@app.get("/health")
async def health():
    return {"ok": True, "status": "JARVIS-LITE listo"}


@app.get("/status", dependencies=[Depends(exigir_llave)])
async def status():
    ultima = memory.obtener_ultima_interaccion()
    return {
        "ok": True,
        "estado_animo": estado_global.to_dict(),
        "ultima_interaccion": ultima.isoformat() if ultima else None,
        "uptime_segundos": (datetime.utcnow() - inicio).total_seconds(),
    }


@app.post("/command", dependencies=[Depends(exigir_llave)])
async def command(texto: str = Form(...)):
    # El remitente lo fija el servidor: quien llama no puede hacerse pasar por otro chat.
    remitente = "hud"
    try:
        respuesta = await asyncio.to_thread(command_router.procesar_comando, texto, remitente)
        return {"ok": True, "respuesta": respuesta}
    except Exception as error:
        logger.exception("Error procesando comando")
        raise HTTPException(status_code=500, detail="Error interno procesando el comando.") from error


@app.get("/memory", dependencies=[Depends(exigir_llave)])
async def get_memory(consulta: str = "", remitente: str = "", limite: int = 20):
    limite = max(1, min(limite, 100))
    if consulta:
        return {"ok": True, "modo": "busqueda", "resultado": memory.buscar_contexto(consulta, limite=limite)}
    return {"ok": True, "modo": "historial", "resultado": memory.obtener_historial(remitente or None, limite)}


@app.post("/spotify/login", dependencies=[Depends(exigir_llave)])
async def spotify_login():
    """Devuelve la URL de autorización de Spotify (se abre a mano en el navegador)."""
    url = spotify_skill.url_autorizacion()
    if not url.startswith("http"):
        raise HTTPException(status_code=500, detail=url)
    estado = secrets.token_urlsafe(24)
    _ESTADOS_SPOTIFY.clear()
    _ESTADOS_SPOTIFY.add(estado)
    separador = "&" if "?" in url else "?"
    return {"ok": True, "url": f"{url}{separador}state={estado}"}


@app.get("/spotify/callback")
async def spotify_callback(code: str = "", error: str = "", state: str = ""):
    # Solo vale la respuesta a una autorización que pidió el dueño con su llave.
    if not state or state not in _ESTADOS_SPOTIFY:
        return HTMLResponse("Autorización no solicitada desde este servidor.", status_code=400)
    _ESTADOS_SPOTIFY.discard(state)
    if error:
        return HTMLResponse(f"Spotify rechazó la autorización: {html.escape(error)}", status_code=400)
    if not code:
        return HTMLResponse("Falta el parámetro code.", status_code=400)
    spotify_skill.completar_autorizacion(code)
    return HTMLResponse("Spotify autorizado. Ya podés cerrar esta ventana.")


@app.on_event("startup")
def startup():
    memory.init_db()
    heartbeat.iniciar_heartbeat()
    if os.getenv("TELEGRAM_ENABLED", "false").lower() == "true":
        threading.Thread(target=iniciar_bot_telegram, daemon=True, name="telegram-bot").start()
    if os.getenv("DISCORD_ENABLED", "false").lower() == "true":
        threading.Thread(target=iniciar_bot_discord, daemon=True, name="discord-bot").start()


@app.on_event("shutdown")
def shutdown():
    heartbeat.detener_heartbeat()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("JARVIS_HOST", "127.0.0.1"), port=int(os.getenv("JARVIS_PORT", "8000")))
