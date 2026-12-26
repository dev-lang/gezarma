"""El registro (services/auditoria.py): quién cambió qué y quién se llevó datos.

Cada camino se recorre por la API y tiene que dejar UNA fila, con quién, desde dónde y cuándo.
Lo que se rechaza o no cambia nada no deja ninguna, y ninguna lleva claves ni datos de clientes.
"""
import inspect
import json
import re
from datetime import date, timedelta

import pytest
from sqlalchemy import func

from backend.app import ajustes, config, database, models, recuperar_acceso
from backend.app.services import auditoria, filtros, ingresos, segunda_copia
from backend.app.timeutils import utcnow
from conftest import ADMIN_PASSWORD, login
from test_rutas import _rutas
from test_traducidos import RAIZ, faltan

HOY = date.today().isoformat()


@pytest.fixture
def anotado(client, admin):
    """anotado() da lo nuevo desde la vez anterior, [(acción, detalle)], y mira que cada fila diga quién, desde dónde y cuándo."""
    A = models.Auditoria
    with database.SessionLocal() as db:
        marca = [db.query(func.max(A.id)).scalar() or 0]

    def _nuevo(quien="admin", ip="testclient"):
        with database.SessionLocal() as db:
            filas = db.query(A).filter(A.id > marca[0]).order_by(A.id).all()
            for f in filas:
                autor = db.get(models.Usuario, f.usuario_id) if f.usuario_id else None
                assert (autor.username if autor else None, f.ip_address) == (quien, ip), f.accion
                assert timedelta(0) <= utcnow() - f.fecha < timedelta(minutes=1)
                marca[0] = f.id
            return [(f.accion, json.loads(f.detalle)) for f in filas]
    return _nuevo


@pytest.fixture
def ajustar(client, admin):
    """Guarda ajustes y al final los deja como estaban."""
    antes = {}

    def _ajustar(**valores):
        with database.SessionLocal() as db:
            for clave in valores:
                antes.setdefault(clave, ajustes.get(db, clave))
        return client.put("/config/ajustes", headers=admin, json=valores)
    yield _ajustar
    with database.SessionLocal() as db:
        for clave, valor in antes.items():
            ajustes.set(db, clave, valor)
        db.commit()
    ajustes.invalidar_cache()


# ── Usuarios ─────────────────────────────────────────────────────────────────
def test_alta_y_borrado_de_alguien_del_taller(client, admin, make_user, anotado):
    _, u = make_user("tecnico")
    persona = {"tipo": "usuario", "id": u["id"], "nombre": u["username"]}
    assert anotado() == [("usuario_alta", {**persona, "despues": "tecnico"})]
    assert client.delete(f"/users/{u['id']}", headers=admin).status_code == 204
    assert anotado() == [("usuario_borrado", {**persona, "antes": "tecnico"})]


def test_de_un_cliente_queda_solo_el_numero(client, admin, make_user, anotado):
    _, u = make_user()
    client.patch(f"/users/{u['id']}/profile", headers=admin, json={"nombre": "Juana Molina", "telefono": "11 5555-4444"})
    client.patch(f"/users/{u['id']}", headers=admin, json={"activo": False})
    client.post(f"/users/{u['id']}/reset-password", headers=admin)
    client.delete(f"/users/{u['id']}", headers=admin)
    cliente = {"tipo": "cliente", "id": u["id"]}
    assert anotado() == [("usuario_alta", {**cliente, "despues": "cliente"}), ("usuario_datos", {**cliente, "campos": ["nombre", "telefono"]}),
                         ("usuario_activo", {**cliente, "antes": True, "despues": False}),
                         ("usuario_clave", cliente), ("usuario_borrado", {**cliente, "antes": "cliente"})]


