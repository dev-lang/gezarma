/**
 * confirm.js — Diálogos propios en lugar de window.confirm / window.prompt
 * (los nativos no respetan el modo oscuro, en el celular se ven como alertas
 * del sistema y algunos navegadores los bloquean).
 *
 *   const ok = await confirmDialog('¿Eliminar este repuesto?', 'No podrá recuperarse.')
 *   const ok = await confirmDialog('¿Aprobar el presupuesto?', '', 'Aprobar', { peligro: false })
 *   confirmDialog(…, { extra: elemento })   // con algo más para completar, debajo del texto
 *   confirmDialog(…, { extra, listo: () => bool })   // y no deja seguir hasta que `listo` diga que sí
 *   const txt = await promptDialog('Editar nota', 'valor actual')   // null si cancelan
 *   const cual = await elegirDialog('¿Cómo le avisaste?', [{ valor, texto, dibujo }])   // un botón por opción; null si cancelan
 *
 * Escape, foco y Tab los maneja ui/modales.js.
 */
const confirmDialog = (title = '¿Estás seguro?', message = 'Esta acción no se puede deshacer.', okLabel = 'Eliminar',
                       { peligro = true, cancelLabel = 'Cancelar', extra = null, listo = null } = {}) => {
    return new Promise((resolve) => {
        const modal   = document.getElementById('confirm-modal');
        const titleEl = document.getElementById('confirm-title');
        const msgEl   = document.getElementById('confirm-message');
        const okBtn   = document.getElementById('confirm-ok-btn');
        const cancelBtn = document.getElementById('confirm-cancel-btn');
        if (!modal) { resolve(window.confirm(title)); return; }

        titleEl.textContent = title;
        msgEl.textContent   = message || '';
        msgEl.classList.toggle('hidden', !message);
        msgEl.classList.toggle('whitespace-pre-line', (message || '').includes('\n• '));   // una lista: un renglón por punto
        okBtn.textContent   = okLabel;
        cancelBtn.textContent = cancelLabel;
        okBtn.classList.toggle('bg-red-600', peligro);
        okBtn.classList.toggle('hover:bg-red-700', peligro);
        okBtn.classList.toggle('bg-blue-600', !peligro);
        okBtn.classList.toggle('hover:bg-blue-700', !peligro);
        modal.querySelector('[data-confirm-icono]')?.classList.toggle('hidden', !peligro);

        if (extra) msgEl.after(extra);           // campos propios de esa pregunta (los lee quien la hizo)
        modal.classList.remove('hidden');
        const revisar = () => { okBtn.disabled = !!listo && !listo(); };
        revisar();
        extra?.addEventListener('change', revisar);
        extra?.addEventListener('input', revisar);
        // En lo destructivo, Enter no borra por accidente. Si falta completar algo, se arranca por ahí
        (okBtn.disabled ? extra.querySelector('input') : peligro ? cancelBtn : okBtn).focus();

        const cleanup = (result) => {
            modal.classList.add('hidden');
            okBtn.disabled = false;
            extra?.remove();
            okBtn.removeEventListener('click', onOk);
            cancelBtn.removeEventListener('click', onCancel);
            resolve(result);
        };

        const onOk     = () => cleanup(true);
        const onCancel = () => cleanup(false);

        okBtn.addEventListener('click', onOk);
        cancelBtn.addEventListener('click', onCancel);
    });
};

