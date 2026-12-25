"""Importar productos y repuestos desde .xlsx y .csv."""
import io
import uuid

import pytest
from openpyxl import Workbook, load_workbook

from backend.app.services.importacion import _numero


def _xlsx(filas):
    wb = Workbook()
    for f in filas:
        wb.active.append(f)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _csv(filas, sep=";", cod="utf-8"):
    return "\n".join(sep.join(str(c) for c in f) for f in filas).encode(cod)


def _subir(client, admin, tipo, contenido, nombre, previa=True, actualizar=True, corregir=False):
    url = f"/importar/{tipo}/vista-previa" if previa else f"/importar/{tipo}"
    return client.post(url, headers=admin, files={"archivo": (nombre, contenido)},
                       data={"actualizar": str(actualizar).lower(), "corregir_stock": str(corregir).lower()})


@pytest.mark.parametrize("texto,valor", [("1.234,50", 1234.5), ("1234.50", 1234.5), ("$ 85.000", 85000), ("1,5", 1.5),
                                         ("12", 12), ("1,234.5", 1234.5), ("0.75", 0.75), ("-3", -3)])
def test_numeros_en_formato_argentino_e_internacional(texto, valor):
    assert _numero(texto) == valor


def test_repuestos_desde_xlsx_crea_actualiza_y_registra_stock(client, admin):
    cod = f"IMP-{uuid.uuid4().hex[:5]}"
    client.post("/parts/", headers=admin, json={"nombre": "Viejo", "codigo": cod + "-A", "stock": 2, "proveedor": "x", "precio": 10})
    archivo = _xlsx([
        ["Código", "Descripción", "Proveedor", "Precio", "Stock", "Stock mínimo", "Columna rara"],
        [cod + "-A", "Pantalla nueva", "Sur", 1500.5, 5, 1, "x"],   # existe: cambia nombre, precio y stock
        [cod + "-B", "Batería", "Sur", "42.000,50", 3, None, None],   # nuevo
        [cod + "-C", "Sin precio", None, "abc", None, None, None],   # error
        [cod + "-B", "Repetido", None, None, None, None, None],     # error: repetido
    ])
    p = _subir(client, admin, "repuestos", archivo, "rep.xlsx", corregir=True).json()
    assert p["resumen"] == {"crear": 1, "actualizar": 1, "sin_cambios": 0, "omitir": 0, "error": 2}
    assert p["ignoradas"] == ["Columna rara"]
    errores = {f["fila"]: f["errores"] for f in p["filas"] if f["errores"]}
    assert "no es un número" in errores[4][0] and "Repetido" in errores[5][0]
    a = next(f for f in p["filas"] if f["fila"] == 2)
    assert a["cambios"]["stock"] == [2, 5] and a["cambios"]["nombre"] == ["Viejo", "Pantalla nueva"]
    # La vista previa no cambió nada
    assert not any(r["codigo"] == cod + "-B" for r in client.get("/parts/", headers=admin).json())

    r = _subir(client, admin, "repuestos", archivo, "rep.xlsx", previa=False, corregir=True).json()
    assert r == {"creados": 1, "actualizados": 1, "sin_cambios": 0, "omitidos": 0, "con_error": 2}
    partes = {x["codigo"]: x for x in client.get("/parts/", headers=admin).json()}
    assert partes[cod + "-A"]["stock"] == 5 and partes[cod + "-A"]["precio"] == 1500.5
    assert partes[cod + "-B"]["precio"] == 42000.5 and partes[cod + "-B"]["stock"] == 3
    # Los cambios de stock quedan en el historial (si no, no cierra)
    for codigo, cantidad in ((cod + "-A", 3), (cod + "-B", 3)):
        movs = client.get("/stock/history", params={"repuesto_id": partes[codigo]["id"]}, headers=admin).json()
        imp = [m for m in movs if "Importación" in (m.get("nota") or "")]
        assert len(imp) == 1 and imp[0]["cantidad"] == cantidad
    # Volver a subir lo mismo: nada para cambiar
    again = _subir(client, admin, "repuestos", archivo, "rep.xlsx").json()
    assert again["resumen"]["sin_cambios"] == 2 and again["resumen"]["crear"] == 0