def test_cambios_de_una_cuenta(client, admin, make_user, anotado):
    _, u = make_user("tecnico")
    persona, url = {"tipo": "usuario", "id": u["id"], "nombre": u["username"]}, f"/users/{u['id']}"
    anotado()
    client.patch(url, headers=admin, json={"rol": "administrador"})
    assert anotado() == [("usuario_rol", {**persona, "antes": "tecnico", "despues": "administrador"})]
    client.patch(url, headers=admin, json={"activo": False})
    assert anotado() == [("usuario_activo", {**persona, "antes": True, "despues": False})]
    client.patch(url, headers=admin, json={"activo": True, "email": "nuevo-mail@taller.com"})
    assert anotado() == [("usuario_activo", {**persona, "antes": False, "despues": True}),
                         ("usuario_datos", {**persona, "campos": ["email"]})]
    client.patch(url + "/profile", headers=admin, json={"nombre": "Otro Nombre"})
    assert anotado() == [("usuario_datos", {**persona, "campos": ["nombre"]})]
    # Lo mismo otra vez, o algo que se rechaza: nada
    client.patch(url, headers=admin, json={"rol": "administrador", "activo": True, "email": " Nuevo-Mail@taller.com "})
    client.patch(url + "/profile", headers=admin, json={"nombre": "Otro Nombre"})
    assert client.patch(url, headers=admin, json={"rol": "jefe"}).status_code == 400
    assert client.patch(url, headers=admin, json={"rol": "tecnico", "email": "admin@gezarma.local"}).status_code == 400
    assert client.delete("/users/1", headers=admin).status_code == 400
    assert anotado() == []
    client.patch(url, headers=admin, json={"activo": False})


def test_al_pasar_de_cliente_a_tecnico_se_lo_nombra(client, admin, make_user, anotado):
    _, u = make_user()
    anotado()
    client.patch(f"/users/{u['id']}", headers=admin, json={"rol": "tecnico"})
    assert anotado() == [("usuario_rol", {"tipo": "usuario", "id": u["id"], "nombre": u["username"], "antes": "cliente",
                                          "despues": "tecnico"})]


def test_lo_que_cada_uno_cambia_de_su_cuenta_no_se_anota(client, make_user, anotado):
    for rol in ("cliente", "tecnico"):
        h, u = make_user(rol)
        anotado()
        assert client.patch(f"/users/{u['id']}/profile", headers=h, json={"nombre": "Me cambio"}).status_code == 200
        assert client.post("/users/change-password", headers=h, json={"current_password": "secret1", "new_password": "otra-clave"}).status_code == 200
        assert anotado() == []


def test_el_registro_publico_no_se_anota(client, anotado):
    r = client.post("/register", json={"username": "solo.registro", "nombre": "Solo", "email": "solo@registro.com", "password": "secret1"})
    assert r.status_code == 200, r.text
    assert anotado() == []


def test_la_clave_temporal_no_queda(client, admin, make_user, anotado):
    _, u = make_user("tecnico")
    anotado()
    clave = client.post(f"/users/{u['id']}/reset-password", headers=admin).json()["temp_password"]
    filas = anotado()
    assert [a for a, _ in filas] == ["usuario_clave"] and clave not in str(filas)


def test_recuperar_el_acceso_no_tiene_quien_ni_desde_donde(client, make_user, anotado):
    _, u = make_user("tecnico")
    anotado()
    with database.SessionLocal() as db:
        clave = recuperar_acceso.recuperar(db, u["username"])
    filas = anotado(quien=None, ip="")
    assert filas == [("clave_recuperada", {"tipo": "usuario", "id": u["id"], "nombre": u["username"]})] and clave not in str(filas)


def test_quien_figura_no_se_puede_borrar_y_sigue_nombrado(client, admin, make_user, anotado):
    """Si se borrara, no se sabría quién fue."""
    h, u = make_user("tecnico")
    assert client.get("/export/productos", headers=h).status_code == 200
    assert client.delete(f"/users/{u['id']}", headers=admin).status_code == 400
    filas = client.get("/auditoria", headers=admin, params={"usuario_id": u["id"]}).json()["filas"]
    assert [(f["usuario"], f["accion"]) for f in filas] == [(u["username"], "exporto")]


# ── Ajustes ──────────────────────────────────────────────────────────────────
def test_ajustes_antes_y_despues_en_una_fila(ajustar, anotado):
    assert ajustar(tarifa_hora=12000, whatsapp_activo=True, pdf_modo="servidor").status_code == 200
    anotado()
    assert ajustar(tarifa_hora=15000, whatsapp_activo=False, pdf_modo="navegador", retiro_dias_guarda=90).status_code == 200
    (accion, detalle), = anotado()
    assert accion == "ajustes"
    assert sorted(detalle["cambios"], key=lambda c: c["clave"]) == [
        {"clave": "pdf_modo", "antes": "servidor", "despues": "navegador"},
        {"clave": "tarifa_hora", "antes": 12000, "despues": 15000},
        {"clave": "whatsapp_activo", "antes": True, "despues": False}]


