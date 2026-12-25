# Power BI y Tableau

GEZARMA publica un feed **OData v4 de solo lectura** con los datos de compras,
stock, presupuestos, mano de obra y tickets. Desde Power BI o Tableau no se puede
cambiar nada.

## 1. Crear un token

**Administración → Power BI / Tableau → Nuevo token.** Poné un nombre que diga
para qué es (por ejemplo, «Power BI · compras y finanzas»). El token se muestra
**una sola vez**: copialo.

- Conviene un token por informe o por persona: si uno se filtra, revocás solo ese.
- *Incluir datos de los clientes* agrega nombre, email y teléfono a la tabla
  `tickets`. Sin marcarlo, cada cliente llega solo como un número (`cliente_id`).
  Ojo: lo que entra a Power BI queda copiado en ese archivo, fuera de los permisos
  de GEZARMA.

## 2. Conectar

La dirección es la de tu sistema más `/bi/v1/` (en la pantalla está, con botón
para copiarla). Por ejemplo `https://rma.tutaller.com.ar/bi/v1/` o, en la misma
PC, `http://localhost:8000/bi/v1/`.

**Power BI Desktop**

1. *Inicio → Obtener datos → Fuente OData*.
2. Pegá la dirección y aceptá.
3. Autenticación **Básica**: usuario cualquiera (por ejemplo `powerbi`) y el token
   como contraseña. Nivel: la dirección completa.
4. Marcá las tablas que quieras y *Cargar*.

**Tableau**: *Conectar → OData*, la misma dirección, *Nombre de usuario y
contraseña* con el token como contraseña.

Si Power BI está en la nube (servicio de Power BI) y GEZARMA corre en una PC del
taller sin acceso desde internet, para que actualice solo hace falta el
**gateway de datos local** de Microsoft instalado en esa red. Desde Power BI
Desktop en la misma red no hace falta.

## 3. Las tablas

| Tabla | Una fila por… | Para |
|---|---|---|
| `proveedores` | proveedor | condición de pago, demora pactada |
| `repuestos` | repuesto | precio y stock actuales |
| `pedidos` | pedido a proveedor | estado, fechas, factura, `demora_real_dias` |
| `pedido_items` | ítem de pedido | gasto por proveedor (`importe_recibido`), precio pedido vs. real, cumplimiento |
| `movimientos_stock` | movimiento | consumo y reposición con el costo de ese momento |
| `stock_diario` | repuesto por día | stock valorizado en cualquier fecha |
| `presupuesto_items` | ítem de presupuesto | lo presupuestado y aprobado, su costo y su margen |
| `mano_obra` | tramo de trabajo | minutos × tarifa de ese momento |
| `tickets` | ticket | producto, garantía, técnico, fechas, reingresos |
| `historial_estados` | estado por el que pasó un ticket | cuánto duró cada estado (`horas`) |
| `estados` | estado de los tickets | cuáles son finales, también los propios del taller |
| `cotizaciones` | día | dólar del día (los fines de semana y feriados, el del día hábil anterior) |

- Fechas y horas en **UTC** (Power BI las muestra en la hora de la PC).
- Montos tal como se cargan: con o sin IVA según *Ajustes → Taller → Los precios
  cargados son…*. Las columnas `*_usd` son el mismo monto en dólares con la
  cotización de su fecha (vacías si no hay cotización para ese día).
- En `presupuesto_items`, para horas usá `cantidad_decimal`: `cantidad` es entera y
  una mano de obra de 1,5 h sale como 1. Los importes ya están bien en las dos.
- Relaciones sugeridas: `pedido_items[proveedor_id] → proveedores[id]`,
  `pedido_items[repuesto_id] → repuestos[id]`, `stock_diario[repuesto_id] →
  repuestos[id]`, `presupuesto_items[ticket_id] → tickets[id]`,
  `mano_obra[ticket_id] → tickets[id]`, `historial_estados[ticket_id] → tickets[id]`.
  Para los estados, `tickets[estado] → estados[valor]` queda **activa** y
  `historial_estados[estado] → estados[valor]`, inactiva (Power BI no deja las dos): en
  las medidas del historial se usa con `USERELATIONSHIP`, como en *Pasos a un final*.
  Para filtrar todo por fecha, creá una tabla calendario y relacionala con la fecha
  de cada tabla.

## 4. Medidas DAX listas para copiar

