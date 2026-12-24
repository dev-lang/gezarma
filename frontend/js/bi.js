/**
 * bi.js — Administración → Power BI / Tableau.
 *
 * Dirección del feed OData de solo lectura (/bi/v1/), pasos para conectar Power
 * BI Desktop y Tableau, tokens de acceso (uno por informe o persona, con o sin
 * datos de clientes, revocables) y las tablas que trae con su cantidad de filas.
 * Guía completa con medidas DAX: docs/powerbi.md.
 */
const BI = (() => {
    const $ = id => document.getElementById(id);
    const T = s => esc(I18N.t(s));
    const req = (url, method = 'GET', body) => api.request(url, { method, ...(body ? { body: JSON.stringify(body) } : {}) });
    const cuando = iso => iso ? new Date(iso).toLocaleString(I18N.locale, { dateStyle: 'short', timeStyle: 'short' }) : '';
    const numero = n => Number(n || 0).toLocaleString(I18N.locale);

    async function copiar(texto, boton) {
        try { await navigator.clipboard.writeText(texto); }
        catch {
            const t = document.createElement('textarea'); t.value = texto; document.body.appendChild(t); t.select();
            try { document.execCommand('copy'); } catch { /* */ } t.remove();
        }
        if (boton) { const antes = boton.textContent; boton.textContent = I18N.t('¡Copiado!'); setTimeout(() => { boton.textContent = antes; }, 1500); }
    }

    function filaToken(t) {
        const revocado = !!t.revocado_en;
        return `<tr class="border-t border-gray-100 ${revocado ? 'opacity-60' : ''}">
            <td class="px-4 py-3" data-label="${T('Nombre')}"><b class="text-gray-900">${esc(t.nombre)}</b>
                <div class="text-xs text-gray-500 font-mono" translate="no">${esc(t.muestra)}</div></td>
            <td class="px-4 py-3 text-sm" data-label="${T('Creado')}">${esc(cuando(t.fecha_creacion))}${t.creado_por ? ` · ${esc(t.creado_por)}` : ''}</td>
            <td class="px-4 py-3 text-sm" data-label="${T('Último uso')}">${t.ultimo_uso ? `${esc(cuando(t.ultimo_uso))}${t.ultimo_ip ? ` · ${esc(I18N.t('desde {0}', t.ultimo_ip))}` : ''}` : `<span class="text-gray-400">${T('nunca')}</span>`}</td>
            <td class="px-4 py-3" data-label="${T('Datos de clientes')}">${t.incluir_clientes
                ? `<span class="text-xs font-semibold text-amber-800 bg-amber-100 px-2 py-0.5 rounded-full">${T('Con nombre y contacto')}</span>`
                : `<span class="text-xs font-semibold text-gray-700 bg-gray-100 px-2 py-0.5 rounded-full">${T('Anónimos')}</span>`}</td>
            <td class="px-4 py-3 text-right">${revocado
                ? `<span class="text-xs font-semibold text-gray-500">${esc(I18N.t('Revocado el {0}', cuando(t.revocado_en)))}</span>`
                : `<button type="button" data-revocar="${t.id}" class="text-sm font-semibold text-red-700 hover:text-red-900">${T('Revocar')}</button>`}</td>
        </tr>`;
    }

    function render(info, tokens) {
        const root = $('bi-root');
        const grupos = {};
        info.tablas.forEach(t => (grupos[t.grupo] = grupos[t.grupo] || []).push(t));
        root.innerHTML = `
        <div class="mb-4"><h3 class="text-xl font-extrabold text-gray-900">${T('Power BI y Tableau')}</h3>
            <p class="text-sm text-gray-600">${T('Conectá tus informes a los datos del taller. Es de solo lectura: desde Power BI o Tableau no se puede cambiar nada.')}</p></div>
        <section class="bg-white rounded-2xl shadow border border-gray-100 p-5 grid gap-6 lg:grid-cols-[1.2fr_1fr] mb-4">
            <div class="flex flex-col gap-3">
                <h4 class="font-bold text-gray-800">1 · ${T('Dirección para conectar')}</h4>
                <div class="flex gap-2">
                    <label for="bi-url" class="sr-only">${T('Dirección del feed')}</label>
                    <input id="bi-url" readonly value="${esc(info.url)}" class="flex-1 min-w-0 px-3 py-2 border border-gray-300 rounded-lg font-mono text-sm bg-gray-50" translate="no">
                    <button type="button" data-copiar-url class="px-4 py-2 border border-gray-300 bg-white rounded-lg text-sm font-semibold text-gray-700 hover:bg-gray-50">${T('Copiar')}</button>
                </div>
                <p class="text-xs text-gray-500">${T('Sale de «URL pública del sistema» (Ajustes → General). Si Power BI está en la nube y el servidor está solo en la red del taller, hace falta el gateway de datos local de Microsoft.')}</p>
            </div>
            <div class="bg-gray-50 border border-gray-200 rounded-xl p-4 text-sm text-gray-700 space-y-1.5">
                <p class="font-bold">${T('En Power BI Desktop')}</p>
                <p>${T('Obtener datos → Fuente OData → pegá la dirección.')}</p>
                <p>${T('Autenticación «Básica»: usuario cualquiera y el token como contraseña.')}</p>
                <p class="font-bold pt-1">${T('En Tableau')}</p>
                <p>${T('Conectar → OData → la misma dirección y el token como contraseña.')}</p>
            </div>
        </section>
        <section class="bg-white rounded-2xl shadow border border-gray-100 overflow-hidden mb-4">
            <div class="px-5 py-4 flex flex-wrap items-center gap-3">
                <div class="flex-1 min-w-[12rem]"><h4 class="font-bold text-gray-800">2 · ${T('Tokens de acceso')}</h4>
                    <p class="text-xs text-gray-500">${T('Uno por informe o por persona: si uno se filtra, revocás solo ese.')}</p></div>
                <button type="button" data-nuevo-token class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-semibold">+ ${T('Nuevo token')}</button>
            </div>
            ${tokens.length ? `<div class="overflow-x-auto"><table class="w-full tabla-tarjetas">
                <thead class="bg-gray-50"><tr class="text-[11px] font-semibold text-gray-500 uppercase tracking-wide text-left">
                    <th class="px-4 py-2.5">${T('Nombre')}</th><th class="px-4 py-2.5">${T('Creado')}</th><th class="px-4 py-2.5">${T('Último uso')}</th>
                    <th class="px-4 py-2.5">${T('Datos de clientes')}</th><th class="px-4 py-2.5"><span class="sr-only">${T('Acciones')}</span></th></tr></thead>
                <tbody>${tokens.map(filaToken).join('')}</tbody></table></div>`
            : `<p class="px-5 pb-5 text-sm text-gray-500">${T('Todavía no hay tokens. Creá uno para conectar Power BI o Tableau.')}</p>`}
        </section>
        <section class="bg-white rounded-2xl shadow border border-gray-100 overflow-hidden">
            <div class="px-5 pt-4 pb-2"><h4 class="font-bold text-gray-800">3 · ${T('Qué tablas trae')}</h4>
                <p class="text-xs text-gray-500">${T('Planas y con nombres (no solo IDs), fechas en UTC, montos según «Los precios cargados son…» (Ajustes) y también en dólares con la cotización de su fecha.')}</p></div>
            <div class="grid gap-x-6 sm:grid-cols-2 px-5 pb-4">${Object.entries(grupos).map(([g, ts]) => `
                <div><p class="text-[11px] font-bold text-gray-500 uppercase tracking-wide py-2">${T(g)}</p>
                    ${ts.map(t => `<div class="flex justify-between gap-3 py-1.5 border-t border-gray-100 text-sm">
                        <span><code class="text-indigo-700" translate="no">${esc(t.nombre)}</code> · <span class="text-gray-600">${T(t.descripcion)}</span></span>
                        <span class="text-gray-500 tabular-nums shrink-0">${numero(t.filas)}</span></div>`).join('')}</div>`).join('')}
            </div>
        </section>`;
        root.querySelector('[data-copiar-url]').addEventListener('click', e => copiar(info.url, e.currentTarget));
        root.querySelector('[data-nuevo-token]').addEventListener('click', () => nuevo(info.url));
        root.querySelectorAll('[data-revocar]').forEach(b => b.addEventListener('click', async () => {
            const t = tokens.find(x => x.id === +b.dataset.revocar);
            if (!(await confirmDialog(I18N.t('¿Revocar el token?'), I18N.t('«{0}» deja de funcionar ya: los informes que lo usan no se van a poder actualizar.', t.nombre), I18N.t('Revocar')))) return;
            try { await req(`bi/tokens/${t.id}`, 'DELETE'); toast.success(I18N.t('Token revocado.')); cargar(); }
            catch (err) { toast.error(err.message); }
        }));
    }

    function nuevo(url) {
        const div = document.createElement('div');
        div.className = 'fixed inset-0 bg-black bg-opacity-50 flex items-start sm:items-center justify-center z-[70] p-4 overflow-y-auto';
        div.setAttribute('data-modal', '');
        div.innerHTML = `
        <div class="bg-white rounded-2xl shadow-2xl w-full max-w-xl my-auto" role="dialog" aria-modal="true">
            <div class="flex items-start justify-between gap-3 px-6 py-4 border-b">
                <div><h3 class="text-lg font-extrabold text-gray-900">${T('Nuevo token')}</h3>
                    <p class="text-sm text-gray-500">${T('Para conectar un informe de Power BI o Tableau.')}</p></div>
                <button type="button" data-cerrar class="w-10 h-10 rounded-lg text-gray-400 hover:text-gray-700 hover:bg-gray-100 flex items-center justify-center" aria-label="${T('Cerrar')}">${icono('x', 'w-5 h-5')}</button>
            </div>
            <form data-form class="p-6 space-y-4" novalidate>
                <div><label for="bi-nombre" class="block text-xs font-semibold text-gray-700 mb-1">${T('Nombre (para reconocerlo)')}</label>
                    <input id="bi-nombre" maxlength="80" placeholder="${T('Ej.: Power BI · compras y finanzas')}" class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"></div>
                <label class="flex gap-2.5 items-start text-sm text-gray-700"><input id="bi-clientes" type="checkbox" class="w-[18px] h-[18px] mt-0.5">
                    <span><b>${T('Incluir datos de los clientes')}</b> ${T('(nombre, email, teléfono)')}<br>
                    <span class="text-xs text-gray-500">${T('Sin marcar, cada cliente llega como un número. Si lo marcás, esos datos quedan copiados en el archivo de Power BI, fuera de los permisos de GEZARMA.')}</span></span></label>
                <div data-resultado class="hidden"></div>
            </form>
            <div class="flex justify-end gap-2 px-6 py-4 bg-gray-50 border-t rounded-b-2xl" data-pie>
                <button type="button" data-cerrar class="px-4 py-2 border border-gray-300 bg-white rounded-lg text-sm font-semibold text-gray-700 hover:bg-gray-50">${T('Cancelar')}</button>
                <button type="button" data-crear-token class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-semibold">${T('Crear token')}</button>
            </div>
        </div>`;
        const cerrar = () => { div.remove(); cargar(); };
        div.querySelectorAll('[data-cerrar]').forEach(b => b.addEventListener('click', cerrar));
        document.body.appendChild(div);
        $('bi-nombre').focus();
        const crear = async () => {
            const nombre = $('bi-nombre').value.trim();
            if (!nombre) { toast.warning(I18N.t('Poné un nombre para reconocer el token')); $('bi-nombre').focus(); return; }
            let t;
            try { t = await req('bi/tokens', 'POST', { nombre, incluir_clientes: $('bi-clientes').checked }); }
            catch (err) { toast.error(err.message); return; }
            $('bi-nombre').disabled = $('bi-clientes').disabled = true;
            const r = div.querySelector('[data-resultado]');
            r.className = 'rounded-xl border-2 border-emerald-600 bg-emerald-50 p-4 space-y-2.5';
            r.innerHTML = `<p class="text-sm font-bold text-emerald-900">${T('Token creado')}</p>
                <div class="flex gap-2"><label for="bi-token" class="sr-only">${T('Token')}</label>
                    <input id="bi-token" readonly value="${esc(t.token)}" class="flex-1 min-w-0 px-3 py-2 border border-emerald-300 rounded-lg font-mono text-sm bg-white" translate="no">
                    <button type="button" data-copiar-token class="px-4 py-2 bg-emerald-700 hover:bg-emerald-800 text-white rounded-lg text-sm font-bold">${T('Copiar')}</button></div>
                <p class="text-sm text-emerald-900"><b>${T('Copialo ahora:')}</b> ${T('no se vuelve a mostrar. Si lo perdés, revocalo y creá otro.')}</p>
                <p class="text-xs text-gray-700 bg-white rounded-lg p-2.5">${esc(I18N.t('En Power BI: Fuente OData → {0} → Básica, usuario cualquiera, contraseña = este token.', url))}</p>`;
            r.querySelector('[data-copiar-token]').addEventListener('click', e => copiar(t.token, e.currentTarget));
            $('bi-token').select();
            div.querySelector('[data-pie]').innerHTML = `<button type="button" data-listo class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-semibold">${T('Listo, ya lo copié')}</button>`;
            div.querySelector('[data-listo]').addEventListener('click', cerrar);
            div.querySelectorAll('[data-cerrar]').forEach(b => { b.replaceWith(b.cloneNode(true)); });
            div.querySelectorAll('[data-cerrar]').forEach(b => b.addEventListener('click', cerrar));
        };
        div.querySelector('[data-crear-token]').addEventListener('click', crear);
        div.querySelector('[data-form]').addEventListener('submit', e => { e.preventDefault(); crear(); });
    }

    // En un sistema de prueba (sin tickets reales): cargar meses de historia de ejemplo para probar el informe
    function ofrecerHistoria(root, estado) {
        if (!estado || !estado.demo || !estado.demo.puede_historia) return;
        const caja = document.createElement('section');
        caja.className = 'mt-4 rounded-2xl border border-indigo-200 bg-indigo-50 p-5 flex flex-wrap items-center gap-3';
        caja.innerHTML = `<p class="flex-1 min-w-[16rem] text-sm text-indigo-900"><b>${T('¿Es un sistema de prueba?')}</b>
            ${T('Cargá 6 meses de historia de ejemplo (proveedores, pedidos, presupuestos, horas y stock) para ver el informe con datos. Se borra con «Borrar datos de ejemplo».')}</p>
            <button type="button" data-historia class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-semibold">${T('Cargar historia de ejemplo')}</button>`;
        root.appendChild(caja);
        caja.querySelector('[data-historia]').addEventListener('click', async e => {
            e.target.disabled = true;
            e.target.textContent = I18N.t('Cargando…');
            try {
                const r = await req('setup/demo/historia', 'POST');
                toast.success(I18N.t('Listo: {0} tickets, {1} pedidos y {2} presupuestos aprobados de ejemplo.', r.tickets, r.pedidos, r.presupuestos_aprobados));
                cargar();
            } catch (err) { toast.error(err.message); e.target.disabled = false; e.target.textContent = I18N.t('Cargar historia de ejemplo'); }
        });
    }

    async function cargar() {
        const root = $('bi-root');
        if (!root) return;
        try {
            const [info, tokens, estado] = await Promise.all([req('bi/tablas'), req('bi/tokens'), req('setup').catch(() => null)]);
            render(info, tokens);
            ofrecerHistoria(root, estado);
        } catch (err) { components.noCargo(root, cargar, 'No se pudo cargar', { entero: true, detalle: err.message }); }
    }

    return { cargar };
})();
window.BI = BI;
