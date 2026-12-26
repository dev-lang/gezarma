from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Float, Boolean, Table, JSON, LargeBinary, UniqueConstraint, Date
from sqlalchemy.orm import deferred, relationship, validates
import enum
from .database import Base
from .timeutils import utcnow

# ── Association Tables ────────────────────────────────────────────────────────
class TicketRepuesto(Base):
    __tablename__ = "ticket_repuestos"
    ticket_id   = Column(Integer, ForeignKey("tickets.id"),   primary_key=True)
    repuesto_id = Column(Integer, ForeignKey("repuestos.id"), primary_key=True)
    cantidad    = Column(Integer, default=1)
    ticket   = relationship("Ticket",   back_populates="repuestos_usados_assoc")
    repuesto = relationship("Repuesto")

ticket_tags = Table(
    "ticket_tags", Base.metadata,
    Column("ticket_id", Integer, ForeignKey("tickets.id"), primary_key=True),
    Column("tag_id",    Integer, ForeignKey("tags.id"), primary_key=True)
)

# ── Enums ────────────────────────────────────────────────────────────────────
class UserRole(str, enum.Enum):
    CLIENTE       = "cliente"
    TECNICO       = "tecnico"
    ADMINISTRADOR = "administrador"

class UserType(str, enum.Enum):
    PERSONA = "persona"
    EMPRESA = "empresa"

class TicketStatus(str, enum.Enum):
    NUEVO          = "Nuevo"
    REVISION       = "En revisión"
    APROBADO       = "Aprobado para RMA"
    RECIBIDO       = "Equipo recibido"
    DIAGNOSTICO    = "En diagnóstico"
    REPARACION     = "En reparación"
    ESPERA_REPUESTO= "Esperando repuestos"
    SERVICIO_EXTERNO = "En servicio técnico oficial"   # enviado a la garantía del fabricante
    REPARADO       = "Reparado"
    ENVIADO        = "Enviado al cliente"
    CERRADO        = "Cerrado"
    CANCELADO      = "Cancelado"

# ── Event types for full audit history ───────────────────────────────────────
class EventoHistorial(str, enum.Enum):
    CAMBIO_ESTADO    = "cambio_estado"
    COMENTARIO       = "comentario"
    NOTA_INTERNA     = "nota_interna"
    TAG_AGREGADO     = "tag_agregado"
    TAG_ELIMINADO    = "tag_eliminado"
    TAG_EDITADO      = "tag_editado"
    REPUESTO_AGREGADO= "repuesto_agregado"
    CAMPO_EDITADO    = "campo_editado"
    TECNICO_ASIGNADO = "tecnico_asignado"
    TICKET_CLONADO   = "ticket_clonado"
    TICKET_RELACIONADO = "ticket_relacionado"
    TICKET_DESASOCIADO = "ticket_desasociado"
    ARCHIVO_SUBIDO   = "archivo_subido"
    ARCHIVO_ELIMINADO= "archivo_eliminado"
    CHECKLIST_INGRESO= "checklist_ingreso"
    FIRMA_REGISTRADA = "firma_registrada"
    TIEMPO_EDITADO   = "tiempo_editado"     # horas cargadas, movidas o corregidas desde el calendario
    UBICACION_CAMBIADA = "ubicacion_cambiada" # el equipo se guardó en otro lugar
    ENVIO_EXTERNO    = "envio_externo"      # enviado al fabricante / servicio oficial, o de vuelta
    PRESUPUESTO_CREADO = "presupuesto_creado"
    PRESUPUESTO_MODIFICADO = "presupuesto_modificado"
    PRESUPUESTO_ESTADO = "presupuesto_estado"   # enviado, aprobado, rechazado…
    PRESUPUESTO_NOTA = "presupuesto_nota"       # lo que anotó el taller al cargar la respuesta (quién contestó)
    AVISO_CLIENTE    = "aviso_cliente"          # si le salió el mail de retiro o presupuesto, y quién lo llamó
    TELEFONO_CORREGIDO = "telefono_corregido"   # el del cliente, desde el ticket: quién y cuándo, sin los números

# Lo que el cliente ve en el historial de su ticket. Lo que no está acá es interno: un tipo
# nuevo nace oculto, y tests/test_visible_cliente.py pide decidir en qué lista va.
EVENTOS_VISIBLES_CLIENTE = frozenset({
    EventoHistorial.CAMBIO_ESTADO, EventoHistorial.COMENTARIO, EventoHistorial.ARCHIVO_SUBIDO,
    EventoHistorial.ARCHIVO_ELIMINADO, EventoHistorial.CHECKLIST_INGRESO, EventoHistorial.FIRMA_REGISTRADA,
    EventoHistorial.REPUESTO_AGREGADO, EventoHistorial.TECNICO_ASIGNADO, EventoHistorial.PRESUPUESTO_ESTADO,
})

