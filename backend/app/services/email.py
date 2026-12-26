"""
email.py — Notificaciones por email.

Cómo funciona:
- Cada evento (cambio de estado, presupuesto, asignación, stock bajo, SLA)
  llama a una función de este módulo dentro del request. Esa función solo
  *programa* el envío: lo guarda en la sesión de base de datos.
- Cuando la transacción se confirma (commit), los envíos programados pasan a
  un hilo aparte: el request no espera al servidor SMTP. Si la transacción se
  revierte, los mails se descartan (no sale un aviso de algo que no pasó).
- La configuración SMTP sale del .env o del panel, según el ajuste smtp_origen.
"""
import logging
import smtplib
import socket
import ssl
import threading
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import event
from sqlalchemy.orm import Session

from .. import ajustes, config, database, idiomas, models
from ..timeutils import utcnow
from . import importes

log = logging.getLogger("uvicorn.error")

_env = Environment(
    loader=FileSystemLoader(str(Path(__file__).resolve().parent.parent / "templates" / "email")),
    autoescape=select_autoescape(["html"]),
)

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="email")
_futuros = []
_lock = threading.Lock()
estado = {"ultimo_ok": None, "ultimo_error": None, "ultimo_error_fecha": None}


class ErrorEmail(Exception):
    pass


# ── Configuración SMTP ───────────────────────────────────────────────────────
def smtp_config(db: Session) -> dict:
    if ajustes.get(db, "smtp_origen") == "panel":
        return {"host": ajustes.get(db, "smtp_host"), "port": ajustes.get(db, "smtp_port"),
                "seguridad": ajustes.get(db, "smtp_seguridad"), "usuario": ajustes.get(db, "smtp_usuario"),
                "password": ajustes.get(db, "smtp_password"), "remitente": ajustes.get(db, "smtp_remitente")}
    return {"host": config.SMTP_HOST, "port": config.SMTP_PORT, "seguridad": config.SMTP_SECURITY,
            "usuario": config.SMTP_USER, "password": config.SMTP_PASSWORD, "remitente": config.SMTP_FROM}


def evento_activo(db: Session, clave: str) -> bool:
    return bool(ajustes.get(db, "email_activo") and ajustes.get(db, clave))


def _direccion(cfg: dict) -> tuple[str, str]:
    """(nombre, dirección) de quien manda; la dirección, vacía si no hay una que sirva."""
    nombre, direccion = parseaddr(cfg.get("remitente") or "")
    direccion = direccion or cfg.get("usuario") or ""
    return nombre, direccion if "@" in direccion else ""


def _remitente(cfg: dict, empresa: str) -> str:
    nombre, direccion = _direccion(cfg)
    if not direccion:
        raise ErrorEmail("Falta la dirección del remitente: completá «Remitente» o un usuario SMTP que sea un email.")
    return formataddr((nombre or empresa, direccion))


def _enviar_smtp(cfg: dict, msg: EmailMessage) -> None:
    if not cfg.get("host"):
        raise ErrorEmail("No hay servidor SMTP configurado.")
    try:
        port = int(cfg.get("port") or 587)
        ctx = ssl.create_default_context()
        if cfg.get("seguridad") == "ssl":
            server = smtplib.SMTP_SSL(cfg["host"], port, timeout=20, context=ctx)
        else:
            server = smtplib.SMTP(cfg["host"], port, timeout=20)
        with server:
            if cfg.get("seguridad") == "starttls":
                server.starttls(context=ctx)
            if cfg.get("usuario"):
                server.login(cfg["usuario"], cfg.get("password") or "")
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise ErrorEmail("El servidor SMTP rechazó el usuario o la contraseña.")
    except smtplib.SMTPNotSupportedError:
        raise ErrorEmail("El servidor no soporta STARTTLS: probá con otra opción de «Seguridad».")
    except (ssl.SSLError, smtplib.SMTPServerDisconnected) as e:
        raise ErrorEmail(f"Error de conexión segura ({e}). Revisá el puerto y la opción de «Seguridad».")
    except ConnectionRefusedError:
        raise ErrorEmail(f"No se pudo conectar a {cfg['host']}:{cfg.get('port')}: el servidor rechazó la conexión. "
                         "Revisá el servidor y el puerto.")
    except socket.gaierror:
        raise ErrorEmail(f"No se encontró el servidor «{cfg['host']}». Revisá que el nombre esté bien escrito.")
    except (socket.timeout, TimeoutError):
        raise ErrorEmail(f"El servidor {cfg['host']}:{cfg.get('port')} no respondió. Revisá el puerto y que no lo "
                         "bloquee un firewall.")
    except smtplib.SMTPRecipientsRefused:
        raise ErrorEmail("El servidor rechazó el destinatario.")
    except (OSError, smtplib.SMTPException) as e:
        raise ErrorEmail(f"No se pudo enviar: {e}")


