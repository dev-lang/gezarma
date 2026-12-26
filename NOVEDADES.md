# Novedades

Qué cambió en cada versión. La versión es la fecha: se ve en *Administración → Ajustes → General*.

## 2026.12.26.3

- **Un color por tipo de botón:** azul es la acción principal en todas las pantallas; verde confirma un paso (aprobar, recibir, iniciar); rojo borra o anula, y los de borde gris son secundarios. «+ Reponer Stock» ya no es rojo ni los «Excel», verdes.
- **Textos que se leen:** los grises claros y los textos chicos de color son más oscuros, para leerlos con luz de banco. No cambian los colores de los estados ni de las prioridades.
- **«Ayuda» para el taller**, en el menú de usuario y también en el celular: cómo recibir, encontrar, cambiar de estado y entregar un equipo, con un botón que lleva a cada pantalla, y qué quieren decir RMA, SLA y otras cuatro palabras.
- **Ya no se puede borrar a un cliente con reparaciones.** Con uno cargado en el mostrador GEZARMA lo dejaba: el ticket quedaba sin dueño y la lista de tickets no abría más. Si te pasó, vuelve a abrir, y ese ticket figura sin cliente.
- **Registro:** *Administración → Registro* dice quién cambió usuarios, ajustes o precios, quién borró un producto o un repuesto, y quién exportó datos o bajó una copia de seguridad. Empieza a anotar con esta versión. No guarda claves ni datos de clientes, y se borra a los dos años.

## 2026.12.26.2

- **Atrás y recargar funcionan dentro de un ticket:** al recargar, o si el celular descarta la página mientras sacás una foto, se vuelve al mismo ticket. Atrás lleva a la pantalla de la que viniste, con sus filtros; con una ventana abierta, la cierra. Un presupuesto a medio cargar pregunta antes de cerrarse.
- **Avisos que no se pierden:** un error queda a la vista hasta que lo cerrás o cambiás de pantalla. Si la sesión venció o la cuenta está deshabilitada, la pantalla de ingreso lo dice, y al taller le avisa una hora antes de que venza, también dentro del mostrador. Al iniciar un trabajo dice cuál quedó en pausa, y cada pestaña del navegador muestra su N° de RMA.
- **Cambiar el estado sin arrastrar:** cada tarjeta del tablero tiene «Mover a…», con la lista de estados. Sirve en el celular y con el teclado, y pregunta lo mismo que al arrastrar.
- **Para quien recién empieza:** «Nuevo ticket» avisa que el equipo queda a tu nombre y sin cliente, con un botón para ir al mostrador. La pantalla de ingreso dice qué hacer si te olvidaste la clave. Y arriba de todo en el README está la «Guía del taller», una página para quien se ocupa de que ande: prender, entrar desde el celular, copias, actualizar y qué hacer con cada mensaje de la ventana.
- **Etiquetas que abren en el celular:** el QR de una etiqueta impresa desde la PC del servidor llevaba una dirección que solo andaba en esa PC. Ahora lleva la que tiene en la red, y los links de los mails al taller también. Las que ya pegaste siguen como estaban: para que abran, imprimilas de nuevo.

## 2026.12.26

- **Copias de seguridad:** se puede elegir una segunda carpeta en otro disco (un pendrive, un disco externo o un NAS) y cada copia va sola también ahí. Si pasan tres días sin copia automática porque falla, o sin que llegue a la segunda carpeta, avisa en la campana. Cada copia revisa la base: si está dañada avisa en el momento y no borra las anteriores. La pantalla dice de cuándo es la última, por qué falló y cuántos adjuntos le faltan.
- **Una instalación nueva nace cerrada:** la contraseña de `admin` ya no es una publicada: es temporal, distinta en cada instalación, y aparece en la ventana del servidor. El registro de clientes arranca apagado. Una instalación en uso no cambia. Esa ventana también avisa si se creó una base nueva (y dónde están los datos si ya usabas GEZARMA), muestra la dirección para entrar desde el celular y, si no arranca, dice qué hacer. Con Docker, el contenedor figura «unhealthy» si la base no se puede leer, el log tiene tope, y `ESCUCHA=127.0.0.1` deja entrar solo al proxy.
- **El mostrador confirma de quién es la cuenta:** al elegir un cliente que tiene clave y todavía no terminó ninguna reparación, recuerda confirmar nombre y teléfono, porque la pudo crear cualquiera por internet. Si el mail ya es de otro, se lo puede cargar sin el mail.
- **Se fue alguien del taller:** al deshabilitar a alguien, o sacarle el rol de administrador, dice cuántos tickets abiertos tiene a su nombre y qué accesos de Power BI creó. Si después se lo vuelve a habilitar, ya no reviven sus sesiones viejas. *Usuarios* muestra el último ingreso, y el menú de cada uno tiene «Cerrar sesión en todos los dispositivos».
- **Datos personales de los clientes:** *Ajustes → General* tiene un aviso, vacío de fábrica, que sale en la orden de ingreso y debajo del registro (el texto pedíselo a tu abogado). El README dice qué hacer si un cliente pide ver, corregir o borrar sus datos. El historial de un ingreso nuevo ya no copia el nombre del cliente.

## 2026.12.25.2

