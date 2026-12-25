"""Los mails al cliente, enteros y en su idioma: se arma cada uno en los cuatro y se busca lo que quedó en español."""
import re
import uuid
from datetime import timedelta

import pytest

from backend.app import database, models
from backend.app.services import email, retiro
from backend.app.timeutils import utcnow
from test_email import smtp  # noqa: F401 — servidor SMTP de prueba

E, P = models.TicketStatus, models.PresupuestoEstado
# Lo que no se traduce porque lo escribió alguien (o es una sigla). Palabras inventadas: no se confunden con el español
PRODUCTO, NOMBRE, TRANSPORTE = "Xaqueta Zurk", "Wolram Quiz", "Truvex"
DATOS = {"xaqueta", "zurk", "wolram", "quiz", "truvex", "gezarma", "taller", "rma", "pdf", "ser", "guia"}
# Palabras que se escriben igual en los dos idiomas
IGUALES = {"en": {"total", "ticket"},
           "pt-BR": {"para", "por", "está", "que", "total", "sistema", "ver", "nos", "desde", "espera", "minuto", "diagnóstico",
                     "oficial", "cliente", "entrega", "enviado", "cancelado", "reparado", "guarda", "política", "aplica", "retirá", "último", "pedido",
                     "registramos", "estamos", "nada", "gasto", "este"}}   # retirá-lo
# En España no se dice así («ingreso» sí: «Comprobante de ingreso»), y el voseo tampoco va
NO_EN_ESPANIA = re.compile(r"\b(retir\w*|mails?|ingresá|podés|traé|tenés|querés|contestale|comunicate|contás|vos)\b", re.I)


def _palabras(texto):
    return set(re.findall(r"[^\W\d_]{3,}", re.sub(r"https?://\S+", " ", texto).lower()))


def _texto(m):
    """Todo lo que se lee: asunto, texto y HTML."""
    html = m.get_body(("html",)).get_content()
    html = re.sub(r"<(style|head)\b.*?</\1>", " ", html, flags=re.S)
    return "\n".join([m["Subject"], m.get_body(("plain",)).get_content(), re.sub(r"<[^>]+>", " ", html)])


def _casos():
    """{nombre: (cambios en el ticket, estado del presupuesto o None, con clave, función, argumentos)}"""
    casos = {f"estado {e.value}": ({"estado": e.value}, None, True, "cliente_cambio_estado", {}) for e in E}
    listo = {"estado": E.REPARADO.value, "fecha_listo": utcnow() - timedelta(days=3)}
    enviado = {"estado": E.ENVIADO.value}
    casos |= {
        "despacho con todo": ({**enviado, "empresa_transporte": TRANSPORTE, "tracking_number": "77"}, None, True, "cliente_cambio_estado", {}),
        "despacho sin guía": ({**enviado, "empresa_transporte": TRANSPORTE}, None, True, "cliente_cambio_estado", {}),
        "despacho sin transporte": ({**enviado, "tracking_number": "77"}, None, True, "cliente_cambio_estado", {}),
        "encuesta": ({"estado": E.CERRADO.value, "fecha_cierre": utcnow()}, None, True, "cliente_cambio_estado", {}),
        "retiro": (listo, None, True, "cliente_retiro", {}),
        "retiro, recordatorio": (listo, None, True, "cliente_retiro", {"recordatorio": True}),
        "retiro, último recordatorio": (listo, None, True, "cliente_retiro", {"recordatorio": True, "ultimo": True}),
        "sin reparar": (listo, P.RECHAZADO, True, "cliente_retiro", {}),
        "sin reparar, recordatorio": (listo, P.RECHAZADO, True, "cliente_retiro", {"recordatorio": True}),
        "sin reparar, aviso común": (listo, P.RECHAZADO, True, "cliente_cambio_estado", {}),
        "presupuesto": ({}, P.ENVIADO, True, "cliente_presupuesto", {}),
        "presupuesto, sin clave": ({}, P.ENVIADO, False, "cliente_presupuesto", {}),
        "presupuesto, recordatorio": ({}, P.ENVIADO, True, "cliente_presupuesto_recordatorio", {}),
        "presupuesto, recordatorio sin clave": ({}, P.ENVIADO, False, "cliente_presupuesto_recordatorio", {}),
    }
    return casos


