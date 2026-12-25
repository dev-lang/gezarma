"""
planillas.py — Las planillas que se bajan (CSV y XLSX), en un solo lugar.

Quien las arma pasa los valores como son: números, fechas (date) y fechas con hora (datetime, ya
en la hora local). Acá se escriben para que Excel en español los reconozca: en CSV, columnas con
«;», coma decimal y dos decimales; en XLSX, celdas con número y fecha de verdad.
"""
import csv
import io
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

FECHA, FECHA_HORA = "%d/%m/%Y", "%d/%m/%Y %H:%M"
_TELEFONO = re.compile(r"\+[\d\s\-.()]+")
_NEGATIVO = re.compile(r"-[\d.,]+")


def celda_segura(v, xlsx: bool = False):
    """Un texto que Excel tomaría como fórmula (= + - @) va con un apóstrofo adelante, p. ej.
    =HYPERLINK(...) en la descripción de un ticket. Un número negativo no se toca. Un teléfono
    con + tampoco en XLSX, donde ya va como texto; en CSV sí, o Excel lo haría número."""
    if not isinstance(v, str) or v[:1] not in ("=", "+", "-", "@", "\t", "\r"):
        return v
    if _NEGATIVO.fullmatch(v) or (xlsx and _TELEFONO.fullmatch(v)):
        return v
    return "'" + v


def _dos_decimales(n: float) -> Decimal:
    return Decimal(str(n)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _para_csv(v):
    if isinstance(v, float):
        return str(_dos_decimales(v)).replace(".", ",")
    if isinstance(v, datetime):
        return v.strftime(FECHA_HORA)
    if isinstance(v, date):
        return v.strftime(FECHA)
    return celda_segura(v)


def a_csv(encabezados: list, filas: list, titulo: str = None) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", quoting=csv.QUOTE_ALL)
    if titulo:
        w.writerow([titulo])
    w.writerow(encabezados)
    w.writerows([[_para_csv(v) for v in f] for f in filas])
    return buf.getvalue()


def a_xlsx(encabezados: list, filas: list, hoja: str, titulo: str = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = hoja
    if titulo:
        ws.append([titulo])
        ws["A1"].font = Font(bold=True)
    ws.append(encabezados)
    cab = ws.max_row
    for c in ws[cab]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1D4ED8")
        c.alignment = Alignment(horizontal="center")

    anchos = [len(str(e)) for e in encabezados]
    for f in filas:
        ws.append([float(_dos_decimales(v)) if isinstance(v, float) else celda_segura(v, xlsx=True) for v in f])
        for i, c in enumerate(ws[ws.max_row]):
            v = c.value
            if isinstance(v, datetime):
                c.number_format, largo = "dd/mm/yyyy hh:mm", 16
            elif isinstance(v, date):
                c.number_format, largo = "dd/mm/yyyy", 10
            elif isinstance(v, float):
                c.number_format, largo = "#,##0.00", len(f"{v:,.2f}")
            else:
                largo = len(str(v if v is not None else ""))
            anchos[i] = max(anchos[i], largo)
    for i, ancho in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = min(ancho + 4, 50)
    ws.freeze_panes = f"A{cab + 1}"
    ws.auto_filter.ref = f"A{cab}:{get_column_letter(len(encabezados))}{ws.max_row}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
