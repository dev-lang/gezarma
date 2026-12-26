/**
 * backups.js — Administración → Copias de seguridad.
 *
 * Lista las copias que hay en el servidor (cuánto ocupan, dónde están, y si se hacen
 * solas o por qué no), y permite crear una, bajarla y borrarla. Restaurar no se hace desde acá: los
 * pasos están en el LEEME.txt de cada zip. La copia automática y la carpeta se configuran
 * con variables de entorno (BACKUP_AUTOMATICO y BACKUP_DIR), no desde el panel.
 */
const Backups = (() => {
    const $ = id => document.getElementById(id);
    const T = (s, ...v) => esc(I18N.t(s, ...v));
    // Texto con partes en código: la frase se traduce entera y los {0} se reemplazan después
    const conCodigo = (s, ...cods) => T(s).replace(/\{(\d)\}/g, (_, i) => `<code class="font-mono text-gray-800 break-words" translate="no">${esc(cods[i])}</code>`);
    let _datos = null;       // última respuesta del servidor
    let _creando = false;    // sigue aunque se cambie de pestaña y se vuelva
    let _error = '';         // queda a la vista hasta el próximo intento (el toast se va solo)
    let _turno = 0;          // si se pide dos veces, vale la última respuesta

    const cuando = c => new Date(c.fecha).toLocaleString(I18N.locale, { dateStyle: 'medium', timeStyle: 'short' });
    const dias = c => Math.round((new Date().setHours(0, 0, 0, 0) - new Date(c.fecha).setHours(0, 0, 0, 0)) / 86400000);
    const hace = n => n <= 0 ? I18N.t('hoy') : n === 1 ? I18N.t('ayer') : I18N.t('hace {0} días', n);

    /** 15214 → "15 KB" · 3400000 → "3,2 MB" */
    function tamano(bytes) {
        const kb = (+bytes || 0) / 1024;
        if (kb < 1000) return `${numero(Math.ceil(kb))} KB`;
        const mb = kb / 1024;
        return mb < 1000 ? `${numero(mb, 1)} MB` : `${numero(mb / 1024, 2)} GB`;
    }

    // ── Pantalla ─────────────────────────────────────────────────────────────
    function filaHtml(c) {
        const fecha = cuando(c);
        return `<tr class="border-t border-gray-100">
            <td class="px-5 py-3"><div class="font-semibold text-gray-900">${esc(fecha)}</div>
                <div class="text-xs text-gray-500 font-mono break-words" translate="no">${esc(c.nombre)}</div></td>
            <td class="px-5 py-3 text-sm text-right tabular-nums whitespace-nowrap">${esc(tamano(c.bytes))}</td>
            <td class="px-5 py-3 text-sm">${c.motivo === 'automatico' ? T('Automática') : T('Manual')}</td>
            <td class="px-5 py-3 text-right whitespace-nowrap">
                <button type="button" data-bajar="${esc(c.nombre)}" aria-label="${T('Descargar la copia del {0}', fecha)}"
                    class="px-2 py-1.5 text-sm font-semibold text-blue-700 hover:text-blue-900">${icono('descargar', 'w-4 h-4 mr-1')}${T('Descargar')}</button>
                <button type="button" data-borrar="${esc(c.nombre)}" aria-label="${T('Borrar la copia del {0}', fecha)}"
                    class="px-2 py-1.5 text-sm font-semibold text-red-700 hover:text-red-900">${icono('papelera', 'w-4 h-4 mr-1')}${T('Borrar')}</button></td>
        </tr>`;
    }

    const dato = (rotulo, valor, detalle = '') => `<div class="px-5 py-4 min-w-0">
        <dt class="text-xs font-semibold text-gray-500">${T(rotulo)}</dt>
        <dd class="mt-1 text-gray-900">${valor}${detalle ? `<div class="text-xs text-gray-500 mt-0.5">${detalle}</div>` : ''}</dd></div>`;

    /** Desde los tres días sin copia va en rojo: es cuando avisa la campana. */
    function ultimaHtml(backups) {
        const c = backups.find(x => x.motivo === 'automatico');
        if (!c) return T('Todavía no se hizo ninguna.');
        return `<span class="${dias(c) >= 3 ? 'font-semibold text-red-700' : 'font-semibold text-gray-700'}">${T('Última copia automática: {0}', hace(dias(c)))}</span>`;
    }

    function problemasHtml({ automatico, fallo, faltan }) {
        const caja = (color, html) => `<p role="alert" class="mx-5 mb-4 rounded-lg border px-4 py-3 text-sm ${color}">${html}</p>`;
        return (automatico && fallo ? caja('bg-red-50 border-red-200 text-red-700',
                `<b>${T('La copia automática no se pudo hacer ({0}).', cuando(fallo))}</b><br>${T(fallo.motivo)}<br>${T('Se vuelve a intentar sola cada pocos minutos.')}`) : '')
            + (faltan ? caja('bg-amber-50 border-amber-200 text-amber-900', faltan === 1
                ? T('A la última copia le falta 1 adjunto: un ticket lo nombra, pero no se encontró el archivo. El LEEME.txt de la copia dice de qué tickets son. Si cambiaste de lugar la carpeta de adjuntos, volvé a ponerla.')
                : T('A la última copia le faltan {0} adjuntos: los tickets los nombran, pero no se encontró el archivo. El LEEME.txt de la copia dice de qué tickets son. Si cambiaste de lugar la carpeta de adjuntos, volvé a ponerla.', numero(faltan))) : '');
    }

    function resumenHtml({ backups, carpeta, automatico }) {
        const total = backups.reduce((s, c) => s + (+c.bytes || 0), 0);
        const cantidad = !backups.length ? T('Ninguna copia guardada')
            : backups.length === 1 ? T('1 copia guardada') : T('{0} copias guardadas', numero(backups.length));
        return `<dl class="grid sm:grid-cols-3 border-t border-gray-100">
            ${dato('Ocupan en total', `<span class="text-xl font-bold tabular-nums">${esc(tamano(total))}</span>`, cantidad)}
            ${dato('Copia automática', components.activoBadge(automatico, I18N.t('Encendida'), I18N.t('Apagada')),
                automatico ? `${ultimaHtml(backups)}<br>${T('Sale una por día, apenas se abre GEZARMA o pasada la medianoche si queda prendido. Lo que cargues después entra en la siguiente.')}`
                    : T('Solo se guardan las copias que hagas a mano.'))}
            ${dato('Carpeta en el servidor', `<code class="block text-sm font-mono [overflow-wrap:anywhere]" translate="no">${esc(carpeta)}</code>`)}
        </dl>`;
    }

    function ayudaHtml({ automatico }) {
        const punto = html => `<li class="flex gap-2"><span aria-hidden="true">·</span><span class="min-w-0">${html}</span></li>`;
        return `<div class="mt-4 grid gap-4 lg:grid-cols-2">
            <section class="bg-white rounded-2xl shadow border border-gray-100 p-5">
                <h3 class="font-bold text-gray-800">${T('Qué guarda cada copia')}</h3>
                <ul class="mt-2 space-y-1.5 text-sm text-gray-600">
                    ${punto(T('Incluye la base (tickets, clientes, stock, presupuestos y ajustes) y los archivos adjuntos.'))}
                    ${punto(T('No incluye la clave del sistema ni la contraseña del correo (SMTP). Al restaurar hay que cargar de nuevo esa contraseña y, si es en otra máquina, volver a iniciar sesión.'))}
                    ${punto(conCodigo('Los pasos para restaurar están en el archivo {0}, adentro de cada copia.', 'LEEME.txt'))}
                </ul>
            </section>
            <section class="bg-white rounded-2xl shadow border border-gray-100 p-5">
                <h3 class="font-bold text-gray-800">${automatico ? T('Apagar la copia automática o cambiar la carpeta') : T('Encender la copia automática o cambiar la carpeta')}</h3>
                <p class="mt-2 text-sm text-gray-600">${conCodigo('Se configura en el archivo {0} del servidor. Después hay que reiniciar GEZARMA.', '.env')}</p>
                <ul class="mt-2 space-y-1.5 text-sm text-gray-600">
                    ${punto(automatico ? conCodigo('Para apagarla: {0}', 'BACKUP_AUTOMATICO=0')
                        : conCodigo('Para encenderla: {0} (solo funciona con SQLite).', 'BACKUP_AUTOMATICO=1'))}
                    ${punto(conCodigo('Para guardarlas en otro disco: {0} y la ruta de la carpeta, por ejemplo {1}. Las copias que ya están no se mueven solas.', 'BACKUP_DIR=', 'BACKUP_DIR=D:/copias-gezarma'))}
                    ${punto(T('Con Docker, esa carpeta tiene que estar montada en el contenedor.'))}
                    ${automatico ? punto(T('Las automáticas viejas se borran solas. Si borrás la de hoy, el sistema la vuelve a hacer.')) : ''}
                </ul>
            </section>
        </div>`;
    }

    function render() {
        const root = $('backups-root');
        if (!root || !_datos) return;
        const conFoco = root.contains(document.activeElement);
        const { backups } = _datos;
        root.innerHTML = `
        <div class="mb-4 rounded-xl bg-amber-50 border border-amber-200 px-4 py-3 flex items-start gap-3">
            ${icono('alerta', 'w-5 h-5 text-amber-700 shrink-0')}
            <p class="text-sm text-amber-900"><b>${T('Bajá una copia cada tanto y guardala fuera de la PC del taller.')}</b>
                ${T('Si se rompe el disco, se pierden también las copias que están en él. Tienen datos de tus clientes: guardalas en un lugar seguro.')}</p>
        </div>
        <section class="bg-white rounded-2xl shadow border border-gray-100 overflow-hidden">
            <div class="px-5 py-4 flex flex-wrap items-center gap-3">
                <h3 class="flex-1 min-w-[12rem] font-bold text-gray-800">${T('Copias guardadas')}</h3>
                <button type="button" id="backups-crear-btn" ${_creando ? 'disabled aria-busy="true"' : ''}
                    class="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-semibold transition ${_creando ? 'guardando' : ''}">${T('Crear copia ahora')}</button>
            </div>
            <p role="status" class="${_creando ? 'px-5 pb-4 text-sm text-gray-600' : 'sr-only'}">${_creando ? T('Haciendo la copia… Si hay muchos adjuntos puede tardar unos minutos.') : ''}</p>
            ${_error ? `<p role="alert" class="mx-5 mb-4 rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">${esc(_error)}</p>` : ''}
            ${problemasHtml(_datos)}
            ${resumenHtml(_datos)}
            ${backups.length ? `<div class="overflow-x-auto"><table class="w-full tabla-tarjetas">
                <thead class="bg-gray-50"><tr class="text-xs font-semibold text-gray-500 text-left">
                    <th scope="col" class="px-5 py-2.5">${T('Fecha')}</th><th scope="col" class="px-5 py-2.5 text-right">${T('Tamaño')}</th>
                    <th scope="col" class="px-5 py-2.5">${T('Tipo')}</th><th scope="col" class="px-5 py-2.5"><span class="sr-only">${T('Acciones')}</span></th></tr></thead>
                <tbody>${backups.map(filaHtml).join('')}</tbody></table></div>`
            : `<div class="border-t border-gray-100">${components.vacio({ icono: 'escudo', chico: true, titulo: I18N.t('Todavía no hay copias de seguridad.'),
                texto: I18N.t('Usá «Crear copia ahora» para hacer la primera.') })}</div>`}
        </section>
        ${ayudaHtml(_datos)}`;
        $('backups-crear-btn').addEventListener('click', crear);
        root.querySelectorAll('[data-bajar]').forEach(b => b.addEventListener('click', () => bajarDesde(b)));
        root.querySelectorAll('[data-borrar]').forEach(b => b.addEventListener('click', () => borrar(b.dataset.borrar)));
        if (conFoco && !_creando) $('backups-crear-btn').focus({ preventScroll: true });
    }

    async function cargar() {
        const root = $('backups-root');
        if (!root) return;
        const turno = ++_turno;
        if (!root.children.length) skeleton.list('backups-root', 3);
        try {
            const datos = await api.request('backups');
            if (turno !== _turno) return;
            _datos = datos;
            render();
        } catch (err) {
            if (turno !== _turno) return;
            components.noCargo(root, cargar, I18N.t('No se pudieron cargar las copias de seguridad.'), { entero: true, detalle: err.message });
        }
    }

    /** El botón que tenía el foco se redibujó: sin esto el teclado vuelve al principio de la página. */
    const recuperarFoco = () => {
        if (document.activeElement === document.body) $('backups-crear-btn')?.focus({ preventScroll: true });
    };

    // ── Acciones ─────────────────────────────────────────────────────────────
    async function crear() {
        if (_creando) return;
        _creando = true;
        _error = '';
        const pedido = api.request('backups', { method: 'POST' });
        render();
        try {
            const copia = await pedido;
            toast.accion(I18N.t('Copia creada.'), I18N.t('Descargar'), () => bajar(copia.nombre));
        } catch (err) { _error = err.message; }
        _creando = false;
        render();          // el botón vuelve aunque falle la recarga
        await cargar();
        recuperarFoco();
    }

    /** Baja el zip con la sesión puesta (el token nunca va en la dirección). */
    async function bajar(nombre) {
        const res = await api.fetchAutenticado(`backups/${encodeURIComponent(nombre)}/descargar`, { siFalla: 'Error al descargar el archivo' });
        const url = URL.createObjectURL(await res.blob());
        const link = Object.assign(document.createElement('a'), { href: url, download: nombre });
        document.body.appendChild(link); link.click(); link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60_000);   // puede ser grande: que llegue a guardarse
    }

    async function bajarDesde(boton) {
        boton.disabled = true;
        boton.classList.add('guardando');
        boton.setAttribute('aria-busy', 'true');
        try { await bajar(boton.dataset.bajar); }
        catch (err) { toast.error(err.message); if (err.status === 404) cargar(); }   // ya la borraron
        boton.disabled = false;
        boton.classList.remove('guardando');
        boton.removeAttribute('aria-busy');
    }

    async function borrar(nombre) {
        const copia = _datos.backups.find(c => c.nombre === nombre);
        if (!copia) return;
        const aviso = _datos.backups.length === 1 ? 'Es la única copia que hay. Se borra del servidor y no se puede recuperar.'
            : 'Se borra del servidor y no se puede recuperar.';
        if (!(await confirmDialog(I18N.t('¿Borrar la copia del {0}?', cuando(copia)), I18N.t(aviso), I18N.t('Borrar')))) return;
        try {
            await api.request(`backups/${encodeURIComponent(nombre)}`, { method: 'DELETE' });
            toast.success(I18N.t('Copia borrada.'));
        } catch (err) {
            toast.error(err.message);
            if (err.status !== 404) return;
        }
        await cargar();
        recuperarFoco();
    }

    return { cargar };
})();
window.Backups = Backups;