# ── Models ────────────────────────────────────────────────────────────────────
class Usuario(Base):
    __tablename__ = "usuarios"
    id              = Column(Integer, primary_key=True, index=True)
    username        = Column(String,  unique=True, index=True)
    password_hash   = Column(String)
    nombre          = Column(String)
    email           = Column(String,  unique=True, index=True)
    rol             = Column(String,  default=UserRole.CLIENTE)
    tipo_cliente    = Column(String,  default=UserType.PERSONA)
    activo          = Column(Boolean, default=True)
    fecha_creacion  = Column(DateTime, default=utcnow)
    telefono        = Column(String,  nullable=True)   # ← nuevo
    # Feature 1: forced password change
    must_change_password = Column(Boolean, default=False)
    # (temp_password_plain was removed: temp passwords are never stored in plain text)
    # Va dentro del JWT: al cambiar o resetear la clave se incrementa y los
    # tokens anteriores dejan de valer
    token_version   = Column(Integer, nullable=False, default=0, server_default="0")
    # es-AR / es-ES / en / pt-BR; vacío = el predeterminado del taller (ver idiomas.py)
    idioma          = Column(String, nullable=True)
    # Orden, ancho y bloques ocultos del panel de control (JSON; vacío = el predeterminado). Ver services/panel.py
    panel_config    = Column(Text, nullable=True)
    vista_defecto_id = Column(Integer, nullable=True)     # vista guardada que se abre al entrar a la lista
    demo = Column(Boolean, nullable=False, default=False, server_default="0")   # datos de ejemplo del setup (se borran juntos)

    # Sin passive_deletes, al borrar la cuenta el ORM los dejaría sin dueño ni autor en vez de rechazarlo
    tickets_creados   = relationship("Ticket", back_populates="cliente",  foreign_keys="Ticket.usuario_id", passive_deletes="all")
    tickets_asignados = relationship("Ticket", back_populates="tecnico",  foreign_keys="Ticket.tecnico_asignado")
    comentarios       = relationship("Comentario",     back_populates="usuario", passive_deletes="all")
    historial_cambios = relationship("HistorialEstado", back_populates="usuario", passive_deletes="all")
    favoritos         = relationship("TicketFavorito",  back_populates="usuario", cascade="all, delete-orphan")

class Producto(Base):
    __tablename__ = "productos"
    id                      = Column(Integer, primary_key=True, index=True)
    marca                   = Column(String)
    modelo                  = Column(String, index=True)
    categoria               = Column(String)
    periodo_garantia_meses  = Column(Integer, default=12)
    numero_parte            = Column(String, unique=True, nullable=True)
    demo = Column(Boolean, nullable=False, default=False, server_default="0")   # datos de ejemplo del setup (se borran juntos)
    tickets = relationship("Ticket", back_populates="producto_obj")

class Repuesto(Base):
    __tablename__ = "repuestos"
    id        = Column(Integer, primary_key=True, index=True)
    nombre    = Column(String)
    codigo    = Column(String, unique=True)
    stock     = Column(Integer, default=0)
    proveedor = Column(String)    # nombre del proveedor (lo mantiene services/proveedores.py)
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="SET NULL"), nullable=True, index=True)
    precio    = Column(Float, default=0.0)     # el de compra: es el costo
    precio_fecha = Column(DateTime, nullable=True)   # cuándo se escribió o confirmó (aunque sea el mismo)
    categoria = Column(String, nullable=True, default="General")
    stock_minimo = Column(Integer, nullable=False, default=0, server_default="0")  # 0 = sin alerta
    demo = Column(Boolean, nullable=False, default=False, server_default="0")   # datos de ejemplo del setup (se borran juntos)
    ubicacion_id = Column(Integer, ForeignKey("ubicaciones.id", ondelete="SET NULL"), nullable=True, index=True)
    ubicacion    = relationship("Ubicacion", foreign_keys=[ubicacion_id])
    proveedor_obj = relationship("Proveedor", foreign_keys=[proveedor_id])

    @validates("precio")
    def _anotar_fecha(self, _campo, precio):
        self.precio_fecha = utcnow() if precio else None
        return precio

    @property
    def ubicacion_ruta(self):
        from .services.ubicaciones import ruta
        return ruta(self.ubicacion) if self.ubicacion else None

class Tag(Base):
    __tablename__ = "tags"
    id     = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, unique=True)
    color  = Column(String, default="#3b82f6")

class DiagnosticaPlantilla(Base):
    """Diagnosis templates — editable from admin (Feature: diagnosis templates admin)."""
    __tablename__ = "diagnostica_plantillas"
    id      = Column(Integer, primary_key=True, index=True)
    nombre  = Column(String, unique=True)   # pill label
    texto   = Column(Text)                  # template body
    orden   = Column(Integer, default=0)    # display order

class TicketStatusConfig(Base):
    """Configurable ticket statuses — admins can rename, add, deactivate (Feature: status admin)."""
    __tablename__ = "ticket_status_config"
    id       = Column(Integer, primary_key=True, index=True)
    valor    = Column(String, unique=True)   # the actual value stored in tickets.estado
    etiqueta = Column(String)                # display label
    color    = Column(String, default="#6b7280")  # hex for badge
    orden    = Column(Integer, default=0)
    activo   = Column(Boolean, default=True)
    es_final = Column(Boolean, default=False)  # Cerrado/Cancelado → sets fecha_cierre

class RmaCounter(Base):
    """Persistent counter for sequential RMA number generation (Feature 12)."""
    __tablename__ = "rma_counters"
    __table_args__ = (UniqueConstraint("year", "rol_prefix", name="uq_rma_counters_year_prefix"),)
    id          = Column(Integer, primary_key=True, index=True)
    year        = Column(Integer, index=True)
    rol_prefix  = Column(String)   # e.g. "CL", "TC", "AD"
    serie       = Column(String)   # e.g. "AA", "AB", ..., "ZZ"
    last_seq    = Column(Integer, default=0)  # 1-999

