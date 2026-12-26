/**
 * sesion.js — Por qué se salió, y una franja que avisa al taller que la sesión está por vencer.
 *
 * El vencimiento viene en el token: acá no se alarga la sesión ni se le pregunta nada al servidor.
 * La franja es una sola: va arriba de todo, o dentro del mostrador si está abierto. Sale cuando queda
 * menos de una hora y, si se cerró, de nuevo al abrir el mostrador y a los diez minutos.
 */
const Sesion = (() => {
    const HORA = 60 * 60e3, DIEZ = 10 * 60e3;
    const MOTIVO = 'gezarma-salida';
    let _cerrada = null;      // el tramo en el que se cerró la franja

    function vence(token = localStorage.getItem('token')) {
        try { return JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).exp * 1000; } catch { return 0; }
    }
    /** Cuánto dura una sesión recién abierta. */
    const dura = token => vence(token) - Date.now();

    /** 'diez' | 'hora' | null. Con sesiones de una hora o menos, avisar «falta una hora» sería avisar siempre. */
    function tramo() {
        const falta = vence() - Date.now();
        if (falta <= 0) return null;
        if (falta <= DIEZ) return 'diez';
        return falta <= HORA && !(auth.getUser()?.dura <= HORA) ? 'hora' : null;
    }

    function revisar() {
        const cual = auth.isLoggedIn() && ['administrador', 'tecnico'].includes(auth.getUser()?.role) ? tramo() : null;
        const lugar = document.querySelector('#mostrador-modal [data-franja]') || document.getElementById('franja-sesion');
        const puesta = document.querySelector('[data-franja] > div');
        if (!cual || cual === _cerrada) { puesta?.remove(); return; }
        if (puesta?.parentElement === lugar) return;      // la hora no cambia: que no se vuelva a leer
        puesta?.remove();
        const hora = new Date(vence()).toLocaleTimeString(I18N.locale, { hour12: false, hour: '2-digit', minute: '2-digit' });
        lugar.innerHTML = `
            <div class="flex items-center gap-3 px-4 py-2 bg-amber-100 text-amber-900 text-sm">
                <p class="flex-1">${esc(I18N.t('Tu sesión vence a las {0}. Volvé a entrar antes de empezar algo largo.', hora))}</p>
                <button type="button" data-volver class="shrink-0 font-bold underline">${esc(I18N.t('Volver a entrar'))}</button>
                <button type="button" data-cerrar-franja aria-label="${esc(I18N.t('Cerrar'))}" class="shrink-0 w-8 h-8 text-lg leading-none">×</button>
            </div>`;
        lugar.querySelector('[data-cerrar-franja]').addEventListener('click', () => { _cerrada = cual; revisar(); });
        lugar.querySelector('[data-volver]').addEventListener('click', async () => {
            // No es «Cerrar sesión»: el ticket abierto y los borradores quedan para cuando vuelva a entrar
            if (await Recepcion.puedeSalir()) auth.logout();
        });
    }

    /** Lo llama el mostrador al abrirse y al cerrarse: un ingreso es lo que más duele perder. */
    function mostrador(abierto) {
        if (abierto) _cerrada = null;
        revisar();
    }

    /** Lo que va a decir la pantalla de ingreso después de recargar. */
    function salir(texto) {
        if (!auth.isLoggedIn()) return;      // varios pedidos a la vez: vale el primero
        const vencio = vence() && vence() <= Date.now();
        try { sessionStorage.setItem(MOTIVO, vencio ? I18N.t('Tu sesión venció. Volvé a entrar.') : texto); } catch { /* sin almacenamiento */ }
        auth.logout();
    }

    /** Lo llama app.bindEvents: en la pantalla de ingreso, dice una vez por qué se salió. */
    function explicar() {
        const p = document.getElementById('login-aviso');
        if (!p) return;
        let texto = null;
        try { texto = sessionStorage.getItem(MOTIVO); sessionStorage.removeItem(MOTIVO); } catch { /* sin almacenamiento */ }
        p.textContent = texto || '';
        p.classList.toggle('hidden', !texto);
    }

    setInterval(revisar, 30e3);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) revisar(); });      // la PC estuvo suspendida
    return { revisar, mostrador, salir, explicar, dura };
})();
window.Sesion = Sesion;