def test_ajustes_sin_cambios_o_rechazados_no_dejan_nada(ajustar, anotado):
    ajustar(tarifa_hora=700)
    anotado()
    assert ajustar(tarifa_hora="700").status_code == 200
    assert ajustar(tarifa_hora=800, sla_aviso_horas="mucho").status_code == 400
    assert anotado() == []


def test_de_un_secreto_queda_que_cambio(ajustar, anotado):
    ajustar(smtp_password="La-Primera-9")
    anotado()
    ajustar(smtp_password="La-Segunda-9")
    filas = anotado()
    assert filas == [("ajustes", {"cambios": [{"clave": "smtp_password"}]})]
    ajustar(smtp_password=ajustes.SECRET_PLACEHOLDER)       # así llega si no se tocó
    ajustar(smtp_password="La-Segunda-9")
    assert anotado() == []


def test_un_texto_largo_se_corta(ajustar, anotado):
    ajustar(empresa_datos="x" * 900)
    (_, detalle), = anotado()
    assert len(detalle["cambios"][0]["despues"]) == 500


def test_los_limites_de_ingreso(client, admin, anotado):
    url = "/config/sistema/login_max_intentos"
    try:
        assert client.put(url, headers=admin, json={"valor": "7"}).status_code == 200
        assert anotado() == [("ajustes", {"cambios": [{"clave": "login_max_intentos", "antes": 5, "despues": 7}]})]
        client.put(url, headers=admin, json={"valor": "7"})
        assert client.put(url, headers=admin, json={"valor": "0"}).status_code == 400
        assert anotado() == []
    finally:
        client.put(url, headers=admin, json={"valor": "5"})


def test_la_carpeta_de_la_segunda_copia(client, admin, anotado, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "copias")
    otra = tmp_path / "pendrive"
    otra.mkdir()
    try:
        assert client.put("/backups/segunda", headers=admin, json={"carpeta": f'"{otra}"'}).status_code == 200
        assert anotado() == [("ajustes", {"cambios": [{"clave": "copia_segunda_carpeta", "antes": "", "despues": str(otra)}]})]
        client.put("/backups/segunda", headers=admin, json={"carpeta": str(otra)})
        assert client.put("/backups/segunda", headers=admin, json={"carpeta": str(tmp_path / "no-existe")}).status_code == 400
        assert anotado() == []
    finally:
        client.put("/backups/segunda", headers=admin, json={"carpeta": ""})
        segunda_copia.esperar(5)
    assert [d["cambios"][0]["despues"] for _, d in anotado()] == [""]


def test_el_asistente_tambien_cambia_ajustes(client, admin, ajustar, anotado):
    ajustar(sla_horas_nuevo=11, sla_aviso_horas=2, sla_horas_diagnostico=48, sla_dias_reparacion=5, checklist_accesorios="Uno",
            checklist_controles="", producto_categorias="")
    anotado()
    assert client.post("/setup/rubros", headers=admin, json={"rubros": ["celulares"]}).status_code == 200
    (accion, detalle), = anotado()
    claves = {c["clave"] for c in detalle["cambios"]}
    assert accion == "ajustes" and {"sla_horas_nuevo", "checklist_accesorios"} <= claves
    assert not {c for c in claves if ajustes.DEFS[c].get("oculto")}           # los pasos del asistente no son ajustes


# ── Salidas de datos ─────────────────────────────────────────────────────────
RANGO = {"desde": HOY, "hasta": HOY}
# Ruta → (dirección, filtros, qué queda anotado). Una exportación nueva: anotarla con auditoria.exporto y sumarla acá.
SALIDAS = {
    "/export/{entidad}": [("/export/tickets", {}, "tickets", {}), ("/export/productos", {}, "productos", {}),
                          ("/export/parts", {}, "repuestos", {}), ("/export/usuarios", {}, "usuarios", {})],
    "/envios/exportar": [("/envios/exportar", {"estado": "enviado"}, "envios", {"estado": "enviado"})],
    "/tiempo/exportar": [("/tiempo/exportar", RANGO, "horas", RANGO)],
    "/pedidos/facturas/exportar": [("/pedidos/facturas/exportar", RANGO, "facturas_compra", RANGO)],
    "/importar/{tipo}/plantilla": [("/importar/productos/plantilla", {"con_datos": 1}, "productos", {}),
                                   ("/importar/repuestos/plantilla", {"con_datos": 1}, "repuestos", {})],
}
# Descargas que no son una lista de datos, o que se anotan de otra manera
APARTE = {"/pedidos/{pedido_id}/csv": "un pedido suelto, para mandárselo al proveedor",
          "/backups/{nombre}/descargar": "copia_descargada"}


