/**
 * proveedores.js — Administración → Proveedores.
 *
 * Lista con los datos de contacto y cómo viene cumpliendo cada uno (últimos 90
 * días: demora real contra la pactada, cuánto de lo pedido llegó, compras y
 * variación de precio), la ficha para editarlo y el aviso de posibles duplicados
 * ("Tecno Partes SRL" / "Tecnopartes") con la ventana para unificarlos.
 *
 * Los proveedores también se crean solos al escribir un nombre nuevo en un
 * repuesto o un pedido (los nombres que solo cambian en mayúsculas, espacios o
 * signos son el mismo proveedor).
 */
const Proveedores = (() => {
    const $ = id => document.getElementById(id);
    const pesos = n => Number(n || 0).toLocaleString(I18N.locale, { style: 'currency', currency: 'ARS', maximumFractionDigits: 0 });
    const req = (url, method = 'GET', body) => api.request(url, { method, ...(body ? { body: JSON.stringify(body) } : {}) });
    const T = s => esc(I18N.t(s));
    let _lista = [];
    let _parecidos = [];
    let _filtro = '';

    function demoraHtml(p) {
        const m = p.metricas || {};
        const pactada = p.demora_dias != null ? p.demora_dias : '—';
        if (m.demora_real == null) return `${pactada} / <span class="text-gray-400">—</span>`;
        const tarde = p.demora_dias != null && m.demora_real > p.demora_dias;
        return `${pactada} / <b class="${tarde ? 'text-amber-700' : 'text-emerald-700'}">${I18N.t('{0} días', m.demora_real)}</b>`;
    }

    function abiertosHtml(m) {
        const a = (m && m.abiertos) || {};
        const partes = [['enviado', 'bg-blue-100 text-blue-800', '{0} enviado(s)'], ['parcial', 'bg-amber-100 text-amber-800', '{0} en parte'],
                        ['borrador', 'bg-gray-100 text-gray-700', '{0} borrador(es)']]
            .filter(([k]) => a[k]).map(([k, cls, txt]) => `<span class="inline-block ${cls} text-xs font-semibold px-2 py-0.5 rounded-full">${esc(I18N.t(txt, a[k]))}</span>`);
        return partes.length ? partes.join(' ') : '<span class="text-gray-400">—</span>';
    }

    function filaHtml(p) {
        const m = p.metricas || {};
        const contacto = [p.cuit ? `CUIT ${esc(p.cuit)}` : '', p.email ? esc(p.email) : ''].filter(Boolean).join(' · ');
        return `<tr class="border-t border-gray-100 ${p.activo ? '' : 'opacity-60'}" data-prov="${p.id}">
            <td class="px-4 py-3" data-label="${T('Proveedor')}">
                <div class="font-bold text-gray-900" translate="no">${esc(p.nombre)}${p.activo ? '' : ` <span class="text-xs font-semibold text-gray-500">(${T('inactivo')})</span>`}</div>
                <div class="text-xs ${p.faltan.length ? 'text-amber-700' : 'text-gray-500'}">${p.faltan.length ? esc(I18N.t('Faltan datos: {0}', p.faltan.join(', '))) : contacto}</div></td>
            <td class="px-4 py-3 text-sm" data-label="${T('Condición de pago')}">${p.condicion_pago ? esc(p.condicion_pago) : '<span class="text-gray-400">—</span>'}</td>
            <td class="px-4 py-3 text-sm text-right tabular-nums" data-label="${T('Demora pactada / real')}">${demoraHtml(p)}</td>
            <td class="px-4 py-3 text-sm text-right tabular-nums" data-label="${T('Llegó completo')}">${m.completo_pct != null ? `${m.completo_pct}%` : '<span class="text-gray-400">—</span>'}</td>
            <td class="px-4 py-3 text-sm text-right tabular-nums font-semibold" data-label="${T('Compras 90 días')}">${pesos(m.compras)}</td>
            <td class="px-4 py-3 text-sm text-right tabular-nums" data-label="${T('Repuestos')}">${m.repuestos || 0}</td>
            <td class="px-4 py-3 text-right" data-label="${T('Pedidos abiertos')}">${abiertosHtml(m)}</td>
            <td class="px-4 py-3 text-right"><button type="button" data-editar="${p.id}" class="text-sm font-semibold text-blue-700 hover:text-blue-900" aria-label="${esc(I18N.t('Editar {0}', p.nombre))}">${T('Editar')}</button></td>
        </tr>`;
    }

    function render() {
        const root = $('proveedores-root');
        if (!root) return;
        const f = _filtro.trim().toLowerCase();
        const lista = f ? _lista.filter(p => [p.nombre, p.cuit, p.email, p.razon_social, ...p.alias].some(v => (v || '').toLowerCase().includes(f))) : _lista;
        const aviso = _parecidos.length ? `
            <div class="mb-4 rounded-xl bg-amber-50 border border-amber-200 px-4 py-3 flex flex-wrap items-center gap-3">
                ${icono('alerta', 'w-5 h-5 text-amber-700 shrink-0')}
                <p class="flex-1 min-w-[14rem] text-sm text-amber-900"><b>${T('Puede haber proveedores repetidos:')}</b>
                    ${esc(I18N.t('«{0}» y «{1}» se escriben parecido.', _parecidos[0].a.nombre, _parecidos[0].b.nombre))}
                    ${_parecidos.length > 1 ? esc(I18N.t('Y {0} caso(s) más.', _parecidos.length - 1)) : ''}</p>
                <button type="button" data-unificar class="px-4 py-2 border-2 border-amber-700 text-amber-900 rounded-lg text-sm font-bold hover:bg-amber-100">${T('Revisar y unificar')}</button>
            </div>` : '';
        root.innerHTML = `${aviso}
        <section class="bg-white rounded-2xl shadow border border-gray-100 overflow-hidden">
            <div class="px-5 py-4 flex flex-wrap items-center gap-3">
                <div class="flex-1 min-w-[12rem]"><h3 class="font-bold text-gray-800">${T('Proveedores')}</h3>
                    <p class="text-xs text-gray-500">${T('Datos de contacto, condiciones y cómo vienen cumpliendo')}</p></div>
                <label class="sr-only" for="prov-buscar">${T('Buscar proveedor')}</label>
                <input id="prov-buscar" type="search" value="${esc(_filtro)}" placeholder="${T('Buscar por nombre o CUIT…')}"
                    class="w-full sm:w-56 px-3 py-2 border border-gray-300 rounded-lg text-sm">
                <button type="button" data-nuevo class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-semibold">+ ${T('Nuevo proveedor')}</button>
            </div>
            ${lista.length ? `<div class="overflow-x-auto"><table class="w-full tabla-tarjetas">
                <thead class="bg-gray-50"><tr class="text-[11px] font-semibold text-gray-500 uppercase tracking-wide text-left">
                    <th class="px-4 py-2.5">${T('Proveedor')}</th><th class="px-4 py-2.5">${T('Condición de pago')}</th>
                    <th class="px-4 py-2.5 text-right">${T('Demora pactada / real')}</th><th class="px-4 py-2.5 text-right">${T('Llegó completo')}</th>
                    <th class="px-4 py-2.5 text-right">${T('Compras 90 días')}</th><th class="px-4 py-2.5 text-right">${T('Repuestos')}</th>
                    <th class="px-4 py-2.5 text-right">${T('Pedidos abiertos')}</th><th class="px-4 py-2.5"><span class="sr-only">${T('Acciones')}</span></th></tr></thead>
                <tbody>${lista.map(filaHtml).join('')}</tbody></table></div>`
            : `<p class="px-5 pb-6 text-sm text-gray-500">${_lista.length ? T('Ningún proveedor coincide con la búsqueda.')
                : T('Todavía no hay proveedores. Se crean solos al cargar un repuesto o un pedido con un proveedor nuevo, o con "Nuevo proveedor".')}</p>`}
            <p class="px-5 py-3 text-xs text-gray-500 bg-gray-50 border-t border-gray-100">${T('«Demora real»: promedio de días entre que se envía el pedido y llega completo (últimos 90 días). «Llegó completo»: unidades recibidas sobre pedidas.')}</p>
        </section>`;
        const buscar = $('prov-buscar');
        buscar.addEventListener('input', () => { _filtro = buscar.value; const pos = buscar.selectionStart; render(); const b = $('prov-buscar'); b.focus(); b.setSelectionRange(pos, pos); });
        root.querySelector('[data-nuevo]').addEventListener('click', () => ficha(null));
        root.querySelector('[data-unificar]')?.addEventListener('click', unificar);
        root.querySelectorAll('[data-editar]').forEach(b => b.addEventListener('click', () => ficha(_lista.find(p => p.id === +b.dataset.editar))));
    }

    async function cargar() {
        const root = $('proveedores-root');
        if (!root) return;
        try {
            [_lista, _parecidos] = await Promise.all([req('proveedores/'), req('proveedores/parecidos')]);
        } catch (err) { components.noCargo(root, cargar, I18N.t('No se pudieron cargar los proveedores.'), { entero: true, detalle: err.message }); return; }
        render();
    }

    // ── Ventanas ─────────────────────────────────────────────────────────────
    function modal(titulo, subtitulo, cuerpo, ancho = 'max-w-4xl') {
        const div = document.createElement('div');
        div.className = 'fixed inset-0 bg-black bg-opacity-50 flex items-start sm:items-center justify-center z-[70] p-4 overflow-y-auto';
        div.setAttribute('data-modal', '');
        div.innerHTML = `
        <div class="bg-white rounded-2xl shadow-2xl w-full ${ancho} my-auto" role="dialog" aria-modal="true">
            <div class="flex items-start justify-between gap-3 px-6 py-4 border-b">
                <div><h3 class="text-lg font-extrabold text-gray-900" translate="no">${esc(titulo)}</h3>
                    ${subtitulo ? `<p class="text-sm text-gray-500">${esc(subtitulo)}</p>` : ''}</div>
                <button type="button" data-cerrar class="w-10 h-10 rounded-lg text-gray-400 hover:text-gray-700 hover:bg-gray-100 flex items-center justify-center" aria-label="${T('Cerrar')}">${icono('x', 'w-5 h-5')}</button>
            </div>
            ${cuerpo}
        </div>`;
        div.querySelectorAll('[data-cerrar]').forEach(b => b.addEventListener('click', () => div.remove()));
        document.body.appendChild(div);
        return div;
    }

    const campo = (id, etiqueta, valor, extra = '', ancho = '') => `
        <div class="${ancho}"><label for="${id}" class="block text-xs font-semibold text-gray-700 mb-1">${T(etiqueta)}</label>
            <input id="${id}" value="${esc(valor ?? '')}" ${extra} class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"></div>`;

    function numeros(p) {
        const m = (p && p.metricas) || {};
        const dato = (valor, texto, cls = '') => `<div><div class="text-xl font-extrabold tabular-nums ${cls}">${valor}</div><div class="text-xs text-gray-600">${esc(texto)}</div></div>`;
        const var_ = m.variacion_precio_pct;
        return `
        <div class="bg-gray-50 border border-gray-200 rounded-xl p-4">
            <p class="text-sm font-bold text-gray-800 mb-3">${T('Cómo viene cumpliendo · 90 días')}</p>
            <div class="grid grid-cols-2 gap-3">
                ${dato(m.demora_real != null ? I18N.t('{0} días', m.demora_real) : '—',
                       p.demora_dias != null ? I18N.t('demora real (pactada {0})', p.demora_dias) : I18N.t('demora real'),
                       m.demora_real != null && p.demora_dias != null && m.demora_real > p.demora_dias ? 'text-amber-700' : '')}
                ${dato(m.completo_pct != null ? `${m.completo_pct}%` : '—', I18N.t('llegó completo'))}
                ${dato(pesos(m.compras), I18N.t('comprado'))}
                ${dato(var_ != null ? `${var_ > 0 ? '+' : ''}${var_}%` : '—', I18N.t('precio vs. antes de los 90 días'), var_ > 0 ? 'text-red-700' : var_ < 0 ? 'text-emerald-700' : '')}
            </div>
        </div>`;
    }

    function ficha(p) {
        const nuevo = !p;
        p = p || { nombre: '', alias: [], activo: true, metricas: null };
        const m = p.metricas || {};
        const sub = nuevo ? I18N.t('Los datos de contacto se usan al mandarle pedidos.')
            : I18N.t('Proveedor de {0} repuesto(s)', m.repuestos || 0);
        const div = modal(nuevo ? I18N.t('Nuevo proveedor') : p.nombre, sub, `
            <form novalidate>
            <div class="grid gap-6 p-6 ${nuevo ? '' : 'lg:grid-cols-[1.5fr_1fr]'}">
                <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    ${campo('pv-nombre', 'Nombre (como lo llaman en el taller) *', p.nombre, 'maxlength="120" required autocomplete="off"', 'sm:col-span-2')}
                    ${campo('pv-razon', 'Razón social', p.razon_social, 'maxlength="160"')}
                    ${campo('pv-cuit', 'CUIT', p.cuit, 'maxlength="20" inputmode="numeric"')}
                    ${campo('pv-email', 'Email para pedidos', p.email, 'type="email" maxlength="160"')}
                    ${campo('pv-tel', 'Teléfono / WhatsApp', p.telefono, 'maxlength="60" type="tel"')}
                    <div><label for="pv-cond" class="block text-xs font-semibold text-gray-700 mb-1">${T('Condición de pago')}</label>
                        <input id="pv-cond" list="pv-conds" value="${esc(p.condicion_pago || '')}" maxlength="60" class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm">
                        <datalist id="pv-conds">${['Contado', '15 días', '30 días', '60 días'].map(c => `<option value="${T(c)}">`).join('')}</datalist></div>
                    ${campo('pv-demora', 'Demora pactada (días)', p.demora_dias, 'type="number" min="0" max="365"')}
                    <div class="sm:col-span-2"><label for="pv-notas" class="block text-xs font-semibold text-gray-700 mb-1">${T('Notas internas')}</label>
                        <textarea id="pv-notas" rows="2" maxlength="2000" class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm">${esc(p.notas || '')}</textarea></div>
                </div>
                ${nuevo ? '' : `<aside class="flex flex-col gap-4">
                    ${numeros(p)}
                    ${p.alias.length ? `<div class="border border-gray-200 rounded-xl p-4">
                        <p class="text-sm font-bold text-gray-800">${T('También escrito como')}</p>
                        <p class="text-xs text-gray-600 mt-1 mb-2">${T('Nombres que se unificaron en este proveedor. Al cargar o importar repuestos, se reconocen.')}</p>
                        <div class="flex flex-wrap gap-1.5">${p.alias.map(a => `<span class="bg-indigo-50 text-indigo-800 text-xs font-semibold px-2.5 py-1 rounded-full" translate="no">${esc(a)}</span>`).join('')}</div>
                    </div>` : ''}
                    <label class="flex items-center gap-2.5 text-sm text-gray-700"><input id="pv-activo" type="checkbox" ${p.activo ? 'checked' : ''} class="w-[18px] h-[18px]"> ${T('Activo (aparece al armar pedidos)')}</label>
                </aside>`}
            </div>
            <p data-error class="hidden mx-6 mb-4 text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2"></p>
            <div class="flex flex-wrap justify-end gap-2 px-6 py-4 bg-gray-50 border-t rounded-b-2xl">
                ${!nuevo && !(m.repuestos) && !Object.keys(m.abiertos || {}).length ? `<button type="button" data-borrar class="mr-auto text-sm font-semibold text-red-600 hover:text-red-800">${T('Borrar')}</button>` : ''}
                <button type="button" data-cerrar class="px-4 py-2 border border-gray-300 bg-white rounded-lg text-sm font-semibold text-gray-700 hover:bg-gray-50">${T('Cancelar')}</button>
                <button type="submit" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-semibold">${T('Guardar')}</button>
            </div>
            </form>`);
        div.querySelectorAll('[data-cerrar]').forEach(b => b.addEventListener('click', () => div.remove()));
        const error = msg => { const e = div.querySelector('[data-error]'); e.textContent = msg; e.classList.toggle('hidden', !msg); };
        div.querySelector('[data-borrar]')?.addEventListener('click', async () => {
            if (!(await confirmDialog(I18N.t('¿Borrar el proveedor?'), I18N.t('No tiene repuestos ni pedidos.'), I18N.t('Borrar')))) return;
            try { await req(`proveedores/${p.id}`, 'DELETE'); div.remove(); toast.success(I18N.t('Proveedor borrado.')); cargar(); }
            catch (err) { error(err.message); }
        });
        div.querySelector('form').addEventListener('submit', async e => {
            e.preventDefault();
            const v = id => $(id).value.trim();
            const demora = v('pv-demora');
            const body = { nombre: v('pv-nombre'), razon_social: v('pv-razon'), cuit: v('pv-cuit'), email: v('pv-email'),
                           telefono: v('pv-tel'), condicion_pago: v('pv-cond'), demora_dias: demora === '' ? null : +demora,
                           notas: $('pv-notas').value, activo: nuevo ? true : $('pv-activo').checked };
            if (!body.nombre) { error(I18N.t('Falta el nombre del proveedor')); $('pv-nombre').focus(); return; }
            try {
                await req(nuevo ? 'proveedores/' : `proveedores/${p.id}`, nuevo ? 'POST' : 'PUT', body);
                div.remove();
                toast.success(I18N.t(nuevo ? 'Proveedor creado.' : 'Proveedor guardado.'));
                cargar();
            } catch (err) { error(err.message); }
        });
    }

    function unificar() {
        const opcion = (par, p, marcado) => `
            <label class="flex gap-2.5 items-start bg-white rounded-xl p-3 border-2 ${marcado ? 'border-indigo-600' : 'border-gray-200'} cursor-pointer" data-opcion>
                <input type="radio" name="queda-${par}" value="${p.id}" ${marcado ? 'checked' : ''} class="mt-1">
                <span><b class="text-sm text-gray-900" translate="no">${esc(p.nombre)}</b><br>
                <span class="text-xs text-gray-600">${esc([p.cuit ? I18N.t('CUIT cargado') : I18N.t('Sin CUIT'),
                    I18N.t('{0} repuesto(s)', (p.metricas || {}).repuestos || 0)].join(' · '))}</span></span></label>`;
        const datos = p => (p.cuit ? 2 : 0) + (p.email ? 1 : 0) + ((p.metricas || {}).repuestos || 0) / 1000;
        const div = modal(I18N.t('Unificar proveedores'),
            I18N.t('Al unificar, los repuestos y pedidos del que se va pasan al que queda, y su nombre se sigue reconociendo. Los pedidos ya enviados no cambian su PDF.'), `
            <div class="p-6 space-y-4" data-pares>${_parecidos.map((x, i) => {
                const primero = datos(x.a) >= datos(x.b);
                return `<div class="rounded-xl bg-amber-50 border-2 border-amber-200 p-4" data-par="${i}">
                    <fieldset class="grid gap-2 sm:grid-cols-2"><legend class="text-sm font-semibold text-amber-900 mb-2">${T('¿Con cuál nombre te quedás?')}</legend>
                        ${opcion(i, x.a, primero)}${opcion(i, x.b, !primero)}</fieldset>
                    <div class="flex flex-wrap justify-end gap-2 mt-3">
                        <button type="button" data-distintos class="px-4 py-2 border border-gray-300 bg-white rounded-lg text-sm font-semibold text-gray-700 hover:bg-gray-50">${T('Son distintos')}</button>
                        <button type="button" data-juntar class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-semibold">${T('Unificar')}</button>
                    </div></div>`;
            }).join('')}</div>
            <div class="flex justify-end px-6 py-4 bg-gray-50 border-t rounded-b-2xl">
                <button type="button" data-cerrar class="px-4 py-2 border border-gray-300 bg-white rounded-lg text-sm font-semibold text-gray-700 hover:bg-gray-50">${T('Listo')}</button>
            </div>`, 'max-w-3xl');
        div.querySelectorAll('[data-cerrar]').forEach(b => b.addEventListener('click', () => { div.remove(); cargar(); }));
        div.querySelectorAll('[data-par]').forEach(caja => {
            const x = _parecidos[+caja.dataset.par];
            caja.querySelectorAll('input[type=radio]').forEach(r => r.addEventListener('change', () =>
                caja.querySelectorAll('[data-opcion]').forEach(l => {
                    const on = l.querySelector('input').checked;
                    l.classList.toggle('border-indigo-600', on); l.classList.toggle('border-gray-200', !on);
                })));
            const listo = texto => { caja.innerHTML = `<p class="text-sm font-semibold text-emerald-800">${icono('check', 'w-4 h-4 mr-1')}${esc(texto)}</p>`;
                caja.className = 'rounded-xl bg-emerald-50 border border-emerald-200 p-4'; };
            caja.querySelector('[data-distintos]').addEventListener('click', async () => {
                try { await req('proveedores/distintos', 'POST', { a_id: x.a.id, b_id: x.b.id }); listo(I18N.t('Quedan como proveedores distintos.')); }
                catch (err) { toast.error(err.message); }
            });
            caja.querySelector('[data-juntar]').addEventListener('click', async () => {
                const queda = +caja.querySelector('input[type=radio]:checked').value;
                const seVa = queda === x.a.id ? x.b : x.a;
                const quedaP = queda === x.a.id ? x.a : x.b;
                try { await req('proveedores/unificar', 'POST', { queda_id: queda, se_va_id: seVa.id });
                      listo(I18N.t('«{0}» se unificó en «{1}».', seVa.nombre, quedaP.nombre)); }
                catch (err) { toast.error(err.message); }
            });
        });
    }

    // Sugerencias de proveedores para los campos de texto (repuestos, pedidos)
    let _nombres = null, _nombresHora = 0;
    async function nombres() {
        if (!_nombres || Date.now() - _nombresHora > 60000) {
            try { _nombres = (await req('proveedores/?activos=true')).map(p => p.nombre); _nombresHora = Date.now(); }
            catch { _nombres = _nombres || []; }
        }
        return _nombres;
    }
    async function llenarLista(id = 'proveedores-lista') {
        const dl = $(id);
        if (!dl) return;
        dl.innerHTML = (await nombres()).map(n => `<option value="${esc(n)}">`).join('');
    }
    document.addEventListener('focusin', e => { if (e.target && e.target.id === 'part-form-proveedor') llenarLista(); });

    return { cargar, nombres };
})();
window.Proveedores = Proveedores;