class Ticket(Base):
    __tablename__ = "tickets"
    id              = Column(Integer, primary_key=True, index=True)
    numero_rma      = Column(String, unique=True, index=True)
    usuario_id      = Column(Integer, ForeignKey("usuarios.id"), index=True)
    producto_id     = Column(Integer, ForeignKey("productos.id"), nullable=True)
    producto        = Column(String)
    numero_serie    = Column(String, index=True)
    fecha_compra    = Column(DateTime)
    en_garantia     = Column(Boolean, default=True)
    descripcion     = Column(Text)
    estado          = Column(String, default=TicketStatus.NUEVO, index=True)
    prioridad       = Column(String, default="Normal")
    diagnostico     = Column(Text, nullable=True)
    tecnico_asignado= Column(Integer, ForeignKey("usuarios.id"), nullable=True, index=True)

    # SLA y Tiempos
    fecha_creacion      = Column(DateTime, default=utcnow, index=True)
    fecha_actualizacion = Column(DateTime, default=utcnow, onupdate=utcnow)
    fecha_cierre        = Column(DateTime, nullable=True)
    deadline_sla        = Column(DateTime, nullable=True, index=True)
    # Último aviso de SLA enviado: para qué vencimiento y de qué nivel
    # ("por_vencer" o "vencido"), así cada aviso sale una sola vez
    sla_aviso_deadline  = Column(DateTime, nullable=True)
    sla_aviso_nivel     = Column(String, nullable=True)

    # Envíos
    empresa_transporte = Column(String, nullable=True)
    tracking_number    = Column(String, nullable=True)
    fecha_envio        = Column(DateTime, nullable=True)

    # Feature 11: ticket cloning / relations
    clonado_de        = Column(Integer, ForeignKey("tickets.id"), nullable=True)
    ticket_relacionado= Column(Integer, ForeignKey("tickets.id"), nullable=True)

    # Recepción: accesorios, estado físico, si enciende y si tiene bloqueo
    # (dict; ver schemas.ChecklistIngreso). La clave de desbloqueo NO se guarda.
    checklist_ingreso = Column(JSON, nullable=True)

    # Retiro: desde cuándo está listo para retirar, último aviso al cliente y
    # si ya se avisó al taller que venció el plazo de guarda
    fecha_listo            = Column(DateTime, nullable=True)
    retiro_ultimo_aviso    = Column(DateTime, nullable=True)
    retiro_recordatorios   = Column(Integer, nullable=False, default=0, server_default="0")
    retiro_vencido_avisado = Column(Boolean, nullable=False, default=False, server_default="0")

    # Reingreso del mismo equipo dentro de la garantía de la reparación
    reingreso_de       = Column(Integer, ForeignKey("tickets.id"), nullable=True)
    reingreso_garantia = Column(Boolean, nullable=False, default=False, server_default="0")

    # Dónde está guardado el equipo y desde cuándo (los cambios quedan en ubicacion_movimientos)
    ubicacion_id    = Column(Integer, ForeignKey("ubicaciones.id", ondelete="SET NULL"), nullable=True, index=True)
    ubicacion_fecha = Column(DateTime, nullable=True)
    demo = Column(Boolean, nullable=False, default=False, server_default="0")   # datos de ejemplo del setup (se borran juntos)

    cliente      = relationship("Usuario", back_populates="tickets_creados",  foreign_keys=[usuario_id])
    tecnico      = relationship("Usuario", back_populates="tickets_asignados", foreign_keys=[tecnico_asignado])
    producto_obj = relationship("Producto", back_populates="tickets")
    origen       = relationship("Ticket", foreign_keys=[clonado_de],         remote_side="Ticket.id", uselist=False)
    relacionado  = relationship("Ticket", foreign_keys=[ticket_relacionado],  remote_side="Ticket.id", uselist=False)
    reingreso_origen = relationship("Ticket", foreign_keys=[reingreso_de],    remote_side="Ticket.id", uselist=False)

    comentarios          = relationship("Comentario",      back_populates="ticket")
    historial            = relationship("HistorialEstado", back_populates="ticket")
    adjuntos             = relationship("Adjunto",         back_populates="ticket")
    favoritos            = relationship("TicketFavorito",  back_populates="ticket", cascade="all, delete-orphan")
    tags                 = relationship("Tag",             secondary=ticket_tags)
    repuestos_usados_assoc = relationship("TicketRepuesto", back_populates="ticket", cascade="all, delete-orphan")
    presupuesto          = relationship("Presupuesto", back_populates="ticket", uselist=False,
                                        cascade="all, delete-orphan")
    firmas               = relationship("Firma", back_populates="ticket", cascade="all, delete-orphan")
    encuesta             = relationship("Encuesta", back_populates="ticket", uselist=False,
                                        cascade="all, delete-orphan")
    tiempos              = relationship("TiempoTrabajo", back_populates="ticket", cascade="all, delete-orphan")
    ubicacion            = relationship("Ubicacion", foreign_keys=[ubicacion_id])
    envios_externos      = relationship("EnvioExterno", back_populates="ticket", cascade="all, delete-orphan",
                                        order_by="EnvioExterno.fecha_envio")

    def firma(self, momento: str):
        return next((f for f in self.firmas if f.momento == momento), None)

    @property
    def repuestos_usados(self):
        result = []
        for assoc in self.repuestos_usados_assoc:
            rep = assoc.repuesto
            class RepuestoConCantidad: pass
            obj = RepuestoConCantidad()
            obj.id       = rep.id
            obj.nombre   = rep.nombre
            obj.codigo   = rep.codigo
            obj.proveedor= rep.proveedor
            obj.precio   = rep.precio
            obj.stock    = rep.stock
            obj.stock_minimo = rep.stock_minimo
            obj.categoria = rep.categoria
            obj.ubicacion_id = rep.ubicacion_id
            obj.ubicacion_ruta = rep.ubicacion_ruta
            obj.cantidad = assoc.cantidad
            result.append(obj)
        return result

