# GEZARMA

Sistema de gestión de **RMA** (devoluciones, garantías y reparaciones) para un servicio técnico: los clientes cargan sus reclamos y siguen el estado del equipo, y el taller diagnostica, repara, presupuesta y despacha, con historial completo de cada caso.

Backend en **FastAPI** + SQLAlchemy (SQLite por defecto) y frontend en HTML/JS sin build, servido por la misma app: funciona sin internet.

![Panel de control](docs/capturas/01-panel.png)

## Funcionalidades

- **Tickets RMA** con número correlativo, estados configurables, prioridad, SLA, técnico asignado, etiquetas, tickets clonados/relacionados y datos de envío.
- **Diagnóstico** con plantillas, **repuestos usados** con descuento de stock y **adjuntos** (PDF, TXT, JPG, PNG; hasta 10 MB por ticket).
- **Comentarios** con el cliente y **notas internas** solo para el taller.
- **Presupuestos** con versiones: el taller ve costo, precio y ganancia; el cliente ve el precio y lo aprueba o rechaza. Los ítems pueden ser repuestos del catálogo: al aprobarse, se descuentan del stock y se agregan al ticket. Las plantillas de ítems pueden ser de un modelo de producto: al presupuestarlo aparecen primero y se cargan todas juntas.
- **Importación desde Excel o CSV** de productos y repuestos, con vista previa fila por fila (nuevos, con cambios, errores), plantillas para bajar y exportación de lo cargado para editarlo y volver a subirlo.
- **Stock de repuestos** con historial de movimientos (no se borran: se anulan con un movimiento inverso que corrige también el ticket o el pedido), **stock mínimo** y aviso a los administradores cuando un repuesto lo cruza.
- **Ingreso en mostrador**: cliente (existente o nuevo, sin clave), equipo, **checklist de recepción** (accesorios, estado físico, si enciende, si tiene bloqueo), **fotos** desde el celular y **firma del cliente en pantalla**, en una sola pantalla; al terminar, etiqueta y comprobante en un click. La firma de entrega se toma desde el ticket.
- **Lector de código de barras**: escanear la etiqueta (o escribir un N° de RMA exacto en el buscador) abre el ticket directo.
- **Seguimiento público** sin login: el cliente consulta el estado con su N° de RMA y N° de serie (o escaneando el QR de su orden de ingreso). Debajo del estado lee qué está pasando y si tiene que hacer algo; el mail de cambio de estado dice lo mismo. Un estado propio, o con otro nombre, muestra solo la etiqueta.
- **Portal del cliente** (*Mis equipos*): sus equipos con todas las reparaciones, los documentos para bajar y lo que tiene pendiente (aprobar un presupuesto, retirar el equipo, calificar la reparación).
- **Listo para retirar**: aviso al cliente con la fecha límite, recordatorios (hasta 3, y uno final una semana antes de vencer; se cambia en *Ajustes → Retiro y encuesta*) y alerta al taller cuando vence el plazo de guarda. A quien no se le puede escribir por mail, el taller recibe un «Llamalo antes del…».
- **A quién no le llegó**: el historial del ticket dice si el mail de retiro o de presupuesto salió o falló («enviado» es que el servidor lo tomó, no que el cliente lo leyó). Si no le va a salir ninguno, al enviar el presupuesto o dejarlo listo aparece «No tiene mail: avisale vos», con el teléfono, y con *Ya le avisé* queda anotado quién lo contactó y cómo. El cliente no ve nada de esto.
- **Recordatorio de presupuesto sin respuesta** (apagado de fábrica): cada N días al cliente y, con el último, aviso al taller. Se activa en *Ajustes → Retiro y encuesta*; al activarlo no se le escribe a quien ya esperaba hace mucho.
- **Garantía del equipo a la vista**: el mostrador la calcula al cargar la fecha de compra y el ticket muestra hasta cuándo está cubierto; si se corrige la fecha, se vuelve a calcular al día del ingreso.
- **Avisos por WhatsApp**: un botón en el ticket y en las alertas del panel abre el chat con el mensaje ya escrito, en el idioma del cliente: de qué equipo es, hasta cuándo puede retirarlo o el total del presupuesto, y el link de seguimiento (no se envía nada solo). El teléfono necesita código de área: si con el que está cargado no se puede, lo dice en el mostrador al escribirlo y donde iría el botón. Lo corrige también un técnico, con *Corregir teléfono* en los datos del cliente del ticket; queda anotado quién lo cambió.
- **Copias de seguridad** diarias de la base y los adjuntos, con rotación, y pantalla para crearlas, descargarlas y borrarlas (ver *Backups*).
- **Encuesta de satisfacción** al cerrar (de 1 a 5, desde la cuenta o el seguimiento público), con promedio y comentarios en el panel.
- **Garantía de la reparación**: si el mismo equipo vuelve dentro del plazo, el ticket se marca como reingreso, sube de prioridad y se avisa al técnico que lo reparó.
- **Tiempo de trabajo** por técnico (iniciar / pausar o cargar a mano), con costo de mano de obra y horas por técnico. El presupuesto puede sumar la mano de obra registrada con un botón; el cliente ve el precio, nunca las horas ni el costo.
- **Horas** (atajo `G H`): calendario de horas de cada técnico por día, semana o mes; cargar a mano, mover entre días (arrastrando, o *Mover a…* en el celular), corregir y borrar con registro de cambios, tareas del taller sin ticket y exportación a Excel/CSV.
- **Ubicaciones**: dónde está guardado cada equipo y cada repuesto (depósito › estante › cajón), con etiqueta para escanear; escanear el equipo y después el estante lo guarda ahí. Historial de por dónde pasó cada equipo y avisos de equipos sin ubicación o quietos.
- **Envíos a la garantía del fabricante** o a un servicio oficial: N° de caso, guía, accesorios y fecha estimada; el ticket pasa solo a *En servicio técnico oficial* y, al volver, se registra el resultado (reparado, reemplazado con serie nueva, rechazado o sin falla). Pantalla *Fuera del taller* (atajo `G F`) con los días afuera, los atrasados y exportación a Excel/CSV.
- **Pedidos a proveedor** en tres pasos: armar (con los repuestos bajo el mínimo o a mano), mandar (por mail con PDF y CSV, o marcarlo como pedido por otro medio) y recibir (todo o en partes, se suma al stock), con el **precio real de la factura** (con o sin IVA) y la opción de actualizar el precio de compra del repuesto. Cada entrega guarda su factura (también la que llega después), y una planilla las lista por período para el contador.
- **Proveedores** con CUIT, condición de pago y demora pactada, y cómo viene cumpliendo cada uno (demora real, cuánto de lo pedido llega, compras y variación de precio en 90 días). Los nombres escritos distinto ("Import GZ", "importgz") son el mismo proveedor, y los parecidos se unifican con un click.
- **Costos históricos**: cada movimiento de stock guarda su costo, cada tramo de trabajo su tarifa y el stock se guarda cada día, así los informes valorizan el pasado a los precios de entonces.
- **Cotización del dólar** del BCRA (automática, una vez por día) o cargada a mano, y **Finanzas en pesos o en dólares** con la cotización de cada fecha.
- **Power BI y Tableau**: feed OData de solo lectura con tablas de compras, stock, presupuestos, mano de obra y tickets, con tokens por informe y clientes anónimos salvo que el token lo permita. Guía con medidas DAX en [docs/powerbi.md](docs/powerbi.md).
- **Documentos**: orden de ingreso, remito de entrega y presupuesto en PDF, **etiqueta** con QR y código de barras para pegar en el equipo, y **comprobantes de ingreso y de entrega para ticketera**.
- **Impresoras térmicas**: etiquetas de 62 × 29, 50 × 25, 40 × 30, 58 × 40 o 100 × 50 mm y ticketeras de 58 u 80 mm, a 203 o 300 dpi. El código de barras se arma a medida de la resolución de la impresora para que siempre se lea.
- **Notificaciones por email**: cambios de estado y presupuestos al cliente (con el PDF adjunto), asignaciones al técnico, stock bajo y SLA al taller.
- **Alertas de SLA**: tickets vencidos o por vencer en el dashboard y aviso automático, una sola vez por ticket.
- **Tablero Kanban** por estado: arrastrar una tarjeta a otra columna le cambia el estado.
- **Filtros de la lista**: filtros rápidos combinables (mis tickets, sin asignar, SLA vencido o por vencer, presupuesto sin respuesta, listos sin retirar, reingresos, ingresados hoy), panel de filtros (técnico, prioridad, cliente, categoría, fecha de ingreso, garantía, días en el taller, producto, ubicación, etiqueta), buscador con atajos (`@técnico`, `#urgente`, `estado:`, `cliente:`, `>7d`) y **vistas guardadas** como pestañas, personales o del taller. Los filtros quedan en el link y se exporta lo filtrado.
- **Notificaciones** in-app, **favoritos**, búsqueda global y **historial/auditoría** de cada cambio.
- **Configuración inicial**: un asistente para el primer ingreso (datos y logo del taller, tipo de taller con su checklist, estados, plantillas y plazos, técnicos, depósito y estantes, impresora y mail) y **datos de ejemplo** que se cargan y se borran con un botón.
- **Panel de administración**: usuarios, productos, repuestos, stock, pedidos a proveedor, etiquetas, estados, plantillas, finanzas, seguridad del login, **ajustes** (documentos, impresoras, email, retiro y encuesta, taller, SLA, seguimiento) y **exportación** a CSV/Excel.
- Bloqueo por intentos fallidos de login y cambio de contraseña obligatorio tras un reset.
- **Panel "Para hoy"**: SLA vencidos y por vencer, equipos listos para retirar, presupuestos sin respuesta y repuestos bajo el mínimo, cada uno con su lista.
- **Guía de primer uso** para el administrador (datos del taller, email, productos, un técnico y una etiqueta de prueba) e **impresión de prueba** de etiqueta y comprobante desde *Ajustes → Impresoras*.
- **Panel a gusto de cada uno** (*Personalizar*, debajo del título): los bloques (guía, resumen, cada gráfico, *Para hoy*, alertas, satisfacción, horas y la lista de tickets) se ordenan arrastrándolos o con flechas, se ponen a ancho completo, mitad o un cuarto, y se ocultan con el ojo (la lista de tickets no). Los gráficos del administrador (tickets por estado, fallas por producto, carga por técnico y tiempo promedio) vienen ocultos: se prenden ahí. Se guarda por usuario, así se ve igual en cualquier computadora. El administrador puede usar el suyo como **predeterminado del equipo** para quien no armó el propio.
- **Ir a…** (`Ctrl + K`, o `⌘ K` en Mac, o el botón del buscador): pantallas, secciones de Administración y ajustes puntuales ("smtp", "etiqueta"), o un ticket por su N° de RMA. Cada sección de Administración tiene su link (`/#admin=ubicaciones`) para guardarlo en favoritos, el botón Atrás del navegador vuelve a la anterior, y el menú de usuario muestra las 3 más usadas.
- **Atajos de teclado** (`?` para verlos: `/` buscar, `N` nuevo ticket, `G` `T` tickets, `G` `K` tablero…; dentro de Administración, una letra por sección: `U` usuarios, `R` repuestos, `L` ubicaciones, `J` ajustes…), barra compacta en el celular, **Deshacer** al quitar etiquetas, repuestos o favoritos, y botones que muestran que están guardando.
- **Idiomas**: español (Argentina), español (España), inglés y portugués (Brasil). Cada usuario elige el suyo desde la barra superior (o el login); los mails, PDF y comprobantes le llegan al cliente en su idioma.