def enviar(db: Session, para: list, asunto: str, titulo: str, parrafos: list,
           boton: tuple = None, adjuntos: list = None, idioma: str = None, para_cliente: bool = False) -> bool:
    """Arma y envía un mail ya mismo (bloquea). Lanza ErrorEmail si falla; False si no hay a quién.

    Los textos se escriben en español y se traducen al idioma del destinatario
    (por defecto, el del taller)."""
    para = [p for p in dict.fromkeys(para) if p and "@" in p]
    if not para:
        return False
    cfg = smtp_config(db)
    empresa = ajustes.get(db, "empresa_nombre") or "GEZARMA"
    idioma = idioma or idiomas.de_usuario(db, None)
    t = lambda x: idiomas.tr(x, idioma)
    asunto, titulo, parrafos = t(asunto), t(titulo), [t(x) for x in parrafos]
    ctx = {"empresa": empresa, "titulo": titulo, "parrafos": parrafos, "idioma": idioma,
           # Al pie del mail al cliente, cómo comunicarse; en los internos no va (None)
           "contacto": [l.strip() for l in (ajustes.get(db, "empresa_datos") or "").splitlines() if l.strip()] if para_cliente else None,
           "boton_texto": t(boton[0]) if boton else None, "boton_url": boton[1] if boton else None}
    msg = EmailMessage()
    msg["Subject"] = asunto
    msg["From"] = _remitente(cfg, empresa)
    msg["To"] = ", ".join(para)
    msg["Date"] = formatdate()
    msg["Message-ID"] = make_msgid(domain=parseaddr(msg["From"])[1].rpartition("@")[2])
    msg["Auto-Submitted"] = "auto-generated"        # que no le conteste un «estoy de vacaciones»
    texto = _env.get_template("mensaje.txt").render(**ctx)
    msg.set_content("\n".join(t(linea) for linea in texto.split("\n")))
    msg.add_alternative(idiomas.traducir_html(_env.get_template("mensaje.html").render(**ctx), idioma), subtype="html")
    for nombre, contenido, mime in adjuntos or []:
        tipo, subtipo = mime.split("/", 1)
        msg.add_attachment(contenido, maintype=tipo, subtype=subtipo, filename=nombre)
    _enviar_smtp(cfg, msg)
    estado["ultimo_ok"] = utcnow()
    return True


# ── Envío diferido: después del commit, en otro hilo ─────────────────────────
def programar(db: Session, trabajo, evento_id: int = None) -> None:
    """trabajo(db) se ejecuta en otro hilo, con su propia sesión, después del commit. Con `evento_id` (el de
    avisos_cliente.en_cola) queda anotado en el ticket si salió: trabajo devuelve lo que devolvió enviar()."""
    # Asegura una transacción abierta: así un rollback siempre descarta lo programado
    # (sin transacción, rollback() no hace nada y el próximo commit lo enviaría).
    db.connection()
    db.info.setdefault("emails_pendientes", []).append((trabajo, evento_id))


def _para_el_registro(e: Exception) -> str:
    """Tipo de falla y código. La respuesta del servidor no: puede traer la dirección del cliente."""
    if not isinstance(e, ErrorEmail):
        return type(e).__name__
    causa = e.__cause__ or e.__context__
    if causa is None:
        return "falta configurar el servidor de mail"
    codigo = getattr(causa, "smtp_code", None)
    if isinstance(causa, smtplib.SMTPRecipientsRefused):
        codigo = next((c for c, _ in causa.recipients.values()), None)
    return f"{type(causa).__name__}{f' {codigo}' if codigo else ''}"


