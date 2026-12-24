/**
 * seguimiento-tema.js — Modo claro u oscuro de la página de seguimiento, antes de que se dibuje.
 * Aparte de seguimiento.html porque esa página, que es la de los desconocidos, solo
 * ejecuta archivos del propio sitio (script-src 'self', ver main.py).
 */
// Modo oscuro: el que eligió la persona en el sistema del taller (mismo navegador) o, si no, el del dispositivo
(function () {
    let pref = null;
    try { pref = localStorage.getItem('gezarma-dark'); } catch (e) { /* sin almacenamiento */ }
    const m = window.matchMedia('(prefers-color-scheme: dark)');
    const aplicar = () => document.documentElement.classList.toggle('dark', pref === null ? m.matches : pref === '1');
    aplicar();
    if (pref === null) m.addEventListener?.('change', aplicar);
})();
