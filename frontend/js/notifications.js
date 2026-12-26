/**
 * notifications.js — In-app notification bell for GEZARMA.
 * Polls the server every 30s while logged in and the tab is visible;
 * si el servidor falla, los reintentos se van espaciando.
 * Injected into the navbar next to the logout button.
 */

const POLL_INTERVAL_MS = 30_000;
const POLL_MAX_MS      = 300_000;   // tope de espera entre reintentos cuando falla
const TIPO_ICONS = {
    comentario:    "mensaje",
    cambio_estado: "cambio",
    campo_editado: "lapiz",
    presupuesto:   "billete",
    asignacion:    "usuario",
    repuesto:      "paquete",
};

let _pollTimer     = null;
let _pollNro       = 0;      // solo el último poll() pedido actualiza y se reprograma
let _pollFallos    = 0;      // fallos seguidos
let _activo        = false;  // entre init() y stop()
let _showAll       = false;
let _dropdownOpen  = false;
let _bellBtn       = null;
let _marcarTimer   = null;

/* ── Init ───────────────────────────────────────────────────────────────── */
export function init() {
    _injectBell();
    _bindEvents();
    _activo = true;
    document.addEventListener("visibilitychange", _alCambiarVisibilidad);
    poll();  // immediate first fetch
}

export function stop() {
    _activo = false;
    _pollFallos = 0;
    _pausar();
}

export async function poll() {
    _pausar();
    // auth es un const global: no cuelga de window (con window.auth nunca sondeaba)
    if (typeof auth === "undefined" || !auth.isLoggedIn()) return;
    if (document.hidden) return;   // nadie mira: se retoma en visibilitychange
    const nro = _pollNro;
    try {
        const { count } = await api.getUnreadCount();
        if (nro !== _pollNro) return;
        _pollFallos = 0;
        _updateBadge(count);
        if (_dropdownOpen) await _loadDropdown({ silencioso: true });
    } catch {
        if (nro !== _pollNro) return;
        _pollFallos++;
    }
    // Mientras se esperaba la respuesta pudo ocultarse la pestaña, cerrarse la
    // sesión o pedirse otro poll(): en esos casos este no se reprograma.
    if (nro === _pollNro) _pollTimer = setTimeout(poll, _espera());
}

/** Corta el próximo sondeo y descarta el que esté en vuelo. */
function _pausar() {
    _pollNro++;
    if (_pollTimer) { clearTimeout(_pollTimer); _pollTimer = null; }
}

/** 30 s; con fallos seguidos 30 → 60 → 120 → 240 → 300 s. */
function _espera() {
    return Math.min(POLL_INTERVAL_MS * 2 ** Math.max(0, _pollFallos - 1), POLL_MAX_MS);
}

function _alCambiarVisibilidad() {
    if (!_activo) return;
    if (document.hidden) _pausar();
    else poll();
}

/* ── Bell button ────────────────────────────────────────────────────────── */
function _injectBell() {
    if (document.getElementById("notif-bell-btn")) return;
    const ancla = document.getElementById("user-menu-wrap");
    if (!ancla) return;

    _bellBtn = document.createElement("button");
    _bellBtn.type = "button";
    _bellBtn.id   = "notif-bell-btn";
    _bellBtn.className =
        "relative w-9 h-9 rounded-lg flex items-center justify-center text-blue-200 hover:bg-blue-700 transition";
    _bellBtn.title = "Notificaciones";
    _bellBtn.innerHTML = `
        ${icono("campana", "w-5 h-5")}
        <span id="notif-badge"
            class="absolute -top-0.5 -right-0.5 w-4 h-4 rounded-full bg-red-600 text-white text-[10px] font-black flex items-center justify-center hidden">
            0
        </span>`;
    ancla.parentElement.insertBefore(_bellBtn, ancla);
}

function _updateBadge(count) {
    const badge = document.getElementById("notif-badge");
    if (!badge) return;
    if (count > 0) {
        badge.textContent = count > 99 ? "99+" : count;
        badge.classList.remove("hidden");
    } else {
        badge.classList.add("hidden");
    }
}

/* ── Dropdown ───────────────────────────────────────────────────────────── */
function _bindEvents() {
    document.addEventListener("click", e => {
        const bell     = document.getElementById("notif-bell-btn");
        const dropdown = document.getElementById("notif-dropdown");
        if (!bell || !dropdown) return;

        if (bell.contains(e.target)) {
            _dropdownOpen = !_dropdownOpen;
            dropdown.classList.toggle("hidden", !_dropdownOpen);
            dropdown.classList.toggle("flex", _dropdownOpen);
            if (_dropdownOpen) _loadDropdown();
            return;
        }
        // Close if clicking outside
        if (!dropdown.contains(e.target)) {
            _dropdownOpen = false;
            dropdown.classList.add("hidden");
            dropdown.classList.remove("flex");
        }
    });

    document.getElementById("notif-mark-all-btn")?.addEventListener("click", async () => {
        await api.markNotificationsRead([]);
        await _loadDropdown();
        poll();
    });

    document.getElementById("notif-show-all-toggle")?.addEventListener("click", async () => {
        _showAll = !_showAll;
        const btn = document.getElementById("notif-show-all-toggle");
        if (btn) btn.textContent = _showAll ? "Solo no leídas" : "Ver todas";
        await _loadDropdown();
    });
}