def _filas_del_csv(r) -> int:
    texto = r.content.decode("utf-8-sig")
    return len([x for x in texto.splitlines() if x and not x.startswith("sep=")]) - 1


@pytest.mark.parametrize("formato", ["csv", "xlsx"])
@pytest.mark.parametrize("url,filtros,que,anota", [c for casos in SALIDAS.values() for c in casos])
def test_cada_exportacion(client, admin, make_part, make_user, make_ticket, anotado, url, filtros, que, anota, formato):
    make_part()
    client.post("/products/", headers=admin, json={"marca": "Acme", "modelo": "Uno", "categoria": "Notebook", "periodo_garantia_meses": 12})
    make_ticket(make_user()[0])
    anotado()
    r = client.get(url, headers=admin, params={"formato": formato, **filtros})
    assert r.status_code == 200, r.text
    (accion, detalle), = anotado()
    assert accion == "exporto" and (detalle["que"], detalle["formato"], detalle.get("filtros", {})) == (que, formato, anota)
    if formato == "csv" and que != "facturas_compra":        # esa planilla lleva un título arriba
        assert detalle["filas"] == _filas_del_csv(r)


def test_la_plantilla_vacia_no_lleva_datos(client, admin, anotado):
    assert client.get("/importar/productos/plantilla", headers=admin).status_code == 200
    assert anotado() == []


def test_de_lo_escrito_en_un_filtro_queda_que_se_uso(client, admin, make_user, make_ticket, anotado):
    """Lo que se busca suele ser el nombre, el mail o el teléfono de un cliente."""
    h, u = make_user()
    make_ticket(h)
    client.patch(f"/users/{u['id']}", headers=admin, json={"nombre": "Ramona Quiroga", "telefono": "1155554444"})
    anotado()
    client.get("/export/tickets", headers=admin, params={"cliente": "Ramona", "q": "Quiroga", "producto": "Notebook de Ramona",
                                                         "estado": "Nuevo,Reparado", "garantia": "si", "tecnico": "yo", "cliente_id": u["id"]})
    client.get("/envios/exportar", headers=admin, params={"destino": "Casa de Ramona Quiroga"})
    filas = anotado()
    assert [d["filtros"] for _, d in filas] == [
        {"estado": ["Nuevo", "Reparado"], "tecnico": ["yo"], "cliente": True, "cliente_id": u["id"], "producto": True, "garantia": True, "q": True},
        {"destino": True}]
    assert not re.search("ramona|quiroga|5555", json.dumps(filas), re.I)


def test_exporta_un_tecnico(client, make_user, anotado):
    h, u = make_user("tecnico")
    anotado()
    assert client.get("/export/usuarios", headers=h).status_code == 403
    assert client.get("/export/nada", headers=h).status_code == 404
    assert anotado(quien=u["username"]) == []
    assert client.get("/tiempo/exportar", headers=h, params=RANGO).status_code == 200
    assert [d["que"] for _, d in anotado(quien=u["username"])] == ["horas"]


def test_toda_descarga_de_datos_se_anota():
    bajan = {r.path for r in _rutas() if hasattr(r, "endpoint") and "GET" in (r.methods or ())
             and re.search(r"attachment;|media_type=\"application/zip\"", inspect.getsource(r.endpoint))}
    assert bajan == set(SALIDAS) | set(APARTE)


# ── Copias y Power BI ────────────────────────────────────────────────────────
def test_copias_de_seguridad(client, admin, anotado, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "copias")
    nombre = client.post("/backups", headers=admin).json()["nombre"]
    segunda_copia.esperar(5)
    assert anotado() == []                                     # hacer una no se lleva nada
    assert client.get(f"/backups/{nombre}/descargar", headers=admin).status_code == 200
    assert anotado() == [("copia_descargada", {"nombre": nombre})]
    assert client.delete(f"/backups/{nombre}", headers=admin).status_code == 204
    assert anotado() == [("copia_borrada", {"nombre": nombre})]
    assert client.get(f"/backups/{nombre}/descargar", headers=admin).status_code == 404
    assert client.delete(f"/backups/{nombre}", headers=admin).status_code == 404
    assert anotado() == []


