"""
series.py — El N° de serie que no es un número: «S/N», «no tiene», «0000»…

Si se compara como cualquier serie, junta equipos de gente distinta. Acá se decide qué cuenta como
«sin serie» (mostrador, corrección, vuelta del fabricante, garantía, portal y lector) y se genera el
código propio que lleva un equipo que no tiene: va a la etiqueta y al QR, y así se lo reconoce si vuelve.
"""
import re
import secrets
import unicodedata

from sqlalchemy.orm import Session

from .. import models

# Sin espacios ni signos y en mayúsculas («s.n.» y «S/N» son lo mismo)
_COMODINES = {"", "SN", "SINSERIE", "NOTIENE", "SINNUMERO", "NOSELEE", "ILEGIBLE", "NA"}
_LETRAS = "ACDEFGHJKMNPRTUVWXY34679"            # sin las que se confunden al leerlas (0/O, 1/I/L, 2/Z, 5/S, 8/B)
_PROPIA = re.compile(rf"GZ-[{_LETRAS}]{{8}}", re.I)

NO_ES_UNA_SERIE = "Eso no sirve como N° de serie: con él no se distingue este equipo de otros."


def es_comodin(serie: str | None) -> bool:
    """True si no identifica a un equipo: vacía, «S/N», «no tiene», solo ceros…"""
    clave = re.sub(r"[\s.\-_/#°º]", "", (serie or "").upper())
    clave = unicodedata.normalize("NFKD", clave).encode("ascii", "ignore").decode() if clave.isalpha() else clave
    return clave in _COMODINES or not clave.strip("0")


def es_propia(serie: str | None) -> bool:
    """La puso GEZARMA: no es la del fabricante."""
    return bool(_PROPIA.fullmatch((serie or "").strip()))


def generar(db: Session) -> str:
    while True:
        serie = "GZ-" + "".join(secrets.choice(_LETRAS) for _ in range(8))
        if not db.query(models.Ticket.id).filter_by(numero_serie=serie).first():
            return serie