class TicketFavorito(Base):
    """Per-user ticket bookmark/star."""
    __tablename__ = "tickets_favoritos"
    id         = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), index=True)
    ticket_id  = Column(Integer, ForeignKey("tickets.id"),  index=True)
    fecha      = Column(DateTime, default=utcnow)

    usuario = relationship("Usuario", back_populates="favoritos")
    ticket  = relationship("Ticket")

    __table_args__ = (
        # One favourite entry per user per ticket
        __import__("sqlalchemy").UniqueConstraint("usuario_id", "ticket_id", name="uq_favorito_usuario_ticket"),
    )


class Comentario(Base):
    __tablename__ = "comentarios"
    id          = Column(Integer, primary_key=True, index=True)
    ticket_id   = Column(Integer, ForeignKey("tickets.id"), index=True)
    usuario_id  = Column(Integer, ForeignKey("usuarios.id"))
    comentario  = Column(Text)
    is_internal = Column(Boolean, default=False)
    fecha       = Column(DateTime, default=utcnow)
    ticket  = relationship("Ticket",   back_populates="comentarios")
    usuario = relationship("Usuario",  back_populates="comentarios")

class StockMovimiento(Base):
    __tablename__ = "stock_movimientos"
    id             = Column(Integer, primary_key=True, index=True)
    repuesto_id    = Column(Integer, ForeignKey("repuestos.id"), index=True)
    ticket_id      = Column(Integer, ForeignKey("tickets.id"),   nullable=True, index=True)
    usuario_id     = Column(Integer, ForeignKey("usuarios.id"))
    tipo           = Column(String)
    cantidad       = Column(Integer)
    stock_anterior = Column(Integer)
    stock_nuevo    = Column(Integer)
    nota           = Column(String, nullable=True)
    fecha          = Column(DateTime, default=utcnow)
    # Recepción de un pedido a proveedor (para poder anularla corrigiendo el pedido)
    pedido_item_id = Column(Integer, ForeignKey("pedido_items.id"), nullable=True)
    # Los movimientos no se borran: se anulan con un movimiento inverso
    anula_id       = Column(Integer, ForeignKey("stock_movimientos.id"), nullable=True)
    anulado        = Column(Boolean, nullable=False, default=False, server_default="0")
    # Costo de una unidad en el momento del movimiento (para valorizar a precio de
    # entonces, no al de hoy). Lo completa services/costos.py al guardar.
    costo_unitario = Column(Float, nullable=True)
    repuesto = relationship("Repuesto")
    ticket   = relationship("Ticket")
    usuario  = relationship("Usuario")
    pedido_item = relationship("PedidoItem")

class StockDiario(Base):
    """Foto del stock de cada repuesto al día (la saca la tarea periódica una vez
    por día). Sirve para ver el stock y su valor en cualquier fecha pasada."""
    __tablename__ = "stock_diario"
    __table_args__ = (UniqueConstraint("fecha", "repuesto_id", name="uq_stock_diario_fecha_repuesto"),)
    id             = Column(Integer, primary_key=True)
    fecha          = Column(Date, nullable=False, index=True)
    repuesto_id    = Column(Integer, ForeignKey("repuestos.id", ondelete="CASCADE"), nullable=False, index=True)
    stock          = Column(Integer, nullable=False)
    costo_unitario = Column(Float, nullable=True)


class Cotizacion(Base):
    """Cotización diaria de una moneda en pesos (USD: cuántos pesos vale un dólar).
    Solo días con dato (hábiles); para otro día se usa la última anterior."""
    __tablename__ = "cotizaciones"
    __table_args__ = (UniqueConstraint("fecha", "moneda", name="uq_cotizacion_fecha_moneda"),)
    id         = Column(Integer, primary_key=True)
    fecha      = Column(Date, nullable=False, index=True)
    moneda     = Column(String, nullable=False, default="USD", server_default="USD")
    valor      = Column(Float, nullable=False)
    fuente     = Column(String, nullable=False, default="bcra", server_default="bcra")   # bcra | manual
    fecha_carga = Column(DateTime, default=utcnow)


class BiToken(Base):
    """Token de solo lectura para el feed de Power BI / Tableau (/bi/v1). Solo se
    guarda el hash; el token se muestra una vez al crearlo."""
    __tablename__ = "bi_tokens"
    id               = Column(Integer, primary_key=True)
    nombre           = Column(String, nullable=False)
    hash             = Column(String, nullable=False, unique=True, index=True)
    prefijo          = Column(String, nullable=False)       # "gzbi_7Kq" para reconocerlo
    sufijo           = Column(String, nullable=False)       # últimos 2 caracteres
    incluir_clientes = Column(Boolean, nullable=False, default=False, server_default="0")
    creado_por       = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    fecha_creacion   = Column(DateTime, default=utcnow)
    ultimo_uso       = Column(DateTime, nullable=True)
    ultimo_ip        = Column(String, nullable=True)
    revocado_en      = Column(DateTime, nullable=True)
    creador = relationship("Usuario")