def test_accesos_de_power_bi(client, admin, anotado):
    t = client.post("/bi/tokens", headers=admin, json={"nombre": "Tablero del dueño", "incluir_clientes": True}).json()
    filas = anotado()
    esperado = {"id": t["id"], "nombre": "Tablero del dueño", "con_clientes": True}
    assert filas == [("bi_token_creado", esperado)] and t["token"] not in str(filas)
    assert client.delete(f"/bi/tokens/{t['id']}", headers=admin).status_code == 204
    assert anotado() == [("bi_token_revocado", esperado)]
    client.delete(f"/bi/tokens/{t['id']}", headers=admin)       # ya estaba revocado
    assert anotado() == []


# ── Precios, borrados y rastros ──────────────────────────────────────────────
@pytest.fixture
def parte(client, admin, make_part):
    """Un repuesto de $ 1.000 y cómo se lo nombra."""
    r = make_part(precio=1000)
    return r, {"tipo": "repuesto", "id": r["id"], "nombre": r["codigo"]}


def test_el_precio_de_un_repuesto_desde_su_ficha(client, admin, parte, anotado):
    r, nombrado = parte
    ficha = {"nombre": r["nombre"], "codigo": r["codigo"], "proveedor": "Prov", "stock_minimo": 0}
    assert client.put(f"/parts/{r['id']}", headers=admin, json={**ficha, "precio": 1500}).status_code == 200
    assert anotado() == [("repuesto_precio", {**nombrado, "antes": 1000, "despues": 1500})]
    client.put(f"/parts/{r['id']}", headers=admin, json={**ficha, "precio": 1500, "stock": 9})        # cambia otra cosa
    client.put(f"/parts/{r['id']}", headers=admin, json=ficha)                                        # sin el precio
    assert client.put(f"/parts/{r['id']}", headers=admin, json={**ficha, "precio": 9, "stock_minimo": -1}).status_code == 400
    assert anotado() == []
    assert client.put(f"/parts/{r['id']}/precio", headers=admin, json={"precio": 1000}).status_code == 200     # al anular una recepción
    client.put(f"/parts/{r['id']}/precio", headers=admin, json={"precio": 1000})
    assert anotado() == [("repuesto_precio", {**nombrado, "antes": 1500, "despues": 1000})]


def test_el_precio_al_recibir_un_pedido_una_fila_por_repuesto(client, admin, make_part, anotado):
    partes = [make_part(precio=1000) for _ in range(3)]
    p = client.post("/pedidos/", headers=admin, json={"proveedor": "Prov", "items": [{"repuesto_id": r["id"], "cantidad": 2} for r in partes]}).json()
    client.post(f"/pedidos/{p['id']}/enviar", headers=admin, json={})
    de = {i["repuesto_id"]: i["id"] for i in p["items"]}
    llego = lambda precios, **extra: client.post(f"/pedidos/{p['id']}/recibir", headers=admin, json={
        "items": [{"item_id": de[r["id"]], "cantidad": 1, "precio": x} for r, x in zip(partes, precios)], **extra})
    assert llego([1100, 1200, 1000]).status_code == 200
    assert anotado() == []                                     # sin «actualizar precio», el catálogo no cambia
    assert llego([1100, 1000, 1300], actualizar_precio=True).status_code == 200
    assert anotado() == [("repuesto_precio", {"tipo": "repuesto", "id": r["id"], "nombre": r["codigo"], "antes": 1000, "despues": x, "pedido": p["id"]})
                         for r, x in ((partes[0], 1100), (partes[2], 1300))]


def test_una_importacion_es_una_sola_fila(client, admin, make_part, anotado):
    a, b, c = [make_part(precio=1000)["codigo"] for _ in range(3)]
    planilla = ("Código;Descripción;Precio de compra\n" + f"{a};Uno;1.250,50\n{b};Dos;1000\n{c};Tres;900\nNUEVO-{a};Nuevo;50\n").encode()
    subir = lambda url, contenido: client.post(url, headers=admin, files={"archivo": ("lista diciembre.csv", contenido)})
    assert subir("/importar/repuestos/vista-previa", planilla).status_code == 200
    assert anotado() == []
    assert subir("/importar/repuestos", planilla).status_code == 200
    assert anotado() == [("importo", {"que": "repuestos", "archivo": "lista diciembre.csv", "creados": 1, "actualizados": 3,
                                      "precios": [[a, 1000, 1250.5], [c, 1000, 900]]})]
    assert subir("/importar/repuestos", planilla).status_code == 200      # la misma otra vez: no cambia nada
    assert subir("/importar/repuestos", b"nada").status_code == 400
    assert anotado() == []
    assert subir("/importar/productos", f"Marca;Modelo\nAcme;{a}\n".encode()).status_code == 200
    assert anotado() == [("importo", {"que": "productos", "archivo": "lista diciembre.csv", "creados": 1, "actualizados": 0})]


