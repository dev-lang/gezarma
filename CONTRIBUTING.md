# Trabajar en GEZARMA

Para usar el sistema, ver el [README](README.md). Esta página es para cambiarlo: cómo arrancarlo, qué correr antes de subir un cambio y por qué es como es.

## Arrancar

Python 3.12 a 3.15, desde la raíz del repo:

```bash
python -m venv .venv
source .venv/bin/activate          # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn backend.app.main:app --reload
```

Queda en <http://localhost:8000>. La primera vez, la contraseña de `admin` sale en la terminal. La base (`rma_system.db`) y los adjuntos (`uploads/`) quedan en esa carpeta. Con `API_DOCS=1` en el `.env`, la API se ve en `/docs`.

- **«La ejecución de scripts está deshabilitada»** en PowerShell: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, una sola vez, o `cmd` con `.venv\Scripts\activate.bat`.
- **`No module named 'backend'`**: se está corriendo desde otra carpeta.

## Antes de subir un cambio

Mientras trabajás, lo que se rompe por un olvido (medio minuto):

```bash
pytest tests/test_convenciones.py tests/test_rutas.py tests/test_traducidos.py tests/test_estilos.py tests/test_modo_oscuro.py tests/test_migrations.py
```

Antes de subir, siempre todo: `pytest`. Tarda unos 8 minutos en una máquina de 2 núcleos (medido en diciembre de 2026); con `pip install pytest-xdist` y `pytest -n 2`, algo más de la mitad. Usa una base y una carpeta temporales: no toca tus datos.

| Si tocaste… | También |
|---|---|
| `models.py` | `alembic revision --autogenerate --rev-id 0030 -m "que cambia"` (el número que sigue), revisar lo que escribió, `alembic upgrade head` y `alembic check`. La app aplica lo pendiente al arrancar |
| un texto que lee alguien | la traducción en `backend/app/traducciones/`: `en`, `pt-BR` y, si tiene voseo, `es-ES`. La clave es el texto en español. Si un texto deja de usarse, se saca |
| una clase de Tailwind | `python herramientas/estilos.py` (necesita Node, solo para esto). Una clase propia se acepta con `--aceptar` |
| un color | `python herramientas/modo_oscuro.py`. En los botones: azul, el principal; verde, confirma un paso; rojo, borra o anula; borde gris, el resto |
| una ruta de la API | si la usa un cliente o no pide sesión, anotarla en `tests/test_rutas.py` |
| usuarios, ajustes, precios, o algo que borra o se lleva datos | anotarlo con `auditoria.registrar` (o `exporto`), con su frase en `js/auditoria.js` y su caso en `tests/test_auditoria.py`. Nunca una clave ni el nombre, el mail o el teléfono de un cliente |
| una variable de entorno | `.env.example`, la tabla del README y `ENTORNO` en `tests/conftest.py` |
| una columna de Power BI | `tests/bi_contrato.json` y `docs/powerbi.md` |
| un número, o algo que el taller va a notar | un renglón en `NOVEDADES.md`. Con «Avisar:» llega a la campana: solo si cambia un número o hay algo que decidir |

## Por qué es así

- **Sin build.** El navegador carga `frontend/` tal cual: una pantalla se corrige editando un archivo, en la PC del taller.
- **Sin internet.** Los estilos, la letra y los gráficos los sirve la app, y el taller sigue trabajando aunque se corte. Una prueba falla si una página pide algo afuera.
- **SQLite y un solo proceso.** Es lo único probado. Las tareas de fondo y varios límites viven en el proceso, y las copias de seguridad son de SQLite.
- **`typeof api`, nunca `window.api`.** Un `const` global no queda en `window`: así entraron cuatro errores.
- **Un `catch` vacío vale para `localStorage`, nunca para un dato que la pantalla afirma.** Si el pedido falló, «Todo al día» es mentira: va `components.noCargo`.
- **Los datos de fábrica y de ejemplo van en JSON** (`backend/app/datos/`, `backend/app/datos_demo/`). En Python, solo la lógica.
- **Cuatro idiomas.** El español del código es la clave del diccionario. Lo que falta se ve en español; nada se rompe.
- **Lo que ve el cliente se elige a propósito.** Un evento nuevo del historial nace interno. Los costos, las notas internas y los datos de otros clientes no salen de su lado de la API, no solo de la pantalla.
- **El stock no se borra, se anula** con un movimiento inverso que corrige también el ticket o el pedido.
- **Las fechas se guardan en UTC** y cada navegador las muestra en su hora. Lo que se cuenta por día usa `TIMEZONE`.
- **Sin `onclick` nuevos en el HTML.** Se enganchan desde el `.js`: es lo que falta para cerrar del todo la política de scripts.

## Dependencias

`backend/requirements.txt` y `requirements-dev.txt` llevan la versión exacta de cada paquete, también de los que instalan otros: el taller instala lo mismo que se probó. Se actualizan a propósito, por una alerta de seguridad o al empezar una tanda de cambios, con la suite completa y en un commit aparte:

```bash
python -m venv /tmp/nuevo && /tmp/nuevo/bin/pip install fastapi uvicorn …   # las directas, sin versión
/tmp/nuevo/bin/pip freeze                                                   # de acá salen las versiones nuevas
```

Antes de subirlo, comprobar que haya paquetes ya compilados para cada sistema y versión de Python que promete el README (si falta uno, a alguien le falla la instalación):

```bash
pip install --dry-run --ignore-installed --only-binary=:all: --target /tmp/x \
    --platform win_amd64 --python-version 3.12 -r backend/requirements.txt
```

Se repite para 3.13, 3.14 y 3.15, y con `--platform manylinux_2_28_x86_64 --platform manylinux_2_17_x86_64 --platform manylinux2014_x86_64`. `pip` decide qué es «solo de Windows» según el sistema donde corre: `colorama` hay que mirarla aparte. `frontend/js/externos/chart-4.6.3.min.js` está copiado a mano: ninguna alerta de GitHub avisa si tiene una falla.

## Dónde está cada cosa

```
backend/
  app/
    main.py            arranque y rutas estáticas
    datos/             datos de fábrica en JSON (semilla.json, filtros rápidos); datos_demo/, los de ejemplo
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
                       presupuestos, documentos, impresión térmica, email, SLA, avisos, backups,
                       auditoria (quién hizo qué) y registro (los errores del servidor)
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
docs/                  la guía del taller, la de Power BI y las capturas del README
```