class HistorialEstado(Base):
    """Full audit trail — records every meaningful change on a ticket."""
    __tablename__ = "historial_estados"
    id              = Column(Integer, primary_key=True, index=True)
    ticket_id       = Column(Integer, ForeignKey("tickets.id"), index=True)
    tipo_evento     = Column(String, default=EventoHistorial.CAMBIO_ESTADO)
    estado_anterior = Column(String, nullable=True)
    estado_nuevo    = Column(String, nullable=True)
    campo           = Column(String, nullable=True)   # field name for CAMPO_EDITADO
    valor_anterior  = Column(Text,   nullable=True)
    valor_nuevo     = Column(Text,   nullable=True)
    detalle         = Column(String, nullable=True)   # human-readable description
    usuario_id      = Column(Integer, ForeignKey("usuarios.id"))
    fecha           = Column(DateTime, default=utcnow)
    ticket  = relationship("Ticket",  back_populates="historial")
    usuario = relationship("Usuario", back_populates="historial_cambios")

class Adjunto(Base):
    __tablename__ = "adjuntos"
    id              = Column(Integer, primary_key=True, index=True)
    ticket_id       = Column(Integer, ForeignKey("tickets.id"), index=True)
    nombre_archivo  = Column(String)          # original filename shown to user
    nombre_guardado = Column(String)          # UUID-prefixed safe filename on disk
    ruta_archivo    = Column(String)          # full path on disk
    tamanio         = Column(Integer, default=0)   # bytes
    mime_type       = Column(String, default="")
    fecha           = Column(DateTime, default=utcnow)
    categoria       = Column(String, nullable=True)   # "ingreso" = foto del estado al recibirlo
    ticket = relationship("Ticket", back_populates="adjuntos")


class Proveedor(Base):
    """Proveedor de repuestos. Repuestos y pedidos guardan además el nombre en texto;
    services/proveedores.py los mantiene enlazados (y crea el proveedor si escriben
    uno nuevo)."""
    __tablename__ = "proveedores"
    id             = Column(Integer, primary_key=True, index=True)
    nombre         = Column(String, nullable=False)
    clave          = Column(String, nullable=False, unique=True, index=True)   # nombre normalizado
    razon_social   = Column(String, nullable=True)
    cuit           = Column(String, nullable=True)
    email          = Column(String, nullable=True)
    telefono       = Column(String, nullable=True)
    condicion_pago = Column(String, nullable=True)     # "Contado", "30 días"…
    demora_dias    = Column(Integer, nullable=True)    # demora de entrega pactada
    notas          = Column(Text, nullable=True)
    activo         = Column(Boolean, nullable=False, default=True, server_default="1")
    demo           = Column(Boolean, nullable=False, default=False, server_default="0")
    fecha_creacion = Column(DateTime, default=utcnow)
    alias = relationship("ProveedorAlias", back_populates="proveedor", cascade="all, delete-orphan",
                         order_by="ProveedorAlias.id")


class ProveedorAlias(Base):
    """Otra forma en que se escribió el nombre de un proveedor (al unificar o renombrar)."""
    __tablename__ = "proveedor_alias"
    id           = Column(Integer, primary_key=True)
    proveedor_id = Column(Integer, ForeignKey("proveedores.id", ondelete="CASCADE"), nullable=False, index=True)
    texto        = Column(String, nullable=False)
    clave        = Column(String, nullable=False, unique=True, index=True)
    proveedor = relationship("Proveedor", back_populates="alias")


class ProveedoresDistintos(Base):
    """Par de proveedores de nombre parecido que el usuario marcó como distintos."""
    __tablename__ = "proveedores_distintos"
    a_id = Column(Integer, ForeignKey("proveedores.id", ondelete="CASCADE"), primary_key=True)
    b_id = Column(Integer, ForeignKey("proveedores.id", ondelete="CASCADE"), primary_key=True)


class PedidoProveedor(Base):
    """Pedido de repuestos a un proveedor: borrador → enviado → parcial / recibido (o cancelado)."""
    __tablename__ = "pedidos_proveedor"
    id              = Column(Integer, primary_key=True, index=True)
    proveedor       = Column(String, nullable=False, index=True)   # nombre tal como salió en el pedido
    proveedor_id    = Column(Integer, ForeignKey("proveedores.id", ondelete="SET NULL"), nullable=True, index=True)
    estado          = Column(String, nullable=False, default="borrador", index=True)
    notas           = Column(Text, nullable=True)
    fecha_creacion  = Column(DateTime, default=utcnow)
    fecha_envio     = Column(DateTime, nullable=True)
    fecha_recepcion = Column(DateTime, nullable=True)
    creado_por      = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    # La última de `facturas` (la mantiene services/facturas_compra.py): la leen el feed y los informes
    factura_numero  = Column(String, nullable=True)
    factura_fecha   = Column(DateTime, nullable=True)
    demo            = Column(Boolean, nullable=False, default=False, server_default="0")   # historia de ejemplo
    proveedor_obj = relationship("Proveedor")
    items   = relationship("PedidoItem", back_populates="pedido", cascade="all, delete-orphan",
                           order_by="PedidoItem.id")
    facturas = relationship("PedidoFactura", back_populates="pedido", cascade="all, delete-orphan", passive_deletes=True,
                            order_by="PedidoFactura.id")
    usuario = relationship("Usuario")