def test_borrar_un_producto_o_un_repuesto(client, admin, parte, make_user, make_ticket, anotado):
    r, nombrado = parte
    prod = client.post("/products/", headers=admin, json={"marca": "Acme", "modelo": f"Borrable {r['id']}", "categoria": "Notebook",
                                                          "periodo_garantia_meses": 12}).json()
    assert client.delete(f"/parts/{r['id']}", headers=admin).status_code == 204
    assert client.delete(f"/products/{prod['id']}", headers=admin).status_code == 204
    assert anotado() == [("repuesto_borrado", {**nombrado, "descripcion": r["nombre"]}),
                         ("producto_borrado", {"tipo": "producto", "id": prod["id"], "nombre": f"Acme Borrable {r['id']}"})]


def test_lo_que_no_se_pudo_borrar_no_se_anota(client, admin, parte, make_user, make_ticket, anotado):
    r, _ = parte
    client.post("/stock/reposicion", headers=admin, params={"repuesto_id": r["id"], "cantidad": 1})     # ya tiene un movimiento
    anotado()
    assert client.delete(f"/parts/{r['id']}", headers=admin).status_code == 400
    assert client.delete("/parts/999999999", headers=admin).status_code == 404
    assert client.delete("/products/999999999", headers=admin).status_code == 404
    assert anotado() == []


def test_la_nota_de_un_movimiento_de_stock(client, admin, parte, anotado):
    r, nombrado = parte
    m = client.post("/stock/reposicion", headers=admin, params={"repuesto_id": r["id"], "cantidad": 1, "nota": "Compra de mostrador"}).json()
    anotado()
    for _ in range(2):                                         # la segunda vez no cambia nada
        assert client.patch(f"/stock/history/{m['id']}", headers=admin, json={"nota": "Ajuste"}).status_code == 200
    assert anotado() == [("stock_nota", {**nombrado, "antes": "Compra de mostrador", "despues": "Ajuste"})]


@pytest.fixture
def fallar(client):
    """Ingresos fallidos, y al final ninguno: cuentan para la conexión, que es una sola."""
    borrar = lambda: client.delete("/config/login-attempts", headers=login(client, "admin", ADMIN_PASSWORD))
    borrar()

    def _fallar(usuario, veces=1):
        for _ in range(veces):
            client.post("/login", data={"username": usuario, "password": "no-es-esta"})
    yield _fallar
    borrar()


def test_borrar_intentos_de_ingreso(client, admin, make_user, fallar, anotado):
    _, tec = make_user("tecnico")
    _, cli = make_user()
    anotado()
    client.delete("/config/login-attempts", headers=admin)
    assert anotado() == []                                     # no había nada que borrar
    for u in (tec["username"], cli["username"], "lo-que-escribi"):
        fallar(u)
    lista = {f["clave"]: f for f in client.get("/config/login-attempts/stats", headers=admin).json()}
    inventado, = [c for c in lista if c.startswith("?")]
    borrar = lambda **q: client.delete("/config/login-attempts", headers=admin, params=q)
    borrar(usuario=tec["username"])
    borrar(usuario=cli["username"], ip="testclient")
    borrar(usuario=inventado)
    fallar(tec["username"], 2)
    borrar(ip="testclient")
    fallar(tec["username"])
    borrar()
    filas = anotado()
    assert filas == [("intentos_borrados", d) for d in (
        {"tipo": "usuario", "id": tec["id"], "nombre": tec["username"], "cuantos": 1},
        {"tipo": "cliente", "id": cli["id"], "cuantos": 1, "conexion": "testclient"},
        {"tipo": "nadie", "cuantos": 1},
        {"cuantos": 2, "conexion": "testclient"},
        {"cuantos": 1})]
    assert inventado not in str(filas) and "lo-que-escribi" not in str(filas)


# ── La pantalla ──────────────────────────────────────────────────────────────
def _leer(client, h, **filtros):
    r = client.get("/auditoria", headers=h, params=filtros)
    assert r.status_code == 200, r.text
    return r.json()