## Capturas

El recorrido de un equipo, desde que llega al mostrador hasta que el cliente lo retira.

### Recepción

| Ingreso en mostrador | Comprobante de ticketera (80 mm) |
|---|---|
| ![Ingreso en mostrador](docs/capturas/02-mostrador.png) | ![Comprobante de ingreso](docs/capturas/03-comprobante.png) |
| Cliente, equipo, accesorios, cómo llega y firma, en una sola pantalla. | Con el QR al seguimiento y el código de barras del N° de RMA. |

![Etiqueta 62 × 29 mm](docs/capturas/04-etiqueta.png)

Etiqueta para pegar en el equipo: el QR abre el ticket en el sistema y el código de barras se lee con cualquier lector.

### En el taller

![Lista de tickets](docs/capturas/05-lista.png)

Lista de tickets: estados con su cantidad (filtran con un clic), días en el taller, alertas de SLA y orden por cualquier columna.

![Tablero por estado](docs/capturas/06-tablero.png)

Tablero: arrastrar una tarjeta a otra columna le cambia el estado.

| Detalle del ticket | Ubicaciones |
|---|---|
| ![Detalle visto por el taller](docs/capturas/07-detalle-taller.png) | ![Ubicaciones del taller](docs/capturas/08-ubicaciones.png) |
| Estado, técnico, ubicación, envío al fabricante, tiempo de trabajo, repuestos, nota interna y presupuesto con costo y ganancia. | Depósito › estante, con su etiqueta para escanear; equipos y repuestos sin ubicación o quietos. |

### Afuera, compras y horas

| Fuera del taller | Pedidos a proveedor |
|---|---|
| ![Equipos en el servicio oficial](docs/capturas/09-fuera-del-taller.png) | ![Pedidos a proveedor](docs/capturas/10-pedidos.png) |
| Equipos en la garantía del fabricante, con días afuera y atrasados. | Armar, mandar y recibir: lo bajo el mínimo se agrupa por proveedor. |

| Horas | Presupuesto en PDF |
|---|---|
| ![Horas de un técnico en la semana](docs/capturas/11-horas.png) | ![Presupuesto en PDF](docs/capturas/12-presupuesto.png) |
| Las horas de cada técnico día por día: arrastrar un tramo lo mueve de día, con clic se corrige. | Precios para el cliente (nunca costos) y QR al seguimiento. |

### El cliente

| Mis equipos | Detalle del ticket (cliente) | Seguimiento público |
|---|---|---|
| ![Portal del cliente](docs/capturas/13-portal-cliente.png) | ![Detalle visto por el cliente](docs/capturas/14-detalle-cliente.png) | ![Seguimiento de una reparación](docs/capturas/15-seguimiento.png) |
| Sus equipos, lo que tiene pendiente y los documentos para bajar. | Sin nota interna y el presupuesto solo con el precio. | Con el N° de RMA y el N° de serie, o escaneando el QR. |

### En el celular y en modo oscuro

| Panel | Ticket | Modo oscuro |
|---|---|---|
| ![Panel en el celular](docs/capturas/16-celular-panel.png) | ![Ticket en el celular](docs/capturas/17-celular-ticket.png) | ![Ticket en modo oscuro](docs/capturas/18-modo-oscuro.png) |
| El "+" de la barra carga un equipo desde cualquier pantalla. | Todo el ticket a una columna. | Cada color con su versión oscura y buen contraste. |

### Configuración

| Configuración inicial | Ajustes |
|---|---|
| ![Asistente de configuración inicial](docs/capturas/19-configuracion.png) | ![Ajustes del sistema](docs/capturas/20-ajustes.png) |
| El primer ingreso: el tipo de taller suma estados, checklist, categorías, plantillas y plazos. | Secciones desplegables con su resumen y un buscador. |