@pytest.fixture
def mandar(client, admin, smtp):  # noqa: F811
    """mandar(idioma) → {caso: mail}, armados con las mismas funciones que usa el sistema."""
    def todos(idioma):
        salida = {}
        for caso, (cambios, presupuesto, con_clave, funcion, extra) in _casos().items():
            n = f"mi_{uuid.uuid4().hex[:8]}"
            comun = caso.startswith("estado") or caso == "sin reparar, aviso común"      # el aviso de cambio de estado, no el propio
            client.put("/config/ajustes", headers=admin, json={"email_cliente_retiro": not comun, "email_cliente_encuesta": not comun})
            with database.SessionLocal() as db:
                u = models.Usuario(username=n, nombre=NOMBRE, email=f"{n}@test.com", idioma=idioma, rol=models.UserRole.CLIENTE.value,
                                   password_hash="x" if con_clave else None)
                db.add(u)
                db.flush()
                t = models.Ticket(numero_rma=f"RMA-{n}", usuario_id=u.id, producto=PRODUCTO, numero_serie="SER-1",
                                  fecha_compra=utcnow(), descripcion="x", **{"estado": E.DIAGNOSTICO.value, **cambios})
                db.add(t)
                db.flush()
                if presupuesto:
                    db.add(models.Presupuesto(ticket_id=t.id, estado=presupuesto))
                    db.flush()
                    db.refresh(t)
                getattr(email, funcion)(db, t, **extra)
                db.commit()
            email.esperar_envios()
            [salida[caso]] = smtp.para(f"{n}@test.com")
        return salida
    yield todos
    client.put("/config/ajustes", headers=admin, json={"email_cliente_retiro": True, "email_cliente_encuesta": True})


def test_se_prueban_todos_los_mails_al_cliente():
    assert {c[3] for c in _casos().values()} == {n for n in vars(email) if n.startswith("cliente_")}


@pytest.mark.parametrize("idioma", ["en", "pt-BR"])
def test_no_queda_nada_en_espaniol(mandar, idioma):
    original, traducido = mandar("es-AR"), mandar(idioma)
    quedo = {}
    for caso, m in traducido.items():
        sobran = (_palabras(_texto(m)) & _palabras(_texto(original[caso]))) - DATOS - IGUALES[idioma]
        if sobran:
            quedo[caso] = (m["Subject"], sorted(sobran))
    assert not quedo, "\n" + "\n".join(f"{c}: {q}" for c, q in quedo.items())


def test_en_espania_no_se_dice_retirar_ni_mail(mandar):
    quedo = {caso: sorted(set(NO_EN_ESPANIA.findall(_texto(m)))) for caso, m in mandar("es-ES").items()}
    assert not any(quedo.values()), "\n" + "\n".join(f"{c}: {q}" for c, q in quedo.items() if q)
    assert not NO_EN_ESPANIA.search("Comprobante de ingreso")


def test_el_asunto_dice_primero_la_novedad(mandar):
    asuntos = {}
    for caso, m in mandar("es-AR").items():
        novedad, resto = m["Subject"].split(f": {PRODUCTO} (RMA-") if ": " in m["Subject"] else m["Subject"].split(f" {PRODUCTO} (RMA-")
        asuntos[caso] = novedad
        assert resto.endswith(")")
    assert asuntos["estado En reparación"] == "En reparación"
    assert asuntos["retiro"] == "Listo para retirar" and asuntos["retiro, recordatorio"] == "Tu equipo te espera"
    assert {asuntos[c] for c in asuntos if c.startswith("sin reparar")} == {"Para pasar a buscar, sin reparar"}
    assert asuntos["presupuesto"] == "Presupuesto para aprobar" and asuntos["encuesta"] == "¿Cómo te fue con la reparación?"
    assert asuntos["presupuesto, recordatorio"] == "Tu presupuesto espera respuesta"
