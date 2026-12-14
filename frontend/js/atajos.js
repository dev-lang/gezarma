/**
 * atajos.js — Atajos de teclado (escritorio). No actúan mientras se escribe
 * en un campo ni con un modal abierto.
 *   /      buscar                 N    nuevo ticket
 *   G D    panel de control       G T  tickets (la lista)
 *   G K    tablero (Kanban)
 *   G M    ingreso en mostrador   G A  administración
 *   G H    horas
 *   ?      esta ayuda
 *   Ctrl K ir a… (navegacion.js)   En Administración: una letra por sección (Nav.SECCIONES)
 */
const Atajos = (() => {
    let _iniciados = false, _g = 0, _ultima = 0, _pend = null;
    // Un lector de códigos "tipea" varias teclas en milisegundos: eso nunca es un atajo.
    // Por eso el atajo se ejecuta un instante después y se cancela si llega otra tecla.
    const RAFAGA = 40, ESPERA = 70;
    const despues = fn => { _pend = setTimeout(() => { _pend = null; fn(); }, ESPERA); };

    const ATAJOS = [
        { teclas: [window.Nav?.teclaPaleta || 'Ctrl K'], texto: 'Ir a… (pantallas, secciones y ajustes)' },
        { teclas: ['/'], texto: 'Buscar' },
        { teclas: ['N'], texto: 'Nuevo ticket' },
        { teclas: ['G', 'D'], texto: 'Ir al panel de control' },
        { teclas: ['G', 'T'], texto: 'Ir a Tickets' },
        { teclas: ['G', 'K'], texto: 'Ir al tablero' },
        { teclas: ['G', 'M'], texto: 'Ingreso en mostrador' },
        { teclas: ['G', 'H'], texto: 'Ir a Horas' },
        { teclas: ['G', 'F'], texto: 'Ir a Fuera del taller' },
        { teclas: ['G', 'A'], texto: 'Ir a Administración' },
        { teclas: ['Esc'], texto: 'Cerrar ventana o menú' },
        { teclas: ['?'], texto: 'Ver los atajos' },
    ];

    const escribiendo = e => {
        const t = e.target;
        return t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
    };
    const hayModal = () => [...document.querySelectorAll('[role=dialog]')].some(d => {
        const caja = d.closest('[id$="-modal"],[data-modal],.fixed') || d;
        return !caja.classList.contains('hidden') && caja.isConnected;
    });
    const rol = () => auth.getUser()?.role || '';
    const taller = () => ['administrador', 'tecnico'].includes(rol());

    async function alDashboard() {
        await ui.conLista();
    }

    function ayuda() {
        if (document.getElementById('atajos-modal')) return;
        const div = document.createElement('div');
        div.id = 'atajos-modal';
        div.className = 'fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[70] p-4';
        div.innerHTML = `
        <div class="bg-white rounded-2xl shadow-2xl w-full ${rol() === 'administrador' ? 'max-w-2xl' : 'max-w-sm'} max-h-[90vh] overflow-y-auto" role="dialog" aria-modal="true">
            <div class="flex items-center justify-between px-5 py-4 border-b">
                <h3 class="font-bold text-gray-800">Atajos de teclado</h3>
                <button type="button" data-cerrar class="text-gray-400 hover:text-gray-600 text-2xl leading-none" aria-label="Cerrar">×</button>
            </div>
            <ul class="p-5 space-y-2 text-sm">${ATAJOS.map(a => `
                <li class="flex items-center justify-between gap-4">
                    <span class="text-gray-700">${a.texto}</span>
                    <span class="flex gap-1">${a.teclas.map(k => `<kbd translate="no" class="min-w-[1.75rem] text-center px-1.5 py-0.5 rounded border border-gray-300 bg-gray-50 text-xs font-mono font-semibold text-gray-700 whitespace-nowrap">${k}</kbd>`).join('<span class="text-gray-400 text-xs self-center">→</span>')}</span>
                </li>`).join('')}
            </ul>
            ${rol() === 'administrador' && window.Nav ? `
            <div class="px-5 pb-5">
                <h4 class="text-xs font-semibold uppercase tracking-wider text-gray-400 mb-2">${esc(I18N.t('Dentro de Administración'))}</h4>
                <ul class="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2 text-sm">${Nav.SECCIONES.map(s => `
                    <li class="flex items-center justify-between gap-4"><span class="text-gray-700">${esc(I18N.t(s.titulo))}</span>
                        <kbd translate="no" class="min-w-[1.75rem] text-center px-1.5 py-0.5 rounded border border-gray-300 bg-gray-50 text-xs font-mono font-semibold text-gray-700">${s.letra}</kbd></li>`).join('')}
                </ul>
            </div>` : ''}
        </div>`;
        div.querySelector('[data-cerrar]').addEventListener('click', () => div.remove());
        div.addEventListener('click', e => { if (e.target === div) div.remove(); });
        document.body.appendChild(div);
    }

    async function ejecutar(accion) {
        switch (accion) {
            case 'buscar':
                if (window.innerWidth < 640) Barra.busqueda(true);
                document.getElementById('global-search')?.focus();
                break;
            case 'nuevo':
                await alDashboard();
                document.getElementById('create-ticket-btn')?.click();
                break;
            case 'dashboard': await ui.initDashboard(); break;
            case 'tickets': if (taller()) await ui.abrirTickets(); break;
            case 'tablero': if (taller()) await ui.abrirTickets({ tablero: true }); break;
            case 'mostrador': if (taller() && window.Recepcion) Recepcion.abrirMostrador(); break;
            case 'horas': if (taller() && window.Horas) Horas.abrir(); break;
            case 'externos': if (taller() && window.Envios) Envios.abrir(); break;
            case 'admin': if (rol() === 'administrador') ui.loadAdminPanel(); break;
        }
    }

    function iniciar() {
        if (_iniciados) return;
        _iniciados = true;
        document.addEventListener('keydown', e => {
            if (['Shift', 'Control', 'Alt', 'Meta', 'AltGraph', 'CapsLock'].includes(e.key)) return;   // solo modificadores: no cuentan
            const ahora = Date.now(), rafaga = ahora - _ultima < RAFAGA;
            _ultima = ahora;
            if (_pend) { clearTimeout(_pend); _pend = null; }
            if (rafaga) { _g = 0; return; }
            if (e.ctrlKey || e.metaKey || e.altKey || escribiendo(e) || !auth.isLoggedIn()) return;
            if (!document.getElementById('dashboard-section') && !document.getElementById('app-root')?.children.length) return;
            if (hayModal() && e.key !== '?') return;
            const k = e.key.toLowerCase();
            if (_g && ahora - _g < 1200) {
                _g = 0;
                const destino = { d: 'dashboard', t: 'tickets', k: 'tablero', m: 'mostrador', h: 'horas', f: 'externos', a: 'admin' }[k];
                if (destino) { e.preventDefault(); despues(() => ejecutar(destino)); }
                return;
            }
            if (k === 'g') { _g = ahora; return; }
            // En Administración, una letra por sección
            const seccion = e.key.length === 1 && document.getElementById('admin-section') ? window.Nav?.seccionDeLetra(k) : null;
            if (seccion) { e.preventDefault(); despues(() => ui.adminSwitchTab(seccion.id)); return; }
            if (e.key === '/') { e.preventDefault(); despues(() => ejecutar('buscar')); }
            else if (k === 'n') { e.preventDefault(); despues(() => ejecutar('nuevo')); }
            else if (e.key === '?') { e.preventDefault(); despues(ayuda); }
        });
    }

    return { iniciar, ayuda };
})();
window.Atajos = Atajos;
