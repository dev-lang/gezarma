from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
import mimetypes
import os
from .version import VERSION
from .database import SessionLocal, engine, run_migrations
from .routers import auth as auth_router, tickets, comments, users, products, parts, stock, export as export_router, tags as tags_router, config as config_router, budget as budget_router, notifications as notif_router, favorites as fav_router, public as public_router, documentos as documentos_router, recepcion as recepcion_router, encuestas as encuestas_router, portal as portal_router, tiempos as tiempos_router, pedidos as pedidos_router, proveedores as proveedores_router, cotizaciones as cotizaciones_router, bi as bi_router, ticket_tags, ticket_repuestos, ticket_adjuntos, auditoria as auditoria_router, importacion as importacion_router, ubicaciones as ubicaciones_router, envios as envios_router, setup as setup_router, vistas as vistas_router, backups as backups_router
from . import ajustes as ajustes_mod, config, idiomas
from .services import auditoria, backups as backups_service, candado, errores, novedades, registro, semilla, sla as sla_service
from .services import costos as _costos, proveedores as _proveedores  # noqa: F401 — registran sus eventos (costos, enlace de proveedores)

UPLOAD_DIR  = config.UPLOAD_DIR
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "frontend")
os.makedirs(UPLOAD_DIR, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: migraciones de la base y datos iniciales (datos/semilla.json)
    registro.iniciar()              # antes de las migraciones: si una falla, queda escrito
    registro.anotar_arranque()
    base = engine.url.database if backups_service.es_sqlite() else None
    if base:                        # antes de las migraciones, que crean la base si falta
        candado.tomar(base)
    try:
        if base:
            candado.revisar_restauracion(base)
        run_migrations()
        with SessionLocal() as db:
            novedades.avisar(db, nueva=semilla.sembrar(db))
        tarea_sla = sla_service.iniciar()   # revisión periódica de SLA
        yield
        if tarea_sla:
            tarea_sla.cancel()
    finally:
        if base:
            candado.soltar(base)
    registro.cerrar()               # si falló al arrancar queda abierto: uvicorn escribe el error después

def _tipos_de_archivo() -> None:
    """En Windows los tipos salen también del registro del sistema, y otro programa los puede haber
    cambiado: con nosniff, un .js que llega como texto no se ejecuta y la app no carga."""
    for tipo, extension in (("text/javascript", ".js"), ("text/css", ".css"), ("image/svg+xml", ".svg"), ("font/woff2", ".woff2")):
        mimetypes.add_type(tipo, extension)


_tipos_de_archivo()

# Que otra página no la muestre adentro de un marco, no cambie la base de los enlaces ni reciba los
# formularios. Sin script-src: la app interna tiene botones con onclick (ver tests/test_en_linea.py).
_POLITICA = "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
CABECERAS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "Content-Security-Policy": _POLITICA}

app = FastAPI(title="GEZARMA API", version=VERSION, lifespan=lifespan,
              **({} if config.API_DOCS else {"docs_url": None, "redoc_url": None, "openapi_url": None}))
# El frontend se sirve desde esta misma app, así que no necesita CORS.
# Solo hace falta si otro origen consume la API (CORS_ORIGINS en .env; vacío = sin CORS).
if config.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS, allow_credentials=True,
        allow_methods=["*"], allow_headers=["*"],
    )

# Pantallas, scripts y JSON viajan comprimidos si el navegador lo acepta. Va antes
# (= más adentro) que el middleware de abajo: ese pasa las respuestas en partes, y
# así la compresión no podría saber el tamaño ni saltear las chicas. Nivel 6: casi
# el mismo tamaño que el 9, con menos procesador.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)

@app.middleware("http")
async def _recordar_base_url(request, call_next):
    # Para armar links (mails, QR) cuando no hay URL pública configurada
    ajustes_mod.request_base_url.set(str(request.base_url))
    auditoria.ip_del_pedido.set(request.client.host if request.client else "")
    respuesta = await call_next(request)
    # El frontend (páginas, scripts y pantallas) se revalida en cada carga: sin
    # esto, después de actualizar el navegador podía seguir usando un script
    # viejo con una pantalla nueva (y botones que no hacían nada). Si no
    # cambió, el servidor responde 304 sin reenviar el archivo.
    ruta = request.url.path
    if ruta in ("/", "/seguimiento") or ruta.startswith(("/js/", "/partials/", "/i18n/")):
        respuesta.headers["Cache-Control"] = "no-cache"
    elif ruta.startswith("/public/"):       # la dirección lleva el RMA y la serie: que no quede guardada
        respuesta.headers["Cache-Control"] = "no-store"
    for nombre, valor in CABECERAS.items():
        respuesta.headers.setdefault(nombre, valor)
    if ruta == "/seguimiento":              # la página de los desconocidos: solo scripts propios, en archivos
        respuesta.headers["Content-Security-Policy"] = f"{_POLITICA}; script-src 'self'"
    return respuesta

