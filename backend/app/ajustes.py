"""
ajustes.py — Ajustes del sistema editables desde el panel de administración.

Cada ajuste tiene tipo, valor por defecto, grupo y etiqueta. Se guardan en la
tabla config_sistema (clave → valor como texto). Los secretos (contraseña SMTP)
se guardan cifrados con una clave derivada de SECRET_KEY y nunca se devuelven
por la API: solo se informa si están cargados.

Uso en el código:  ajustes.get(db, "pdf_modo")
"""
import base64
import contextvars
import hashlib
import ipaddress
import re
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from . import config, models
from .services import ventana

# tipo: str | text | int | bool | choice | secret
# en_registro: el nombre fuera de su grupo, si «label» sola no dice de qué es (Administración → Registro)
DEFS = {
    # ── General ──────────────────────────────────────────────────────────────
    "public_url": dict(grupo="general", tipo="str", default="",
                       label="URL pública del sistema",
                       ayuda="Se usa en los QR y en los links de los mails (ej. https://rma.tuempresa.com). "
                             "Si queda vacía, se usa la dirección con la que se accede al sistema, si es pública."),
    "empresa_nombre": dict(grupo="general", tipo="str", default="GEZARMA",
                           label="Nombre del taller",
                           ayuda="Figura en la barra superior, la pantalla de ingreso, los documentos y los mails."),
    "empresa_datos": dict(grupo="general", tipo="text", default="",
                          label="Datos de contacto para los documentos",
                          ayuda="Dirección, teléfono, mail, CUIT… (una línea por dato). Los ve el cliente: van en los "
                                "documentos, al pie de los mails y en el seguimiento."),
    "aviso_datos_personales": dict(grupo="general", tipo="text", default="",
                                   label="Aviso de datos personales",
                                   ayuda="Sale en la orden de ingreso y debajo del registro de clientes. Vacío, no sale nada. "
                                         "Pedile el texto a tu abogado. Tiene que decir para qué se usan los datos y a quién se "
                                         "pasan, quién responde por ellos y su domicilio, si es obligatorio darlos y qué pasa si no, "
                                         "y cómo pedir verlos, corregirlos o borrarlos."),
    "idioma_predeterminado": dict(grupo="general", tipo="choice", default="es-AR",
                                  opciones={"es-AR": "Español (Argentina)", "es-ES": "Español (España)",
                                            "en": "English", "pt-BR": "Português (Brasil)"},
                                  label="Idioma predeterminado",
                                  ayuda="Para los mails y documentos de quien no eligió idioma, y los pedidos a proveedores. "
                                        "Cada usuario puede elegir el suyo desde la barra superior."),
    "registro_publico": dict(grupo="general", tipo="bool", default=True,
                             label="Los clientes pueden crearse una cuenta",
                             ayuda="Muestra \"Registrate\" en la pantalla de ingreso. Si lo desactivás, las cuentas las crea el taller."),
    "seguimiento_publico": dict(grupo="general", tipo="bool", default=True,
                                label="Seguimiento público de reparaciones",
                                ayuda="Permite consultar el estado con N° de RMA + N° de serie, sin iniciar sesión."),
    # ── Documentos ───────────────────────────────────────────────────────────
    "pdf_modo": dict(grupo="documentos", tipo="choice", default="servidor",
                     opciones={"servidor": "PDF generado por el servidor",
                               "navegador": "Imprimir desde el navegador"},
                     label="Cómo se generan los documentos",
                     ayuda="Orden de ingreso, remito, presupuesto y etiqueta. Los PDF adjuntos a los mails "
                           "siempre los genera el servidor."),
    # ── Impresoras térmicas ──────────────────────────────────────────────────
    "etiqueta_tamano": dict(grupo="impresion", tipo="choice", default="62x29",
                            opciones={"62x29": "62 × 29 mm (Brother QL DK-11209 y similares)",
                                      "50x25": "50 × 25 mm", "40x30": "40 × 30 mm",
                                      "58x40": "58 × 40 mm", "100x50": "100 × 50 mm"},
                            label="Tamaño de la etiqueta"),
    "etiqueta_dpi": dict(grupo="impresion", tipo="choice", default="300",
                         opciones={"203": "203 dpi (Zebra, TSC, Xprinter, Godex… la mayoría)",
                                   "300": "300 dpi (Brother QL, Zebra de 300…)"},
                         label="Resolución de la impresora de etiquetas",
                         ayuda="Está en la hoja de datos de la impresora. Con la resolución correcta, el código de "
                               "barras sale con barras parejas; si no entra en la etiqueta, queda solo el QR."),
    "ticketera_ancho": dict(grupo="impresion", tipo="choice", default="80",
                            opciones={"80": "80 mm", "58": "58 mm"},
                            label="Ancho del rollo de la ticketera",
                            ayuda="Para los comprobantes de ingreso y entrega en formato ticket."),
    "ticketera_dpi": dict(grupo="impresion", tipo="choice", default="203",
                          opciones={"203": "203 dpi (la mayoría de las ticketeras)", "300": "300 dpi"},
                          label="Resolución de la ticketera"),
    # Apagada de fábrica: el mostrador sigue igual hasta que el taller la elija.
    "impresion_automatica": dict(grupo="impresion", tipo="choice", default="no",
                                 opciones={"no": "No abrir nada", "etiqueta": "Solo la etiqueta",
                                           "comprobante": "Solo el comprobante de ingreso",
                                           "ambos": "La etiqueta y el comprobante"},
                                 label="Al registrar un ingreso en el mostrador, abrir para imprimir",
                                 ayuda="Se abren solos en otra pestaña. El navegador tiene que permitir las ventanas "
                                       "emergentes de este sitio."),
    # ── Email ────────────────────────────────────────────────────────────────
    "email_activo": dict(grupo="email", tipo="bool", default=False, label="Enviar notificaciones por email"),
    "smtp_origen": dict(grupo="email", tipo="choice", default="env",
                        opciones={"env": "Archivo .env (SMTP_HOST, SMTP_USER…)", "panel": "Este panel"},
                        label="De dónde se toma la configuración SMTP"),
    "smtp_host": dict(grupo="email", tipo="str", default="", label="Servidor SMTP"),
    "smtp_port": dict(grupo="email", tipo="int", default=587, label="Puerto", en_registro="Puerto del correo"),
    "smtp_seguridad": dict(grupo="email", tipo="choice", default="starttls",
                           opciones={"starttls": "STARTTLS (587)", "ssl": "SSL/TLS (465)", "ninguna": "Sin cifrado"},
                           label="Seguridad", en_registro="Seguridad del correo"),
    "smtp_usuario": dict(grupo="email", tipo="str", default="", label="Usuario", en_registro="Usuario del correo"),
    "smtp_password": dict(grupo="email", tipo="secret", default="", label="Contraseña", en_registro="Contraseña del correo",
                          ayuda="Se guarda cifrada. Si cambiás la SECRET_KEY hay que volver a cargarla."),
    "smtp_remitente": dict(grupo="email", tipo="str", default="", label="Remitente (From)", en_registro="Remitente del correo",
                           ayuda="Ej. GEZARMA <rma@tuempresa.com>. Vacío = el usuario SMTP."),
    "email_cliente_estado": dict(grupo="email_eventos", tipo="bool", default=True,
                                 label="Al cliente: cambio de estado de su ticket"),
    "email_cliente_presupuesto": dict(grupo="email_eventos", tipo="bool", default=True,
                                      label="Al cliente: presupuesto listo para aprobar"),
    "email_adjuntar_pdf": dict(grupo="email_eventos", tipo="bool", default=True,
                               label="Adjuntar el PDF (presupuesto, remito)"),
    "email_tecnico_asignacion": dict(grupo="email_eventos", tipo="bool", default=True,
                                     label="Al técnico: ticket asignado"),
    "email_sla": dict(grupo="email_eventos", tipo="bool", default=True,
                      label="Al taller: SLA vencido o por vencer"),
    "email_stock_bajo": dict(grupo="email_eventos", tipo="bool", default=True,
                             label="A los administradores: repuesto bajo el stock mínimo"),
    "email_reingreso": dict(grupo="email_eventos", tipo="bool", default=True,
                            label="Al técnico que lo reparó: reingreso en garantía de la reparación"),
    "email_cliente_retiro": dict(grupo="email_eventos", tipo="bool", default=True,
                                 label="Al cliente: equipo listo para retirar y recordatorios"),
    "email_cliente_encuesta": dict(grupo="email_eventos", tipo="bool", default=True,
                                   label="Al cliente: encuesta de satisfacción al cerrar el ticket"),
    # ── Retiro de equipos ────────────────────────────────────────────────────
    "retiro_estado": dict(grupo="retiro", tipo="choice", default="Reparado",
                          opciones={e.value: e.value for e in models.TicketStatus
                                    if e.name not in ("NUEVO", "ENVIADO", "CERRADO", "CANCELADO")},
                          label="Estado en el que el equipo queda listo para retirar",
                          ayuda="Al pasar a este estado se avisa al cliente y empieza a correr el plazo de guarda."),
    "retiro_dias_guarda": dict(grupo="retiro", tipo="int", default=90, minimo=1,
                               label="Plazo para retirar (días)",
                               ayuda="Desde el aviso. Pasado el plazo, el equipo figura en las alertas del taller."),
    "retiro_recordatorio_dias": dict(grupo="retiro", tipo="int", default=7, minimo=0,
                                     label="Recordarle al cliente cada (días)",
                                     ayuda="0 = sin recordatorios. Se mandan mientras el equipo siga sin retirar y "
                                           "dentro del plazo."),
    "retiro_recordatorio_max": dict(grupo="retiro", tipo="int", default=3, minimo=1, maximo=10,
                                    label="Cantidad máxima de recordatorios de retiro",
                                    ayuda="Además sale uno final, 7 días antes de que venza el plazo (si el plazo es de 7 "
                                          "días o menos, no). Si al cliente no se le puede escribir por mail, en lugar del "
                                          "final se les avisa a los administradores para que lo llamen."),
    "retiro_politica": dict(grupo="retiro", tipo="text",
                            default="Retirá tu equipo dentro de los {dias} días desde que te avisamos que está listo. "
                                    "Pasado ese plazo se aplica la política de guarda del taller.",
                            label="Texto sobre el plazo de retiro",
                            ayuda="Sale en la orden de ingreso, el comprobante y los avisos. {dias} se reemplaza por el plazo."),
    # ── Presupuesto sin respuesta ────────────────────────────────────────────
    # Apagado de fábrica: actualizar el sistema no puede empezar a mandar mails solo.
    "presupuesto_recordatorio_dias": dict(grupo="retiro", tipo="int", default=0, minimo=0,
                                          label="Presupuesto sin respuesta: recordarle al cliente cada (días)",
                                          ayuda="0 = sin recordatorios. Se mandan mientras el presupuesto siga enviado, "
                                                "sin aprobar ni rechazar."),
    "presupuesto_recordatorio_max": dict(grupo="retiro", tipo="int", default=3, minimo=1, maximo=10,
                                         label="Presupuesto sin respuesta: cantidad máxima de recordatorios",
                                         ayuda="Con el último se avisa al técnico asignado y a los administradores, y no "
                                               "se insiste más. Si se vuelve a enviar el presupuesto, la cuenta empieza "
                                               "de nuevo."),
    # ── WhatsApp (link wa.me: el mensaje lo manda la persona, no el sistema) ──
    "whatsapp_activo": dict(grupo="retiro", tipo="bool", default=True,
                            label="Botón para avisar por WhatsApp",
                            ayuda="En las alertas del panel, abre WhatsApp con el mensaje para el cliente ya escrito. "
                                  "No se envía nada solo."),
    "whatsapp_prefijo": dict(grupo="retiro", tipo="str", default="549",
                             label="WhatsApp: código de país",
                             ayuda="Se antepone a los teléfonos cargados sin +. Celulares de Argentina: 549."),
    # ── Encuesta ─────────────────────────────────────────────────────────────
    "encuesta_activa": dict(grupo="retiro", tipo="bool", default=True,
                            label="Encuesta de satisfacción al cerrar",
                            ayuda="El cliente califica la reparación de 1 a 5 desde el seguimiento o su cuenta."),
    # ── Gestión del taller ───────────────────────────────────────────────────
    "garantia_reparacion_dias": dict(grupo="taller", tipo="int", default=90, minimo=0,
                                     label="Garantía de la reparación (días)",
                                     ayuda="Si el mismo equipo (N° de serie) vuelve dentro de este plazo desde que se "
                                           "cerró, el ticket se marca como reingreso en garantía, sube la prioridad y se "
                                           "avisa al técnico que lo reparó. 0 = desactivado."),
    "ubicacion_dias_quieto": dict(grupo="taller", tipo="int", default=7, minimo=1, maximo=365,
                                  label="Avisar equipos que no se mueven hace (días)",
                                  ayuda="En Ubicaciones → Para ordenar se listan los equipos abiertos que siguen en el mismo lugar desde hace más días que esto."),
    "horas_dias_correccion": dict(grupo="taller", tipo="int", default=7, minimo=0, maximo=365,
                                  label="Días para corregir horas",
                                  ayuda="Hasta cuántos días atrás un técnico puede cargar, mover o corregir sus horas. "
                                        "Después solo un administrador. 0 = solo el día de hoy."),
    "checklist_accesorios": dict(grupo="taller", tipo="text",
                                 default="Cargador\nCable\nCaja\nFunda\nBatería\nControl remoto\nTarjeta de memoria\nChip / SIM",
                                 label="Accesorios del checklist de ingreso",
                                 ayuda="Uno por línea. Se tildan al recibir el equipo; lo que no está se escribe en «Otros»."),
    "checklist_controles": dict(grupo="taller", tipo="text", default="",
                                label="Preguntas extra del checklist de ingreso",
                                ayuda="Una por línea, para responder Sí / No / No se sabe (ej. «¿Lee discos?»). "
                                      "Se suman a «¿Enciende?» y «¿Tiene contraseña o patrón?»."),
    "producto_categorias": dict(grupo="taller", tipo="text", default="",
                                label="Categorías de productos sugeridas",
                                ayuda="Una por línea. Aparecen como opciones al cargar un producto."),
    "tarifa_hora": dict(grupo="taller", tipo="int", default=0, minimo=0, moneda=True,
                        label="Costo de la hora de trabajo ($)",
                        ayuda="Para calcular el costo de mano de obra con el tiempo registrado. 0 = no se calcula."),
    "precios_con_iva": dict(grupo="taller", tipo="choice", default="con",
                            opciones={"con": "Con IVA incluido", "sin": "Sin IVA (se suma aparte)"},
                            label="Los precios cargados (repuestos y presupuestos) son",
                            ayuda="Al recibir un pedido, la factura se pasa a este criterio. También lo usan los informes y Power BI. "
                                  "Cambiarlo no convierte los precios ya cargados: hay que corregirlos a mano."),
    "sumar_iva": dict(grupo="taller", tipo="bool", default=False,
                      label="Sumar el IVA al total que ve el cliente",
                      ayuda="Vale si los precios se cargan sin IVA: el presupuesto muestra neto, IVA y total final. Solo si el taller "
                            "es responsable inscripto. Si es monotributista, dejalo apagado y elegí «Con IVA incluido»."),
    "alicuota_iva": dict(grupo="taller", tipo="int", default=21, minimo=0, maximo=50,
                         label="Alícuota de IVA (%)",
                         ayuda="Para pasar precios con IVA a sin IVA y al revés."),
    "cotizacion_fuente": dict(grupo="taller", tipo="choice", default="bcra",
                              opciones={"bcra": "BCRA, automática (necesita internet)", "manual": "Solo carga manual"},
                              label="Cotización del dólar",
                              ayuda="Para ver montos en dólares (Finanzas y Power BI). La del BCRA es el tipo de cambio "
                                    "de referencia que publica cada día hábil; se trae sola una vez por día."),
    # ── SLA ──────────────────────────────────────────────────────────────────
    # ── Internos (no aparecen en el panel) ───────────────────────────────────
    "guia_oculta": dict(grupo="interno", tipo="bool", default=False, oculto=True,
                        label="Guía de primer uso oculta"),
    "guia_impresion_probada": dict(grupo="interno", tipo="bool", default=False, oculto=True,
                                   label="Ya se imprimió una etiqueta o un comprobante"),
    "novedades_avisadas": dict(grupo="interno", tipo="str", default="", oculto=True,
                               label="Última versión de la que se avisó en la campana"),
    "admin_clave_generada": dict(grupo="interno", tipo="bool", default=False, oculto=True,
                                 label="La clave de admin la puso el sistema y nadie entró todavía (nunca la clave)"),
    "copias_estado": dict(grupo="interno", tipo="str", default="", oculto=True,
                          label="Cómo salió la última copia de seguridad (JSON, services/backups.py)"),
    "copia_segunda_carpeta": dict(grupo="interno", tipo="str", default="", oculto=True,
                                  label="Carpeta de la segunda copia de seguridad"),
    "copia_segunda_estado": dict(grupo="interno", tipo="str", default="", oculto=True,
                                 label="Cómo viene la segunda copia (JSON, services/segunda_copia.py)"),
    "setup_terminado": dict(grupo="interno", tipo="bool", default=False, oculto=True,
                            label="Se terminó la configuración inicial"),
    "setup_pospuesto": dict(grupo="interno", tipo="bool", default=False, oculto=True,
                            label="Se dejó la configuración inicial para después"),
    "setup_pasos": dict(grupo="interno", tipo="str", default="", oculto=True,
                        label="Pasos de la configuración inicial ya hechos"),
    "panel_predeterminado": dict(grupo="interno", tipo="str", default="", oculto=True,
                                 label="Disposición del panel de control para quien no armó la suya"),
    "setup_rubros": dict(grupo="interno", tipo="str", default="", oculto=True,
                         label="Rubros elegidos en la configuración inicial"),
    "sla_alertas": dict(grupo="sla", tipo="bool", default=True, label="Avisar SLA vencidos y por vencer"),
    "sla_horas_nuevo": dict(grupo="sla", tipo="int", default=24, minimo=1, maximo=720,
                            label="Plazo para un ticket nuevo (horas)",
                            ayuda="Desde que se carga hasta que alguien lo revisa."),
    "sla_horas_diagnostico": dict(grupo="sla", tipo="int", default=48, minimo=1, maximo=720,
                                  label="Plazo para revisar y diagnosticar (horas)"),
    "sla_dias_reparacion": dict(grupo="sla", tipo="int", default=5, minimo=1, maximo=90,
                                label="Plazo para reparar (días)"),
    "sla_aviso_horas": dict(grupo="sla", tipo="int", default=4, minimo=1,
                            label="Avisar cuando falten menos de (horas)",
                            ayuda="Tiene que ser menor que el plazo más corto (el de un ticket nuevo); "
                                  "si no, todo ticket nace «por vencer»."),
    "sla_intervalo_minutos": dict(grupo="sla", tipo="int", default=15, minimo=1,
                                  label="Cada cuántos minutos se revisan los SLA"),
}