| Administración | Ir a… (Ctrl + K) |
|---|---|
| ![Panel de administración](docs/capturas/21-admin.png) | ![Ir a](docs/capturas/22-ir-a.png) |
| Menú agrupado por tema, con una letra por sección. | Pantallas, secciones y ajustes puntuales, o un ticket por su N° de RMA. |

![Personalizar el panel](docs/capturas/23-personalizar.png)

Personalizar el panel: cada bloque se arrastra, cambia de ancho o se oculta; se guarda por usuario.

*(Datos de demostración ficticios.)*

## Roles y permisos

| Acción | Cliente | Técnico | Administrador |
|---|:---:|:---:|:---:|
| Registrarse por su cuenta | ✅ | — | — |
| Crear tickets | ✅ | ✅ | ✅ |
| Ver tickets | solo los suyos | todos | todos |
| Comentar | ✅ | ✅ | ✅ |
| Notas internas | — | ✅ | ✅ |
| Subir / descargar adjuntos | en sus tickets | ✅ | ✅ |
| Ingreso en mostrador, checklist, fotos de ingreso y firmas | — | ✅ | ✅ |
| Borrar adjuntos | — | ✅ | ✅ |
| Cambiar estado, asignar técnico, diagnóstico, etiquetas, repuestos, envío | — | ✅ | ✅ |
| Crear, editar y enviar presupuestos | — | ✅ | ✅ |
| Ver costo interno y ganancia | — | ✅ | ✅ |
| Aprobar / rechazar presupuesto | los suyos | ✅ | ✅ |
| Mis equipos (portal) y calificar la reparación | los suyos | — | — |
| Registrar tiempo de trabajo | — | ✅ | ✅ |
| Ver y corregir horas de otros técnicos, o fuera del plazo | — | — | ✅ |
| Dashboard con estadísticas, alertas de SLA y stock, tablero Kanban, favoritos | — | ✅ | ✅ |
| Documentos: orden de ingreso, remito, presupuesto | los suyos | ✅ | ✅ |
| Etiqueta del equipo y comprobantes de ticketera | — | ✅ | ✅ |
| Exportar tickets, productos y repuestos | — | ✅ | ✅ |
| Administrar usuarios, productos, repuestos, stock, etiquetas, estados y plantillas | — | — | ✅ |
| Finanzas, seguridad del login, ajustes, exportar usuarios | — | — | ✅ |
| Pedidos a proveedor y horas por técnico | — | — | ✅ |
| Guardar equipos y repuestos en una ubicación, enviar al fabricante y registrar la vuelta | — | ✅ | ✅ |
| Crear, editar y borrar ubicaciones | — | — | ✅ |

El **seguimiento público** (`/seguimiento`) no requiere usuario: lo puede consultar cualquiera que tenga el N° de RMA **y** el N° de serie del equipo, y muestra solo el estado, la línea de tiempo y los datos de envío.

El registro público siempre crea usuarios **cliente**. Los técnicos y administradores los crea un administrador desde *Administración → Usuarios → Nuevo usuario*.

## Instalación

### Con Docker (recomendado)

```bash
git clone https://github.com/dev-lang/gezarma.git
cd gezarma
cp .env.example .env          # completá al menos SECRET_KEY y ADMIN_PASSWORD
docker compose up -d --build
```

La app queda en <http://localhost:8000> (el puerto se cambia con `PORT` en `.env`). La base de datos y los adjuntos se guardan en el volumen `gezarma-data`, así que sobreviven a reconstruir o borrar el contenedor.