class PedidoFactura(Base):
    """Una factura (o remito) de un pedido: puede haber una por entrega, y llegar después."""
    __tablename__ = "pedido_facturas"
    id        = Column(Integer, primary_key=True, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos_proveedor.id", ondelete="CASCADE"), nullable=False, index=True)
    numero    = Column(String, nullable=False)
    fecha     = Column(Date, nullable=True)       # vacía solo en las de antes de que existiera la tabla
    total     = Column(Float, nullable=True)
    pedido = relationship("PedidoProveedor", back_populates="facturas")


class PedidoItem(Base):
    __tablename__ = "pedido_items"
    id          = Column(Integer, primary_key=True, index=True)
    pedido_id   = Column(Integer, ForeignKey("pedidos_proveedor.id", ondelete="CASCADE"), nullable=False, index=True)
    repuesto_id = Column(Integer, ForeignKey("repuestos.id"), nullable=False)
    cantidad    = Column(Integer, nullable=False)
    recibido    = Column(Integer, nullable=False, default=0, server_default="0")
    precio      = Column(Float, nullable=True)   # costo unitario al armar el pedido
    precio_real = Column(Float, nullable=True)   # costo unitario de la factura (última recepción)
    pedido   = relationship("PedidoProveedor", back_populates="items")
    repuesto = relationship("Repuesto")


class TiempoTrabajo(Base):
    """Un tramo de trabajo de un técnico (fin vacío = en curso): sobre un ticket o,
    sin ticket, en una tarea del taller (categoria: capacitación, limpieza…)."""
    __tablename__ = "tiempos_trabajo"
    id         = Column(Integer, primary_key=True, index=True)
    ticket_id  = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=True, index=True)
    categoria  = Column(String, nullable=True)   # solo si no hay ticket (ver services/horas.py)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    inicio     = Column(DateTime, nullable=False, default=utcnow, index=True)
    fin        = Column(DateTime, nullable=True)
    nota       = Column(String, nullable=True)
    manual     = Column(Boolean, nullable=False, default=False, server_default="0")
    editado    = Column(Boolean, nullable=False, default=False, server_default="0")
    # Tarifa por hora vigente al cargar el tramo (cambiar la de Ajustes no recalcula
    # el pasado). Vacía solo en registros viejos sin tarifa: se usa la actual.
    tarifa_hora = Column(Float, nullable=True)
    ticket  = relationship("Ticket", back_populates="tiempos")
    usuario = relationship("Usuario")


class Ubicacion(Base):
    """Lugar donde se guardan equipos y repuestos, en árbol: Depósito → Estante B → B3.
    tipo "externa" = fuera del taller (fabricante, servicio oficial): la usa el sistema."""
    __tablename__ = "ubicaciones"
    id       = Column(Integer, primary_key=True, index=True)
    nombre   = Column(String(60), nullable=False)
    padre_id = Column(Integer, ForeignKey("ubicaciones.id", ondelete="RESTRICT"), nullable=True, index=True)
    codigo   = Column(String(20), unique=True, index=True)      # lo que lleva la etiqueta: U-0001
    tipo     = Column(String(10), nullable=False, default="taller", server_default="taller")
    nota     = Column(String(200), nullable=True)
    activa   = Column(Boolean, nullable=False, default=True, server_default="1")
    orden    = Column(Integer, nullable=False, default=0, server_default="0")
    demo = Column(Boolean, nullable=False, default=False, server_default="0")   # datos de ejemplo del setup (se borran juntos)
    padre    = relationship("Ubicacion", remote_side="Ubicacion.id")


class UbicacionMovimiento(Base):
    """Cada vez que un equipo o un repuesto cambia de lugar (no se borran)."""
    __tablename__ = "ubicacion_movimientos"
    id          = Column(Integer, primary_key=True, index=True)
    ticket_id   = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=True, index=True)
    repuesto_id = Column(Integer, ForeignKey("repuestos.id", ondelete="CASCADE"), nullable=True, index=True)
    desde_id    = Column(Integer, ForeignKey("ubicaciones.id", ondelete="SET NULL"), nullable=True)
    hacia_id    = Column(Integer, ForeignKey("ubicaciones.id", ondelete="SET NULL"), nullable=True)
    usuario_id  = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    motivo      = Column(String(30), nullable=True)   # manual, escaneo, mostrador, lote, envio, regreso, salida, importacion
    fecha       = Column(DateTime, default=utcnow, index=True)
    desde   = relationship("Ubicacion", foreign_keys=[desde_id])
    hacia   = relationship("Ubicacion", foreign_keys=[hacia_id])
    usuario = relationship("Usuario")


class EnvioExterno(Base):
    """Un envío del equipo (o de una parte) al fabricante o a un servicio oficial, y su vuelta."""
    __tablename__ = "envios_externos"
    id              = Column(Integer, primary_key=True, index=True)
    ticket_id       = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    destino         = Column(String(120), nullable=False)      # fabricante o servicio oficial
    numero_caso     = Column(String(60), nullable=True)        # RMA / caso del fabricante
    fecha_envio     = Column(DateTime, nullable=False, default=utcnow)
    transportista   = Column(String(80), nullable=True)
    guia            = Column(String(80), nullable=True)
    contenido       = Column(String(120), nullable=True)       # equipo completo, solo la placa…
    accesorios      = Column(String(300), nullable=True)
    fecha_estimada  = Column(DateTime, nullable=True)
    nota            = Column(Text, nullable=True)
    estado          = Column(String(10), nullable=False, default="enviado", server_default="enviado", index=True)
    fecha_recepcion = Column(DateTime, nullable=True)
    resultado       = Column(String(15), nullable=True)        # reparado, reemplazado, rechazado, sin_falla
    serie_nueva     = Column(String(80), nullable=True)
    comprobante     = Column(String(80), nullable=True)
    nota_recepcion  = Column(Text, nullable=True)
    usuario_envio_id     = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    usuario_recepcion_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    ticket            = relationship("Ticket", back_populates="envios_externos")
    usuario_envio     = relationship("Usuario", foreign_keys=[usuario_envio_id])
    usuario_recepcion = relationship("Usuario", foreign_keys=[usuario_recepcion_id])