app.include_router(auth_router.router)
app.include_router(tickets.router)
app.include_router(ticket_tags.router)
app.include_router(ticket_repuestos.router)
app.include_router(ticket_adjuntos.router)
app.include_router(comments.router)
app.include_router(users.router)
app.include_router(products.router)
app.include_router(parts.router)
app.include_router(stock.router)
app.include_router(export_router.router)
app.include_router(tags_router.router)
app.include_router(config_router.router)
app.include_router(budget_router.router)
app.include_router(notif_router.router)
app.include_router(fav_router.router)
app.include_router(public_router.router)
app.include_router(documentos_router.router)
app.include_router(recepcion_router.router)
app.include_router(encuestas_router.router)
app.include_router(portal_router.router)
app.include_router(tiempos_router.router)
app.include_router(pedidos_router.router)
app.include_router(proveedores_router.router)
app.include_router(cotizaciones_router.router)
app.include_router(bi_router.router)
app.include_router(importacion_router.router)
app.include_router(ubicaciones_router.router)
app.include_router(envios_router.router)
app.include_router(setup_router.router)
app.include_router(vistas_router.router)
app.include_router(backups_router.router)
app.include_router(auditoria_router.router)

# ── Idiomas ──────────────────────────────────────────────────────────────────
@app.exception_handler(StarletteHTTPException)
async def _error_traducido(request: Request, exc: StarletteHTTPException):
    """Los mensajes de error en el idioma de quien llama (Accept-Language)."""
    detalle = exc.detail
    if isinstance(detalle, str):
        detalle = idiomas.tr(detalle, idiomas.desde_header(request.headers.get("accept-language")))
    return JSONResponse({"detail": detalle}, status_code=exc.status_code, headers=getattr(exc, "headers", None))


@app.exception_handler(Exception)
async def _error_inesperado(request: Request, exc: Exception):
    """Un 500 con un código para buscarlo en el registro. El traceback lo escribe uvicorn."""
    detalle = f"Algo falló en el servidor. Código: {errores.anotar(request, exc)}"
    return JSONResponse({"detail": idiomas.tr(detalle, idiomas.desde_header(request.headers.get("accept-language")))},
                        status_code=500, headers=CABECERAS)      # no pasa por el middleware de arriba


@app.get("/i18n/idiomas")
def lista_idiomas():
    return [{"codigo": k, "nombre": v} for k, v in idiomas.IDIOMAS.items()]


@app.get("/i18n/{codigo}.js")
def diccionario_js(codigo: str, request: Request):
    cod = idiomas.normalizar(codigo) or idiomas.BASE
    texto, etag = idiomas.js_con_etag(cod)
    cabeceras = {"Cache-Control": "no-cache", "ETag": etag}
    # Si el navegador ya tiene esta misma versión, 304 y no se baja de nuevo
    pedidos = [e.strip() for e in request.headers.get("if-none-match", "").split(",")]
    if etag in pedidos or "*" in pedidos:
        return Response(status_code=304, headers=cabeceras)
    return Response(texto, media_type="application/javascript", headers=cabeceras)


@app.get("/")
def read_index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

@app.get("/favicon.svg")
def favicon():
    """Ícono por defecto de la pestaña (si el taller carga su logo, se usa ese: /config/logo)."""
    return FileResponse(os.path.join(FRONTEND_DIR, "favicon.svg"), media_type="image/svg+xml")

@app.get("/seguimiento")
def read_seguimiento():
    """Página pública de seguimiento de reparaciones (sin login)."""
    return FileResponse(os.path.join(FRONTEND_DIR, "seguimiento.html"))

app.mount("/css",      StaticFiles(directory=os.path.join(FRONTEND_DIR, "css")),      name="css")
app.mount("/js",       StaticFiles(directory=os.path.join(FRONTEND_DIR, "js")),       name="js")
app.mount("/partials", StaticFiles(directory=os.path.join(FRONTEND_DIR, "partials")), name="partials")
# Attachments are NOT served statically: they go through
# GET /tickets/{id}/attachments/{adj_id}/download, which checks permissions.
