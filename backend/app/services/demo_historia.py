"""
demo_historia.py — Historia de ejemplo de varios meses, para probar los informes
(Finanzas, Power BI / Tableau) con datos que se parezcan a un taller real:
proveedores con sus condiciones, repuestos con precios que suben mes a mes,
pedidos enviados y recibidos (a veces en parte, a veces tarde, con el precio real
de la factura), tickets que pasan por sus estados, presupuestos aprobados y
rechazados, horas de los técnicos, consumo de repuestos, reingresos y la foto
diaria del stock.

Los datos (proveedores, repuestos, técnicos, clientes, productos, fallas y los
parámetros de la simulación) están en datos_demo/historia.json; acá solo está
la lógica. Todo queda marcado como ejemplo: «Borrar datos de ejemplo» lo saca
junto con el resto. Solo se carga en un sistema sin tickets reales.
"""
import random
from datetime import datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import auth, models
from . import datos_demo, facturas_compra
from ..timeutils import utc_to_local, utcnow



def _hora(r: random.Random, dia: datetime) -> datetime:
    """Un horario de taller (de 9 a 18, hora de Argentina = UTC-3) ese día, en UTC."""
    return datetime.combine(dia.date(), time(12, 0)) + timedelta(minutes=r.randint(0, 9 * 60))


