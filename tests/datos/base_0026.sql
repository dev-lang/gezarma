-- Base en la versión 0026 con una fila inventada por tabla. La usa tests/test_migrations.py.
BEGIN TRANSACTION;
CREATE TABLE adjuntos (
	id INTEGER NOT NULL, 
	ticket_id INTEGER, 
	nombre_archivo VARCHAR, 
	nombre_guardado VARCHAR, 
	ruta_archivo VARCHAR, 
	tamanio INTEGER, 
	mime_type VARCHAR, 
	fecha DATETIME, categoria VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id)
);
INSERT INTO "adjuntos" VALUES(1,1,'nombre_archivo de ejemplo','nombre_guardado de ejemplo','ruta_archivo de ejemplo',1,'mime_type de ejemplo','2026-12-01 15:00:00.000000','categoria de ejemplo');
CREATE TABLE alembic_version (
	version_num VARCHAR(32) NOT NULL, 
	CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
INSERT INTO "alembic_version" VALUES('0026');
CREATE TABLE auditoria (
	id INTEGER NOT NULL, 
	usuario_id INTEGER, 
	accion VARCHAR, 
	detalle TEXT, 
	ip_address VARCHAR, 
	fecha DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
INSERT INTO "auditoria" VALUES(1,1,'accion de ejemplo','detalle de ejemplo','ip_address de ejemplo','2026-12-01 15:00:00.000000');
CREATE TABLE bi_tokens (
	id INTEGER NOT NULL, 
	nombre VARCHAR NOT NULL, 
	hash VARCHAR NOT NULL, 
	prefijo VARCHAR NOT NULL, 
	sufijo VARCHAR NOT NULL, 
	incluir_clientes BOOLEAN DEFAULT '0' NOT NULL, 
	creado_por INTEGER, 
	fecha_creacion DATETIME, 
	ultimo_uso DATETIME, 
	ultimo_ip VARCHAR, 
	revocado_en DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(creado_por) REFERENCES usuarios (id)
);
INSERT INTO "bi_tokens" VALUES(1,'nombre de ejemplo','hash de ejemplo','prefijo de ejemplo','sufijo de ejemplo',1,1,'2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000','ultimo_ip de ejemplo','2026-12-01 15:00:00.000000');
CREATE TABLE comentarios (
	id INTEGER NOT NULL, 
	ticket_id INTEGER, 
	usuario_id INTEGER, 
	comentario TEXT, 
	is_internal BOOLEAN, 
	fecha DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
INSERT INTO "comentarios" VALUES(1,1,1,'comentario de ejemplo',1,'2026-12-01 15:00:00.000000');
CREATE TABLE config_sistema (
	id INTEGER NOT NULL, 
	clave VARCHAR, 
	valor VARCHAR, 
	PRIMARY KEY (id)
);
INSERT INTO "config_sistema" VALUES(1,'clave de ejemplo','valor de ejemplo');
CREATE TABLE cotizaciones (
	id INTEGER NOT NULL, 
	fecha DATE NOT NULL, 
	moneda VARCHAR DEFAULT 'USD' NOT NULL, 
	valor FLOAT NOT NULL, 
	fuente VARCHAR DEFAULT 'bcra' NOT NULL, 
	fecha_carga DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_cotizacion_fecha_moneda UNIQUE (fecha, moneda)
);
INSERT INTO "cotizaciones" VALUES(1,'2026-12-01','moneda de ejemplo',10.5,'fuente de ejemplo','2026-12-01 15:00:00.000000');
CREATE TABLE diagnostica_plantillas (
	id INTEGER NOT NULL, 
	nombre VARCHAR, 
	texto TEXT, 
	orden INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (nombre)
);
INSERT INTO "diagnostica_plantillas" VALUES(1,'nombre de ejemplo','texto de ejemplo',1);
CREATE TABLE encuestas (
	id INTEGER NOT NULL, 
	ticket_id INTEGER NOT NULL, 
	puntaje INTEGER NOT NULL, 
	comentario TEXT, 
	fecha DATETIME, 
	origen VARCHAR, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_encuestas_ticket_id FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE, 
	CONSTRAINT uq_encuestas_ticket_id UNIQUE (ticket_id)
);
INSERT INTO "encuestas" VALUES(1,1,1,'comentario de ejemplo','2026-12-01 15:00:00.000000','origen de ejemplo');
CREATE TABLE envios_externos (
	id INTEGER NOT NULL, 
	ticket_id INTEGER NOT NULL, 
	destino VARCHAR(120) NOT NULL, 
	numero_caso VARCHAR(60), 
	fecha_envio DATETIME NOT NULL, 
	transportista VARCHAR(80), 
	guia VARCHAR(80), 
	contenido VARCHAR(120), 
	accesorios VARCHAR(300), 
	fecha_estimada DATETIME, 
	nota TEXT, 
	estado VARCHAR(10) DEFAULT 'enviado' NOT NULL, 
	fecha_recepcion DATETIME, 
	resultado VARCHAR(15), 
	serie_nueva VARCHAR(80), 
	comprobante VARCHAR(80), 
	nota_recepcion TEXT, 
	usuario_envio_id INTEGER, 
	usuario_recepcion_id INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_envios_externos_ticket_id FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE, 
	CONSTRAINT fk_envios_externos_usuario_envio_id FOREIGN KEY(usuario_envio_id) REFERENCES usuarios (id), 
	CONSTRAINT fk_envios_externos_usuario_recepcion_id FOREIGN KEY(usuario_recepcion_id) REFERENCES usuarios (id)
);
INSERT INTO "envios_externos" VALUES(1,1,'destino de ejemplo','numero_caso de ejemplo','2026-12-01 15:00:00.000000','transportista de ejemplo','guia de ejemplo','contenido de ejemplo','accesorios de ejemplo','2026-12-01 15:00:00.000000','nota de ejemplo','Nuevo','2026-12-01 15:00:00.000000','resultado de ej','serie_nueva de ejemplo','comprobante de ejemplo','nota_recepcion de ejemplo',1,1);
CREATE TABLE firmas (
	id INTEGER NOT NULL, 
	ticket_id INTEGER NOT NULL, 
	momento VARCHAR NOT NULL, 
	imagen BLOB NOT NULL, 
	ancho INTEGER NOT NULL, 
	alto INTEGER NOT NULL, 
	aclaracion VARCHAR, 
	fecha DATETIME, 
	registrado_por INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_firmas_ticket_id FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE, 
	CONSTRAINT fk_firmas_registrado_por FOREIGN KEY(registrado_por) REFERENCES usuarios (id), 
	CONSTRAINT uq_firmas_ticket_momento UNIQUE (ticket_id, momento)
);
INSERT INTO "firmas" VALUES(1,1,'ingreso',X'706E67',1,1,'aclaracion de ejemplo','2026-12-01 15:00:00.000000',1);
CREATE TABLE historial_estados (
	id INTEGER NOT NULL, 
	ticket_id INTEGER, 
	tipo_evento VARCHAR, 
	estado_anterior VARCHAR, 
	estado_nuevo VARCHAR, 
	campo VARCHAR, 
	valor_anterior TEXT, 
	valor_nuevo TEXT, 
	detalle VARCHAR, 
	usuario_id INTEGER, 
	fecha DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
INSERT INTO "historial_estados" VALUES(1,1,'tipo_evento de ejemplo','estado_anterior de ejemplo','estado_nuevo de ejemplo','campo de ejemplo','valor_anterior de ejemplo','valor_nuevo de ejemplo','detalle de ejemplo',1,'2026-12-01 15:00:00.000000');
CREATE TABLE login_attempts (
	id INTEGER NOT NULL, 
	ip_address VARCHAR, 
	username VARCHAR, 
	fecha DATETIME, 
	exitoso BOOLEAN, 
	PRIMARY KEY (id)
);
INSERT INTO "login_attempts" VALUES(1,'ip_address de ejemplo','cliente.ejemplo','2026-12-01 15:00:00.000000',1);
CREATE TABLE notificaciones (
	id INTEGER NOT NULL, 
	usuario_id INTEGER, 
	ticket_id INTEGER, 
	tipo VARCHAR, 
	titulo VARCHAR, 
	mensaje TEXT, 
	leida BOOLEAN, 
	fecha DATETIME, 
	origen_usuario_id INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(origen_usuario_id) REFERENCES usuarios (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
INSERT INTO "notificaciones" VALUES(1,1,1,'tipo de ejemplo','titulo de ejemplo','mensaje de ejemplo',1,'2026-12-01 15:00:00.000000',1);
CREATE TABLE pedido_items (
	id INTEGER NOT NULL, 
	pedido_id INTEGER NOT NULL, 
	repuesto_id INTEGER NOT NULL, 
	cantidad INTEGER NOT NULL, 
	recibido INTEGER DEFAULT '0' NOT NULL, 
	precio FLOAT, precio_real FLOAT, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_pedido_items_pedido_id FOREIGN KEY(pedido_id) REFERENCES pedidos_proveedor (id) ON DELETE CASCADE, 
	CONSTRAINT fk_pedido_items_repuesto_id FOREIGN KEY(repuesto_id) REFERENCES repuestos (id)
);
INSERT INTO "pedido_items" VALUES(1,1,1,1,1,10.5,10.5);
CREATE TABLE "pedidos_proveedor" (
	id INTEGER NOT NULL, 
	proveedor VARCHAR NOT NULL, 
	estado VARCHAR NOT NULL, 
	notas TEXT, 
	fecha_creacion DATETIME, 
	fecha_envio DATETIME, 
	fecha_recepcion DATETIME, 
	creado_por INTEGER, 
	proveedor_id INTEGER, 
	factura_numero VARCHAR, 
	factura_fecha DATETIME, demo BOOLEAN DEFAULT '0' NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_pedidos_proveedor_creado_por FOREIGN KEY(creado_por) REFERENCES usuarios (id), 
	CONSTRAINT fk_pedidos_proveedor_proveedor FOREIGN KEY(proveedor_id) REFERENCES proveedores (id) ON DELETE SET NULL
);
INSERT INTO "pedidos_proveedor" VALUES(1,'proveedor de ejemplo','Nuevo','notas de ejemplo','2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000',1,1,'factura_numero de ejemplo','2026-12-01 15:00:00.000000',1);
CREATE TABLE "plantillas_presupuesto" (
	id INTEGER NOT NULL, 
	nombre VARCHAR, 
	descripcion VARCHAR, 
	costo_interno FLOAT, 
	precio_cliente FLOAT, 
	categoria VARCHAR, 
	activo BOOLEAN, 
	orden INTEGER, 
	producto_id INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_plantillas_presupuesto_producto_id FOREIGN KEY(producto_id) REFERENCES productos (id) ON DELETE SET NULL, 
	UNIQUE (nombre)
);
INSERT INTO "plantillas_presupuesto" VALUES(1,'nombre de ejemplo','descripcion de ejemplo',10.5,10.5,'categoria de ejemplo',1,1,1);
CREATE TABLE "presupuesto_items" (
	id INTEGER NOT NULL, 
	presupuesto_id INTEGER, 
	descripcion VARCHAR, 
	cantidad FLOAT, 
	costo_interno FLOAT, 
	precio_cliente FLOAT, 
	repuesto_id INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_presupuesto_items_repuesto_id FOREIGN KEY(repuesto_id) REFERENCES repuestos (id), 
	FOREIGN KEY(presupuesto_id) REFERENCES presupuestos (id) ON DELETE CASCADE
);
INSERT INTO "presupuesto_items" VALUES(1,1,'descripcion de ejemplo',10.5,10.5,10.5,1);
CREATE TABLE presupuesto_versiones (
	id INTEGER NOT NULL, 
	presupuesto_id INTEGER, 
	version INTEGER, 
	estado VARCHAR, 
	notas TEXT, 
	items_snapshot JSON, 
	usuario_id INTEGER, 
	fecha DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(presupuesto_id) REFERENCES presupuestos (id) ON DELETE CASCADE, 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
INSERT INTO "presupuesto_versiones" VALUES(1,1,1,'Nuevo','notas de ejemplo','[]',1,'2026-12-01 15:00:00.000000');
CREATE TABLE presupuestos (
	id INTEGER NOT NULL, 
	ticket_id INTEGER, 
	estado VARCHAR, 
	version INTEGER, 
	notas TEXT, 
	fecha_creacion DATETIME, 
	fecha_actualizacion DATETIME, 
	creado_por INTEGER, 
	actualizado_por INTEGER, recordatorios INTEGER DEFAULT '0' NOT NULL, recordatorio_ultimo DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(actualizado_por) REFERENCES usuarios (id), 
	FOREIGN KEY(creado_por) REFERENCES usuarios (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE
);
INSERT INTO "presupuestos" VALUES(1,1,'Nuevo',1,'notas de ejemplo','2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000',1,1,1,'2026-12-01 15:00:00.000000');
CREATE TABLE productos (
	id INTEGER NOT NULL, 
	marca VARCHAR, 
	modelo VARCHAR, 
	categoria VARCHAR, 
	periodo_garantia_meses INTEGER, 
	numero_parte VARCHAR, demo BOOLEAN DEFAULT '0' NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (numero_parte)
);
INSERT INTO "productos" VALUES(1,'marca de ejemplo','modelo de ejemplo','categoria de ejemplo',1,'numero_parte de ejemplo',1);
CREATE TABLE proveedor_alias (
	id INTEGER NOT NULL, 
	proveedor_id INTEGER NOT NULL, 
	texto VARCHAR NOT NULL, 
	clave VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(proveedor_id) REFERENCES proveedores (id) ON DELETE CASCADE
);
INSERT INTO "proveedor_alias" VALUES(1,1,'texto de ejemplo','clave de ejemplo');
CREATE TABLE proveedores (
	id INTEGER NOT NULL, 
	nombre VARCHAR NOT NULL, 
	clave VARCHAR NOT NULL, 
	razon_social VARCHAR, 
	cuit VARCHAR, 
	email VARCHAR, 
	telefono VARCHAR, 
	condicion_pago VARCHAR, 
	demora_dias INTEGER, 
	notas TEXT, 
	activo BOOLEAN DEFAULT '1' NOT NULL, 
	demo BOOLEAN DEFAULT '0' NOT NULL, 
	fecha_creacion DATETIME, 
	PRIMARY KEY (id)
);
INSERT INTO "proveedores" VALUES(1,'nombre de ejemplo','clave de ejemplo','razon_social de ejemplo','cuit de ejemplo','ejemplo@example.com','1100000000','condicion_pago de ejemplo',1,'notas de ejemplo',1,1,'2026-12-01 15:00:00.000000');
CREATE TABLE proveedores_distintos (
	a_id INTEGER NOT NULL, 
	b_id INTEGER NOT NULL, 
	PRIMARY KEY (a_id, b_id), 
	FOREIGN KEY(a_id) REFERENCES proveedores (id) ON DELETE CASCADE, 
	FOREIGN KEY(b_id) REFERENCES proveedores (id) ON DELETE CASCADE
);
INSERT INTO "proveedores_distintos" VALUES(1,1);
CREATE TABLE "repuestos" (
	id INTEGER NOT NULL, 
	nombre VARCHAR, 
	codigo VARCHAR, 
	stock INTEGER, 
	proveedor VARCHAR, 
	precio FLOAT, 
	categoria VARCHAR, 
	stock_minimo INTEGER DEFAULT '0' NOT NULL, 
	ubicacion_id INTEGER, 
	demo BOOLEAN DEFAULT '0' NOT NULL, 
	proveedor_id INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_repuestos_ubicacion_id FOREIGN KEY(ubicacion_id) REFERENCES ubicaciones (id) ON DELETE SET NULL, 
	CONSTRAINT fk_repuestos_proveedor FOREIGN KEY(proveedor_id) REFERENCES proveedores (id) ON DELETE SET NULL, 
	UNIQUE (codigo)
);
INSERT INTO "repuestos" VALUES(1,'nombre de ejemplo','codigo de ejemplo',1,'proveedor de ejemplo',10.5,'categoria de ejemplo',1,1,1,1);
CREATE TABLE "rma_counters" (
	id INTEGER NOT NULL, 
	year INTEGER, 
	rol_prefix VARCHAR, 
	serie VARCHAR, 
	last_seq INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_rma_counters_year_prefix UNIQUE (year, rol_prefix)
);
INSERT INTO "rma_counters" VALUES(1,1,'CL','AA',1);
CREATE TABLE stock_diario (
	id INTEGER NOT NULL, 
	fecha DATE NOT NULL, 
	repuesto_id INTEGER NOT NULL, 
	stock INTEGER NOT NULL, 
	costo_unitario FLOAT, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_stock_diario_fecha_repuesto UNIQUE (fecha, repuesto_id), 
	FOREIGN KEY(repuesto_id) REFERENCES repuestos (id) ON DELETE CASCADE
);
INSERT INTO "stock_diario" VALUES(1,'2026-12-01',1,1,10.5);
CREATE TABLE "stock_movimientos" (
	id INTEGER NOT NULL, 
	repuesto_id INTEGER, 
	ticket_id INTEGER, 
	usuario_id INTEGER, 
	tipo VARCHAR, 
	cantidad INTEGER, 
	stock_anterior INTEGER, 
	stock_nuevo INTEGER, 
	nota VARCHAR, 
	fecha DATETIME, 
	pedido_item_id INTEGER, 
	anula_id INTEGER, 
	anulado BOOLEAN DEFAULT '0' NOT NULL, costo_unitario FLOAT, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_stock_movimientos_pedido_item_id FOREIGN KEY(pedido_item_id) REFERENCES pedido_items (id), 
	CONSTRAINT fk_stock_movimientos_anula_id FOREIGN KEY(anula_id) REFERENCES stock_movimientos (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(repuesto_id) REFERENCES repuestos (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
INSERT INTO "stock_movimientos" VALUES(1,1,1,1,'tipo de ejemplo',1,1,1,'nota de ejemplo','2026-12-01 15:00:00.000000',1,NULL,1,10.5);
CREATE TABLE tags (
	id INTEGER NOT NULL, 
	nombre VARCHAR, 
	color VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (nombre)
);
INSERT INTO "tags" VALUES(1,'nombre de ejemplo','color de ejemplo');
CREATE TABLE ticket_repuestos (
	ticket_id INTEGER NOT NULL, 
	repuesto_id INTEGER NOT NULL, 
	cantidad INTEGER, 
	PRIMARY KEY (ticket_id, repuesto_id), 
	FOREIGN KEY(repuesto_id) REFERENCES repuestos (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id)
);
INSERT INTO "ticket_repuestos" VALUES(1,1,1);
CREATE TABLE ticket_status_config (
	id INTEGER NOT NULL, 
	valor VARCHAR, 
	etiqueta VARCHAR, 
	color VARCHAR, 
	orden INTEGER, 
	activo BOOLEAN, 
	es_final BOOLEAN, 
	PRIMARY KEY (id), 
	UNIQUE (valor)
);
INSERT INTO "ticket_status_config" VALUES(1,'valor de ejemplo','etiqueta de ejemplo','color de ejemplo',1,1,1);
CREATE TABLE "ticket_tags" (
	ticket_id INTEGER NOT NULL, 
	tag_id INTEGER NOT NULL, 
	CONSTRAINT pk_ticket_tags PRIMARY KEY (ticket_id, tag_id), 
	FOREIGN KEY(tag_id) REFERENCES tags (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id)
);
INSERT INTO "ticket_tags" VALUES(1,1);
CREATE TABLE "tickets" (
	id INTEGER NOT NULL, 
	numero_rma VARCHAR, 
	usuario_id INTEGER, 
	producto_id INTEGER, 
	producto VARCHAR, 
	numero_serie VARCHAR, 
	fecha_compra DATETIME, 
	en_garantia BOOLEAN, 
	descripcion TEXT, 
	estado VARCHAR, 
	prioridad VARCHAR, 
	diagnostico TEXT, 
	tecnico_asignado INTEGER, 
	fecha_creacion DATETIME, 
	fecha_actualizacion DATETIME, 
	fecha_cierre DATETIME, 
	deadline_sla DATETIME, 
	empresa_transporte VARCHAR, 
	tracking_number VARCHAR, 
	fecha_envio DATETIME, 
	clonado_de INTEGER, 
	ticket_relacionado INTEGER, 
	sla_aviso_deadline DATETIME, 
	sla_aviso_nivel VARCHAR, 
	checklist_ingreso JSON, 
	fecha_listo DATETIME, 
	retiro_ultimo_aviso DATETIME, 
	retiro_recordatorios INTEGER DEFAULT '0' NOT NULL, 
	retiro_vencido_avisado BOOLEAN DEFAULT '0' NOT NULL, 
	reingreso_de INTEGER, 
	reingreso_garantia BOOLEAN DEFAULT '0' NOT NULL, 
	ubicacion_id INTEGER, 
	ubicacion_fecha DATETIME, demo BOOLEAN DEFAULT '0' NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_tickets_reingreso_de FOREIGN KEY(reingreso_de) REFERENCES tickets (id), 
	CONSTRAINT fk_tickets_ubicacion_id FOREIGN KEY(ubicacion_id) REFERENCES ubicaciones (id) ON DELETE SET NULL, 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id), 
	FOREIGN KEY(producto_id) REFERENCES productos (id), 
	FOREIGN KEY(ticket_relacionado) REFERENCES tickets (id), 
	FOREIGN KEY(tecnico_asignado) REFERENCES usuarios (id), 
	FOREIGN KEY(clonado_de) REFERENCES tickets (id)
);
INSERT INTO "tickets" VALUES(1,'RMA-2026-CLAA001',1,1,'producto de ejemplo','SN-EJEMPLO','2026-12-01 15:00:00.000000',1,'descripcion de ejemplo','Nuevo','prioridad de ejemplo','diagnostico de ejemplo',1,'2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000','empresa_transporte de ejemplo','tracking_number de ejemplo','2026-12-01 15:00:00.000000',NULL,NULL,'2026-12-01 15:00:00.000000','sla_aviso_nivel de ejemplo','[]','2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000',1,1,NULL,1,1,'2026-12-01 15:00:00.000000',1);
CREATE TABLE tickets_favoritos (
	id INTEGER NOT NULL, 
	usuario_id INTEGER, 
	ticket_id INTEGER, 
	fecha DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket_id) REFERENCES tickets (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id), 
	CONSTRAINT uq_favorito_usuario_ticket UNIQUE (usuario_id, ticket_id)
);
INSERT INTO "tickets_favoritos" VALUES(1,1,1,'2026-12-01 15:00:00.000000');
CREATE TABLE tiempo_cambios (
	id INTEGER NOT NULL, 
	registro_id INTEGER, 
	tecnico_id INTEGER NOT NULL, 
	usuario_id INTEGER NOT NULL, 
	fecha DATETIME NOT NULL, 
	accion VARCHAR NOT NULL, 
	antes JSON, 
	despues JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(registro_id) REFERENCES tiempos_trabajo (id) ON DELETE SET NULL, 
	FOREIGN KEY(tecnico_id) REFERENCES usuarios (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
INSERT INTO "tiempo_cambios" VALUES(1,1,1,1,'2026-12-01 15:00:00.000000','accion de ejemplo','[]','[]');
CREATE TABLE "tiempos_trabajo" (
	id INTEGER NOT NULL, 
	ticket_id INTEGER, 
	usuario_id INTEGER NOT NULL, 
	inicio DATETIME NOT NULL, 
	fin DATETIME, 
	nota VARCHAR, 
	manual BOOLEAN DEFAULT '0' NOT NULL, 
	categoria VARCHAR, 
	editado BOOLEAN DEFAULT '0' NOT NULL, tarifa_hora FLOAT, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_tiempos_trabajo_ticket_id FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE, 
	CONSTRAINT fk_tiempos_trabajo_usuario_id FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
INSERT INTO "tiempos_trabajo" VALUES(1,1,1,'2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000','nota de ejemplo',1,'categoria de ejemplo',1,10.5);
CREATE TABLE ubicacion_movimientos (
	id INTEGER NOT NULL, 
	ticket_id INTEGER, 
	repuesto_id INTEGER, 
	desde_id INTEGER, 
	hacia_id INTEGER, 
	usuario_id INTEGER, 
	motivo VARCHAR(30), 
	fecha DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_ubicacion_movimientos_ticket_id FOREIGN KEY(ticket_id) REFERENCES tickets (id) ON DELETE CASCADE, 
	CONSTRAINT fk_ubicacion_movimientos_repuesto_id FOREIGN KEY(repuesto_id) REFERENCES repuestos (id) ON DELETE CASCADE, 
	CONSTRAINT fk_ubicacion_movimientos_desde_id FOREIGN KEY(desde_id) REFERENCES ubicaciones (id) ON DELETE SET NULL, 
	CONSTRAINT fk_ubicacion_movimientos_hacia_id FOREIGN KEY(hacia_id) REFERENCES ubicaciones (id) ON DELETE SET NULL, 
	CONSTRAINT fk_ubicacion_movimientos_usuario_id FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
INSERT INTO "ubicacion_movimientos" VALUES(1,1,1,1,1,1,'motivo de ejemplo','2026-12-01 15:00:00.000000');
CREATE TABLE ubicaciones (
	id INTEGER NOT NULL, 
	nombre VARCHAR(60) NOT NULL, 
	padre_id INTEGER, 
	codigo VARCHAR(20), 
	tipo VARCHAR(10) DEFAULT 'taller' NOT NULL, 
	nota VARCHAR(200), 
	activa BOOLEAN DEFAULT '1' NOT NULL, 
	orden INTEGER DEFAULT '0' NOT NULL, demo BOOLEAN DEFAULT '0' NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_ubicaciones_padre_id FOREIGN KEY(padre_id) REFERENCES ubicaciones (id) ON DELETE RESTRICT
);
INSERT INTO "ubicaciones" VALUES(1,'nombre de ejemplo',NULL,'codigo de ejemplo','tipo de ej','nota de ejemplo',1,1,1);
CREATE TABLE "usuarios" (
	id INTEGER NOT NULL, 
	username VARCHAR, 
	password_hash VARCHAR, 
	nombre VARCHAR, 
	email VARCHAR, 
	rol VARCHAR, 
	tipo_cliente VARCHAR, 
	activo BOOLEAN, 
	fecha_creacion DATETIME, 
	telefono VARCHAR, 
	must_change_password BOOLEAN, token_version INTEGER DEFAULT '0' NOT NULL, idioma VARCHAR, demo BOOLEAN DEFAULT '0' NOT NULL, panel_config TEXT, vista_defecto_id INTEGER, 
	PRIMARY KEY (id)
);
INSERT INTO "usuarios" VALUES(1,'cliente.ejemplo','x','nombre de ejemplo','ejemplo@example.com','cliente','tipo_cliente de ejemplo',1,'2026-12-01 15:00:00.000000','1100000000',1,1,'idioma de ejemplo',1,'panel_config de ejemplo',1);
CREATE TABLE vistas_guardadas (
	id INTEGER NOT NULL, 
	usuario_id INTEGER NOT NULL, 
	nombre VARCHAR(60) NOT NULL, 
	filtros JSON NOT NULL, 
	orden VARCHAR(30) DEFAULT 'fecha_desc' NOT NULL, 
	compartida BOOLEAN DEFAULT '0' NOT NULL, 
	posicion INTEGER DEFAULT '0' NOT NULL, 
	fecha_creacion DATETIME, 
	fecha_actualizacion DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE
);
INSERT INTO "vistas_guardadas" VALUES(1,1,'nombre de ejemplo','[]','orden de ejemplo',1,1,'2026-12-01 15:00:00.000000','2026-12-01 15:00:00.000000');
CREATE UNIQUE INDEX ix_config_sistema_clave ON config_sistema (clave);
CREATE INDEX ix_config_sistema_id ON config_sistema (id);
CREATE INDEX ix_diagnostica_plantillas_id ON diagnostica_plantillas (id);
CREATE INDEX ix_login_attempts_id ON login_attempts (id);
CREATE INDEX ix_login_attempts_ip_address ON login_attempts (ip_address);
CREATE INDEX ix_productos_id ON productos (id);
CREATE INDEX ix_productos_modelo ON productos (modelo);
CREATE INDEX ix_tags_id ON tags (id);
CREATE INDEX ix_ticket_status_config_id ON ticket_status_config (id);
CREATE INDEX ix_auditoria_id ON auditoria (id);
CREATE INDEX ix_adjuntos_id ON adjuntos (id);
CREATE INDEX ix_comentarios_id ON comentarios (id);
CREATE INDEX ix_historial_estados_id ON historial_estados (id);
CREATE INDEX ix_notificaciones_fecha ON notificaciones (fecha);
CREATE INDEX ix_notificaciones_id ON notificaciones (id);
CREATE INDEX ix_notificaciones_leida ON notificaciones (leida);
CREATE INDEX ix_notificaciones_usuario_id ON notificaciones (usuario_id);
CREATE INDEX ix_presupuestos_id ON presupuestos (id);
CREATE INDEX ix_tickets_favoritos_id ON tickets_favoritos (id);
CREATE INDEX ix_tickets_favoritos_ticket_id ON tickets_favoritos (ticket_id);
CREATE INDEX ix_tickets_favoritos_usuario_id ON tickets_favoritos (usuario_id);
CREATE INDEX ix_presupuesto_versiones_id ON presupuesto_versiones (id);
CREATE UNIQUE INDEX ix_usuarios_email ON usuarios (email);
CREATE UNIQUE INDEX ix_usuarios_username ON usuarios (username);
CREATE INDEX ix_usuarios_id ON usuarios (id);
CREATE INDEX ix_presupuesto_items_id ON presupuesto_items (id);
CREATE INDEX ix_firmas_id ON firmas (id);
CREATE INDEX ix_firmas_ticket_id ON firmas (ticket_id);
CREATE INDEX ix_encuestas_id ON encuestas (id);
CREATE INDEX ix_encuestas_fecha ON encuestas (fecha);
CREATE INDEX ix_pedido_items_id ON pedido_items (id);
CREATE INDEX ix_pedido_items_pedido_id ON pedido_items (pedido_id);
CREATE INDEX ix_plantillas_presupuesto_id ON plantillas_presupuesto (id);
CREATE INDEX ix_plantillas_presupuesto_producto_id ON plantillas_presupuesto (producto_id);
CREATE INDEX ix_rma_counters_id ON rma_counters (id);
CREATE INDEX ix_rma_counters_year ON rma_counters (year);
CREATE INDEX ix_stock_movimientos_id ON stock_movimientos (id);
CREATE INDEX ix_comentarios_ticket_id ON comentarios (ticket_id);
CREATE INDEX ix_historial_estados_ticket_id ON historial_estados (ticket_id);
CREATE INDEX ix_adjuntos_ticket_id ON adjuntos (ticket_id);
CREATE INDEX ix_stock_movimientos_repuesto_id ON stock_movimientos (repuesto_id);
CREATE INDEX ix_stock_movimientos_ticket_id ON stock_movimientos (ticket_id);
CREATE INDEX ix_login_attempts_username ON login_attempts (username);
CREATE INDEX ix_presupuestos_ticket_id ON presupuestos (ticket_id);
CREATE INDEX ix_presupuesto_items_presupuesto_id ON presupuesto_items (presupuesto_id);
CREATE INDEX ix_tiempos_trabajo_ticket_id ON tiempos_trabajo (ticket_id);
CREATE INDEX ix_tiempos_trabajo_usuario_id ON tiempos_trabajo (usuario_id);
CREATE INDEX ix_tiempos_trabajo_id ON tiempos_trabajo (id);
CREATE INDEX ix_tiempos_trabajo_inicio ON tiempos_trabajo (inicio);
CREATE INDEX ix_tiempo_cambios_id ON tiempo_cambios (id);
CREATE INDEX ix_tiempo_cambios_registro_id ON tiempo_cambios (registro_id);
CREATE INDEX ix_tiempo_cambios_tecnico_id ON tiempo_cambios (tecnico_id);
CREATE INDEX ix_ubicaciones_id ON ubicaciones (id);
CREATE INDEX ix_ubicaciones_padre_id ON ubicaciones (padre_id);
CREATE UNIQUE INDEX ix_ubicaciones_codigo ON ubicaciones (codigo);
CREATE INDEX ix_ubicacion_movimientos_id ON ubicacion_movimientos (id);
CREATE INDEX ix_ubicacion_movimientos_ticket_id ON ubicacion_movimientos (ticket_id);
CREATE INDEX ix_ubicacion_movimientos_repuesto_id ON ubicacion_movimientos (repuesto_id);
CREATE INDEX ix_ubicacion_movimientos_fecha ON ubicacion_movimientos (fecha);
CREATE INDEX ix_envios_externos_id ON envios_externos (id);
CREATE INDEX ix_envios_externos_ticket_id ON envios_externos (ticket_id);
CREATE INDEX ix_envios_externos_estado ON envios_externos (estado);
CREATE INDEX ix_tickets_fecha_creacion ON tickets (fecha_creacion);
CREATE INDEX ix_tickets_numero_serie ON tickets (numero_serie);
CREATE INDEX ix_tickets_usuario_id ON tickets (usuario_id);
CREATE INDEX ix_tickets_tecnico_asignado ON tickets (tecnico_asignado);
CREATE INDEX ix_tickets_id ON tickets (id);
CREATE INDEX ix_tickets_estado ON tickets (estado);
CREATE INDEX ix_tickets_deadline_sla ON tickets (deadline_sla);
CREATE UNIQUE INDEX ix_tickets_numero_rma ON tickets (numero_rma);
CREATE INDEX ix_tickets_ubicacion_id ON tickets (ubicacion_id);
CREATE INDEX ix_stock_diario_fecha ON stock_diario (fecha);
CREATE INDEX ix_stock_diario_repuesto_id ON stock_diario (repuesto_id);
CREATE INDEX ix_proveedores_id ON proveedores (id);
CREATE UNIQUE INDEX ix_proveedores_clave ON proveedores (clave);
CREATE INDEX ix_proveedor_alias_proveedor_id ON proveedor_alias (proveedor_id);
CREATE UNIQUE INDEX ix_proveedor_alias_clave ON proveedor_alias (clave);
CREATE INDEX ix_repuestos_id ON repuestos (id);
CREATE INDEX ix_repuestos_ubicacion_id ON repuestos (ubicacion_id);
CREATE INDEX ix_repuestos_proveedor_id ON repuestos (proveedor_id);
CREATE INDEX ix_pedidos_proveedor_estado ON pedidos_proveedor (estado);
CREATE INDEX ix_pedidos_proveedor_proveedor ON pedidos_proveedor (proveedor);
CREATE INDEX ix_pedidos_proveedor_id ON pedidos_proveedor (id);
CREATE INDEX ix_pedidos_proveedor_proveedor_id ON pedidos_proveedor (proveedor_id);
CREATE INDEX ix_cotizaciones_fecha ON cotizaciones (fecha);
CREATE UNIQUE INDEX ix_bi_tokens_hash ON bi_tokens (hash);
CREATE INDEX ix_vistas_guardadas_id ON vistas_guardadas (id);
CREATE INDEX ix_vistas_guardadas_usuario_id ON vistas_guardadas (usuario_id);
CREATE INDEX ix_vistas_guardadas_compartida ON vistas_guardadas (compartida);
COMMIT;