class TiempoCambio(Base):
    """Registro de cada alta, edición, movimiento o borrado de horas hecho a mano
    (quién, cuándo, antes y después). Sobrevive al borrado del tramo."""
    __tablename__ = "tiempo_cambios"
    id          = Column(Integer, primary_key=True, index=True)
    registro_id = Column(Integer, ForeignKey("tiempos_trabajo.id", ondelete="SET NULL"), nullable=True, index=True)
    tecnico_id  = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)   # dueño de las horas
    usuario_id  = Column(Integer, ForeignKey("usuarios.id"), nullable=False)               # quién hizo el cambio
    fecha       = Column(DateTime, nullable=False, default=utcnow)
    accion      = Column(String, nullable=False)   # alta / edicion / movido / borrado
    antes       = Column(JSON, nullable=True)
    despues     = Column(JSON, nullable=True)
    usuario = relationship("Usuario", foreign_keys=[usuario_id])


class Encuesta(Base):
    """Calificación del cliente al cerrar el ticket (una por ticket)."""
    __tablename__ = "encuestas"
    id         = Column(Integer, primary_key=True, index=True)
    ticket_id  = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, unique=True)
    puntaje    = Column(Integer, nullable=False)        # 1 a 5
    comentario = Column(Text, nullable=True)
    fecha      = Column(DateTime, default=utcnow, index=True)
    origen     = Column(String, nullable=True)          # "cuenta" | "seguimiento"
    ticket = relationship("Ticket", back_populates="encuesta")


class Firma(Base):
    """Firma del cliente en pantalla, al dejar el equipo ("ingreso") o al
    retirarlo ("entrega"). Una por momento: firmar de nuevo la reemplaza."""
    __tablename__ = "firmas"
    __table_args__ = (UniqueConstraint("ticket_id", "momento", name="uq_firmas_ticket_momento"),)
    id             = Column(Integer, primary_key=True, index=True)
    ticket_id      = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    momento        = Column(String, nullable=False)
    # PNG en blanco y negro. Diferida: solo se lee al mostrar o imprimir la firma
    # (los listados de tickets cargan las firmas para saber si están, no la imagen)
    imagen         = deferred(Column(LargeBinary, nullable=False))
    ancho          = Column(Integer, nullable=False)
    alto           = Column(Integer, nullable=False)
    aclaracion     = Column(String, nullable=True)
    fecha          = Column(DateTime, default=utcnow)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    ticket = relationship("Ticket", back_populates="firmas")

# ── Budget Models ─────────────────────────────────────────────────────────────

class PresupuestoEstado(str, enum.Enum):
    BORRADOR  = "borrador"
    ENVIADO   = "enviado"
    APROBADO  = "aprobado"
    RECHAZADO = "rechazado"

class PresupuestoItem(Base):
    __tablename__ = "presupuesto_items"
    id              = Column(Integer, primary_key=True, index=True)
    presupuesto_id  = Column(Integer, ForeignKey("presupuestos.id", ondelete="CASCADE"), index=True)
    descripcion     = Column(String)
    cantidad        = Column(Float, default=1)
    costo_interno   = Column(Float, default=0.0)
    precio_cliente  = Column(Float, default=0.0)
    # Si el ítem es un repuesto del catálogo: se descuenta del stock al aprobar el presupuesto
    repuesto_id     = Column(Integer, ForeignKey("repuestos.id"), nullable=True)
    presupuesto     = relationship("Presupuesto", back_populates="items")
    repuesto        = relationship("Repuesto")

    @property
    def costo_total(self):
        return self.cantidad * self.costo_interno

    @property
    def precio_total(self):
        return self.cantidad * self.precio_cliente

class Presupuesto(Base):
    __tablename__ = "presupuestos"
    id              = Column(Integer, primary_key=True, index=True)
    ticket_id       = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), index=True)
    estado          = Column(String, default=PresupuestoEstado.BORRADOR)
    version         = Column(Integer, default=1)
    notas           = Column(Text, nullable=True)
    fecha_creacion  = Column(DateTime, default=utcnow)
    fecha_actualizacion = Column(DateTime, default=utcnow, onupdate=utcnow)
    creado_por      = Column(Integer, ForeignKey("usuarios.id"))
    actualizado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    # Recordatorios al cliente mientras sigue enviado sin respuesta (services/presupuesto_recordatorio.py)
    recordatorios       = Column(Integer, nullable=False, default=0, server_default="0")
    recordatorio_ultimo = Column(DateTime, nullable=True)
    # Con qué IVA y cuándo se le envió al cliente (services/importes.py). Vacío: enviado antes de que existiera
    condiciones = Column(JSON, nullable=True)

    ticket      = relationship("Ticket", back_populates="presupuesto")
    items       = relationship("PresupuestoItem", back_populates="presupuesto",
                               cascade="all, delete-orphan")
    versiones   = relationship("PresupuestoVersion", back_populates="presupuesto",
                               cascade="all, delete-orphan", order_by="PresupuestoVersion.id.desc()")
    creador     = relationship("Usuario", foreign_keys=[creado_por])
    actualizador = relationship("Usuario", foreign_keys=[actualizado_por])

    @property
    def costo_total(self):
        return sum(i.cantidad * i.costo_interno for i in self.items)

    @property
    def precio_total(self):
        return sum(i.cantidad * i.precio_cliente for i in self.items)

    @property
    def ganancia(self):
        return self.precio_total - self.costo_total