def test_solo_lo_lee_un_administrador_y_nadie_lo_cambia(client, make_user):
    assert client.get("/auditoria", headers=make_user("tecnico")[0]).status_code == 403
    assert {(r.path, *r.methods) for r in _rutas() if "auditoria" in getattr(r, "path", "")} == {("/auditoria", "GET")}


def test_del_mas_nuevo_al_mas_viejo_con_quien_desde_donde_y_cuando(client, admin, make_user):
    _, u = make_user("tecnico")
    client.patch(f"/users/{u['id']}", headers=admin, json={"rol": "administrador"})
    client.patch(f"/users/{u['id']}", headers=admin, json={"activo": False})
    dos = _leer(client, admin)["filas"][:2]
    assert [f["accion"] for f in dos] == ["usuario_activo", "usuario_rol"]
    f = dos[1]
    assert f["usuario"] == "admin" and f["ip"] == "testclient" and f["tema"] == "usuarios" and f["fecha"].endswith("Z")
    assert f["detalle"] == {"tipo": "usuario", "id": u["id"], "nombre": u["username"], "antes": "tecnico", "despues": "administrador"}


def test_filtros(client, admin, make_user, ajustar):
    h, u = make_user("tecnico")
    client.get("/export/productos", headers=h)
    ajustar(tarifa_hora=4321)
    todo = _leer(client, admin)
    assert {"id": u["id"], "nombre": u["username"]} in todo["usuarios"]
    assert todo["usuarios"] == sorted(todo["usuarios"], key=lambda x: x["nombre"].lower())
    assert {f["usuario"] for f in _leer(client, admin, usuario_id=u["id"])["filas"]} == {u["username"]}
    assert {f["accion"] for f in _leer(client, admin, tema="ajustes")["filas"]} == {"ajustes"}
    assert _leer(client, admin, tema="copias", usuario_id=u["id"])["filas"] == []
    assert client.get("/auditoria", headers=admin, params={"tema": "chismes"}).status_code == 422


def _envejecer(id_, dias):
    with database.SessionLocal() as db:
        db.get(models.Auditoria, id_).fecha = utcnow() - timedelta(days=dias)
        db.commit()


def test_el_periodo_cuenta_dias_enteros(client, admin, make_user):
    make_user("tecnico")
    f = _leer(client, admin, dias=1)["filas"][0]
    _envejecer(f["id"], 2)
    ids = lambda dias: {x["id"] for x in _leer(client, admin, dias=dias)["filas"]}
    assert f["id"] not in ids(1) and f["id"] in ids(7) and f["id"] in ids(0)
    _envejecer(f["id"], 60)
    assert f["id"] not in ids(30) and f["id"] in ids(90)
    _envejecer(f["id"], 0)


def test_de_a_paginas(client, admin, make_user, monkeypatch):
    monkeypatch.setattr(auditoria, "POR_PAGINA", 2)
    for _ in range(3):
        make_user("tecnico")
    una = _leer(client, admin)
    assert len(una["filas"]) == 2 and una["hay_mas"]
    otra = _leer(client, admin, antes_de=una["filas"][-1]["id"])
    assert otra["filas"][0]["id"] < una["filas"][-1]["id"]
    monkeypatch.setattr(auditoria, "POR_PAGINA", 1000)
    assert not _leer(client, admin)["hay_mas"]


def test_los_ajustes_se_muestran_con_su_nombre(client, admin, ajustar):
    ajustar(pdf_modo="servidor", tarifa_hora=1)
    ajustar(pdf_modo="navegador", tarifa_hora=2, smtp_password="Otra-mas-9")
    cambios = {c["clave"]: c for c in _leer(client, admin, tema="ajustes")["filas"][0]["detalle"]["cambios"]}
    assert cambios["pdf_modo"] == {"clave": "pdf_modo", "etiqueta": "Cómo se generan los documentos", "moneda": False, "opcion": True,
                                   "antes": "PDF generado por el servidor", "despues": "Imprimir desde el navegador"}
    assert cambios["tarifa_hora"]["moneda"] and cambios["tarifa_hora"]["despues"] == 2 and not cambios["tarifa_hora"]["opcion"]
    assert "despues" not in cambios["smtp_password"] and cambios["smtp_password"]["etiqueta"] == "Contraseña del correo"
    client.put("/config/sistema/login_bloqueo_segundos", headers=admin, json={"valor": "601"})
    c, = _leer(client, admin, tema="ajustes")["filas"][0]["detalle"]["cambios"]
    client.put("/config/sistema/login_bloqueo_segundos", headers=admin, json={"valor": "600"})
    assert c["etiqueta"] == "Tiempo de bloqueo del ingreso (segundos)" and (c["antes"], c["despues"]) == (600, 601)