def _ejecutar(trabajo, evento_id: int = None) -> None:
    from . import avisos_cliente
    db, falla, salio = database.SessionLocal(), None, False
    try:
        salio = trabajo(db)
    except Exception as e:  # el mail nunca rompe nada: se registra y se sigue
        falla = _para_el_registro(e)
        estado["ultimo_error"] = str(e)
        estado["ultimo_error_fecha"] = utcnow()
        if isinstance(e, ErrorEmail):
            log.warning("No se pudo enviar un email: %s", falla)
        else:                # un error nuestro (una plantilla, un dato que falta): con archivo y línea
            log.warning("No se pudo enviar un email", exc_info=True)
    finally:
        db.close()
    if evento_id:
        avisos_cliente.resultado(evento_id, bool(salio), falla)


@event.listens_for(database.SessionLocal, "after_commit")
def _despachar(session) -> None:
    pendientes = session.info.pop("emails_pendientes", [])
    with _lock:
        for trabajo, evento_id in pendientes:
            _futuros.append(_executor.submit(_ejecutar, trabajo, evento_id))


@event.listens_for(database.SessionLocal, "after_soft_rollback")
def _descartar(session, previous_transaction) -> None:
    # after_soft_rollback se dispara en todo rollback(), haya o no transacción activa
    session.info.pop("emails_pendientes", None)


def esperar_envios(timeout: float = 15) -> None:
    """Espera a que terminen los envíos en curso (para tests)."""
    with _lock:
        futuros, _futuros[:] = list(_futuros), []
    for f in futuros:
        f.result(timeout=timeout)


# ── Eventos ──────────────────────────────────────────────────────────────────
def _mail_usuario(u) -> str:
    return u.email if u is not None and u.activo and u.email else ""


def por_que_no(db: Session, u: models.Usuario, *eventos: str) -> str | None:
    """Por qué a esa persona no le va a salir ninguno de esos mails; None si le sale."""
    if not u.activo:
        return "Tiene la cuenta deshabilitada"
    if not u.email:
        return "No tiene mail"
    if not ajustes.get(db, "email_activo"):
        return "Los mails están apagados"
    if not any(ajustes.get(db, e) for e in eventos):
        return "Ese aviso por mail está apagado"
    cfg = smtp_config(db)
    return None if cfg.get("host") and _direccion(cfg)[1] else "Falta configurar el servidor de mail"


def _etiqueta_estado(db, valor) -> str:
    cfg = db.query(models.TicketStatusConfig).filter_by(valor=valor).first()
    return cfg.etiqueta if cfg else valor


def _pdf(db, ticket, tipo, base, idioma=None):
    from . import documentos
    return (documentos.nombre_archivo(tipo, ticket, "pdf"),
            documentos.generar_pdf(db, ticket, tipo, base, idioma), "application/pdf")


def _enviar_al_cliente(s: Session, t: models.Ticket, novedad: str, titulo: str, parrafos: list,
                       boton: tuple = None, adjuntos: list = None) -> bool:
    """El asunto empieza por la novedad («Listo para retirar: Notebook Dell (RMA-…)»): en el celular se corta."""
    from .ticket_service import serie_para_mostrar
    idioma = idiomas.de_usuario(s, t.cliente)
    novedad = idiomas.tr(novedad, idioma)
    asunto = f"{novedad}{'' if novedad.endswith('?') else ':'} " + (f"{t.producto} ({t.numero_rma})" if t.producto else t.numero_rma)
    serie = serie_para_mostrar(t)
    if serie:     # después de nombrar el equipo: quien dejó varios iguales sabe de cuál se trata
        parrafos = [parrafos[0], f"N° de serie: {serie}", *parrafos[1:]]
    return enviar(s, [_mail_usuario(t.cliente)], asunto, titulo, [f"Hola {t.cliente.nombre},"] + parrafos, boton, adjuntos,
           idioma=idioma, para_cliente=True)


def _boton_seguimiento(s: Session, base: str | None, t: models.Ticket, texto: str = "Ver el seguimiento", ancla: str = ""):
    """El botón, o None si ese link al cliente no le va a abrir."""
    from . import documentos
    url = documentos.link_seguimiento(s, base, t)
    return (texto, url + ancla) if url else None