def test_productos_desde_csv_con_punto_y_coma_y_latin1(client, admin):
    marca = f"Marca{uuid.uuid4().hex[:4]}"
    archivo = _csv([["Marca", "Modelo", "Categoría", "Garantía (meses)", "N° de parte"],
                    [marca, "Modelo Ñ", "Monitores", "36", ""],
                    [marca, "Otro", "", "doce", ""]], cod="cp1252")
    p = _subir(client, admin, "productos", archivo, "productos.csv").json()
    assert p["resumen"]["crear"] == 1 and p["resumen"]["error"] == 1
    _subir(client, admin, "productos", archivo, "productos.csv", previa=False)
    prods = [x for x in client.get("/products/", headers=admin).json() if x["marca"] == marca]
    assert [(x["modelo"], x["periodo_garantia_meses"]) for x in prods] == [("Modelo Ñ", 36)]
    # Sin "actualizar": lo existente se omite
    archivo2 = _csv([["marca", "modelo", "garantia"], [marca, "modelo ñ", "24"]], sep=",")
    p2 = _subir(client, admin, "productos", archivo2, "p.csv", actualizar=False).json()
    assert p2["resumen"]["omitir"] == 1
    p3 = _subir(client, admin, "productos", archivo2, "p.csv").json()
    assert p3["resumen"]["actualizar"] == 1 and p3["filas"][0]["cambios"]["periodo_garantia_meses"] == [36, 24]


def test_columnas_obligatorias_formato_y_permisos(client, admin, make_user):
    r = _subir(client, admin, "repuestos", _csv([["Nombre", "Precio"], ["x", "1"]]), "a.csv")
    assert r.status_code == 400 and "Código" in r.json()["detail"]
    assert _subir(client, admin, "repuestos", b"x", "a.pdf").status_code == 400
    assert _subir(client, admin, "clientes", _csv([["a"], ["b"]]), "a.csv").status_code == 404
    h, _ = make_user(rol="tecnico")
    assert client.post("/importar/repuestos/vista-previa", headers=h,
                       files={"archivo": ("a.csv", b"codigo;nombre\nx;y")}).status_code == 403


def test_plantillas_y_exportar_para_editar(client, admin):
    r = client.get("/importar/repuestos/plantilla", headers=admin)
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    ws = load_workbook(io.BytesIO(r.content)).active
    assert [c.value for c in ws[1]][:2] == ["Código", "Nombre"] and ws.max_row == 3
    csv_txt = client.get("/importar/productos/plantilla", params={"formato": "csv", "con_datos": True}, headers=admin).content.decode("utf-8-sig")
    assert csv_txt.splitlines()[0] == "Marca;Modelo;Categoría;Garantía (meses);N° de parte"
    # Lo exportado se puede volver a subir sin cambios
    p = _subir(client, admin, "productos", csv_txt.encode("utf-8"), "productos.csv").json()
    assert p["resumen"]["error"] == 0 and p["resumen"]["crear"] == 0


# ── Importar no cambia un número sin avisar ──────────────────────────────────
def _parte(client, admin, cod, **mas):
    r = client.post("/parts/", headers=admin, json={"nombre": "N", "codigo": cod, "stock": 5, "proveedor": "x", "precio": 100,
                                                    "categoria": "General", **mas})
    assert r.status_code == 201, r.text
    return r.json()


def _buscar(client, admin, cod):
    return next(p for p in client.get("/parts/", headers=admin).json() if p["codigo"] == cod)


def test_un_precio_con_tres_decimales_no_se_multiplica_por_mil(client, admin):
    cod = f"MIL-{uuid.uuid4().hex[:5]}"
    p = _subir(client, admin, "repuestos", _xlsx([["Código", "Nombre", "Precio"], [cod + "a", "x", 847.121], [cod + "b", "x", "1.234"],
                                                  [cod + "c", "x", 1234.5]]), "r.xlsx").json()
    assert [f["datos"]["precio"] for f in p["filas"]] == [847.12, 1234, 1234.5]
    assert p["precios_nuevos"] == [847.12, 1234.5]


