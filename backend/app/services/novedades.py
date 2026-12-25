"""
novedades.py — Un aviso en la campana cuando una actualización cambia un número.

Se mira al arrancar. Lo que se avisa son los renglones «Avisar:» de NOVEDADES.md (version.py)
de las versiones posteriores a la última avisada: si se saltearon varias, van todas en una sola
notificación, unidas con « · » (idiomas.tr traduce cada parte por separado).
"""
from sqlalchemy.orm import Session

from .. import ajustes, models, version
from ..config import ROOT_DIR
from . import avisos

TITULO = "Cambios en esta versión"


def avisar(db: Session, nueva: bool, archivo=ROOT_DIR / "NOVEDADES.md") -> None:
    """`nueva`: la base se acaba de crear; no hay ningún número anterior con qué comparar."""
    if version.VERSION == version.DESCONOCIDA:
        return
    avisada, actual = ajustes.get(db, "novedades_avisadas"), version.clave(version.VERSION)
    if avisada and version.clave(avisada) >= actual:
        return
    desde = version.clave(avisada) if avisada else ()
    textos = [t for v, t in version.avisos(archivo) if desde < version.clave(v) <= actual]
    if textos and not nueva:
        avisos.notificar(db, avisos.admins(db), models.TipoNotificacion.SISTEMA, TITULO, " · ".join(textos))
    ajustes.set(db, "novedades_avisadas", version.VERSION)
    db.commit()
    ajustes.invalidar_cache()
