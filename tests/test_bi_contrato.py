"""El contrato del feed de Power BI (tests/bi_contrato.json): los informes ya armados dependen de
los nombres y tipos de estas columnas. Si algo cambia, falla acá y no en la PC de quien los usa."""
import copy
import json
import re
from pathlib import Path

from backend.app.services import bi

CONTRATO = json.loads((Path(__file__).parent / "bi_contrato.json").read_text(encoding="utf-8"))
GUIA = (Path(bi.__file__).resolve().parents[3] / "docs" / "powerbi.md").read_text(encoding="utf-8")


def _actual() -> dict:
    return {t.nombre: {"clave": t.clave,
                       "columnas": dict(t.columnas(bi.Contexto(None, True))),
                       "datos_de_clientes": sorted(t.solo_con_clientes)} for t in bi.TABLAS}


def diferencias(contrato: dict, actual: dict) -> list:
    out = [f"falta la tabla «{t}»: si es un renombre, rompe informes" for t in contrato if t not in actual]
    out += [f"tabla nueva sin anotar: «{t}»" for t in actual if t not in contrato]
    for t in contrato.keys() & actual.keys():
        c, a = contrato[t], actual[t]
        if c["clave"] != a["clave"]:
            out.append(f"{t}: cambió la clave ({c['clave']} → {a['clave']})")
        for col, tipo in c["columnas"].items():
            if col not in a["columnas"]:
                out.append(f"falta {t}[{col}]: si es un renombre, rompe informes")
            elif a["columnas"][col] != tipo:
                out.append(f"{t}[{col}] cambió de tipo ({tipo} → {a['columnas'][col]}): un significado nuevo va en una columna nueva")
        out += [f"columna nueva sin anotar: {t}[{col}]" for col in a["columnas"] if col not in c["columnas"]]
        for col in sorted(set(c["datos_de_clientes"]) ^ set(a["datos_de_clientes"])):
            out.append(f"{t}[{col}]: cambió si es un dato de clientes (sale solo si el token lo permite)")
    return out


def test_el_feed_cumple_el_contrato():
    dif = diferencias(CONTRATO, _actual())
    assert not dif, ("\n- " + "\n- ".join(dif) + "\nSi es a propósito: tests/bi_contrato.json y «Cambios del feed» en docs/powerbi.md.")


def test_el_control_detecta_cada_cambio():
    a = _actual()
    renombre, tipo, expuesto, nueva = (copy.deepcopy(a) for _ in range(4))
    renombre["presupuesto_items"]["columnas"]["ganancia"] = renombre["presupuesto_items"]["columnas"].pop("margen")
    tipo["repuestos"]["columnas"]["stock"] = "dec"
    expuesto["tickets"]["datos_de_clientes"].remove("cliente_email")
    nueva["cobros"] = nueva["pedidos"]
    assert "presupuesto_items[margen]" in " ".join(diferencias(CONTRATO, renombre))
    assert "repuestos[stock] cambió de tipo" in " ".join(diferencias(CONTRATO, tipo))
    assert "tickets[cliente_email]" in " ".join(diferencias(CONTRATO, expuesto))
    assert "tabla nueva sin anotar: «cobros»" in diferencias(CONTRATO, nueva)


def test_la_guia_nombra_tablas_y_columnas_que_existen():
    a = _actual()
    usadas = re.findall(r"\b([a-z_]+)\[([a-z_]+)\]", GUIA)
    assert len(usadas) > 30
    malas = sorted({f"{t}[{c}]" for t, c in usadas if c not in a.get(t, {}).get("columnas", {})})
    assert not malas, f"docs/powerbi.md nombra lo que no existe: {malas}"
    en_la_tabla = set(re.findall(r"^\| `([a-z_]+)` \|", GUIA, re.M))
    assert en_la_tabla == set(a), "la tabla de la sección 3 de docs/powerbi.md no coincide con el feed"