class PresupuestoVersion(Base):
    """Snapshot of a presupuesto before each modification."""
    __tablename__ = "presupuesto_versiones"
    id              = Column(Integer, primary_key=True, index=True)
    presupuesto_id  = Column(Integer, ForeignKey("presupuestos.id", ondelete="CASCADE"))
    version         = Column(Integer)
    estado          = Column(String)
    notas           = Column(Text, nullable=True)
    items_snapshot  = Column(JSON)   # list of item dicts at time of snapshot
    usuario_id      = Column(Integer, ForeignKey("usuarios.id"))
    fecha           = Column(DateTime, default=utcnow)

    presupuesto = relationship("Presupuesto", back_populates="versiones")
    usuario     = relationship("Usuario")

class PlantillaPresupuesto(Base):
    """Budget item templates configurable from admin."""
    __tablename__ = "plantillas_presupuesto"
    id              = Column(Integer, primary_key=True, index=True)
    nombre          = Column(String, unique=True)
    descripcion     = Column(String)
    costo_interno   = Column(Float, default=0.0)
    precio_cliente  = Column(Float, default=0.0)
    categoria       = Column(String, nullable=True, default="General")
    activo          = Column(Boolean, default=True)
    orden           = Column(Integer, default=0)
    # Ítem típico de un modelo: se sugiere primero al presupuestar ese producto
    producto_id     = Column(Integer, ForeignKey("productos.id", ondelete="SET NULL"), nullable=True, index=True)
    producto        = relationship("Producto")

class TipoNotificacion(str, enum.Enum):
    COMENTARIO      = "comentario"
    CAMBIO_ESTADO   = "cambio_estado"
    CAMPO_EDITADO   = "campo_editado"
    PRESUPUESTO     = "presupuesto"
    ASIGNACION      = "asignacion"
    REPUESTO        = "repuesto"
    SISTEMA         = "sistema"      # lo que cambió al actualizar GEZARMA

class Notificacion(Base):
    """In-app notification for assigned technician or ticket owner."""
    __tablename__ = "notificaciones"
    id              = Column(Integer, primary_key=True, index=True)
    usuario_id      = Column(Integer, ForeignKey("usuarios.id"), index=True)  # recipient
    ticket_id       = Column(Integer, ForeignKey("tickets.id"), nullable=True)
    tipo            = Column(String, default=TipoNotificacion.COMENTARIO)
    titulo          = Column(String)
    mensaje         = Column(Text)
    leida           = Column(Boolean, default=False, index=True)
    fecha           = Column(DateTime, default=utcnow, index=True)
    origen_usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)  # who triggered it

    usuario         = relationship("Usuario", foreign_keys=[usuario_id])
    ticket          = relationship("Ticket")
    origen_usuario  = relationship("Usuario", foreign_keys=[origen_usuario_id])

class Auditoria(Base):
    __tablename__ = "auditoria"
    id          = Column(Integer, primary_key=True, index=True)
    usuario_id  = Column(Integer, ForeignKey("usuarios.id"))
    accion      = Column(String)
    detalle     = Column(Text)
    ip_address  = Column(String)
    fecha       = Column(DateTime, default=utcnow)
    usuario     = relationship("Usuario")

class ConfigSistema(Base):
    """Key-value system configuration settable from admin panel."""
    __tablename__ = "config_sistema"
    id    = Column(Integer, primary_key=True, index=True)
    clave = Column(String, unique=True, index=True)
    valor = Column(String)

class LoginAttempt(Base):
    """Track failed login attempts per IP for brute-force protection."""
    __tablename__ = "login_attempts"
    id         = Column(Integer, primary_key=True, index=True)
    ip_address = Column(String, index=True)
    username   = Column(String, index=True)
    fecha      = Column(DateTime, default=utcnow)
    exitoso    = Column(Boolean, default=False)


class VistaGuardada(Base):
    """Filtros, búsqueda y orden de la lista de tickets guardados con un nombre (pestañas de la
    lista). Las compartidas las ve todo el taller y solo un administrador las cambia o borra."""
    __tablename__ = "vistas_guardadas"
    id         = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True)
    nombre     = Column(String(60), nullable=False)
    filtros    = Column(JSON, nullable=False, default=dict)       # los parámetros de services/filtros.py
    orden      = Column(String(30), nullable=False, default="fecha_desc", server_default="fecha_desc")
    compartida = Column(Boolean, nullable=False, default=False, server_default="0", index=True)
    posicion   = Column(Integer, nullable=False, default=0, server_default="0")
    fecha_creacion      = Column(DateTime, default=utcnow)
    fecha_actualizacion = Column(DateTime, default=utcnow, onupdate=utcnow)
    autor = relationship("Usuario")