```DAX
-- Compras
Compras = SUM ( pedido_items[importe_recibido] )
Compras USD = SUM ( pedido_items[importe_recibido_usd] )
Llegó completo % = DIVIDE ( SUM ( pedido_items[recibido] ), SUM ( pedido_items[cantidad] ) )
Variación precio % =
    DIVIDE (
        SUMX ( FILTER ( pedido_items, NOT ISBLANK ( pedido_items[precio_real] ) ),
               pedido_items[recibido] * ( pedido_items[precio_real] - pedido_items[precio_pedido] ) ),
        SUMX ( FILTER ( pedido_items, NOT ISBLANK ( pedido_items[precio_real] ) ),
               pedido_items[recibido] * pedido_items[precio_pedido] ) )
Demora real (días) = AVERAGE ( pedidos[demora_real_dias] )

-- Stock (usar con una fecha elegida: toma el último día del período)
Stock valorizado =
    CALCULATE ( SUM ( stock_diario[valor] ), LASTDATE ( stock_diario[fecha] ) )
Stock valorizado USD =
    CALCULATE ( SUM ( stock_diario[valor_usd] ), LASTDATE ( stock_diario[fecha] ) )
Consumo = - CALCULATE ( SUM ( movimientos_stock[importe] ),
                        movimientos_stock[tipo] = "consumo", movimientos_stock[anulado] = FALSE () )

-- Finanzas (lo presupuestado y aprobado, sin los tickets cancelados: igual que en GEZARMA)
Presupuestos aprobados =
    CALCULATE ( SUM ( presupuesto_items[precio] ), presupuesto_items[estado_presupuesto] = "aprobado",
                tickets[estado] <> "Cancelado" )
Costo =
    CALCULATE ( SUM ( presupuesto_items[costo] ), presupuesto_items[estado_presupuesto] = "aprobado",
                tickets[estado] <> "Cancelado" )
Margen = [Presupuestos aprobados] - [Costo]
Margen % = DIVIDE ( [Margen], [Presupuestos aprobados] )
Presupuestos aprobados USD =
    CALCULATE ( SUM ( presupuesto_items[precio_usd] ), presupuesto_items[estado_presupuesto] = "aprobado",
                tickets[estado] <> "Cancelado" )
Costo USD =
    CALCULATE ( SUM ( presupuesto_items[costo_usd] ), presupuesto_items[estado_presupuesto] = "aprobado",
                tickets[estado] <> "Cancelado" )
Aprobado en cancelados =
    CALCULATE ( SUM ( presupuesto_items[precio] ), presupuesto_items[estado_presupuesto] = "aprobado",
                tickets[estado] = "Cancelado" )
Costo de aprobados en cancelados =
    CALCULATE ( SUM ( presupuesto_items[costo] ), presupuesto_items[estado_presupuesto] = "aprobado",
                tickets[estado] = "Cancelado" )
Aprobación % =
    DIVIDE (
        CALCULATE ( DISTINCTCOUNT ( presupuesto_items[ticket_id] ), presupuesto_items[estado_presupuesto] = "aprobado" ),
        CALCULATE ( DISTINCTCOUNT ( presupuesto_items[ticket_id] ),
                    presupuesto_items[estado_presupuesto] IN { "aprobado", "rechazado" } ) )
Mano de obra = SUM ( mano_obra[costo] )
Horas sin tarifa = DIVIDE ( CALCULATE ( SUM ( mano_obra[minutos] ), ISBLANK ( mano_obra[tarifa_hora] ) ), 60 )

-- Taller
Horas promedio por estado = AVERAGE ( historial_estados[horas] )
Cerrados = CALCULATE ( COUNTROWS ( tickets ), estados[es_final] = TRUE (), estados[valor] <> "Cancelado" )
Pasos a un final =
    CALCULATE ( COUNTROWS ( historial_estados ), estados[es_final] = TRUE (),
                USERELATIONSHIP ( historial_estados[estado], estados[valor] ) )
Siguen en ese estado = COUNTROWS ( FILTER ( historial_estados, ISBLANK ( historial_estados[hasta] ) ) )
Mediana de horas por estado (90 días) =
    VAR terminados =
        FILTER ( historial_estados,
                 NOT ISBLANK ( historial_estados[hasta] ) && historial_estados[hasta] >= UTCNOW () - 90 )
    RETURN IF ( COUNTROWS ( terminados ) >= 5, MEDIANX ( terminados, historial_estados[horas] ) )
Reingresos en garantía = CALCULATE ( COUNTROWS ( tickets ), tickets[reingreso_en_garantia] = TRUE () )
```

Cómo leerlas:

- **Horas promedio por estado** cuenta solo los pasos que ya terminaron. Un equipo
  trabado en «Esperando repuestos» no suma ahí hasta que sale: mirala siempre al lado
  de *Siguen en ese estado*.
- **La mediana y el promedio no coinciden**, y está bien: un solo equipo olvidado dos
  meses sube el promedio y casi no mueve la mediana. Con menos de 5 casos queda vacía.
  Un equipo que pasó dos veces por un estado cuenta dos veces.
- **Presupuestos aprobados no es plata cobrada**: es lo que el cliente aceptó. Para que dé lo
  mismo que *Finanzas*, el mes es el de `fecha_respuesta` en la hora del taller (abajo) y no
  suman los tickets cancelados, que tienen su medida aparte. Necesita la relación
  `presupuesto_items[ticket_id] → tickets[id]`.
- **Cerrados** son los finales menos Cancelado, igual que en GEZARMA. *Enviado al
  cliente* no es final.
- Un estado propio que se borró antes de diciembre de 2026 sale como «(en blanco)».
  Ahora, uno que ya se usó no se puede borrar: se desactiva.