def crear(db: Session, admin: models.Usuario, meses: int | None = None, semilla: int | None = None) -> dict:
    from .setup import hay_tickets_reales
    from .ticket_service import generate_rma_number
    if hay_tickets_reales(db):
        raise HTTPException(400, "Ya hay tickets reales: la historia de ejemplo solo se carga en un sistema de prueba.")
    if db.query(models.PedidoProveedor.id).filter(models.PedidoProveedor.demo.is_(True)).first():
        raise HTTPException(400, "La historia de ejemplo ya está cargada.")
    D = datos_demo.cargar("historia")
    P = D["simulacion"]
    meses = meses or D["meses"]
    r = random.Random(D["semilla"] if semilla is None else semilla)
    inflacion = D["inflacion_mensual"]
    ahora = utcnow()
    inicio = (ahora - timedelta(days=30 * meses)).replace(hour=12, minute=0, second=0, microsecond=0)
    dias = (ahora.date() - inicio.date()).days
    clave = lambda: f"{r.randrange(16**4):04x}"

    # ── Gente, productos, proveedores y repuestos ───────────────────────────
    tecnicos = []
    for t in D["tecnicos"]:
        u = models.Usuario(username=f"{t['usuario']}_{clave()}", nombre=t["nombre"], rol=models.UserRole.TECNICO.value,
                           password_hash=auth.get_password_hash(clave() * 8), demo=True, activo=True)
        db.add(u)
        tecnicos.append(u)
    clientes = []
    for c in D["clientes"]:
        u = models.Usuario(username=f"ejemplo_{c['nombre'].split()[0].lower()}_{clave()}", nombre=f"{c['nombre']} (ejemplo)",
                           rol=models.UserRole.CLIENTE.value, tipo_cliente=c["tipo"],
                           password_hash=auth.get_password_hash(clave() * 8), demo=True, activo=True)
        db.add(u)
        clientes.append(u)
    productos = []
    for pr in D["productos"]:
        p = models.Producto(marca=pr["marca"], modelo=f"{pr['modelo']} (ejemplo)", categoria=pr["categoria"],
                            periodo_garantia_meses=pr["garantia_meses"], demo=True)
        db.add(p)
        productos.append(p)
    proveedores = []
    from . import proveedores as svc_prov
    for pv in D["proveedores"]:
        nombre = pv["nombre"]
        existente = svc_prov.buscar(db, nombre)
        p = existente or models.Proveedor(nombre=nombre, clave=svc_prov.clave(nombre), demo=True)
        p.razon_social, p.cuit, p.condicion_pago = pv["razon_social"], pv["cuit"], pv["condicion_pago"]
        p.demora_dias = pv["demora_pactada_dias"]
        p.email = p.email or f"ventas@{svc_prov.clave(nombre)}.example"
        db.add(p)
        proveedores.append(p)
    db.flush()
    prov_de = {pv["nombre"]: p for pv, p in zip(D["proveedores"], proveedores)}
    repuestos, stock, costo_base = [], {}, {}
    uso = {}   # categoría de producto → repuestos que suele llevar
    for rd in D["repuestos"]:
        rep = db.query(models.Repuesto).filter_by(codigo=rd["codigo"]).first()
        if rep is None:
            rep = models.Repuesto(nombre=f"{rd['nombre']} (ejemplo)", codigo=rd["codigo"], categoria="Ejemplo", demo=True)
            db.add(rep)
        pv = prov_de[rd["proveedor"]]
        rep.proveedor_id, rep.proveedor = pv.id, pv.nombre
        rep.stock_minimo, rep.precio = rd["stock_minimo"], rd["costo_inicial"]
        repuestos.append(rep)
        stock[rd["codigo"]], costo_base[rd["codigo"]] = rd["stock_inicial"], rd["costo_inicial"]
        for cat in rd["se_usa_en"]:
            uso.setdefault(cat, []).append(len(repuestos) - 1)
    db.flush()

    def costo(rep, cuando: datetime) -> float:
        m = (cuando - inicio).days / 30
        return round(costo_base[rep.codigo] * (1 + inflacion) ** m, 2)

    movs = []   # (fecha, repuesto, cantidad)

    def mover(rep, cantidad, cuando, tipo, costo_u, ticket=None, item=None, nota=None, usuario=None):
        anterior = stock[rep.codigo]
        if anterior + cantidad < 0:      # sin stock: ese repuesto se consiguió por otro lado
            return
        stock[rep.codigo] = anterior + cantidad
        db.add(models.StockMovimiento(repuesto_id=rep.id, usuario_id=(usuario or admin).id, tipo=tipo, cantidad=cantidad,
                                      stock_anterior=anterior, stock_nuevo=stock[rep.codigo], fecha=cuando,
                                      ticket_id=ticket.id if ticket else None, pedido_item_id=item.id if item else None,
                                      costo_unitario=costo_u, nota=nota))
        movs.append((cuando, rep, cantidad))

    eventos = []   # (fecha, función) para que stock y movimientos sigan el orden del tiempo

    # ── Tickets: de 4 a 8 por semana ────────────────────────────────────────
    n_tickets = n_aprob = 0
    tickets = []
    consumos = []   # (fecha, repuesto, ticket, técnico): se aplican después, junto con las reposiciones

    def tarifa_de(cuando):
        return round(D["tarifa_hora_inicial"] * (1 + inflacion) ** ((cuando - inicio).days / 30), -2)
    for dia in range(dias):
        cuando = inicio + timedelta(days=dia)
        if cuando.weekday() == 6:
            continue
        for _ in range(1 if r.random() < 0.8 else 2):
            if r.random() < 0.15:
                continue
            ingreso = _hora(r, cuando)
            prod = r.choice(productos)
            cli = r.choice(clientes)
            tec = r.choice(tecnicos)
            garantia = r.random() < P["prob_garantia"]
            t = models.Ticket(numero_rma=generate_rma_number(db, models.UserRole.ADMINISTRADOR.value),
                              usuario_id=cli.id, producto_id=prod.id, producto=f"{prod.marca} {prod.modelo}",
                              numero_serie=f"EJH{dia:03d}{r.randint(100, 999)}", fecha_compra=ingreso - timedelta(days=r.randint(60, 700)),
                              en_garantia=garantia, descripcion=r.choice(D["fallas"]), estado=models.TicketStatus.NUEVO.value,
                              prioridad="Alta" if cli.tipo_cliente == "empresa" else r.choice(["Normal", "Normal", "Baja"]),
                              tecnico_asignado=tec.id, fecha_creacion=ingreso, fecha_actualizacion=ingreso, demo=True)
            t.deadline_sla = ingreso + timedelta(hours=P["sla_horas_por_prioridad"].get(t.prioridad, 72))
            db.add(t)
            db.flush()
            n_tickets += 1
            tickets.append(t)
            camino = [(models.TicketStatus.NUEVO.value, ingreso)]
            momento = ingreso + timedelta(hours=r.uniform(2, 30))
            camino.append((models.TicketStatus.DIAGNOSTICO.value, momento))
            # Presupuesto: casi todos los que no son garantía
            usa = r.sample(uso.get(prod.categoria, []), k=min(len(uso.get(prod.categoria, [])), r.randint(1, 2)))
            minutos = [r.randint(*P["minutos_por_tramo"]) for _ in range(r.randint(*P["tramos_por_ticket"]))]   # trabajo que va a llevar
            pres = None
            if not garantia or r.random() < P["prob_presupuesto_en_garantia"]:
                env = momento + timedelta(hours=r.uniform(4, 48))
                respuesta = env + timedelta(hours=r.uniform(3, 96))
                estado_p = "aprobado" if r.random() < P["prob_aprobado"] else "rechazado"
                if respuesta > ahora:
                    estado_p, respuesta = "enviado", None
                pres = models.Presupuesto(ticket_id=t.id, estado=estado_p, version=1, notas="Presupuesto de ejemplo",
                                          fecha_creacion=env, fecha_actualizacion=respuesta or env, creado_por=admin.id)
                db.add(pres)
                db.flush()
                for i in usa:
                    rep = repuestos[i]
                    c = costo(rep, env)
                    db.add(models.PresupuestoItem(presupuesto_id=pres.id, descripcion=rep.nombre, cantidad=1,
                                                  costo_interno=c, precio_cliente=round(c * r.uniform(*P["margen_repuesto"]), -2),
                                                  repuesto_id=rep.id))
                # La mano de obra se cobra por las horas que lleva, con su margen
                mano = round(sum(minutos) / 60 * tarifa_de(env) * r.uniform(*P["margen_mano_obra"]), -2)
                db.add(models.PresupuestoItem(presupuesto_id=pres.id, descripcion="Mano de obra", cantidad=1,
                                              costo_interno=0, precio_cliente=mano))
                if estado_p == "aprobado":
                    n_aprob += 1
            aprobado = pres is None or pres.estado == "aprobado"
            if pres is not None and pres.estado != "aprobado":
                fin = (pres.fecha_actualizacion if pres.estado == "rechazado" else None)
                if fin:
                    camino.append((models.TicketStatus.CERRADO.value, fin + timedelta(hours=r.uniform(24, 96))))
            else:
                momento = (pres.fecha_actualizacion if pres else momento) + timedelta(hours=r.uniform(1, 8))
                if r.random() < P["prob_espera_repuesto"]:
                    camino.append((models.TicketStatus.ESPERA_REPUESTO.value, momento))
                    momento += timedelta(days=r.uniform(1, 6))
                camino.append((models.TicketStatus.REPARACION.value, momento))
                trabajo = momento
                momento += timedelta(hours=r.uniform(3, 40))
                camino.append((models.TicketStatus.REPARADO.value, momento))
                camino.append((models.TicketStatus.CERRADO.value, momento + timedelta(days=r.uniform(0.5, 9))))
                # Repuestos usados (consumo) y horas
                for i in (usa if trabajo <= ahora else []):
                    consumos.append((trabajo, repuestos[i], t, tec))
                ini = trabajo
                for m in minutos:
                    ini += timedelta(minutes=r.randint(0, 180))
                    if ini + timedelta(minutes=m) > ahora:
                        break
                    db.add(models.TiempoTrabajo(ticket_id=t.id, usuario_id=tec.id, inicio=ini,
                                                fin=ini + timedelta(minutes=m), manual=True, tarifa_hora=tarifa_de(ini)))
                    ini += timedelta(minutes=m)
            camino = [(e, f) for e, f in camino if f <= ahora]
            for (ant, _), (nuevo, f) in zip([(None, None)] + camino[:-1], camino):
                db.add(models.HistorialEstado(ticket_id=t.id, tipo_evento=models.EventoHistorial.CAMBIO_ESTADO.value,
                                              estado_anterior=ant, estado_nuevo=nuevo, usuario_id=tec.id, fecha=f,
                                              detalle="Historia de ejemplo"))
            t.estado, t.fecha_actualizacion = camino[-1][0], camino[-1][1]
            if t.estado == models.TicketStatus.CERRADO.value:
                t.fecha_cierre = camino[-1][1]
            if t.estado in (models.TicketStatus.REPARADO.value, models.TicketStatus.CERRADO.value) and aprobado:
                t.fecha_listo = next((f for e, f in camino if e == models.TicketStatus.REPARADO.value), None)

    # Reingresos: algunos equipos vuelven dentro de la garantía de la reparación
    cerrados = [t for t in tickets if t.estado == models.TicketStatus.CERRADO.value and t.fecha_cierre
                and t.fecha_cierre < ahora - timedelta(days=20)]
    for orig in r.sample(cerrados, k=min(len(cerrados), max(1, len(tickets) // P["un_reingreso_cada_tickets"]))):
        vuelta = orig.fecha_cierre + timedelta(days=r.randint(5, 40))
        if vuelta > ahora:
            continue
        t = models.Ticket(numero_rma=generate_rma_number(db, models.UserRole.ADMINISTRADOR.value), usuario_id=orig.usuario_id,
                          producto_id=orig.producto_id, producto=orig.producto, numero_serie=orig.numero_serie,
                          fecha_compra=orig.fecha_compra, en_garantia=True, descripcion=f"Volvió: {orig.descripcion.lower()}",
                          estado=models.TicketStatus.DIAGNOSTICO.value, prioridad="Alta", tecnico_asignado=orig.tecnico_asignado,
                          reingreso_de=orig.id, reingreso_garantia=True, fecha_creacion=vuelta, fecha_actualizacion=vuelta,
                          demo=True)
        db.add(t)
        db.flush()
        n_tickets += 1
        for ant, nuevo, f in ((None, models.TicketStatus.NUEVO.value, vuelta),
                              (models.TicketStatus.NUEVO.value, models.TicketStatus.DIAGNOSTICO.value, vuelta + timedelta(hours=3))):
            if f <= ahora:
                db.add(models.HistorialEstado(ticket_id=t.id, tipo_evento=models.EventoHistorial.CAMBIO_ESTADO.value,
                                              estado_anterior=ant, estado_nuevo=nuevo, fecha=f, detalle="Reingreso de ejemplo"))

    # ── Pedidos a proveedor: se repone lo que queda en el mínimo ────────────
    # Se simula el stock semana a semana con el consumo de los tickets y las
    # llegadas; cuando un repuesto queda en el mínimo (contando lo ya pedido) se
    # le pide a su proveedor hasta unas tres veces el mínimo.
    n_pedidos = 0
    sim = dict(stock)
    pend = {rep.codigo: 0 for rep in repuestos}
    llegadas = []   # (fecha, código, llegó, pedido)
    cons = sorted(consumos, key=lambda c: c[0])
    k = 0
    for semana in range(dias // 7 + 1):
        corte = inicio + timedelta(days=semana * 7)
        while k < len(cons) and cons[k][0] <= corte:
            sim[cons[k][1].codigo] = max(0, sim[cons[k][1].codigo] - 1)
            k += 1
        for ll in [ll for ll in llegadas if ll[0] <= corte]:
            sim[ll[1]] += ll[2]
            pend[ll[1]] -= ll[3]
            llegadas.remove(ll)
        for ip, prov in enumerate(proveedores):
            real_media, llega = D["proveedores"][ip]["demora_real_media_dias"], D["proveedores"][ip]["prob_llega_completo"]
            faltan = [rep for rep in repuestos if rep.proveedor_id == prov.id
                      and sim[rep.codigo] + pend[rep.codigo] <= rep.stock_minimo]
            creado = _hora(r, corte + timedelta(days=r.randint(0, 2)))
            if not faltan or creado > ahora:
                continue
            envio = creado + timedelta(hours=r.randint(1, 30))
            recepcion = envio + timedelta(days=max(1, r.gauss(real_media, 1.5)))
            estado = "recibido" if recepcion <= ahora else "enviado"
            p = models.PedidoProveedor(proveedor=prov.nombre, proveedor_id=prov.id, estado=estado, creado_por=admin.id,
                                       fecha_creacion=creado, fecha_envio=envio, demo=True,
                                       fecha_recepcion=recepcion if estado == "recibido" else None,
                                       notas="Pedido de ejemplo")
            db.add(p)
            db.flush()
            n_pedidos += 1
            incompleto = False
            for rep in faltan:
                cant = max(3, rep.stock_minimo * P["reponer_hasta_veces_minimo"] - sim[rep.codigo] - pend[rep.codigo])
                pend[rep.codigo] += cant
                precio = costo(rep, creado)
                item = models.PedidoItem(pedido_id=p.id, repuesto_id=rep.id, cantidad=cant, precio=precio)
                db.add(item)
                db.flush()
                if estado == "recibido":
                    llego = cant if r.random() < llega else max(1, cant - r.randint(1, 3))
                    incompleto |= llego < cant
                    real = round(precio * (1 + r.uniform(*P["variacion_precio_factura"])), 2)
                    item.recibido, item.precio_real = llego, real
                    llegadas.append((recepcion, rep.codigo, llego, cant))
                    eventos.append((recepcion, lambda rep=rep, llego=llego, real=real, item=item, p=p:
                                    mover(rep, llego, p.fecha_recepcion, "reposicion", real, item=item,
                                          nota=f"Pedido N° {p.id} a {p.proveedor}")))
            if estado == "recibido":
                facturas_compra.agregar(p, f"A-0003-{r.randint(10000, 99999):08d}", utc_to_local(recepcion).date(), None)
                if incompleto and r.random() < P["prob_cancelar_incompleto"]:
                    p.estado = "cancelado"
    for trabajo, rep, t, tec in consumos:
        eventos.append((trabajo, lambda rep=rep, trabajo=trabajo, t=t, tec=tec:
                        mover(rep, -1, trabajo, "consumo", costo(rep, trabajo), ticket=t, usuario=tec,
                              nota=f"Usado en {t.numero_rma}")))

    # ── Stock en orden de tiempo y foto diaria ──────────────────────────────
    for _, fn in sorted(eventos, key=lambda e: e[0]):
        fn()
    db.flush()
    final = dict(stock)
    actual = {rep.codigo: final[rep.codigo] for rep in repuestos}
    # Reconstruye la foto de cada día desde el principio
    al_dia = {rep.codigo: actual[rep.codigo] - sum(c for f, rp, c in movs if rp.codigo == rep.codigo) for rep in repuestos}
    movs.sort(key=lambda m: m[0])
    j = 0
    fotos = 0
    ya = {(s.fecha, s.repuesto_id) for s in db.query(models.StockDiario.fecha, models.StockDiario.repuesto_id)
          .filter(models.StockDiario.repuesto_id.in_([rep.id for rep in repuestos]))}
    for d in range(dias + 1):
        dia = (inicio + timedelta(days=d)).date()
        fin_dia = datetime.combine(dia, time(23, 59, 59)) + timedelta(hours=3)
        while j < len(movs) and movs[j][0] <= fin_dia:
            al_dia[movs[j][1].codigo] += movs[j][2]
            j += 1
        for rep in repuestos:
            if (dia, rep.id) in ya:
                continue
            db.add(models.StockDiario(fecha=dia, repuesto_id=rep.id, stock=al_dia[rep.codigo],
                                      costo_unitario=costo(rep, fin_dia)))
            fotos += 1
    for rep in repuestos:
        rep.stock = actual[rep.codigo]
        rep.precio = costo(rep, ahora)
    db.flush()
    return {"meses": meses, "proveedores": len(proveedores), "repuestos": len(repuestos), "pedidos": n_pedidos,
            "tickets": n_tickets, "presupuestos_aprobados": n_aprob, "fotos_de_stock": fotos}