def _como_responder(base: str | None, t: models.Ticket) -> tuple[str, tuple | None]:
    """(qué se le pide, botón) para el presupuesto. Quien no tiene clave, o a quien el sistema no
    le abre, le contesta al taller."""
    if base and t.cliente.password_hash:
        return ("Ingresá al sistema para aprobarlo o rechazarlo. Hasta que lo apruebes no avanzamos con la reparación.",
                ("Ver y aprobar", f"{base}/#ticket={t.id}"))
    return "Contestale al taller si lo aprobás o no. Hasta que lo apruebes no avanzamos con la reparación.", None


def _adjuntar(db, ticket, tipo, base, idioma=None) -> list:
    """[el PDF], o [] si no se piden adjuntos o no se pudo armar: el mail sale igual, sin él."""
    if not ajustes.get(db, "email_adjuntar_pdf"):
        return []
    try:
        return [_pdf(db, ticket, tipo, base, idioma)]
    except Exception:
        log.warning("No se pudo adjuntar el %s; el mail sale sin él", tipo, exc_info=True)
        return []


def _programar_aviso(db: Session, t: models.Ticket, de_que: str, trabajo, recordatorio: bool = False) -> None:
    """El mail de retiro o de presupuesto, con lo que pasó anotado en el ticket."""
    from . import avisos_cliente
    evento_id = avisos_cliente.en_cola(db, t, de_que, recordatorio)
    if evento_id:
        programar(db, trabajo, evento_id)


def cliente_cambio_estado(db: Session, ticket: models.Ticket) -> None:
    if not ticket.cliente or ticket.cliente.rol != models.UserRole.CLIENTE:
        return
    from . import retiro
    if ticket.estado == retiro.estado_retiro(db) and evento_activo(db, "email_cliente_retiro"):
        cliente_retiro(db, ticket)   # en lugar del aviso genérico de cambio de estado
        return
    from . import encuestas
    base = ajustes.direccion_clientes(db)
    # Sin un link que abra no hay cómo calificar: sale el aviso de cierre común
    encuesta = (encuestas.pendiente(db, ticket) and evento_activo(db, "email_cliente_encuesta")
                and _boton_seguimiento(db, base, ticket) is not None)
    if not encuesta and not evento_activo(db, "email_cliente_estado"):
        return
    ticket_id = ticket.id

    def trabajo(s):
        t = s.get(models.Ticket, ticket_id)
        etiqueta = _etiqueta_estado(s, t.estado)
        idioma = idiomas.de_usuario(s, t.cliente)
        if encuesta:
            return _enviar_al_cliente(s, t, "¿Cómo te fue con la reparación?", "¿Cómo te fue?",
                   [f"Cerramos el ticket de tu {t.producto} (RMA {t.numero_rma}). ¡Gracias por confiar en nosotros!",
                    "¿Nos contás cómo te fue? Calificar la reparación lleva un minuto y nos ayuda a mejorar."],
                   _boton_seguimiento(s, base, t, "Calificar la reparación", "#encuesta"))
        m = retiro.mensaje(s, t)
        if m["sin_reparar"]:
            return _enviar_al_cliente(s, t, m["titulo"], m["titulo"],
                   [f"Es por tu equipo {t.producto} (RMA {t.numero_rma}).", m["texto"]],
                   _boton_seguimiento(s, base, t))
        from . import frases_estado
        frase = frases_estado.frase(s, t)
        parrafos = [f"Es por tu equipo {t.producto} (RMA {t.numero_rma}).", frase[0]] if frase else \
            [f"Tu equipo {t.producto} (RMA {t.numero_rma}) cambió de estado: ahora está «{etiqueta}»."]
        adjuntos = []
        if t.estado == models.TicketStatus.ENVIADO:
            if t.empresa_transporte and t.tracking_number:
                parrafos.append(f"Lo despachamos por {t.empresa_transporte}, con N° de seguimiento {t.tracking_number}.")
            elif t.empresa_transporte:
                parrafos.append(f"Lo despachamos por {t.empresa_transporte}.")
            elif t.tracking_number:
                parrafos.append(f"Lo despachamos con N° de seguimiento {t.tracking_number}.")
            adjuntos = _adjuntar(s, t, "remito", base, idioma)
            if adjuntos:
                parrafos.append("Te adjuntamos el remito de entrega.")
        parrafos += (frase or [])[1:]
        return _enviar_al_cliente(s, t, etiqueta, f"Tu equipo está «{etiqueta}»",
                                  parrafos, _boton_seguimiento(s, base, t), adjuntos)
    if ticket.estado == retiro.estado_retiro(db):       # con el de retiro apagado, este es el que le avisa
        _programar_aviso(db, ticket, "retiro", trabajo)
    else:
        programar(db, trabajo)