def test_los_nombres_de_los_ajustes_estan_traducidos():
    """La pantalla los pide con una variable, y así test_traducidos.py no los ve."""
    nombres = [d.get("en_registro") or d["label"] for d in [*ajustes.DEFS.values(), *ingresos.LIMITES.values()]
               if not d.get("oculto") or d is ajustes.DEFS["copia_segunda_carpeta"]]
    assert not faltan((n, n) for n in nombres)


def test_a_un_cliente_se_lo_muestra_por_su_nombre_de_hoy(client, admin, make_user):
    """En la fila va el número; el nombre sale de su ficha mientras exista."""
    _, u = make_user()
    ultima = lambda: _leer(client, admin, tema="usuarios")["filas"][0]["detalle"]
    assert ultima() == {"tipo": "cliente", "id": u["id"], "nombre": u["nombre"], "despues": "cliente"}
    client.patch(f"/users/{u['id']}/profile", headers=admin, json={"nombre": "Nombre Corregido"})
    assert ultima()["nombre"] == "Nombre Corregido"
    client.delete(f"/users/{u['id']}", headers=admin)
    assert "nombre" not in ultima()
    # SQLite vuelve a usar el número del último borrado: ese otro cliente no es el de estas filas
    _, otro = make_user()
    if otro["id"] == u["id"]:
        filas = [f["detalle"] for f in _leer(client, admin, tema="usuarios")["filas"][:4]]
        assert [d.get("nombre") for d in filas] == [otro["nombre"], None, None, None]


def test_lo_viejo(client, admin, make_user, make_ticket, anotado):
    """El alta de un ticket ya no se anota (está en su historial) y lo anotado antes no se muestra."""
    h, u = make_user()
    anotado()
    make_ticket(h)
    assert anotado(quien=u["username"]) == []
    with database.SessionLocal() as db:
        db.add(models.Auditoria(usuario_id=1, accion="CREATE_TICKET", detalle="Ticket creado: RMA-1 para SN1", ip_address="1.2.3.4"))
        db.add(models.Auditoria(accion="RECUPERAR_ACCESO", detalle="Clave temporal para «druiz» generada desde la PC del servidor", ip_address=""))
        db.commit()
    f, siguiente = _leer(client, admin)["filas"][:2]
    assert f["accion"] == "clave_recuperada" and f["usuario"] is None and f["detalle"] == {"tipo": "usuario", "nombre": "druiz"}
    assert siguiente["accion"] != "CREATE_TICKET"
    with database.SessionLocal() as db:
        db.query(models.Auditoria).filter(models.Auditoria.accion.in_(["CREATE_TICKET", "RECUPERAR_ACCESO"])).delete()
        db.commit()


def test_la_pantalla_sabe_decir_cada_cosa():
    js = (RAIZ / "frontend/js/auditoria.js").read_text(encoding="utf-8")
    claves = lambda desde: set(re.findall(r"(\w+): (?:\(|INGRESO|CLIENTE)", js[js.index(desde):].split("\n    };")[0]))
    assert claves("const FRASES") == set(auditoria.TEMA_DE)
    assert claves("const LISTAS") == {que for casos in SALIDAS.values() for _, _, que, _ in casos}
    assert claves("const FILTROS") == set(filtros.Filtros.__dataclass_fields__) | {"destino"}
    html = (RAIZ / "frontend/partials/admin.html").read_text(encoding="utf-8")
    temas = html[html.index('id="registro-tema"'):].split("</select>")[0]
    assert set(re.findall(r'value="(\w+)"', temas)) == set(auditoria.TEMAS)


def test_a_los_dos_anios_se_borra(client, admin, make_user):
    make_user("tecnico")
    make_user("tecnico")
    a, b = [f["id"] for f in _leer(client, admin)["filas"][:2]]
    _envejecer(a, 729)
    _envejecer(b, 731)
    with database.SessionLocal() as db:
        assert auditoria.limpiar(db) == 1
    ids = {f["id"] for f in _leer(client, admin, dias=0)["filas"]}
    assert a in ids and b not in ids


def test_una_accion_sin_tema_no_se_puede_anotar(client):
    with database.SessionLocal() as db, pytest.raises(KeyError):
        auditoria.registrar(db, None, "inventada")

