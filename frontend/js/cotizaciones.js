/**
 * cotizaciones.js — Ventana "Cotizaciones del dólar" (desde Finanzas).
 *
 * Muestra de dónde sale la cotización (BCRA automática o carga manual, en
 * Ajustes → Taller), las últimas cargadas, permite traer ya las que falten del
 * BCRA y cargar a mano una o varias (pegando "fecha;valor" por renglón).
 */
const Cotizaciones = (() => {
    const T = s => esc(I18N.t(s));
    const pesos = n => Number(n || 0).toLocaleString(I18N.locale, { style: 'currency', currency: 'ARS' });
    const dia = iso => new Date(iso + 'T12:00').toLocaleDateString(I18N.locale);
    const hoyIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const req = (url, method = 'GET', body) => api.request(url, { method, ...(body ? { body: JSON.stringify(body) } : {}) });

    // "13/12/2026;1410,50" o "2026-12-13 1410.50" → { fecha, valor }
    function leerRenglon(linea) {
        const m = linea.trim().match(/^(\d{1,4})[\/\-.](\d{1,2})[\/\-.](\d{1,4})[\s;,\t]+([\d.,]+)$/);
        if (!m) return null;
        let [, a, b, c, v] = m;
        const [y, mo, d] = a.length === 4 ? [a, b, c] : [c.length === 2 ? '20' + c : c, b, a];
        const fecha = `${y.padStart(4, '0')}-${mo.padStart(2, '0')}-${d.padStart(2, '0')}`;
        // "1.410,50" (es-AR) o "1410.50"
        const valor = v.includes(',') ? +v.replace(/\./g, '').replace(',', '.')
            : /^\d{1,3}(\.\d{3})+$/.test(v) ? +v.replace(/\./g, '') : +v;      // "1.050" = mil cincuenta
        return isNaN(Date.parse(fecha)) || !(valor > 0) ? null : { fecha, valor };
    }

    async function abrir(alCerrar) {
        const div = document.createElement('div');
        div.className = 'fixed inset-0 bg-black bg-opacity-50 flex items-start sm:items-center justify-center z-[70] p-4 overflow-y-auto';
        div.setAttribute('data-modal', '');
        div.innerHTML = `
        <div class="bg-white rounded-2xl shadow-2xl w-full max-w-2xl my-auto" role="dialog" aria-modal="true">
            <div class="flex items-start justify-between gap-3 px-6 py-4 border-b">
                <div><h3 class="text-lg font-extrabold text-gray-900">${T('Cotizaciones del dólar')}</h3>
                    <p data-resumen class="text-sm text-gray-500"></p></div>
                <button type="button" data-cerrar class="w-10 h-10 rounded-lg text-gray-400 hover:text-gray-700 hover:bg-gray-100 flex items-center justify-center" aria-label="${T('Cerrar')}">${icono('x', 'w-5 h-5')}</button>
            </div>
            <div class="p-6 space-y-5">
                <div data-acciones class="flex flex-wrap items-center gap-2"></div>
                <form data-manual class="rounded-xl border border-gray-200 p-4" novalidate>
                    <p class="text-sm font-bold text-gray-800 mb-3">${T('Cargar a mano')}</p>
                    <div class="flex flex-wrap items-end gap-3">
                        <div><label for="cot-fecha" class="block text-xs font-semibold text-gray-700 mb-1">${T('Fecha')}</label>
                            <input id="cot-fecha" type="date" max="${hoyIso()}" value="${hoyIso()}" class="px-3 py-2 border border-gray-300 rounded-lg text-sm"></div>
                        <div><label for="cot-valor" class="block text-xs font-semibold text-gray-700 mb-1">${T('Pesos por dólar')}</label>
                            <input id="cot-valor" type="number" min="0" step="0.01" class="w-36 px-3 py-2 border border-gray-300 rounded-lg text-sm text-right"></div>
                        <button type="submit" class="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-semibold">${T('Guardar')}</button>
                        <button type="button" data-varias class="text-sm font-semibold text-blue-700 hover:text-blue-900">${T('Pegar varias')}</button>
                    </div>
                    <div data-pegar class="hidden mt-3">
                        <label for="cot-lote" class="block text-xs font-semibold text-gray-700 mb-1">${T('Una por renglón: fecha y valor (ej.: 12/12/2026;1410,50)')}</label>
                        <textarea id="cot-lote" rows="4" class="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm font-mono"></textarea>
                        <button type="button" data-lote class="mt-2 px-4 py-2 border border-gray-300 rounded-lg text-sm font-semibold hover:bg-gray-50">${T('Guardar todas')}</button>
                    </div>
                    <p class="text-xs text-gray-500 mt-2">${T('Lo cargado a mano no lo pisa la carga automática.')}</p>
                </form>
                <div><p class="text-sm font-bold text-gray-800 mb-2">${T('Últimas cargadas')}</p>
                    <div data-lista class="max-h-72 overflow-y-auto border border-gray-100 rounded-xl"></div></div>
            </div>
        </div>`;
        const cerrar = () => { div.remove(); if (alCerrar) alCerrar(); };
        div.querySelectorAll('[data-cerrar]').forEach(b => b.addEventListener('click', cerrar));
        document.body.appendChild(div);

        async function cargar() {
            let d;
            try { d = await req('cotizaciones/?limite=60'); }
            catch (err) { div.querySelector('[data-lista]').innerHTML = `<p class="p-4 text-sm text-red-600">${esc(err.message)}</p>`; return; }
            const r = d.resumen;
            div.querySelector('[data-resumen]').textContent = r.fuente === 'bcra'
                ? I18N.t('Se traen solas del BCRA (tipo de cambio de referencia, días hábiles). Se cambia en Ajustes → Taller.')
                : I18N.t('Carga manual (se cambia en Ajustes → Taller).');
            div.querySelector('[data-acciones]').innerHTML = `
                <p class="flex-1 min-w-[12rem] text-sm text-gray-700">${r.ultima_fecha
                    ? esc(I18N.t('Última: {0} · {1}. Hay {2} desde el {3}.', dia(r.ultima_fecha), pesos(r.ultimo_valor), r.cantidad, dia(r.desde)))
                    : T('Todavía no hay cotizaciones cargadas.')}</p>
                ${r.fuente === 'bcra' ? `<button type="button" data-actualizar class="px-4 py-2 bg-emerald-700 hover:bg-emerald-800 text-white rounded-lg text-sm font-semibold">${T('Actualizar ahora')}</button>` : ''}`;
            div.querySelector('[data-actualizar]')?.addEventListener('click', async e => {
                e.target.disabled = true;
                try { const x = await req('cotizaciones/actualizar', 'POST'); toast.success(I18N.t('{0} cotización(es) nuevas.', x.nuevas)); cargar(); }
                catch (err) { toast.error(err.message); e.target.disabled = false; }
            });
            div.querySelector('[data-lista]').innerHTML = d.filas.length ? `<table class="w-full text-sm">
                <thead class="bg-gray-50 sticky top-0"><tr class="text-xs text-gray-500 text-left"><th class="px-4 py-2">${T('Fecha')}</th>
                    <th class="px-4 py-2 text-right">${T('Pesos por dólar')}</th><th class="px-4 py-2">${T('Origen')}</th><th class="px-4 py-2"><span class="sr-only">${T('Acciones')}</span></th></tr></thead>
                <tbody>${d.filas.map(f => `<tr class="border-t border-gray-100">
                    <td class="px-4 py-2">${dia(f.fecha)}</td><td class="px-4 py-2 text-right tabular-nums font-semibold">${pesos(f.valor)}</td>
                    <td class="px-4 py-2 text-xs text-gray-500">${f.fuente === 'manual' ? T('a mano') : 'BCRA'}</td>
                    <td class="px-4 py-2 text-right"><button type="button" data-borrar="${f.fecha}" class="text-red-600 hover:text-red-800" aria-label="${esc(I18N.t('Borrar la del {0}', dia(f.fecha)))}">${icono('papelera', 'w-4 h-4')}</button></td></tr>`).join('')}</tbody></table>`
                : `<p class="p-4 text-sm text-gray-500">${T('Sin cotizaciones.')}</p>`;
            div.querySelectorAll('[data-borrar]').forEach(b => b.addEventListener('click', async () => {
                try { await req(`cotizaciones/${b.dataset.borrar}`, 'DELETE'); cargar(); } catch (err) { toast.error(err.message); }
            }));
        }

        const guardar = async filas => {
            try { await req('cotizaciones/', 'POST', { filas }); toast.success(I18N.t('{0} cotización(es) guardadas.', filas.length)); cargar(); return true; }
            catch (err) { toast.error(err.message); return false; }
        };
        div.querySelector('[data-manual]').addEventListener('submit', async e => {
            e.preventDefault();
            const fecha = div.querySelector('#cot-fecha').value, valor = +div.querySelector('#cot-valor').value;
            if (!fecha || !(valor > 0)) { toast.warning(I18N.t('Poné la fecha y cuántos pesos vale un dólar.')); return; }
            if (await guardar([{ fecha, valor }])) div.querySelector('#cot-valor').value = '';
        });
        div.querySelector('[data-varias]').addEventListener('click', () => div.querySelector('[data-pegar]').classList.toggle('hidden'));
        div.querySelector('[data-lote]').addEventListener('click', async () => {
            const lineas = div.querySelector('#cot-lote').value.split('\n').filter(l => l.trim());
            const filas = lineas.map(leerRenglon);
            const malas = filas.map((f, i) => f ? null : i + 1).filter(Boolean);
            if (!lineas.length) return;
            if (malas.length) { toast.warning(I18N.t('No se entienden los renglones {0}.', malas.join(', '))); return; }
            if (await guardar(filas)) div.querySelector('#cot-lote').value = '';
        });
        cargar();
    }

    return { abrir, leerRenglon };
})();
window.Cotizaciones = Cotizaciones;
