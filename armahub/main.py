"""
main.py
-------
Punto de entrada de FastAPI.

Responsabilidades:
- Crear la app FastAPI
- Inicializar DB (tablas/índices)
- Montar routers (auth, importer, barras, ui)

En Render, lo ideal es arrancar con:
    uvicorn armahub.main:app --host 0.0.0.0 --port 10000
"""

from fastapi import FastAPI, Response, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, RedirectResponse
import os, time, logging, traceback

from .db import init_db, get_conn
from . import mailer, storage
from .auth import router as auth_router
from .importer import router as importer_router
from .barras import router as barras_router
from .ui import router as ui_router
from .admin import router as admin_router
from .export import router as export_router
from .lotes import router as lotes_router
from .pedidos import router as pedidos_router
from .constructoras import router as constructoras_router
from .calculistas import router as calculistas_router
from .catalogo import router as catalogo_router
from .modelador import router as modelador_router
from .modelador_config import router as modelador_config_router
from .reclamos import router as reclamos_router
from .notifications import router as notifications_router
from .obra_config import router as obra_config_router
from .programacion import router as programacion_router
from .asistente import router as asistente_router
from .auditorias import router as auditorias_router
from .chequeos_api import router as chequeos_router
from .control_auditorias import router as control_auditorias_router
from .licencias import router as licencias_router
from .armascanner import router as armascanner_router
from .armascanner_chat import router as armascanner_chat_router
# Material disponible (25-nov, SPECS §15): reciclar barras.
from .material_api import router as material_router
from .programa_cyd_api import router as programa_cyd_router
from .cursos_api import router as cursos_router
# Protocolo de cubicación (3-dic, SPECS §5.3): plantilla de la empresa y protocolo por obra (caluga Obras).
from .protocolo_api import router as protocolo_router
from .obras_registro_api import router as obras_registro_router


def _iniciar_base():
    """init_db corre en CADA cold-start (Render free tier duerme el proceso). Si algo
    falla (una migración, la BD lenta), NUNCA debe impedir que el web server arranque
    → causa del "carga una vez y luego no": init_db hacía raise y tumbaba el boot.
    Se envuelve: si falla, se loguea y la app arranca igual (las migraciones pendientes
    se reintentan en el próximo arranque; son idempotentes). El server SIEMPRE responde.

    LAS PRUEBAS NO CAMBIAN EL ESQUEMA (25-nov): las que miden contra la base real arrancan
    la app con ARMAHUB_INIT_DB=0 (tests/entorno_real.py). Antes, correr la batería dejaba
    aplicadas en producción las migraciones nuevas del árbol, sin publicar."""
    if os.getenv("ARMAHUB_INIT_DB", "1") == "0":
        return
    try:
        init_db()
    except Exception as _exc:
        logging.getLogger("armahub").error(
            "init_db falló en el arranque (la app arranca igual; se reintenta luego): %s", _exc
        )


def _salud_db(hlog) -> str:
    """"ok" si la base responde un SELECT 1; si no, "error" (el detalle va al log)."""
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
    except Exception as e:
        hlog.error("health db error: %s", e)
        return "error"
    return "ok"


def _salud_correo(result: dict) -> None:
    """mail / mail_from / mail_via del /health. El REMITENTE, no sólo si hay clave. Con el
    remitente de pruebas de Resend (onboarding@resend.dev) los correos sólo le llegan al
    dueño de la cuenta, así que «mail: ok» no alcanza para saber si un aviso va a
    llegarle a un cubicador. No es un secreto: es la dirección que aparece en el correo
    que se manda."""
    mh = mailer.health()
    result["mail"] = mh.get("mail", "?")
    result["mail_from"] = mh.get("from") or "?"
    result["mail_via"] = mh.get("via") or "?"
    if "resend.dev" in str(result["mail_from"]):
        result["mail"] = "remitente-de-pruebas"