SECRET_PLACEHOLDER = "••••••••"


# ── Cifrado de secretos ──────────────────────────────────────────────────────
def _fernet() -> Fernet:
    key = hashlib.sha256(("gezarma-ajustes:" + config.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def _encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def _decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except (InvalidToken, ValueError):
        return ""   # cifrado con otra SECRET_KEY: hay que volver a cargarlo


# ── Conversión texto ↔ tipo ──────────────────────────────────────────────────
def _parse(d: dict, raw: str):
    t = d["tipo"]
    if t == "bool":
        return str(raw).strip().lower() in ("1", "true", "si", "sí", "on")
    if t == "int":
        try:
            return int(raw)
        except (TypeError, ValueError):
            return d["default"]
    return raw


def _validate(clave: str, value) -> str:
    """Valida un valor recibido de la API y lo devuelve como texto para guardar."""
    d = DEFS[clave]
    t = d["tipo"]
    if t == "bool":
        if not isinstance(value, bool) and str(value).lower() not in ("true", "false", "1", "0"):
            raise ValueError("Debe ser verdadero o falso")
        return "1" if (value is True or str(value).lower() in ("true", "1")) else "0"
    if t == "int":
        try:
            n = int(value)
        except (TypeError, ValueError):
            raise ValueError("Debe ser un número entero")
        if n < d.get("minimo", 0):
            raise ValueError(f"Debe ser al menos {d.get('minimo', 0)}")
        if "maximo" in d and n > d["maximo"]:
            raise ValueError(f"Debe ser como mucho {d['maximo']}")
        return str(n)
    if t == "choice":
        if value not in d["opciones"]:
            raise ValueError(f"Opción inválida. Opciones: {', '.join(d['opciones'])}")
        return value
    value = "" if value is None else str(value).strip()
    if clave == "public_url" and value and not value.startswith(("http://", "https://")):
        raise ValueError("Debe empezar con http:// o https://")
    if clave == "whatsapp_prefijo" and not re.fullmatch(r"[0-9]{1,5}", value):
        raise ValueError("Tienen que ser entre 1 y 5 números, sin + ni espacios")
    return value.rstrip("/") if clave == "public_url" else value


# ── API para el resto del código ─────────────────────────────────────────────
def politica_con_fecha(db: Session) -> str:
    """La política de retiro donde ya se lee «hasta el dd/mm»: la de fábrica diría el plazo dos veces.
    La que escribió el taller va entera."""
    if (get(db, "retiro_politica") or "") == DEFS["retiro_politica"]["default"]:
        return "Pasado ese plazo se aplica la política de guarda del taller."
    return politica_retiro(db)


def politica_retiro(db: Session) -> str:
    texto = get(db, "retiro_politica") or ""
    return texto.replace("{dias}", str(get(db, "retiro_dias_guarda")))


# Caché de los valores guardados: get() se llama muchas veces por request (en
# listados, una o más veces por ticket). Se recarga entera cada pocos segundos
# (por si otro proceso cambió algo) y se vacía al guardar un ajuste.
_CACHE_SEGUNDOS = 5
_cache = {"hasta": 0.0, "valores": {}}


def invalidar_cache() -> None:
    _cache["hasta"] = 0.0


def _guardados(db: Session) -> dict:
    import time
    ahora = time.monotonic()
    if ahora >= _cache["hasta"]:
        _cache["valores"] = {r.clave: r.valor for r in db.query(models.ConfigSistema).all()}
        _cache["hasta"] = ahora + _CACHE_SEGUNDOS
    return _cache["valores"]


def get(db: Session, clave: str):
    d = DEFS[clave]
    valor = _guardados(db).get(clave)
    if valor is None:
        return d["default"]
    if d["tipo"] == "secret":
        return _decrypt(valor) if valor else ""
    return _parse(d, valor)


def set(db: Session, clave: str, value) -> None:
    if clave not in DEFS:
        raise KeyError(clave)
    d = DEFS[clave]
    if d["tipo"] == "secret":
        if value == SECRET_PLACEHOLDER:      # sin cambios desde el formulario
            return
        stored = _encrypt(str(value)) if value else ""
    else:
        stored = _validate(clave, value)
    row = db.query(models.ConfigSistema).filter_by(clave=clave).first()
    if row:
        row.valor = stored
    else:
        db.add(models.ConfigSistema(clave=clave, valor=stored))
    invalidar_cache()


def listado(db: Session) -> list:
    """Todos los ajustes para el panel (los secretos solo indican si están cargados)."""
    out = []
    for clave, d in DEFS.items():
        if d.get("oculto"):
            continue
        valor = get(db, clave)
        item = {"clave": clave, "grupo": d["grupo"], "tipo": d["tipo"], "label": d["label"],
                "ayuda": d.get("ayuda", ""), "default": d["default"]}
        if d["tipo"] == "choice":
            item["opciones"] = d["opciones"]
        if d["tipo"] == "secret":
            item["valor"] = SECRET_PLACEHOLDER if valor else ""
            item["cargado"] = bool(valor)
        else:
            item["valor"] = valor
        out.append(item)
    return out


# URL con la que se está accediendo al sistema en el request actual (la fija un
# middleware en main.py). Sirve de último recurso para QR y links de los mails.
request_base_url: contextvars.ContextVar = contextvars.ContextVar("request_base_url", default="")


def _alcance(url: str) -> str:
    """Desde dónde abre esa dirección: "esta_pc", "red" (la del taller) o "publica"."""
    host = (urlsplit(url).hostname or "").lower()
    try:
        ip = ipaddress.ip_address(host)
        return "esta_pc" if ip.is_loopback or ip.is_unspecified else "publica" if ip.is_global else "red"
    except ValueError:
        if host == "localhost" or host.endswith(".localhost"):
            return "esta_pc"
        return "red" if "." not in host or host.endswith(".local") else "publica"


def direccion_clientes(db: Session, request=None) -> str | None:
    """La dirección para los links que recibe un cliente, o None si no le va a abrir.

    La cargada a mano vale siempre, salvo localhost: el taller sabrá por qué puso esa. La
    deducida de cómo se entró al sistema, solo si es pública: con la de la red del taller, el
    QR llevaría al cliente a ningún lado."""
    cargada = get(db, "public_url") or config.PUBLIC_URL
    if cargada:
        return None if _alcance(cargada) == "esta_pc" else cargada.rstrip("/")
    deducida = str(request.base_url) if request is not None else request_base_url.get()
    return deducida.rstrip("/") if deducida and _alcance(deducida) == "publica" else None


def aviso_direccion(db: Session, request=None) -> str | None:
    """Lo que hay que saber en Ajustes si los links de los clientes no funcionan."""
    direccion = direccion_clientes(db, request)
    if direccion is None:
        return "Los links que reciben tus clientes no van a abrir: falta la dirección pública. Mientras tanto, los papeles y los mails salen sin QR ni links."
    if _alcance(direccion) == "red":
        return "Con esta dirección, los links que reciben tus clientes solo abren dentro de tu red."
    return None


def aviso_iva(db: Session) -> str | None:
    """El cliente aprueba un total sin IVA y ningún papel se lo aclara. No recomienda prenderlo sin más."""
    if get(db, "precios_con_iva") == "con" or get(db, "sumar_iva"):
        return None
    return ("Los presupuestos salen sin IVA y el papel no lo aclara. Si el taller es responsable inscripto, prendé «Sumar el IVA "
            "al total que ve el cliente». Si es monotributista, elegí «Con IVA incluido».")


def public_url(db: Session, request=None) -> str:
    """URL base para los links del propio taller (para los del cliente, direccion_clientes): ajuste del panel → PUBLIC_URL del entorno →
    la dirección con la que se accede al sistema."""
    url = get(db, "public_url") or config.PUBLIC_URL
    if not url and request is not None:
        url = str(request.base_url)
    if not url:
        url = request_base_url.get()
    return (url or "http://localhost:8000").rstrip("/")


def direccion_taller(db: Session, request=None) -> str:
    """La de public_url, para lo que se abre con otro aparato: el QR de la etiqueta y los mails al
    taller. GEZARMA.bat abre localhost, y en un celular eso es el propio celular."""
    url = public_url(db, request)
    if _alcance(url) != "esta_pc":
        return url
    return ventana.direccion_en_la_red(urlsplit(url).port or 80) or url