def cliente_retiro(db: Session, ticket: models.Ticket, recordatorio: bool = False, ultimo: bool = False) -> None:
    """Equipo listo para retirar (o recordatorio, o el último), con el plazo de guarda."""
    if not evento_activo(db, "email_cliente_retiro"):
        return
    if not ticket.cliente or ticket.cliente.rol != models.UserRole.CLIENTE:
        return
    ticket_id, base = ticket.id, ajustes.direccion_clientes(db)

    def trabajo(s):
        t = s.get(models.Ticket, ticket_id)
        from . import retiro
        from ..timeutils import utc_to_local
        v = retiro.vence(s, t)
        hasta = utc_to_local(v).strftime("%d/%m/%Y") if v else ""
        parrafos = []
        m = retiro.mensaje(s, t)
        if m["sin_reparar"]:
            desde = utc_to_local(t.fecha_listo).strftime("%d/%m/%Y")
            parrafos += [f"Te recordamos que tu equipo {t.producto} (RMA {t.numero_rma}) te espera desde el {desde}."
                         if recordatorio else f"Es por tu equipo {t.producto} (RMA {t.numero_rma}).", m["texto"]]
        elif recordatorio:
            parrafos.append(f"Te recordamos que tu equipo {t.producto} (RMA {t.numero_rma}) está listo para retirar "
                            f"desde el {utc_to_local(t.fecha_listo).strftime('%d/%m/%Y')}.")
        else:
            parrafos.append(f"¡Tu equipo {t.producto} (RMA {t.numero_rma}) está listo para retirar!")
        if ultimo:
            parrafos.append("Es el último recordatorio que te mandamos.")
        if hasta:
            parrafos.append(f"Podés retirarlo hasta el {hasta}. {ajustes.politica_con_fecha(s)}")
        parrafos.append("Traé el comprobante de ingreso o tu N° de RMA.")
        if m["sin_reparar"]:
            novedad = titulo = m["titulo"]
        elif recordatorio:
            novedad = titulo = "Tu equipo te espera"
        else:
            novedad, titulo = m["titulo"], "Tu equipo está listo para retirar"
        return _enviar_al_cliente(s, t, novedad, titulo, parrafos, _boton_seguimiento(s, base, t))
    _programar_aviso(db, ticket, "retiro", trabajo, recordatorio)


def cliente_presupuesto(db: Session, ticket: models.Ticket) -> None:
    if not evento_activo(db, "email_cliente_presupuesto"):
        return
    if not ticket.cliente or ticket.cliente.rol != models.UserRole.CLIENTE:
        return
    ticket_id, base = ticket.id, ajustes.direccion_clientes(db)

    def trabajo(s):
        t = s.get(models.Ticket, ticket_id)
        from . import documentos
        total = importes.del_presupuesto(s, t.presupuesto).final
        pedido, boton = _como_responder(base, t)
        parrafos = [f"Ya tenemos el presupuesto para tu equipo {t.producto} (RMA {t.numero_rma}): "
                    f"{documentos._pesos(total)}.",
                    pedido]
        idioma = idiomas.de_usuario(s, t.cliente)
        adjuntos = _adjuntar(s, t, "presupuesto", base, idioma)
        if adjuntos:
            parrafos.append("Te adjuntamos el presupuesto en PDF.")
        return _enviar_al_cliente(s, t, "Presupuesto para aprobar", "Presupuesto listo para aprobar",
                                  parrafos, boton, adjuntos)
    _programar_aviso(db, ticket, "presupuesto", trabajo)