- **Encontrar el equipo:** la búsqueda de arriba también encuentra por nombre y teléfono del cliente, escrito de cualquier forma, y el RMA o la serie exactos salen primero. El lector abre el ticket al leer la serie de fábrica; con una ventana abierta avisa en vez de cambiar la pantalla.
- **Mostrador más rápido:** «Otro equipo de este cliente» arranca el ingreso siguiente con el cliente ya elegido, y un teléfono ya cargado, escrito de cualquier forma, dice de quién es y deja elegirlo o seguir con «Es otra persona»; si no sirve para WhatsApp, lo avisa, y desde el ticket lo corrige también un técnico. Un equipo sin N° de serie se marca «No tiene / no se lee» y lleva un código propio en la etiqueta; «S/N» ya no se acepta ni junta equipos de clientes distintos.
- **Prioridad:** un equipo de particular fuera de garantía entra como «Normal» (antes, «Baja»), y «Normal» se puede elegir a mano, también para una empresa. Lo que elige el taller se respeta, salvo un reingreso en garantía, que sube a «Alta». Los tickets que ya están no cambian.
- **Avisos al cliente:** los mails salen enteros en su idioma y el asunto empieza por la novedad: «Listo para retirar: Notebook Dell (RMA-…)». En vez de «cambió de estado», cada mail y el seguimiento dicen qué pasa y si hay que hacer algo. El mensaje de WhatsApp sale en ese idioma, con el N° de serie, el plazo o el total, y el link. El idioma se elige al editar el usuario. Los recordatorios de retiro pasan de unos 12 a 4 como mucho; si al cliente no se le puede escribir, el taller recibe un «Llamalo antes del…».
- **A quién no le llegó:** si a un cliente no le va a salir el mail, lo dice al enviar el presupuesto o dejar listo el equipo, con el teléfono a mano. «Ya le avisé» anota quién lo contactó, y el historial del ticket dice si cada mail salió o falló.

## 2026.12.25

**Antes de actualizar:** si un programa o un informe (también en Power BI) lee los CSV que baja GEZARMA, ahora las columnas van separadas con `;` y los decimales con coma.

Avisar: Finanzas ahora abre en «Este mes», «Ingresos» se llama «Presupuestos aprobados» y ya no suma lo aprobado en tickets cancelados, así que el total puede ser menor que antes.

- **El IVA en un solo lugar:** si cargás los precios sin IVA, podés prender *Sumar el IVA al total que ve el cliente* (Ajustes → Gestión del taller) y el papel, los mails y la pantalla muestran neto, IVA y total final. Viene apagado: no cambia ningún total.
- **La respuesta del cliente queda anotada:** si la carga el taller, dice si fue por teléfono, WhatsApp, en persona o mail, y el cliente la ve en el seguimiento. Con «Aceptó en el mostrador» un borrador se aprueba en un paso.
- **Finanzas** muestra este mes, el pasado o todo, comparado con el mismo tramo del mes anterior, y aparte lo aprobado en tickets cancelados. En un informe de Power BI ya armado hay que corregir las medidas a mano (`docs/powerbi.md`).
- **El costo de un repuesto es el que se pagó:** al recibir, el precio arranca vacío y se escribe o se confirma el del pedido con un botón; anular una recepción corrige también el costo. En las planillas la columna es «Precio de compra», y «Precio de venta» ya no se toma.
- **Ninguna factura de compra perdida:** un pedido que llega en dos entregas guarda las dos, se puede cargar la que llega después, y *Pedidos a proveedor → Facturas de compra* baja la planilla del período. Todas las planillas se abren en columnas, con fechas y números de verdad; la de repuestos suma categoría, mínimo y ubicación.

## 2026.12.24.2

**Antes de actualizar:** si los QR y los links de los mails usaban la dirección de tu red (`192.168…`) sin haberla cargado, desaparecen: cargá la dirección en *Ajustes → General*.

- **Algunos números cambian:** el panel cuenta los últimos 90 días, «Listos sin retirar» solo los que siguen listos, y el dólar de Power BI es el mismo de Finanzas (`docs/powerbi.md`).
- Al cerrar o enviar se pausan los cronómetros y se libera el estante. Al cancelar, se elige qué repuestos vuelven al stock. Hay un filtro nuevo, «Trabados +7 d», que no ve a los que van y vienen de estado.
- Importar no toca stock ni ubicación si no se lo pedís, y cargar horas a mano sigue las reglas de *Horas*: 2 h cargadas a las 00:30 van por ahí, con desde y hasta.
- Lo que escribís en un ticket no se pierde al recargar, las fotos pesadas entran y, en el mostrador, el lector no registra solo.
- Equivocarse de clave ya no deja afuera a todo el taller, y un puntaje de 1 o 2 en la encuesta avisa en el momento.

## 2026.12.24

**Antes de actualizar:** con SQLite, dos GEZARMA abiertos con la misma base ya no pueden funcionar a la vez. Si usás más de uno, dejá uno solo. Y si otro sitio llama a la API de GEZARMA, definí `CORS_ORIGINS` en el `.env` con su dirección: ya no viene abierto.

- El cliente ya no recibe datos internos del taller, y los mails dicen lo que pasó de verdad: un equipo sin reparar no llega como «reparado».
- El presupuesto no se traba ni sale en $ 0, y se aprueba el mismo que vio el cliente.
- Restaurar una copia de seguridad es un solo paso: se arrastra el zip sobre `GEZARMA.bat`.
- Antes de cambiar la base queda una copia, y si la actualización se corta no la deja a medias.
- Si algo falla, la pantalla muestra un código para encontrar el error en `registros/gezarma.log`.

## 2026.12.22

- Funciona sin internet.
- Copias de seguridad automáticas, una por día.
- En Windows se abre con doble clic en `GEZARMA.bat`.
