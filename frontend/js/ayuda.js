/**
 * ayuda.js — «Ayuda» del menú de usuario, para el taller: cuatro tareas, que llevan a su
 * pantalla, y seis palabras. No repite el manual ni describe botones: así no envejece.
 */
const Ayuda = (() => {
    const TAREAS = [
        ['Recibir un equipo', 'Buscá al cliente, cargá el equipo y la falla, e imprimí la etiqueta.', () => Atajos.ejecutar('mostrador')],
        ['Encontrar un equipo', 'Escaneá la etiqueta o buscá por RMA, serie, cliente o teléfono.', () => Atajos.ejecutar('buscar')],
        ['Cambiar el estado', 'Abrí el ticket y elegí el estado. Se guarda solo y el cliente lo ve.', () => ui.abrirTickets()],
        ['Entregar un equipo', 'Abrí el ticket, pedí la firma de entrega y pasalo a Cerrado.', () => ui.abrirTickets({ qs: 'estado=' + encodeURIComponent(ui._estadoRetiro) })],
    ];
    const PALABRAS = [
        ['RMA', 'El número de cada reparación. Está en la etiqueta.'],
        ['SLA', 'El plazo para terminar, según la prioridad.'],
        ['Garantía', 'El equipo sigue dentro del plazo de garantía del producto.'],
        ['Nota interna', 'Un comentario que el cliente no ve.'],
        ['Listo para retirar', 'El cliente ya puede pasar a buscarlo.'],
        ['Fuera del taller', 'Está en el servicio técnico oficial.'],
    ];
    const T = t => esc(I18N.t(t));

    function abrir() {
        const div = modal(I18N.t('Ayuda'), '', `
            <div role="tablist" aria-label="${T('Ayuda')}" class="flex border-b px-4 text-sm font-semibold">
                <button type="button" role="tab" id="ayuda-tab-tareas" aria-controls="ayuda-tareas" class="flex-1 py-3 -mb-px border-b-2">${T('Tareas')}</button>
                <button type="button" role="tab" id="ayuda-tab-palabras" aria-controls="ayuda-palabras" class="flex-1 py-3 -mb-px border-b-2">${T('Palabras')}</button>
            </div>
            <div id="ayuda-tareas" role="tabpanel" aria-labelledby="ayuda-tab-tareas" class="p-4 space-y-3 bg-gray-50 rounded-b-2xl">${TAREAS.map(([titulo, texto], i) => `
                <button type="button" data-tarea="${i}" class="w-full flex items-center gap-3 text-left px-4 py-3 bg-white border border-gray-300 hover:border-blue-400 rounded-xl transition">
                    <span class="flex-1 min-w-0"><span class="block font-semibold text-gray-900">${T(titulo)}</span><span class="block text-sm text-gray-600">${T(texto)}</span></span>
                    ${icono('abajo', 'w-4 h-4 -rotate-90 text-blue-700')}</button>`).join('')}
            </div>
            <dl id="ayuda-palabras" role="tabpanel" aria-labelledby="ayuda-tab-palabras" class="px-6 py-2 divide-y">${PALABRAS.map(([palabra, texto]) => `
                <div class="py-3"><dt class="font-semibold text-gray-900">${T(palabra)}</dt><dd class="text-sm text-gray-600">${T(texto)}</dd></div>`).join('')}
            </dl>`, 'max-w-md');
        const tabs = [...div.querySelectorAll('[role=tab]')];
        const elegir = cual => tabs.forEach(b => {
            const activa = b === cual;
            ui._marcarPestana(b, activa);
            ['border-blue-600', 'text-blue-700'].forEach(c => b.classList.toggle(c, activa));
            ['border-transparent', 'text-gray-600'].forEach(c => b.classList.toggle(c, !activa));
            div.querySelector('#' + b.getAttribute('aria-controls')).classList.toggle('hidden', !activa);
        });
        tabs.forEach(b => b.addEventListener('click', () => elegir(b)));
        ui._flechasPestanas(div.querySelector('[role=tablist]'));
        div.querySelectorAll('[data-tarea]').forEach(b => b.addEventListener('click', () => { div.remove(); TAREAS[+b.dataset.tarea][2](); }));
        elegir(tabs[0]);
    }

    return { abrir };
})();
window.Ayuda = Ayuda;