def test_bajar_consumir_cambiar_un_precio_y_subir_no_devuelve_el_stock(client, admin):
    cod = f"VIEJO-{uuid.uuid4().hex[:5]}"
    p = _parte(client, admin, cod)
    bajado = client.get("/importar/repuestos/plantilla?con_datos=1", headers=admin).content
    from backend.app import database, models
    with database.SessionLocal() as db:            # se usaron 3
        db.get(models.Repuesto, p["id"]).stock = 2
        db.commit()
    wb = load_workbook(io.BytesIO(bajado))
    fila = next(f for f in wb.active.iter_rows(min_row=2) if f[0].value == cod)
    fila[3].value = 1500
    out = io.BytesIO()
    wb.save(out)
    antes = len([m for m in client.get("/stock/history", headers=admin).json()])
    v = _subir(client, admin, "repuestos", out.getvalue(), "r.xlsx").json()
    f = next(f for f in v["filas"] if f["datos"].get("codigo") == cod)
    assert f["cambios"] == {"precio": [100.0, 1500.0]} and v["no_se_tocan"] == 1 and "10 veces" in f["avisos"][0]
    assert _subir(client, admin, "repuestos", out.getvalue(), "r.xlsx", previa=False).json()["actualizados"] == 1
    q = _buscar(client, admin, cod)
    assert (q["stock"], q["precio"]) == (2, 1500) and len(client.get("/stock/history", headers=admin).json()) == antes
    # Con la casilla tildada (un recuento), sí
    _subir(client, admin, "repuestos", out.getvalue(), "r.xlsx", previa=False, corregir=True)
    assert _buscar(client, admin, cod)["stock"] == 5


def test_bajar_y_subir_sin_tocar_da_sin_cambios_tambien_en_negativo(client, admin):
    cod = f"NEG-{uuid.uuid4().hex[:5]}"
    p = _parte(client, admin, cod, nombre="=raro", stock=0)
    from backend.app import database, models
    with database.SessionLocal() as db:
        db.get(models.Repuesto, p["id"]).stock = -1
        db.commit()
    for formato in ("xlsx", "csv"):
        bajado = client.get(f"/importar/repuestos/plantilla?con_datos=1&formato={formato}", headers=admin).content
        for corregir in (False, True):
            v = _subir(client, admin, "repuestos", bajado, f"r.{formato}", corregir=corregir).json()
            f = next(f for f in v["filas"] if f["datos"].get("codigo") == cod)
            assert f["accion"] == "sin_cambios", (formato, corregir, f)


def test_un_numero_de_parte_repetido_no_tira_todo(client, admin):
    x = uuid.uuid4().hex[:5]
    archivo = _csv([["Marca", "Modelo", "N° de parte"], [f"M{x}", "A", f"P{x}"], [f"M{x}", "B", f"p{x}"], [f"M{x}", "C", ""]])
    v = _subir(client, admin, "productos", archivo, "p.csv").json()
    assert [f["accion"] for f in v["filas"]] == ["crear", "error", "crear"] and "fila 2" in v["filas"][1]["errores"][0]
    assert _subir(client, admin, "productos", archivo, "p.csv", previa=False).json()["creados"] == 2


def test_la_fila_es_la_del_archivo_y_puede_haber_un_titulo(client, admin):
    x = uuid.uuid4().hex[:5]
    wb = Workbook()
    for f in (["Lista de precios 2026"], [], ["Código", "Nombre", "Precio"], [f"F{x}", "ok", 1], [], [f"G{x}", "mal", "abc"]):
        wb.active.append(f)
    wb.active.title = "Precios"
    wb.create_sheet("Otra")
    out = io.BytesIO()
    wb.save(out)
    v = _subir(client, admin, "repuestos", out.getvalue(), "r.xlsx").json()
    assert [(f["fila"], f["accion"]) for f in v["filas"]] == [(4, "crear"), (6, "error")] and v["hoja"] == "Precios"
    r = _subir(client, admin, "repuestos", _csv([["Lista"], ["Nombre", "Precio"], ["a", 1]]), "r.csv")
    assert r.status_code == 400 and "Código" in r.json()["detail"] and "Nombre" not in r.json()["detail"]


def test_una_ubicacion_vacia_se_completa_y_una_cargada_no_se_pisa(client, admin):
    cod = f"UBI-{uuid.uuid4().hex[:5]}"
    _parte(client, admin, cod)
    sube = lambda lugar, **k: _subir(client, admin, "repuestos", _csv([["Código", "Nombre", "Ubicación"], [cod, "N", lugar]]), "r.csv", previa=False, **k)  # noqa: E731
    sube(f"Dep {cod} > A")
    assert _buscar(client, admin, cod)["ubicacion_ruta"].endswith("A")
    sube(f"Dep {cod} > B")
    assert _buscar(client, admin, cod)["ubicacion_ruta"].endswith("A")
    sube(f"Dep {cod} > B", corregir=True)
    assert _buscar(client, admin, cod)["ubicacion_ruta"].endswith("B")


def test_saca_solo_el_apostrofo_que_pone_la_exportacion():
    from backend.app.services.importacion import sin_escape
    from backend.app.services.planillas import celda_segura
    assert sin_escape(celda_segura("=1+1")) == "=1+1" and sin_escape("'t Hooft") == "'t Hooft"