/** silencioso: el refresco automático no muestra «Cargando...» ni mueve la lista. */
async function _loadDropdown({ silencioso = false } = {}) {
    const list = document.getElementById("notif-list");
    if (!list) return;
    const y = list.scrollTop;
    if (!silencioso) list.innerHTML = `<p class="text-sm text-gray-400 text-center py-6">Cargando...</p>`;
    try {
        const items = await api.getNotifications(_showAll);
        if (!items.length) {
            list.innerHTML = `<p class="text-sm text-gray-400 text-center py-6">${_showAll ? "Sin notificaciones" : "No hay notificaciones sin leer"}</p>`;
            return;
        }
        list.innerHTML = items.map(n => _renderItem(n)).join("");
        if (silencioso) list.scrollTop = y;

        // Bind ticket navigation
        list.querySelectorAll(".notif-ticket-link").forEach(btn => {
            btn.addEventListener("click", async () => {
                const ticketId = parseInt(btn.dataset.ticketId);
                if (!ticketId) return;
                // Mark as read
                await api.markNotificationsRead([parseInt(btn.closest("[data-notif-id]").dataset.notifId)]);
                _dropdownOpen = false;
                document.getElementById("notif-dropdown").classList.add("hidden");
                document.getElementById("notif-dropdown").classList.remove("flex");
                // Navigate to ticket
                try {
                    const ticket = await api.getTicket(ticketId);
                    await ui.showTicketDetail(ticket);
                    poll();
                } catch (e) { toast.error(I18N.t("No se pudo abrir el ticket.") + " " + e.message); }
            });
        });

        // Bind dismiss buttons
        list.querySelectorAll(".notif-dismiss-btn").forEach(btn => {
            btn.addEventListener("click", async e => {
                e.stopPropagation();
                const id = parseInt(btn.dataset.notifId);
                await api.deleteNotification(id);
                await _loadDropdown();
                await poll();
            });
        });

        // Se marcan leídas las que se vieron: solo si el panel sigue abierto a
        // los 2 s (abrir y cerrar enseguida no cuenta). El contador se pide al
        // servidor: pudo llegar otra notificación mientras tanto.
        clearTimeout(_marcarTimer);
        const unreadIds = items.filter(n => !n.leida).map(n => n.id);
        if (unreadIds.length) {
            _marcarTimer = setTimeout(async () => {
                if (!_dropdownOpen) return;
                try { await api.markNotificationsRead(unreadIds); } catch { return; }
                list.querySelectorAll(".notif-unread-dot").forEach(d => d.classList.add("hidden"));
                try { _updateBadge((await api.getUnreadCount()).count); } catch { /* el próximo poll lo corrige */ }
            }, 2000);
        }
    } catch (e) {
        if (!silencioso) components.noCargo(list, _loadDropdown, "No se pudieron cargar las notificaciones.", { entero: true, detalle: e.message });
    }
}

function _renderItem(n) {
    const icon    = icono(TIPO_ICONS[n.tipo] || "campana", "w-4 h-4");
    const timeAgo = _timeAgo(new Date(n.fecha));
    const unread  = !n.leida;
    return `
        <div data-notif-id="${n.id}"
            class="flex items-start gap-3 px-4 py-3 hover:bg-gray-50 transition cursor-pointer group ${unread ? "bg-blue-50/40" : ""}">
            <span class="mt-0.5 shrink-0 w-8 h-8 rounded-full bg-gray-100 text-gray-500 flex items-center justify-center">${icon}</span>
            <div class="flex-1 min-w-0">
                <div class="flex items-start justify-between gap-1">
                    <p class="text-xs font-bold text-gray-800 leading-snug">${esc(n.titulo)}</p>
                    ${unread ? '<span class="notif-unread-dot w-2 h-2 rounded-full bg-blue-500 shrink-0 mt-1"></span>' : ""}
                </div>
                <p class="text-xs text-gray-500 mt-0.5 ${n.tipo === "sistema" ? "" : "line-clamp-2"}">${esc(n.mensaje)}</p>
                <div class="flex items-center gap-3 mt-1">
                    <span class="text-[10px] text-gray-400">${timeAgo}</span>
                    ${n.ticket_rma ? `
                        <button type="button" class="notif-ticket-link text-[10px] font-bold text-blue-700 hover:text-blue-900 hover:underline"
                            data-ticket-id="${n.ticket_id}" data-notif-id="${n.id}">
                            Ver ${esc(n.ticket_rma)} →
                        </button>` : ""}
                </div>
            </div>
            <button type="button" class="notif-dismiss-btn opacity-0 group-hover:opacity-100 focus-within:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100 transition text-gray-400 hover:text-red-600 text-base leading-none shrink-0 mt-0.5"
                data-notif-id="${n.id}" title="Descartar">×</button>
        </div>`;
}

function _timeAgo(date) {
    const diff = Math.floor((Date.now() - date) / 1000);
    if (diff < 60)    return "Ahora mismo";
    if (diff < 3600)  return `Hace ${Math.floor(diff / 60)} min`;
    if (diff < 86400) return `Hace ${Math.floor(diff / 3600)} h`;
    const dias = Math.floor(diff / 86400);
    return `Hace ${dias} ${dias === 1 ? 'día' : 'días'}`;
}