def _salud_asa(result: dict, hlog) -> None:
    """EL RELOJ DE aSa. Sin esto no hay manera de saber desde afuera si el espejo se
    refresca solo: el hilo vive dentro del proceso web y no deja rastro hasta que
    dispara. Es un on/off —igual que `mail`—, no lleva horarios ni datos de obras."""
    try:
        from . import asa, asa_scheduler
        result["asa"] = "ok" if asa.configurado() else "not-configured"
        _r = asa_scheduler.estado()
        result["reloj"] = "on" if _r["corriendo"] else ("sin-hilo" if _r["activo"] else "off")
    except Exception as e:
        result["asa"] = "error"
        hlog.error("health asa error: %s", e)


def create_app() -> FastAPI:
    app = FastAPI(title="ArmaHub Backend")

    # --- Compresión ---
    # El reporte de aSa con todos los años son 25.314 filas y 6,4 MB de JSON. Comprimido
    # baja a una fracción, y el JSON comprime muy bien porque repite los mismos nombres
    # de campo en cada fila. Beneficia a todo lo demás por igual: listados de barras,
    # despieces, cualquier respuesta grande. `minimum_size` evita gastar CPU en las
    # respuestas chicas, que son la mayoría.
    from starlette.middleware.gzip import GZipMiddleware
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    # --- CORS ---
    allowed_origins = os.getenv("CORS_ORIGINS", "").split(",")
    allowed_origins = [o.strip() for o in allowed_origins if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _iniciar_base()

    # --- Current routes (no prefix, backward compatible) ---
    app.include_router(auth_router)
    app.include_router(importer_router)
    app.include_router(barras_router)
    app.include_router(ui_router)
    app.include_router(admin_router)
    app.include_router(export_router)
    app.include_router(lotes_router)
    app.include_router(pedidos_router)
    app.include_router(constructoras_router)
    app.include_router(calculistas_router)
    app.include_router(catalogo_router)
    app.include_router(modelador_router)
    # Configuración GLOBAL del modelador (/modelador/config): con qué figura, φ,
    # separación, modo y recubrimiento nace cada barra. Es del CATÁLOGO, no de una
    # obra — por eso no va con obra_config.
    app.include_router(modelador_config_router)
    app.include_router(reclamos_router)
    app.include_router(notifications_router)
    # obra_config expone /proyectos/{id}/config y /pisos-combinados. Se monta IGUAL que
    # barras_router (sin prefijo Y bajo /api/v1) porque comparte el espacio de rutas
    # /proyectos; así el front lo consume por cualquiera de las dos bases, sin sorpresas.
    app.include_router(obra_config_router)
    app.include_router(programacion_router)
    # Asistente IA de enfierrado (SPECS seccion 12): chat del Template Editor que
    # arma recetas de muro via API de Anthropic. Solo POST /asistente/chat.
    app.include_router(asistente_router)
    # Auditorías de cubicación (Calidad): hoy maqueta, sólo lecturas sobre las barras.
    app.include_router(auditorias_router)
    app.include_router(chequeos_router)
    # Licencias de ArmaScanner: casilla en Gestión de usuarios y validación desde la herramienta.
    app.include_router(licencias_router)
    # Subir plano desde ArmaScanner (con la ficha de su licencia).
    app.include_router(armascanner_router)
    # Chat del cubicador de ArmaScanner (ficha de licencia): la IA vive acá, nunca en el equipo.
    app.include_router(armascanner_chat_router)

    # --- API v1 (same routers under /api/v1 prefix) ---
    _api_routers = [
        auth_router, importer_router, barras_router, admin_router,
        export_router, lotes_router, pedidos_router, constructoras_router,
        calculistas_router, catalogo_router, modelador_router, modelador_config_router,
        reclamos_router,
        notifications_router, obra_config_router, asistente_router,
        # El front habla SIEMPRE por /api/v1 (apiUrl). Un router que sólo se monta sin
        # prefijo responde 404 a toda la pantalla, sin que ningún test lo note: el módulo
        # de Programación estuvo así desde que nació.
        programacion_router,
        auditorias_router,
        chequeos_router,
        control_auditorias_router,
        licencias_router,
        armascanner_router,
        armascanner_chat_router,
        material_router,
        cursos_router,   # Cursos (28-nov, SPECS §17)
        programa_cyd_router,   # Programa C&D (2-dic, SPECS §18)
        protocolo_router,   # Protocolo de cubicación (3-dic, SPECS §5.3)
        obras_registro_router,   # Obras: estado global de cada obra (4-dic, SPECS §5)
    ]
    for r in _api_routers:
        app.include_router(r, prefix="/api/v1")
    
    # Servir archivos estáticos (CSS, JS, imágenes)
    static_path = os.path.join(os.path.dirname(__file__), "static")
    if os.path.exists(static_path):
        app.mount("/static", StaticFiles(directory=static_path), name="static")

    # Reloj de sincronización con aSa (29-sep): refresca el espejo a las 06:00, 11:00 y
    # 14:00 de Chile, sin que nadie apriete nada. Viene ENCENDIDO desde el 7-oct —antes
    # había que poner ASA_SYNC_ACTIVO=1 y nadie la puso, así que estuvo nueve días sin
    # correr—; ASA_SYNC_ACTIVO=0 lo apaga. Nunca puede impedir que el server arranque.
    try:
        from . import asa_scheduler
        asa_scheduler.iniciar()
    except Exception as _exc:
        logging.getLogger("armahub").error("No se pudo iniciar el reloj de aSa: %s", _exc)

    @app.api_route("/", methods=["GET", "HEAD"])
    def root(request: Request):
        # Quien escribe la dirección en un navegador (pide HTML) llega a la aplicación; los
        # chequeos de salud y las herramientas siguen recibiendo el JSON de siempre.
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return RedirectResponse("/ui", status_code=307)
        return {"ok": True, "service": "armahub-backend"}

    @app.api_route("/health", methods=["GET", "HEAD"])
    def health():
        # M0.6 — endpoint público: solo estados ok/error por componente. El detalle
        # (mensajes de excepción, nombres de bucket, remitente) va al log, no al cliente.
        _hlog = logging.getLogger("armahub.health")
        result = {"status": "ok", "db": "ok"}
        result["db"] = _salud_db(_hlog)
        sh = storage.health()
        result["storage"] = sh.get("storage", "?")
        if sh.get("detail"):
            _hlog.error("health storage error: %s", sh.get("detail"))
        _salud_correo(result)
        _salud_asa(result, _hlog)
        if result["db"] != "ok" or result["storage"] not in ("ok", "not-configured"):
            result["status"] = "error"
        return result
    # --- Request logging middleware ---
    logger = logging.getLogger("armahub.access")

    # M0.7 — security headers en toda respuesta (incl. el 500 genérico).
    def _security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Strict-Transport-Security"] = "max-age=15552000"
        return response

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.time()
        try:
            response = await call_next(request)
        except Exception:
            # Cualquier excepción NO capturada por un endpoint caía en el manejador
            # genérico de Starlette, que responde 500 con texto plano ("Internal
            # Server Error"). El frontend siempre espera JSON (hace res.json()), así
            # que ese texto plano rompía el parseo (SyntaxError) y el guardado
            # quedaba sin completar SIN aviso claro al usuario. Ahora se loguea el
            # traceback completo (para diagnosticar) y se devuelve JSON siempre.
            ms = round((time.time() - start) * 1000)
            logger.error("UNHANDLED %s %s %dms\n%s", request.method, request.url.path, ms, traceback.format_exc())
            return _security_headers(JSONResponse(status_code=500, content={"detail": "Error interno del servidor. Ya quedó registrado — vuelve a intentar en un momento."}))
        ms = round((time.time() - start) * 1000)
        if not request.url.path.startswith(("/static", "/health")):
            logger.info("%s %s %s %dms", request.method, request.url.path, response.status_code, ms)
        return _security_headers(response)

    return app


app = create_app()