def cliente_presupuesto_recordatorio(db: Session, ticket: models.Ticket) -> None:
    """El presupuesto sigue enviado y el cliente todavía no lo aprobó ni lo rechazó."""
    if not evento_activo(db, "email_cliente_presupuesto"):
        return
    if not ticket.cliente or ticket.cliente.rol != models.UserRole.CLIENTE:
        return
    ticket_id, base = ticket.id, ajustes.direccion_clientes(db)

    def trabajo(s):
        t = s.get(models.Ticket, ticket_id)
        if not t.presupuesto or t.presupuesto.estado != models.PresupuestoEstado.ENVIADO:
            return False   # lo respondió justo antes de que saliera el mail
        from . import documentos
        pedido, boton = _como_responder(base, t)
        return _enviar_al_cliente(s, t, "Tu presupuesto espera respuesta", "Tu presupuesto espera respuesta",
               [f"Te recordamos que el presupuesto para tu equipo {t.producto} (RMA {t.numero_rma}) sigue sin "
                f"respuesta. El total es {documentos._pesos(importes.del_presupuesto(s, t.presupuesto).final)}.",
                pedido], boton)
    _programar_aviso(db, ticket, "presupuesto", trabajo, recordatorio=True)


def tecnico_asignado(db: Session, ticket: models.Ticket, tecnico_id: int, asignado_por: str) -> None:
    if not evento_activo(db, "email_tecnico_asignacion") or not tecnico_id:
        return
    ticket_id, base = ticket.id, ajustes.direccion_taller(db)

    def trabajo(s):
        t = s.get(models.Ticket, ticket_id)
        tec = s.get(models.Usuario, tecnico_id)
        enviar(s, [_mail_usuario(tec)], f"Te asignaron el {t.numero_rma}", "Nuevo ticket asignado",
               [f"Hola {tec.nombre},",
                f"{asignado_por} te asignó el ticket {t.numero_rma}: {t.producto} (SN {t.numero_serie}).",
                f"Falla informada: {t.descripcion}"],
               ("Abrir el ticket", f"{base}/#ticket={t.id}"), idioma=idiomas.de_usuario(s, tec))
    programar(db, trabajo)


def reingreso(db: Session, ticket: models.Ticket, anterior: models.Ticket) -> None:
    """Al técnico que reparó el equipo: volvió dentro de la garantía de la reparación."""
    if not evento_activo(db, "email_reingreso"):
        return
    ticket_id, anterior_id, base = ticket.id, anterior.id, ajustes.direccion_taller(db)

    def trabajo(s):
        t, prev = s.get(models.Ticket, ticket_id), s.get(models.Ticket, anterior_id)
        tec = prev.tecnico
        enviar(s, [_mail_usuario(tec)], f"Reingreso en garantía: {t.numero_rma}", "Volvió un equipo que reparaste",
               [f"Hola {tec.nombre},",
                f"El {t.producto} (SN {t.numero_serie}) que reparaste en {prev.numero_rma} volvió dentro de la "
                f"garantía de la reparación. Nuevo ticket: {t.numero_rma}.",
                f"Falla informada: {t.descripcion}",
                f"Diagnóstico anterior: {prev.diagnostico or 'sin diagnóstico cargado'}"],
               ("Abrir el ticket", f"{base}/#ticket={t.id}"), idioma=idiomas.de_usuario(s, tec))
    programar(db, trabajo)


def stock_bajo(db: Session, repuesto, destinatarios, titulo: str, mensaje: str) -> None:
    if not evento_activo(db, "email_stock_bajo"):
        return
    mails, base = [_mail_usuario(u) for u in destinatarios], ajustes.direccion_taller(db)

    def trabajo(s):
        enviar(s, mails, titulo, titulo, [mensaje], ("Abrir el sistema", base))
    programar(db, trabajo)


def sla(db: Session, destinatarios, titulo: str, lineas: list) -> None:
    if not evento_activo(db, "email_sla"):
        return
    mails, base = [_mail_usuario(u) for u in destinatarios], ajustes.direccion_taller(db)

    def trabajo(s):
        enviar(s, mails, titulo, titulo, lineas, ("Abrir el sistema", base))
    programar(db, trabajo)
