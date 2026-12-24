"""
reportes.py — Los números que se muestran en más de un lugar, calculados una sola vez.
"""
from datetime import timedelta
from statistics import median

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from .. import ajustes, models
from ..timeutils import utcnow
from . import catalogo, estados

DIAS_PANEL = 90
S = models.TicketStatus


def tiempo_de_reparacion(db: Session, dias: int = DIAS_PANEL, finales: set = None) -> dict:
    """Mediana de ingreso a cierre, en horas, de lo cerrado en los últimos `dias`, y cuántos son.
    La mediana, porque un equipo olvidado tres meses corría el promedio de todos. Un cancelado
    no es una reparación."""
    T = models.Ticket
    filas = db.query(T.fecha_creacion, T.fecha_cierre).filter(
        T.fecha_cierre >= utcnow() - timedelta(days=dias),
        T.estado.in_((finales or estados.finales(db)) - {S.CANCELADO.value})).all()
    horas = [(cierre - ingreso).total_seconds() / 3600 for ingreso, cierre in filas]
    return {"horas": round(median(horas), 2) if horas else None, "casos": len(horas)}


def carga_por_tecnico(db: Session, finales: set = None) -> dict:
    """Los tickets abiertos, cada uno en un solo grupo y en este orden: listo para retirar,
    enviado al cliente, en el fabricante y, el resto, en el banco. Solo lo del banco va por
    técnico: es lo que tiene para hacer."""
    T, U = models.Ticket, models.Usuario
    grupo = case((T.estado == ajustes.get(db, "retiro_estado"), "listos"),
                 (T.estado == S.ENVIADO.value, "enviados"),
                 (T.estado == S.SERVICIO_EXTERNO.value, "fabricante"), else_="banco")
    out = {"banco": [], "listos": 0, "enviados": 0, "fabricante": 0}
    filas = (db.query(grupo, U.nombre, U.username, func.count(T.id)).select_from(T)
             .outerjoin(U, U.id == T.tecnico_asignado).filter(T.estado.notin_(finales or estados.finales(db)))
             .group_by(grupo, U.id, U.nombre, U.username).order_by(U.nombre, U.id).all())
    for g, nombre, usuario, n in filas:
        if g == "banco":
            out["banco"].append((nombre, usuario, n))
        else:
            out[g] += n
    return out


def fallas_por_producto(db: Session, dias: int = DIAS_PANEL) -> list:
    """[(nombre, cantidad)] de lo ingresado en los últimos `dias`. Con producto elegido se cuenta por
    producto y con su nombre de hoy: cambiarle la categoría o corregirle el modelo no parte la barra.
    Los escritos a mano van por texto, aparte."""
    T, P = models.Ticket, models.Producto
    filas = (db.query(T.producto_id, P.marca, P.modelo, T.producto, func.count(T.id))
             .outerjoin(P, P.id == T.producto_id)
             .filter(T.fecha_creacion >= utcnow() - timedelta(days=dias))
             .group_by(T.producto_id, P.marca, P.modelo, T.producto)
             .order_by(func.count(T.id).desc(), T.producto).all())
    elegidos, a_mano = {}, {}
    for pid, marca, modelo, texto, n in filas:
        if pid is not None:
            nombre = f"{marca or ''} {modelo or ''}".strip()
            elegidos[nombre] = elegidos.get(nombre, 0) + n
        else:
            previo = a_mano.setdefault(catalogo.clave(texto), [texto, 0])     # la forma más usada es la primera
            previo[1] += n
    return [*elegidos.items(), *((f"{t} (escrito a mano)" if t in elegidos else t, n) for t, n in a_mano.values())]