- **Horas sin tarifa** son horas cargadas cuando no había costo de la hora en Ajustes.
  En `mano_obra` su `costo` queda vacío y `SUM` lo ignora sin avisar; la pantalla del
  ticket, en cambio, las calcula con la tarifa de hoy. Si no da 0, *Mano de obra* está
  contando de menos.

### El día y el mes, en la hora del taller

Las fechas con hora vienen en UTC: algo de las 22:30 del 31 figura el 1. Antes de sacar
el día o el mes, pasalas a tu hora en Power Query (*Agregar columna → Columna
personalizada*). Para Argentina, 3 horas menos:

```
= DateTime.Date ( DateTimeZone.SwitchZone ( [fecha_respuesta], -3 ) )
```

Usá esa columna nueva para la relación con el calendario. Las que ya son solo fecha
(`stock_diario[fecha]`, `cotizaciones[fecha]`) van como están.

## 5. Actualización incremental (opcional)

Sirve **solo para `stock_diario`**, que es la tabla que más crece y cuyos días pasados
no cambian. Con los parámetros `RangeStart` y `RangeEnd` (tipo fecha/hora) filtrá
`fecha` con `>= RangeStart` y `< RangeEnd`: el feed devuelve solo ese tramo. Del lado
de GEZARMA está probado; **en Power BI está sin comprobar**.

- `stock` y `valor` de un día pasado no cambian, pero **`valor_usd` sí**, si se carga,
  se corrige o se borra una cotización de ese día. Después de tocar cotizaciones viejas,
  hacé una actualización completa.
- **No la uses en `historial_estados`**: `hasta` y `horas` se completan después, cuando
  el equipo cambia de estado, y Power BI se quedaría con el valor vacío.
- **Tampoco en `movimientos_stock`**: `anulado` puede cambiar días más tarde.

## 6. Qué promete el feed

- Las tablas y las columnas de hoy **no se renombran, no se sacan ni cambian de
  tipo**: un informe armado sigue andando después de actualizar GEZARMA. Una prueba
  automática lo controla (`tests/bi_contrato.json`).
- Se pueden sumar tablas y columnas. Un significado nuevo va en una columna nueva.
- A veces se corrige **cómo se calcula** una columna, y el número de un informe
  puede cambiar. Queda anotado acá abajo.

### Cambios del feed

| Desde | Tabla | Qué cambió |
|---|---|---|
| diciembre de 2026 | — | Primera versión con contrato. Sin cambios. |
| diciembre de 2026 | `presupuesto_items` | Columna nueva `cantidad_decimal`. Un presupuesto ahora acepta 1,5 horas; `cantidad` sigue siendo entera (1,5 sale como 1). |
| diciembre de 2026 | `tickets` | `producto` ya no trae la categoría entre paréntesis en los tickets nuevos («ASUS X515», antes «ASUS X515 (Notebooks)»). Para contar por producto, agrupá por `producto_id` y mostrá `marca` y `modelo`, que son los de hoy: así el mismo modelo no se parte en dos. |
| diciembre de 2026 | `tickets`, `repuestos` | Corregir la forma de una categoría («baterias» → «Baterías») la cambia en todos los registros, también en los viejos. |
| diciembre de 2026 | todas las `*_usd` | El dólar es el del día en la hora del taller, igual que en *Finanzas*. Antes, lo de después de las 21 tomaba el del día siguiente. Pueden moverse algunos números viejos. |
| diciembre de 2026 | — | La guía ya no recomienda la actualización incremental en `movimientos_stock` ni en `historial_estados`: si tu informe la usa ahí, sacala. Medidas nuevas para copiar: *Horas sin tarifa*, *Siguen en ese estado* y *Mediana de horas por estado*. |
| diciembre de 2026 | `estados` | Tabla nueva: qué estados hay y cuáles son finales. Antes había que escribirlos a mano en las medidas. |
| diciembre de 2026 | — | El feed no cambia, las medidas de la guía sí: *Ingresos* pasa a *Presupuestos aprobados* y deja afuera los tickets cancelados, igual que *Finanzas*. En un informe ya armado hay que corregirlas a mano. |
| diciembre de 2026 | `pedido_items` | `importe_recibido` (y su `_usd`) suma lo que costó cada entrega: 5 a $ 100 y 5 a $ 150 dan $ 1.250. Antes valuaba todo con el último precio ($ 1.500). |

## 7. Si algo falla

- **Pide usuario y contraseña una y otra vez**: el token está mal copiado o fue
  revocado. En *Archivo → Opciones → Configuración de origen de datos* borrá los
  permisos guardados de esa dirección y probá de nuevo.
- **«Filtro no soportado»**: el feed entiende comparaciones (`=`, `<`, `>`…) unidas
  con «y». Otros filtros (por ejemplo por año con una función) hacelos en Power BI
  después de cargar, o con una columna de fecha.
- **Una columna `*_usd` vacía**: no hay cotización del dólar para esa fecha
  (*Finanzas → Cotizaciones del dólar*).