const promptDialog = (title, valor = '', { okLabel = 'Guardar', multilinea = false } = {}) => {
    return new Promise((resolve) => {
        const div = document.createElement('div');
        div.className = 'fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[60] p-4';
        div.setAttribute('data-modal', '');
        div.innerHTML = `
        <form class="bg-white rounded-xl shadow-2xl p-6 w-full max-w-sm" role="dialog" aria-modal="true">
            <h3 class="text-lg font-bold text-gray-900 mb-3"></h3>
            ${multilinea ? '<textarea rows="3"' : '<input type="text"'} data-valor
                class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500">${multilinea ? '</textarea>' : ''}
            <div class="flex gap-3 mt-5">
                <button type="button" data-cancelar class="flex-1 px-4 py-2 border border-gray-300 text-gray-700 rounded-lg font-semibold hover:bg-gray-50 transition">Cancelar</button>
                <button type="submit" class="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg font-semibold hover:bg-blue-700 transition"></button>
            </div>
        </form>`;
        div.querySelector('h3').textContent = title;
        div.querySelector('[type=submit]').textContent = okLabel;
        const campo = div.querySelector('[data-valor]');
        campo.value = valor ?? '';
        const fin = r => { div.remove(); resolve(r); };
        div.querySelector('[data-cancelar]').addEventListener('click', () => fin(null));
        div.querySelector('form').addEventListener('submit', e => { e.preventDefault(); fin(campo.value); });
        document.body.appendChild(div);
        campo.focus(); campo.select();
    });
};
/** `dibujo` es un ícono (iconos.js) y `color`, un punto de ese color; `debajo`, de qué se está eligiendo. */
const elegirDialog = (titulo, opciones, { debajo = '' } = {}) => {
    return new Promise((resolve) => {
        const div = document.createElement('div');
        div.className = 'fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[60] p-4';
        div.setAttribute('data-modal', '');
        div.innerHTML = `
        <div class="bg-white rounded-xl shadow-2xl p-6 w-full max-w-sm max-h-full flex flex-col" role="dialog" aria-modal="true">
            <h3 class="text-lg font-bold text-gray-900">${esc(I18N.t(titulo))}</h3>
            ${debajo ? `<p class="text-sm text-gray-500 truncate" translate="no">${esc(debajo)}</p>` : ''}
            <div class="space-y-2 mt-3 min-h-0 overflow-y-auto">${opciones.map(o => `
                <button type="button" data-valor="${esc(o.valor)}" class="w-full flex items-center gap-3 px-4 py-2.5 border border-gray-300 rounded-lg text-left text-sm font-semibold text-gray-700 hover:bg-gray-50 transition">
                    ${o.dibujo ? icono(o.dibujo, 'w-4 h-4 text-gray-400') : `<span class="w-3 h-3 rounded-full shrink-0" style="background:${esc(o.color)}"></span>`}${esc(I18N.t(o.texto))}</button>`).join('')}
            </div>
            <button type="button" data-cancelar class="w-full mt-4 px-4 py-2 text-gray-500 font-semibold hover:text-gray-700">${esc(I18N.t('Cancelar'))}</button>
        </div>`;
        const fin = r => { div.remove(); resolve(r); };
        div.querySelector('[data-cancelar]').addEventListener('click', () => fin(null));
        div.querySelectorAll('[data-valor]').forEach(b => b.addEventListener('click', () => fin(b.dataset.valor)));
        // Enter apretado de más al abrirla no elige la primera
        div.addEventListener('keydown', e => { if (e.repeat && e.key === 'Enter') e.preventDefault(); });
        document.body.appendChild(div);
        div.querySelector('[data-valor]').focus();
    });
};
/** Al cerrar una ventana con algo a medio cargar. */
const descartarDialog = () => confirmDialog('¿Descartar cambios?', 'Tenés cambios sin guardar. Si cerrás perderás la información ingresada.',
    'Sí, descartar', { cancelLabel: 'Seguir cargando' });
/** Guarda un teléfono con `enviar(otraPersona)`. Si ya es de otro cliente, pregunta y lo manda de nuevo; null si cancela. */
const telefonoRepetido = async enviar => {
    try { return await enviar(false); } catch (err) {
        if (!err.detail?.clientes) throw err;
        const seguir = await confirmDialog(err.message, 'Si comparten el número, guardalo igual.', 'Es otra persona',
            { peligro: false, cancelLabel: 'Cancelar' });
        return seguir ? enviar(true) : null;
    }
};
window.telefonoRepetido = telefonoRepetido;
window.confirmDialog = confirmDialog;
window.promptDialog = promptDialog;
window.elegirDialog = elegirDialog;
window.descartarDialog = descartarDialog;