Para pasar a una versión nueva, ver [Actualizar](#actualizar).

> **Al actualizar una instalación anterior a noviembre 2026:** una migración pasa a UTC las fechas que se guardaban en hora local, usando `TIMEZONE`. Si el servidor viejo no estaba en hora argentina, definí `TIMEZONE` con su zona **antes** de actualizar.

### Local (sin Docker)

Requiere Python 3.12 o más nuevo (hay paquetes listos para Windows y Linux hasta la 3.15).

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
cp .env.example .env           # opcional
uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

Se ejecuta desde la raíz del repo. Por defecto la base (`rma_system.db`) y los adjuntos (`uploads/`) quedan en esa misma carpeta.

> El navegador no necesita internet: los estilos, la letra y los gráficos los sirve la propia app.

#### En Windows, con doble clic

Doble clic en **`GEZARMA.bat`**: arranca el servidor y abre el navegador cuando está listo. La primera vez arma el entorno solo (hace falta Python 3.12 a 3.15, e internet). Si el servidor ya estaba andando, solo abre el navegador. Para frenarlo, `Ctrl + C` o cerrar la ventana.

La ventana del servidor tiene que quedar abierta mientras se usa. Ahí se lee:

- la dirección para entrar desde el celular u otra PC de la misma red. Si no abre, puede ser el firewall: la primera vez, Windows pregunta si se permite el acceso, y hay que aceptar en redes privadas;
- la primera vez, el usuario y la contraseña (ver [Primer ingreso](#primer-ingreso)). Si aparece «Se creó una base nueva» y ya usabas GEZARMA, esa no es la carpeta donde están tus datos: no cargues nada ahí;
- si no arranca, qué hacer.

Para tenerlo a mano: clic derecho sobre `GEZARMA.bat` → *Enviar a* → *Escritorio (crear acceso directo)*. Para usar otro puerto: `GEZARMA.bat 8080`.

#### En Windows, a mano (PowerShell)

La primera vez, **parado en la carpeta del repo** (la que tiene `backend`, `frontend` y este README):

```powershell
cd C:\ruta\a\gezarma
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
copy .env.example .env         # opcional
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

Abrí <http://localhost:8000>. Para frenarlo: `Ctrl + C`.

Los días siguientes alcanza con entrar a la carpeta, activar el entorno y arrancar:

```powershell
cd C:\ruta\a\gezarma
.venv\Scripts\Activate.ps1
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

Para pasar a una versión nueva, ver [Actualizar](#actualizar).

Problemas comunes:

- **"la ejecución de scripts está deshabilitada en este sistema"** al activar el entorno: es la política de PowerShell. Habilitala solo para tu usuario (una vez) con `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, o usá `cmd` y activá con `.venv\Scripts\activate.bat`.
- **`ModuleNotFoundError: No module named 'backend'`**: `uvicorn` se ejecutó desde otra carpeta (por ejemplo, dentro de `.venv` o de `backend`). Volvé a la raíz del repo y ejecutalo de nuevo.
- **El prompt no muestra `(.venv)` adelante**: el entorno no está activo y `uvicorn` o los paquetes no se encuentran. Activalo de nuevo.
- **El puerto 8000 está ocupado**: usá otro, por ejemplo `--port 8080`.

### Primer ingreso

Usuario **`admin`**. La primera vez, la contraseña aparece en la ventana del servidor, en un recuadro que dice «PRIMER INGRESO». Con Docker:

```bash
docker compose logs gezarma
```

En el mismo recuadro dice dónde se creó la base. La contraseña es temporal: al entrar se pide cambiarla. Si reiniciás GEZARMA antes de entrar, aparece otra y vale la última. No queda guardada en ningún archivo.

Si preferís elegirla, definí `ADMIN_PASSWORD` en el `.env` antes de abrir por primera vez. Después del primer ingreso, cambiar `ADMIN_PASSWORD` no modifica la clave de `admin`: si se perdió, seguí *No puedo entrar*.

El registro de clientes nace cerrado: las cuentas las crea el taller. Se abre en la configuración inicial o en *Ajustes → General*.

### No puedo entrar

**Se perdió la clave de un administrador o un técnico**, y nadie más puede cambiarla desde *Administración → Usuarios*. En la PC del servidor:

- **Windows:** cerrá GEZARMA. En la carpeta de GEZARMA, escribí `powershell` en la barra de direcciones del Explorador, Enter, y corré (si tu entorno se llama `venv`, sin el punto):

  ```powershell
  .venv\Scripts\python.exe -m backend.app.recuperar_acceso
  ```

- **Docker**, desde la carpeta de `docker-compose.yml`:

  ```bash
  docker compose stop
  docker compose run --rm gezarma python -m backend.app.recuperar_acceso
  docker compose up -d
  ```

Pide el usuario y muestra una clave temporal en la ventana; al entrar hay que cambiarla. Las sesiones abiertas de esa cuenta se cierran. Una cuenta deshabilitada no se habilita: eso lo hace otro administrador.

**«Demasiados intentos fallidos»:** se destraba solo a los minutos que dice el mensaje. El comando de arriba también borra los intentos de esa cuenta.

### Configuración inicial

En un sistema nuevo se abre la **configuración inicial**, un asistente de 8 pasos. Cada paso guarda al avanzar y se puede saltear:

1. **Tu taller**: nombre, logo, datos de contacto e idioma, con la vista previa de la orden de ingreso.
2. **Tu cuenta**: nombre, mail y cambio de clave.
3. **Qué reparás**: uno o varios tipos de taller (celulares y tablets, computación, consolas, electrodomésticos, audio y TV, herramientas eléctricas o general). Se suman los estados extra (*Respaldo de datos*, *En prueba*), los accesorios y las preguntas del checklist de ingreso, las categorías de productos, las plantillas de diagnóstico y los plazos de SLA de ese rubro. Se puede aplicar de nuevo sin duplicar nada ni pisar lo que el taller cambió.
4. **Tu equipo**: técnicos con clave temporal, que cambian al entrar.
5. **Catálogo y lugares**: importar productos y repuestos desde Excel, armar un depósito con sus estantes y, opcionalmente, **cargar datos de ejemplo** (clientes, equipos y tickets ficticios en distintos estados, incluso uno en el servicio oficial). Los datos de ejemplo solo se ofrecen mientras no haya tickets reales y se borran todos juntos; lo de ejemplo que ya se usó en algo real se conserva.
6. **Impresión**: etiqueta, resolución, ticketera, con etiqueta y comprobante de prueba.
7. **Avisos y clientes**: mail (SMTP, con mail de prueba), seguimiento público y registro de clientes.
8. **Listo**: lo hecho y lo salteado.

*Terminar más tarde* lo cierra; se retoma desde la guía del panel o desde *Ajustes → General → Abrir la configuración inicial*. Una instalación que ya tenía tickets se actualiza con la configuración inicial marcada como hecha.

## Configuración

Todo se configura con variables de entorno o con un archivo `.env` en la raíz (ver [`.env.example`](.env.example)). Nada es obligatorio: sin configuración, la app usa los valores por defecto.

| Variable | Por defecto | Para qué sirve |
|---|---|---|
| `SECRET_KEY` | (generada) | Firma las sesiones (JWT) y cifra la contraseña SMTP del panel. Si no la definís, la app genera una aleatoria la primera vez y la guarda en `secret_key`, junto a la base (en Docker, en `/data`). La clave de ejemplo que tenía el repo antes se ignora. Para elegirla vos: `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Cambiarla cierra todas las sesiones abiertas y obliga a volver a cargar la contraseña SMTP del panel. |
| `SECRET_KEY_FILE` | `secret_key` junto a la base | Dónde guardar la clave generada, si no querés que quede al lado de la base. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` (1 día) | Duración de la sesión. |
| `CORS_ORIGINS` | *(vacía)* | Orígenes externos que pueden llamar a la API, separados por coma. El frontend se sirve desde la misma app, así que normalmente queda vacía. |
| `API_DOCS` | `0` | Con `1`, la documentación interactiva de la API queda en `/docs`. Pide archivos a internet. |
| `ADMIN_PASSWORD` | una al azar | Contraseña del `admin` inicial (solo al crear la base). Sin definir, se muestra en la ventana del servidor. |
| `ADMIN_EMAIL` | `admin@gezarma.local` | Email del `admin` inicial. |
| `TIMEZONE` | `America/Argentina/Buenos_Aires` | Zona horaria del negocio (nombre IANA). Las fechas se guardan en UTC y cada navegador las muestra en su hora local; esta zona se usa para las exportaciones a CSV/Excel. |
| `DATABASE_URL` | `sqlite:///./rma_system.db` | Base de datos (cualquier URL de SQLAlchemy). En Docker está fija a `/data`. |
| `UPLOAD_DIR` | `uploads` | Carpeta de adjuntos. En Docker está fija a `/data/uploads`. |
| `BACKUP_DIR` | `backups` junto a la base | Carpeta de las copias de seguridad (solo SQLite). Cambiarla las muda, no las duplica: para tenerlas también en otro disco, ver *Backups*. |
| `BACKUP_AUTOMATICO` | `1` | Copia automática una vez por día. `0` la apaga (se pueden seguir haciendo a mano). |
| `BACKUP_DIARIOS` / `BACKUP_SEMANALES` | `7` / `4` | Cuántas copias automáticas se conservan. Las hechas a mano no se borran solas. |
| `PUBLIC_URL` | (vacía) | Dirección pública del sistema, para los QR y los links de los mails (ej. `https://rma.tuempresa.com`). Vacía = la dirección con la que se accede. También se puede cargar en *Ajustes*. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | (vacías), `587`, `starttls` | Servidor de correo, si en *Ajustes* elegís tomar la configuración SMTP del `.env` (la otra opción es cargarla en el panel). |
| `TAREAS_PERIODICAS` | `1` | Revisión automática de SLA y recordatorios de equipos para retirar. Con `0` no salen avisos ni se hace la copia diaria. |
| `PORT` | `8000` | Puerto publicado por Docker Compose. |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | IP(s) del proxy inverso en el que se confía para conocer la IP real del cliente (ver *Deploy*). |

Al arrancar, la app avisa en el log si generó la `SECRET_KEY`, si ignoró la clave de ejemplo del repo o si `CORS_ORIGINS` está en `*`.

### Ajustes desde el panel

En *Administración → Ajustes* se configura lo que no hace falta tocar en el servidor. Cada sección se despliega por separado: cerrada muestra un resumen (por ejemplo *Email: activado · smtp.gmail.com*), marca *Sin guardar* si cambiaste algo y *Revisar* si un valor no es válido. Arriba hay un buscador ("smtp", "etiqueta", "garantía") y *Expandir / Contraer todo*; un solo botón guarda y dice cuántos cambios hay. Las secciones que dejás abiertas quedan así la próxima vez.

- **General**: nombre del taller (barra superior, pantalla de ingreso, pestaña del navegador, documentos y mails) y logo (barra superior, pantalla de ingreso y pestaña del navegador), datos de contacto, URL pública, idioma predeterminado, si los clientes pueden crearse una cuenta solos y si el seguimiento público está habilitado.
- **Documentos**: generarlos como PDF en el servidor o abrirlos para imprimir desde el navegador. Los PDF adjuntos a los mails siempre los genera el servidor.
- **Email**: activar las notificaciones, elegir si el SMTP se toma del `.env` o del panel (en el panel la contraseña se guarda cifrada con la `SECRET_KEY`; si la cambiás, hay que volver a cargarla), qué eventos se notifican, y un botón para mandar un mail de prueba que muestra el error real si algo falla.
- **Impresoras térmicas**: tamaño de etiqueta y resolución de la etiquetadora; ancho de rollo y resolución de la ticketera (ver *Impresoras térmicas*, más abajo).
- **Retiro y encuesta**: en qué estado el equipo queda listo para retirar (por defecto *Reparado*), plazo de guarda (90 días), cada cuántos días recordarle al cliente (7; 0 = nunca), el texto del plazo que sale en los documentos, y si se manda la encuesta al cerrar.
- **Gestión del taller**: plazo de la garantía de la reparación (90 días; 0 = desactivada) y costo de la hora de trabajo para calcular la mano de obra. Si los precios se cargan sin IVA, *Sumar el IVA al total que ve el cliente* (apagado de fábrica) hace que el papel, los mails y la pantalla muestren neto, IVA y total final.
- **SLA**: los plazos (ticket nuevo 24 h, revisión y diagnóstico 48 h, reparación 5 días por defecto; el rubro elegido en la configuración inicial los ajusta), con cuántas horas de anticipación avisar (por defecto 4; tiene que ser menor que el plazo más corto) y cada cuántos minutos revisar.

Ejemplo con Gmail: servidor `smtp.gmail.com`, puerto `587`, STARTTLS, y como contraseña una *contraseña de aplicación* de la cuenta (Gmail no acepta la contraseña normal por SMTP).

### Interfaz

- **Barra superior**: el nombre y el logo del taller, el buscador (`/`), las notificaciones y el menú del usuario (*Administración* para los administradores, idioma, mis horas, modo oscuro o claro, atajos de teclado y cerrar sesión).
- **Panel de control y sección Tickets**: el panel muestra el resumen, *Para hoy*, las alertas y lo que cada uno elija; la lista entera está en su propia sección, **Tickets** (primer botón de los accesos rápidos, con los abiertos y los de SLA vencido; atajo `G` `T`; *Ir a…*). Cada tarjeta del resumen y los SLA de *Para hoy* abren Tickets ya filtrado (rápidos *En proceso* y *Cerrados* para las tarjetas). La dirección de la sección es `#lista` y el botón Atrás vuelve al panel. El cliente sigue viendo sus equipos en el panel.
- **Lista de tickets**: estados con su cantidad, que filtran con un clic; columnas de cliente, técnico, días en el taller y prioridad (el cliente ve sus equipos, estado y fecha); se ordena tocando el título de cada columna, se pagina (25, 50 o 100 por página) y tiene una *vista compacta* que se recuerda. Toda la fila abre el ticket (también con Enter). En el celular, cada ticket es una tarjeta.
- **Filtros y vistas** (taller): *Rápidos* (menú con casillas y contador; se combinan entre sí; se definen en `backend/app/datos/filtros_rapidos.json`), *Filtros* (panel que se aplica solo), buscador de la lista con atajos que se vuelven filtros, fila de filtros aplicados con *Limpiar todo* y *Exportar lo filtrado*. La dirección guarda los filtros (`#lista?prioridad=Alta&rapido=mios`). Las vistas guardadas son pestañas: ★ la que se abre al entrar; las *del taller* las crea y cambia un administrador. En el celular, *Filtros* abre una hoja desde abajo. El tablero usa los mismos filtros. API: `GET /tickets/?estado=…&tecnico=yo&rapido=…` (ver `services/filtros.py`), `GET /tickets/filtros/rapidos`, `GET /tickets/filtros/opciones`, `/vistas`.
- **Íconos y etiquetas**: íconos SVG propios (sin emojis, que se ven distinto en cada sistema) y etiquetas de estado, prioridad, garantía, rol y SLA con la misma forma en todo el sistema. En las tablas de administración, *Editar* y *Eliminar* son íconos.

### Idiomas

El sistema está escrito en español rioplatense y se traduce a **español (España)**, **inglés** y **portugués (Brasil)**:

- **Interfaz**: cada usuario elige el idioma en su menú (arriba a la derecha) o en el login y el registro. Se guarda en su cuenta y, la primera vez, se toma el del navegador. A un cliente que no entra al sistema se lo elige un administrador, en *Administración → Usuarios*. El seguimiento público tiene su propio selector.
- **Mails, documentos y comprobantes**: los del cliente (orden de ingreso, remito, presupuesto, tickets de ticketera) salen en el idioma del cliente; la etiqueta, en el de quien la imprime; los pedidos a proveedor, en el idioma predeterminado del taller (*Ajustes → General*), que también se usa para quien no eligió idioma.
- **Mensajes de error** de la API en el idioma del navegador (encabezado `Accept-Language`).
- Fechas y precios con el formato de cada idioma (los montos siguen en pesos).

Los diccionarios están en `backend/app/traducciones/<idioma>.json`: `{"texto en español": "traducción"}`, con `{0}`, `{1}`… para las partes variables. Un texto nuevo que no esté en el diccionario se ve en español hasta que se agrega. Los textos que cargó el taller (estados con otro nombre, plantillas, política de retiro modificada) y lo que escriben los usuarios no se traducen.

### Para el cliente

- **Mis equipos**: al entrar, el cliente ve sus equipos agrupados por N° de serie, cada uno con sus reparaciones, y puede bajar la orden de ingreso, el presupuesto (cuando se lo mandaron) y el remito (cuando se entregó). Arriba, lo que tiene pendiente.
- **Listo para retirar**: cuando el ticket pasa al estado configurado, el cliente recibe un aviso (mail y notificación) con la fecha límite. Mientras no lo retire, se le recuerda cada N días; al vencer el plazo, los administradores reciben un aviso y el equipo figura como vencido en el panel *Listos para retirar*. El seguimiento público también lo muestra.
- **Encuesta**: al cerrar el ticket, el cliente recibe un mail para calificar la reparación de 1 a 5. Puede responder desde su cuenta o desde el seguimiento público (así también responden los clientes cargados en mostrador, que no tienen clave). Una sola vez por ticket. El taller ve la calificación en el ticket y el promedio de los últimos 90 días en el panel.

### Gestión del taller

- **Garantía de la reparación**: al cargar un ticket, si ese N° de serie se entregó o cerró dentro del plazo, el ticket queda marcado como *reingreso en garantía*, vinculado al anterior y con prioridad Alta (o Urgente, si ya la tenía). El técnico que lo reparó recibe un aviso con el diagnóstico anterior. Se ve en el detalle, en el tablero y en la orden de ingreso.
- **Tiempo de trabajo**: en cada ticket, *Iniciar* / *Pausar* o cargar minutos a mano. Cada técnico tiene un solo trabajo en curso (al iniciar otro, el anterior se pausa solo) y lo ve en la barra superior con un contador. Con el costo de la hora en *Ajustes* se calcula la mano de obra; el administrador ve las horas por técnico de los últimos 30 días en el panel.
- **Horas** (botón *⏱ Horas* del panel, menú de usuario o atajo `G H`): cada técnico ve sus horas día por día; el administrador elige un técnico o ve a todos. Vista de día, semana o mes (en el celular, un día por vez), con totales y avisos de días hábiles sin horas, tramos superpuestos y cronómetros que quedaron corriendo.
  - **Cargar a mano**: en un ticket o en una *tarea del taller* (capacitación, limpieza, administración u otra: cuentan en las horas del técnico pero no en el costo de ningún ticket), con *desde / hasta* o *solo duración* (se ubica después de lo último cargado ese día).
  - **Reglas**: el fin después del inicio, nada a futuro, sin superposiciones y hasta 16 h por día. Un técnico corrige sus horas de los últimos *Días para corregir horas* (Ajustes, 7 por defecto); antes de eso, solo un administrador. Un cronómetro en curso se pausa antes de editarlo.
  - **Mover y corregir**: arrastrar un tramo a otro día (con *Deshacer*), o abrirlo para cambiar el día, el horario, el ticket o la nota. Cada cambio queda registrado (quién, cuándo, antes y después), el tramo se marca *editado* y el ticket lo anota en su historial interno.
  - **Exportar** el período a Excel o CSV.
- **Pedidos a proveedor** (*Administración → Pedidos a proveedor*, o desde la alerta de stock bajo): el sistema sugiere qué pedir, agrupado por proveedor, para llevar cada repuesto al doble de su mínimo (descontando lo que ya está pedido). El borrador se edita, se baja en PDF o CSV y se marca enviado; si se carga el email del proveedor, se le manda con los dos archivos. Cuando llega la mercadería se registra lo recibido (todo o una parte) y se suma al stock.
- **Ubicaciones** (*Administración → Ubicaciones*): un árbol de lugares (*Depósito › Estante C › Cajón 4*), cada uno con su código (`U-0001`) y su etiqueta para imprimir. Desde ahí se ve qué hay en cada lugar y *Para ordenar*: equipos sin ubicación, equipos que no se movieron en los últimos *N* días (Ajustes → Taller, 7 por defecto) y repuestos sin ubicación. Un lugar con cosas guardadas no se borra ni se desactiva; uno que ya se usó, se desactiva en lugar de borrarse.
  - **Equipos**: el ticket muestra dónde está y desde cuándo, con *Mover a…* (y *Deshacer*) y el historial de por dónde pasó. Con un lector USB, escanear la etiqueta del equipo y después la del estante lo guarda ahí; escanear un estante solo muestra qué tiene, y un repuesto, dónde está. En el ingreso en mostrador se puede elegir dónde queda. La ubicación se ve también en la lista y en el tablero; el cliente no la ve.
  - **Repuestos**: columna y filtro por ubicación (incluye los lugares de adentro), *Sin ubicación*, cambio en lote marcando varios y etiqueta por repuesto. Al importar repuestos, la columna *Ubicación* (`Depósito > Estante A`) crea los lugares que falten.
- **Envíos al fabricante**: en el ticket, *Enviar al fabricante* (destino, N° de caso, transporte y guía, qué se mandó, accesorios, fecha estimada de vuelta y nota). El ticket pasa a *En servicio técnico oficial* y el equipo queda en *Fuera del taller*; mientras está afuera no se cambia el estado a mano ni se mueve. Al volver, *Registrar vuelta*: resultado (reparado, reemplazado — se actualiza el N° de serie y el anterior queda en el historial —, rechazado o sin falla), fecha, comprobante, nota y dónde se guarda; el ticket vuelve a *Equipo recibido*. Un ticket puede tener varios envíos. La pantalla *Fuera del taller* (botón del panel con el número de equipos afuera, o `G F`) lista lo que está afuera y lo que volvió, con días, atrasados (pasada la fecha estimada; también en *Para hoy*), filtro por destino y exportación a Excel/CSV. El cliente solo ve el estado.
- **Plantillas por producto**: en *Plantillas Presupuesto*, cada plantilla puede asociarse a un modelo. Al presupuestar un equipo de ese modelo, sus ítems típicos aparecen primero y se pueden cargar todos juntos.

### Ingreso en mostrador

Desde el panel, **🧾 Ingreso en mostrador** (técnicos y administradores):

1. **Cliente**: se busca por nombre, teléfono o email. Si no existe, se carga en el momento con nombre y teléfono o email. Un teléfono ya cargado se reconoce escrito de cualquier forma (`11 5555-0000`, `011 15 5555-0000`, `+54 9 11 5555-0000`): dice de quién es y deja elegirlo o seguir con *Es otra persona*. Queda **sin clave**: sigue la reparación con el QR del comprobante (y, si dejó email, recibe los avisos). Si después quiere entrar al sistema, un administrador le genera una clave temporal desde *Administración → Usuarios*. El ticket queda a nombre del cliente y el historial registra quién lo cargó.
2. **Equipo**: producto, N° de serie, fecha de compra, prioridad y falla. Con *No tiene / no se lee* el sistema le pone un código propio (`GZ-…`), que va en la etiqueta y el QR: así se lo reconoce si vuelve. «S/N», «no tiene» o solo ceros no se aceptan como serie, porque juntan equipos de gente distinta. En *Automática*, la prioridad es *Alta* para una empresa y *Normal* para un particular; la que se elige a mano se respeta, salvo un reingreso en garantía, que sube a *Alta*.
3. **Cómo llega**: accesorios que deja, estado físico, si enciende, si tiene contraseña o patrón y las preguntas extra del rubro (por ejemplo *¿Lee discos?* o *¿Se desvinculó la cuenta Google / iCloud?*). Los accesorios y las preguntas se configuran en *Ajustes → Taller* y salen en la orden de ingreso y el comprobante. **La clave de desbloqueo no se guarda**: si el técnico la necesita, se la pide al cliente.
4. **Fotos** (opcional): desde el celular abre la cámara. Se achican en el navegador antes de subir, así no se come el espacio de adjuntos del ticket, y quedan marcadas como *Ingreso*.
5. **Firma** (opcional): el cliente firma con el dedo, un lápiz o el mouse.

Con el ajuste *Al registrar un ingreso en el mostrador, abrir para imprimir* (*Ajustes → Impresoras térmicas*) la etiqueta, el comprobante o los dos se abren solos al registrar (para los dos hay que permitir una vez las ventanas emergentes del sitio en el navegador). Al registrar, se imprimen la etiqueta, el comprobante de ticketera o la orden de ingreso A4, y con *Otro equipo de este cliente* se carga el siguiente con el cliente ya elegido. El checklist y la firma salen en la orden de ingreso y en el comprobante; la **firma de entrega** (desde la tarjeta *Recepción* del ticket) sale en el remito y en el comprobante de entrega. Las firmas se guardan recortadas y en blanco y negro, listas para imprimir en una térmica. Los tickets cargados de la forma habitual también pueden completar su checklist, fotos y firmas desde esa tarjeta.

**Lector de código de barras**: con un lector USB (funciona como un teclado), escanear la etiqueta en cualquier pantalla abre el ticket; si después se escanea la etiqueta de un estante, el equipo queda guardado ahí (ver *Ubicaciones*). Lo que tipea el lector nunca dispara un atajo de teclado (tampoco las letras de Administración). En el buscador, un N° de RMA exacto + Enter también lo abre directo.

### Impresoras térmicas

Desde el detalle del ticket, *Documentos* ofrece la **etiqueta** del equipo y los **comprobantes de ingreso y de entrega** para ticketera. Se imprimen con el driver de la impresora, como cualquier documento: no hace falta instalar nada más en el sistema.

**Etiqueta** (*Ajustes → Impresoras térmicas*: tamaño y dpi de la etiquetadora)

| Tamaño | 203 dpi | 300 dpi |
|---|---|---|
| 62 × 29 mm (Brother QL y similares) | QR + código de barras | QR + código de barras |
| 100 × 50 mm | QR + código de barras | QR + código de barras |
| 58 × 40 mm | solo QR | QR + código de barras |
| 50 × 25 mm | solo QR | QR + código de barras |
| 40 × 30 mm | solo QR | solo QR |

- El **QR** abre el ticket en el sistema (después de iniciar sesión, si hace falta).
- El **código de barras** tiene el N° de RMA: con un lector USB, escanearlo en el buscador encuentra el ticket.
- El texto (RMA, equipo, serie, cliente, fecha de ingreso) se acomoda al tamaño; si no entra todo, se omiten las últimas líneas.

**Comprobantes para ticketera** (*Ajustes → Impresoras térmicas*: rollo de 58 u 80 mm y dpi)

- **Ingreso**: datos del cliente y del equipo, falla informada, QR al seguimiento público y código de barras del RMA. Se lo lleva el cliente.
- **Entrega**: trabajo realizado, repuestos, datos de envío y lugar para la firma de conformidad.
- Salen en una sola tira con el largo justo para el contenido. En rollos de 58 mm a 203 dpi el código de barras no entra (lleva solo el QR).

**Al imprimir**, elegí el tamaño de papel de la etiqueta o del rollo y **escala 100 % / tamaño real**, y la misma resolución configurada en *Ajustes*. Cada barra del código mide un número entero de puntos de la impresora: así todas las barras salen parejas. Por eso el código de barras aparece solo si entra legible en el tamaño elegido; si se achica o se imprime a otra resolución, puede dejar de leerse. El QR se lee siempre.

## Deploy

Para exponerla a internet, poné la app detrás de un **proxy inverso con HTTPS** (Caddy, Nginx, Traefik, Nginx Proxy Manager…). Ejemplo con Caddy, que obtiene el certificado solo:

```caddy
rma.tudominio.com {
    reverse_proxy 127.0.0.1:8000
}
```

Checklist:

- `SECRET_KEY` propia (o dejar que la app genere una y respaldar `secret_key`), y `ADMIN_PASSWORD` propia (o cambiar la del admin en el primer login: hasta entonces esa cuenta solo puede cambiar la clave).
- `CORS_ORIGINS` sin definir (o vacía).
- `FORWARDED_ALLOW_IPS` con la IP desde la que el proxy llega a la app. Así los límites de ingreso y del seguimiento público usan la IP real de cada uno y no la del proxy (que frenaría a todos a la vez). Si falta, al primer ingreso queda un aviso en el registro del servidor. Con Docker y el proxy en el mismo host, suele ser el gateway de la red de Docker: `docker network inspect gezarma_default` → `Gateway`.
- No publicar el puerto 8000 directo a internet si hay proxy: en `docker-compose.yml` se puede usar `"127.0.0.1:8000:8000"`.
- `PUBLIC_URL` (o *Ajustes → URL pública*) con la dirección real, para que los QR y los links de los mails funcionen desde afuera.
- Correr **un solo proceso** de la app (sin `--workers` > 1): la revisión de SLA y el límite de intentos del seguimiento público viven en el proceso. Con SQLite, un segundo proceso con la misma base no arranca y lo avisa.

### Backups

Con SQLite, la app hace sola una copia por día (base y adjuntos) en `backups/`, junto a la base (en Docker, `/data/backups`), y conserva 7 diarias y 4 semanales. Sale cerca de un minuto después de abrir GEZARMA, o pasada la medianoche si queda prendido: lo que se carga después entra en la siguiente. En *Administración → Copias de seguridad* se ve de cuándo es la última y cuánto ocupan, y se pueden crear, descargar y borrar. No incluye la `secret_key`, el `.env` ni la contraseña SMTP del panel: guardalos aparte.

Si falla y hace tres días que no sale ninguna, los administradores reciben un aviso en la campana, uno por problema. Cada copia revisa la base: si está dañada, avisa en el momento y no la guarda, para que la rotación no borre las buenas. Si faltan archivos adjuntos que la base nombra, la copia se hace igual y dice cuántos (en su `LEEME.txt`, de qué tickets).

**Las copias quedan en el mismo disco que los datos.** Para que cada una vaya también a otro, elegí la carpeta en *Copias de seguridad → Guardar también en esta carpeta*: un pendrive, un disco externo o una carpeta de red (con Docker, montada en el contenedor).

- La carpeta tiene que existir. GEZARMA deja ahí el archivo `gezarma-segunda-copia.txt`, y si no está no escribe: así no llena el mismo disco cuando el NAS no está montado.
- Quedan las 3 últimas automáticas; las hechas a mano no se borran solas. Si el disco no estaba, al volver llega la última.
- Si hace tres días que no llega ninguna, avisa en la campana.
- Llevan datos de tus clientes, sin cifrar: que la carpeta no la vea cualquiera y que el pendrive quede guardado.

Sin una segunda carpeta, bajá una copia cada tanto y guardala fuera de la PC del taller.

Además, cuando una versión nueva cambia la base, antes de tocarla queda una copia en `antes-de-actualizar/`, al lado de la base (las tres últimas). Si no hay lugar para copiarla, no se actualiza y lo dice. Esa copia no trae los adjuntos, porque la actualización no los toca.

**Para restaurar una copia**, con GEZARMA cerrado:

- En Windows, arrastrá el zip (sin descomprimir) sobre `GEZARMA.bat`.
- Con la terminal: `python -m backend.app.restaurar RUTA_DEL_ZIP`.
- Con Docker:

  ```bash
  docker compose stop
  docker compose run --rm -v "RUTA_DEL_ZIP:/copia.zip:ro" gezarma python -m backend.app.restaurar /copia.zip
  docker compose up -d
  ```

Revisa la copia antes de tocar nada y pide confirmación. Lo que había no se borra: queda en `antes-de-restaurar-FECHA/`, al lado de la base. Al terminar dice qué falta revisar. El `LEEME.txt` del zip explica lo mismo, cómo hacerlo en una PC nueva y los pasos a mano. También acepta las copias `.db` de `antes-de-actualizar/`.

También se puede respaldar a mano. Con Docker (frená la app para que la copia de SQLite sea consistente):

```bash
docker compose stop
docker run --rm -v gezarma_gezarma-data:/data -v "$PWD":/backup alpine \
  tar czf /backup/gezarma-$(date +%F).tgz -C /data .
docker compose start
```

Sin Docker, alcanza con copiar `rma_system.db`, la carpeta `uploads/` y el archivo `secret_key` (si la clave la generó la app) con la app detenida. Sin `secret_key`, al restaurar se cierran las sesiones y hay que volver a cargar la contraseña SMTP del panel.

Si en lugar del volumen usás una carpeta del host (por ejemplo en un NAS: `./data:/data`), esa carpeta tiene que pertenecer al usuario del contenedor: `sudo chown -R 10001 ./data`.

### Actualizar

Qué cambió está en [`NOVEDADES.md`](NOVEDADES.md); la versión instalada se ve en *Administración → Ajustes → General*. La base se actualiza sola al abrir, y antes queda una copia en `antes-de-actualizar/`.

**Con Docker:** `git pull && docker compose up -d --build`.

**Sin Docker, siempre con GEZARMA cerrado** (con el servidor andando, el doble clic solo abre el navegador y quedan pantallas nuevas con el programa viejo):

- Con git: `git pull`, y abrir de nuevo con `GEZARMA.bat`, que instala lo que haga falta. Si lo arrancás a mano, antes corré `pip install -r backend/requirements.txt`.
- Con el ZIP de GitHub, **en la misma carpeta de siempre** (en otra arrancaría vacío):
  1. Si alguna ruta del `.env` apunta adentro de `backend` o `frontend`, mové esos datos a otro lado.
  2. Si quedaron `backend-anterior` y `frontend-anterior` de la vez pasada, borralas.
  3. Renombrá `backend` a `backend-anterior` y `frontend` a `frontend-anterior`. Descomprimir encima no alcanza: quedarían archivos viejos mezclados.
  4. Copiá el **contenido** del ZIP (no la carpeta que trae adentro).
  5. No toques `rma_system.db`, `uploads`, `backups`, `secret_key` ni `.env`.

### Volver atrás

Si la versión nueva no anda, se vuelve a la anterior con los datos del momento en que actualizaste. Lo cargado después hay que cargarlo de nuevo. El orden importa:

1. Conseguí la versión anterior **antes de borrar nada**: con el ZIP, son `backend-anterior` y `frontend-anterior`.
2. Cerrá GEZARMA.
3. Con el programa **nuevo**, sin abrirlo, restaurá la última copia de `antes-de-actualizar/`: arrastrala sobre `GEZARMA.bat`, o `python -m backend.app.restaurar antes-de-actualizar/base-….db`. Con Docker: `docker compose stop` y `docker compose run --rm gezarma python -m backend.app.restaurar /data/antes-de-actualizar/base-….db`. Si la carpeta no existe o la copia es de otra actualización, esta versión no cambió la base: salteá este paso.
4. Poné el programa anterior: con git, `git checkout` a esa versión; con el ZIP, sacá `backend` y `frontend` y devolvé el nombre a las anteriores.
5. Abrí GEZARMA (con Docker, `docker compose up -d --build`).

Los adjuntos no se tocan en ningún paso.

### Registro de errores

Lo que sale por la ventana del servidor, menos la contraseña inicial, queda también en `registros/gezarma.log`, al lado de la base (en Docker, `/data/registros`): cinco archivos de 1 MB como mucho. Cada arranque anota la versión de GEZARMA y la de la base, de Python y del sistema, el espacio libre y la última copia de seguridad. Cuando la pantalla dice «Algo falló en el servidor», muestra un código de seis caracteres: con ese código se encuentra la línea en el archivo.

No lleva los pedidos ni los valores que fallaron, para que no queden datos de clientes. Igual conviene mirarlo antes de mandarlo. No viaja en las copias de seguridad.

## Desarrollo

### Migraciones de la base

El esquema se maneja con [Alembic](https://alembic.sqlalchemy.org/). La app aplica las migraciones pendientes al arrancar; una base creada antes de usar Alembic se reconoce y se actualiza sola, sin perder datos.

Después de cambiar `backend/app/models.py`:

```bash
alembic revision --autogenerate -m "descripcion del cambio"   # genera la migración en backend/migrations/versions/
alembic upgrade head                                          # la aplica (o reiniciá la app)
alembic check                                                 # confirma que base y modelos coinciden
```

Conviene revisar la migración generada antes de commitearla.

### Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Usan una base y una carpeta de adjuntos temporales: no tocan los datos locales. Cubren permisos por rol, adjuntos, presupuestos, stock, pedidos a proveedor, ingreso en mostrador (clientes sin clave, checklist, firmas), ubicaciones y envíos al fabricante, configuración inicial (rubros, datos de ejemplo), retiro, encuestas, portal del cliente, garantía de la reparación, tiempos de trabajo, documentos, seguimiento público, email (contra un servidor SMTP de prueba), SLA, fechas, contraseñas y migraciones, más regresiones de la revisión de seguridad (XSS, sesiones, permisos) e integridad (N° de RMA con altas simultáneas, stock, estados, garantía). Las etiquetas y los comprobantes se pasan a imagen a la resolución de cada impresora, en blanco y negro puro como una térmica, y se comprueba con un lector real que el QR y el código de barras se lean.

Completa tarda unos 6 minutos (medido en diciembre de 2026, en una máquina de 2 núcleos). Con `pip install pytest-xdist` y `pytest -n 2`, menos de la mitad. Una ruta nueva se anota en `tests/test_rutas.py`; un texto nuevo, en los diccionarios de `backend/app/traducciones`.

### Versiones de las dependencias

`backend/requirements.txt` y `requirements-dev.txt` llevan la versión exacta de cada paquete, también de los que instalan otros paquetes: el taller instala lo mismo que se probó. Se actualizan a propósito, por una alerta de seguridad o al empezar una tanda de cambios, con la suite completa y en un commit aparte:

```bash
python -m venv /tmp/nuevo && /tmp/nuevo/bin/pip install fastapi uvicorn …   # las directas, sin versión
/tmp/nuevo/bin/pip freeze                                                   # de acá salen las versiones nuevas
```

Antes de commitear, comprobar que haya paquetes ya compilados para cada sistema y versión de Python que promete este README (si falta uno, a alguien le va a fallar la instalación):

```bash
pip install --dry-run --ignore-installed --only-binary=:all: --target /tmp/x \
    --platform win_amd64 --python-version 3.12 -r backend/requirements.txt
```

Se repite para 3.13, 3.14 y 3.15, y con `--platform manylinux_2_28_x86_64 --platform manylinux_2_17_x86_64 --platform manylinux2014_x86_64`. `pip` decide qué es "solo de Windows" según el sistema donde corre: `colorama` hay que mirarla aparte.

`frontend/js/externos/chart-4.6.3.min.js` está copiado a mano: ninguna alerta de GitHub avisa si tiene una falla.

### Estilos (sin internet)

La app no pide nada afuera: los estilos, la letra (Inter) y los gráficos (Chart.js) los sirve ella misma, así que en el taller se puede trabajar sin internet mientras se llegue al servidor. Solo necesitan conexión los mails, el dólar del BCRA y los links de WhatsApp.

`frontend/css/tailwind.css` se genera con las clases de Tailwind que usa el frontend. Después de usar una clase nueva (hace falta Node, solo para esto):

```bash
python herramientas/estilos.py
```

Si te olvidás, `tests/test_estilos.py` falla y dice cuál falta. Una clase propia (la que no es de Tailwind) se da por buena con `--aceptar`. El mismo test revisa que ninguna página pida algo a otro sitio.

### Modo oscuro

Los colores del modo oscuro están en `frontend/css/oscuro.css`, que se genera solo: el script recorre el frontend, junta cada clase de color de Tailwind que se usa (con sus variantes `hover:`, `has-[:checked]:`, `peer-checked:` y su opacidad `/50`) y escribe la versión oscura de cada una. Después de usar un color nuevo:

```bash
python herramientas/modo_oscuro.py
```

Si te olvidás, `tests/test_modo_oscuro.py` falla y lo avisa. El mismo test revisa que los textos de la paleta oscura den buen contraste (≥ 4,5:1) y que no haya texto blanco sobre botones de color claro. La página pública de seguimiento sigue el modo que eligió la persona en el sistema o, si no, el de su dispositivo.

### Estructura

```
backend/
  app/
    main.py            arranque y rutas estáticas
    datos/             datos de fábrica en JSON (semilla.json, filtros rápidos)
    config.py          configuración (variables de entorno / .env)
    database.py        conexión y migraciones al arrancar
    models.py          modelos SQLAlchemy
    schemas.py         esquemas Pydantic (entrada/salida de la API)
    auth.py            contraseñas (bcrypt), JWT y permisos por rol
    routers/           endpoints por área (tickets, presupuestos, stock, …)
    ajustes.py         ajustes editables desde el panel (secretos cifrados)
    idiomas.py         traducción (interfaz, mails, documentos, errores)
    traducciones/      diccionarios por idioma (en, pt-BR, es-ES)
    services/          lógica: tickets, recepción, retiro, encuestas, garantía, stock, pedidos,
                       presupuestos, documentos, impresión térmica, email, SLA, avisos, backups
    templates/         plantillas de documentos (PDF/impresión) y de mails
  migrations/          migraciones de Alembic
frontend/
  index.html, seguimiento.html (página pública), partials/ (pantallas en HTML)
  css/tailwind.css     estilos (generado por herramientas/estilos.py); css/fuentes/ y js/externos/:
                       la letra y Chart.js, servidas por la app
  css/oscuro.css       colores del modo oscuro (generado por herramientas/modo_oscuro.py)
  js/                  un módulo por área (kanban, recepción, pedidos, adjuntos, búsqueda, …)
  js/ui.js, app.js     pantallas y eventos generales; Administración y el detalle del ticket, en
                       ui-admin.js, app-admin.js y app-detalle.js
  js/i18n.js           idioma de la interfaz (traduce la pantalla con el diccionario del servidor)
  js/ui/               piezas comunes: escape.js (esc() para todo texto que va a HTML),
                       confirm.js (confirmDialog/promptDialog), modales.js (Escape, foco
                       y role="dialog" para todos los modales), components.js, toast.js
tests/                 tests de pytest
herramientas/          estilos.py (genera css/tailwind.css), modo_oscuro.py (genera css/oscuro.css)
docs/capturas/         capturas de este README
```

La documentación interactiva de la API (Swagger) viene apagada: con `API_DOCS=1` en el `.env` queda en `/docs`.
