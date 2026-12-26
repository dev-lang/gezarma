# Guía del taller

Para quien se ocupa de que GEZARMA ande en la PC del taller, con Windows. Lo de todos los días (tickets, mostrador, presupuestos) está en el [README](../README.md), y lo básico, en *Ayuda*, dentro del menú de usuario; si lo tenés en un servidor o un NAS, lo que cambia está en [Con Docker](../README.md#en-un-servidor-o-un-nas-docker).

## Prender

Doble clic en **`GEZARMA.bat`**. Se abre una ventana negra y, cuando está listo, el navegador.

**Esa ventana es GEZARMA andando.** Si se cierra, se corta en todas las PC y los celulares a la vez: por eso se llama «GEZARMA - NO CERRAR». Minimizala. Si se cerró sin querer, lo guardado no se pierde: abrilo de nuevo.

- Para apagarlo, `Ctrl + C` en la ventana, o cerrarla.
- Si ya estaba andando, el doble clic solo abre el navegador.
- Para tenerlo a mano: clic derecho sobre `GEZARMA.bat` → *Enviar a* → *Escritorio (crear acceso directo)*.
- Cuando la PC se reinicia, por ejemplo por una actualización de Windows, hay que abrirlo de nuevo.

## Entrar desde otra PC o el celular

La ventana dice con qué dirección: «Desde otra PC o el celular, en la misma red, probá con: `http://192.168.…`». Se escribe entera en el navegador. Tiene que ser la red del taller: con los datos del celular o el wifi de invitados no abre.

1. **El firewall.** La primera vez, Windows pregunta si permite el acceso: aceptá solo en **redes privadas**. Si no preguntó o dijiste que no: *Seguridad de Windows → Firewall y protección de red → Permitir una aplicación a través del firewall*, y en *Python* marcá la columna *Privada*, no la *Pública*. En *Configuración → Red e Internet*, la red del taller tiene que figurar como privada.
2. **Que la dirección no cambie.** La reparte el router, y un día puede dar otra: dejarían de andar los accesos guardados y el QR de las etiquetas ya pegadas. En la página del router, reservá la de esa PC (suele llamarse «reserva de DHCP» o «IP fija»).
3. **Que la PC no se duerma.** En *Configuración → Sistema*, en la parte de energía, poné *Suspender* en **Nunca** cuando está enchufada; si es una notebook, que tampoco se duerma al cerrar la tapa. La pantalla sí se puede apagar.

Para entrar desde afuera del taller hace falta HTTPS: no alcanza con abrir el puerto en el router. Ver [Deploy](../README.md#deploy).

## Qué dice la ventana y qué hacer

No borres nada de la carpeta de GEZARMA: ahí están tus datos.

| La ventana dice | Qué hacer |
|---|---|
| «PRIMER INGRESO» | Es el usuario y la contraseña para entrar por primera vez. Al entrar te pide cambiarla. |
| «Se creó una base nueva» | En una instalación nueva es normal. Si ya usabas GEZARMA, **no cargues nada**: abriste otra carpeta, y tus datos están en la de siempre. |
| «GEZARMA ya esta andando» | Nada. La ventana de antes sigue abierta, quizás minimizada. |
| «No se encontro Python» | Falta instalarlo, o no se marcó *Add python.exe to PATH*. Corré de nuevo el instalador. |
| «No se pudieron instalar las dependencias» | La primera vez hace falta internet. Si hay, es la versión de Python: la ventana dice cuál tenés y cuál sirve. |
| «No se pudieron revisar las dependencias» | Nada: arranca igual. Se revisan cuando haya internet. |
| «Faltan componentes de esta version» | Conectá la PC a internet y volvé a abrir. |
| «El puerto 8000 lo esta usando otro programa» | En las propiedades del acceso directo, agregá otro al final de *Destino*: `…\GEZARMA.bat 8080`. También cambia la dirección para los celulares. |
| «Ya hay un GEZARMA abierto con esta base» | Hay otra ventana abierta: usá esa, o cerrala antes. |
| «No se actualizó la base» | No tocó nada. El mismo renglón dice por qué (casi siempre, falta lugar en el disco) y qué hacer. |
| «Esta base es de una versión más nueva de GEZARMA» | Abriste un programa viejo: usá la carpeta con la última versión. |
| «La actualización de la base no terminó» | La base de antes está guardada: [volvé a la versión anterior](#si-la-nueva-no-anda) o [pedí ayuda](#pedir-ayuda). |
| «Quedó una restauración a medias» | Arrastrá de nuevo la misma copia sobre `GEZARMA.bat`. |
| «No se pudo abrir el registro» | Anda igual, pero los errores se ven solo en la ventana. Fijate si queda lugar en el disco. |
| «GEZARMA no pudo arrancar, o se corto por un error» | [Pedí ayuda](#pedir-ayuda). |

## Copias de seguridad

GEZARMA hace una sola por día, de la base y los adjuntos. Sale cerca de un minuto después de abrirlo, o pasada la medianoche si queda prendido. Quedan las de los últimos 7 días y una por semana, de las últimas cuatro. En *Administración → Copias de seguridad* se ve de cuándo es la última, y se pueden hacer, bajar y borrar.

**Si se rompe el disco a la tarde, ¿qué se pierde?**

- Sin una segunda carpeta, **todo**: las copias están en el mismo disco que los datos.
- Con la segunda carpeta, lo que se cargó después de la copia de ese día. Si fue un día de mucho trabajo, hacé una a mano antes de cerrar.

**La segunda carpeta** se elige en *Copias de seguridad → Guardar también en esta carpeta*: un pendrive, un disco externo o una carpeta de red. Desde ahí, cada copia va sola también a ese disco.

- La carpeta tiene que existir. GEZARMA deja ahí el archivo `gezarma-segunda-copia.txt`, y si no está no escribe: así no llena el disco de la PC cuando el otro no está conectado.
- Quedan las 3 últimas automáticas; las hechas a mano no se borran solas. Si el disco no estaba, al volver llega la última.
- Llevan datos de tus clientes, sin cifrar: que la carpeta no la vea cualquiera y que el pendrive quede guardado.

Si no hay forma de tenerla, bajá una copia cada tanto y guardala fuera de la PC.

Si hace tres días que no sale ninguna, o que no llega a la segunda carpeta, los administradores reciben un aviso en la campana. Si la base está dañada avisa en el momento y no guarda esa copia, para que no reemplace a las buenas; si faltan adjuntos la guarda igual, y su `LEEME.txt` dice de qué tickets. La copia no trae el archivo `secret_key`, el `.env` ni la contraseña del correo: guardalos aparte.

### Volver a una copia

Cerrá GEZARMA y arrastrá el zip, sin descomprimir, sobre `GEZARMA.bat`. Pregunta antes de tocar nada, y lo que había no se borra. Qué revisar después y cómo hacerlo en una PC nueva lo dice el `LEEME.txt` que está adentro del zip; el detalle está en [Backups](../README.md#backups).

## Actualizar

Qué cambió está en las [novedades](../NOVEDADES.md); tu versión se ve en *Administración → Ajustes → General*. Si es anterior a noviembre de 2026, leé antes [este aviso](../README.md#actualizar).

1. **Cerrá GEZARMA.** Con la ventana abierta quedarían pantallas nuevas con el programa viejo.
2. Bajá la versión nueva **en la carpeta de siempre** (en otra arrancaría vacío). Con git es `git pull`. Con el ZIP de GitHub:
   1. Si alguna ruta del `.env` apunta adentro de `backend` o `frontend`, mové esos datos a otro lado.
   2. Si quedaron `backend-anterior` y `frontend-anterior` de la vez pasada, borralas.
   3. Renombrá `backend` a `backend-anterior` y `frontend` a `frontend-anterior`. Descomprimir encima no alcanza: quedarían archivos viejos mezclados.
   4. Copiá el **contenido** del ZIP, no la carpeta que trae adentro.
   5. No toques `rma_system.db`, `uploads`, `backups`, `secret_key` ni `.env`.
3. Abrí `GEZARMA.bat`: instala lo que haga falta y actualiza la base, que antes copia en `antes-de-actualizar/`.

### Si la nueva no anda

Se vuelve a la anterior con los datos del momento en que actualizaste; lo cargado después hay que cargarlo de nuevo. El orden importa:

1. Conseguí la versión anterior **antes de borrar nada**: con el ZIP, son `backend-anterior` y `frontend-anterior`.
2. Cerrá GEZARMA.
3. Sin abrirlo, arrastrá la última copia de `antes-de-actualizar/` sobre `GEZARMA.bat`. Si esa carpeta no existe, o la última es de otra actualización, esta versión no cambió la base: salteá este paso.
4. Poné el programa anterior: con el ZIP, sacá `backend` y `frontend` y devolvé el nombre a las anteriores; con git, `git checkout` a esa versión.
5. Abrí `GEZARMA.bat`.

## Pedir ayuda

- **Una foto de la ventana**, sobre todo de las últimas líneas. Si la pantalla dice «Algo falló en el servidor», también el código de seis caracteres.
- **El archivo `registros/gezarma.log`**, de la carpeta de GEZARMA: dice qué versión tenés y qué falló. No guarda la contraseña inicial ni lo que cargaste, pero miralo antes de mandarlo.

No mandes la base (`rma_system.db`) ni una copia de seguridad: tienen los datos de tus clientes.

## Otras cosas que pasan

Para saber quién cambió un ajuste o un precio, le sacó el acceso a alguien o se bajó una lista, mirá *Administración → Registro*. Dejando el mouse sobre la hora se ve desde qué dirección de la red lo hizo.

En el README está qué hacer si [no podés entrar](../README.md#no-puedo-entrar), si [se fue alguien del taller](../README.md#se-fue-alguien) o si [un cliente pide ver, corregir o borrar sus datos](../README.md#un-cliente-pide-ver-corregir-o-borrar-sus-datos).
