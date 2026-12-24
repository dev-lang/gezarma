/**
 * api.js — All HTTP calls to the backend.
 */
// ── Botón ocupado mientras se guarda ─────────────────────────────────────────
// Cuando un click o un submit dispara un POST/PUT/PATCH/DELETE, ese botón queda
// deshabilitado con un indicador hasta que termina (evita el doble envío y se ve
// igual en todas las pantallas). Los que ya manejan su propio estado (disabled) se respetan.
const _ocupado = (() => {
    let ultimo = null, cuando = 0;
    const anotar = b => { if (b && b.tagName === 'BUTTON') { ultimo = b; cuando = Date.now(); } };
    document.addEventListener('click', e => anotar(e.target.closest?.('button')), true);
    document.addEventListener('submit', e => anotar(e.submitter || e.target.querySelector('[type=submit]')), true);
    return {
        tomar() {
            const b = ultimo;
            if (!b || Date.now() - cuando > 1500 || !b.isConnected || b.disabled) return null;
            b.dataset.pedidos = String((+b.dataset.pedidos || 0) + 1);
            b.disabled = true;
            b.classList.add('guardando');
            b.setAttribute('aria-busy', 'true');
            return b;
        },
        soltar(b) {
            if (!b) return;
            const n = (+b.dataset.pedidos || 1) - 1;
            b.dataset.pedidos = String(n);
            if (n > 0) return;
            b.disabled = false;
            b.classList.remove('guardando');
            b.removeAttribute('aria-busy');
        },
    };
})();

const api = {
    baseUrl: "/",

    async request(endpoint, options = {}) {
        const escribe = /^(POST|PUT|PATCH|DELETE)$/i.test(options.method || 'GET');
        const boton = escribe ? _ocupado.tomar() : null;
        try { return await this._request(endpoint, options); }
        finally { _ocupado.soltar(boton); }
    },

    // ── Camino común de todos los pedidos ─────────────────────────────────────
    /** Cabeceras de la sesión: token (si hay) e idioma. Con `json`, también el Content-Type. */
    cabeceras({ json = false } = {}) {
        const token = localStorage.getItem("token");
        return {
            ...(json ? { "Content-Type": "application/json" } : {}),
            "Accept-Language": window.I18N?.codigo || "es-AR",
            ...(token ? { "Authorization": `Bearer ${token}` } : {}),
        };
    },

    /**
     * fetch que devuelve la respuesta ya validada o tira un Error con un texto para mostrar.
     * El Error lleva además `status` y `detail` (lo que mandó el servidor, p. ej. los errores por campo).
     *   - conSesion: false → un 401 no cierra la sesión (login).
     *   - siFalla: texto cuando el servidor no explica el error (si no, "Error <status>").
     */
    async _fetch(url, { conSesion = true, siFalla = "", ...opts } = {}) {
        const token = conSesion && localStorage.getItem("token");
        const t = texto => window.I18N?.t(texto) ?? texto;
        let res;
        try {
            res = await fetch(this.baseUrl + url.replace(/^\//, ""), opts);
        } catch (e) {
            if (e.name === "AbortError") throw e;   // lo canceló la pantalla, no es una falla de red
            throw new Error(t("No se pudo conectar con el servidor. Revisá la conexión y probá de nuevo."));
        }
        if (res.ok) return res;
        // Token vencido o inválido, o cuenta deshabilitada → de vuelta al login
        if (res.status === 401 && token && typeof auth !== "undefined") auth.logout();
        let detail = null;
        try { detail = (await res.json())?.detail ?? null; } catch { /* no es JSON (p. ej. el 502 de un proxy) */ }
        const msg = this._textoDetalle(detail) || (siFalla ? t(siFalla) : `Error ${res.status}`);
        throw Object.assign(new Error(msg), { status: res.status, detail });
    },

    /** `detail` puede ser un texto, la lista de FastAPI (422) o { mensaje, errores: { campo: texto } }. */
    _textoDetalle(d) {
        if (!d || typeof d === "string") return d || "";
        if (Array.isArray(d)) return d.filter(x => x?.msg).map(({ msg, loc }) =>
            // Los mensajes propios ("Value error, …") ya se entienden solos; a los genéricos se les suma el campo
            msg.startsWith("Value error, ") ? msg.slice(13) : `${loc?.at(-1) ?? ""}: ${msg}`.replace(/^: /, "")).join(" · ");
        return d.errores ? Object.values(d.errores).join(" · ") : (d.mensaje || "");
    },

    /**
     * Para lo que no pasa por request() (archivos, FormData, leer encabezados): suma las cabeceras
     * de la sesión y devuelve el Response ya validado. Mismas opciones que fetch, más `siFalla`.
     * Si el body es texto (JSON.stringify) agrega el Content-Type; con FormData lo pone el navegador.
     */
    async fetchAutenticado(url, opts = {}) {
        const headers = { ...this.cabeceras({ json: typeof opts.body === "string" }), ...(opts.headers || {}) };
        return this._fetch(url, { ...opts, headers });
    },

    async _request(endpoint, options = {}) {
        const res = await this._fetch(endpoint, { ...options, headers: { ...this.cabeceras({ json: true }), ...(options.headers || {}) } });
        if (res.status === 204) return null;
        const ct = res.headers.get("content-type") || "";
        if (ct.includes("application/json")) return res.json();
        return res.blob();   // for file downloads
    },

    // ── Auth ──────────────────────────────────────────────────────────────────
    async login(username, password) {
        const siFalla = "Error al iniciar sesión";
        const res = await this._fetch("login", {
            method: "POST", conSesion: false, siFalla,
            headers: { "Content-Type": "application/x-www-form-urlencoded", "Accept-Language": window.I18N?.codigo || "es-AR" },
            body: new URLSearchParams({ username, password }),
        });
        // Un 200 que no es JSON tampoco es nuestro servidor (p. ej. la página de un proxy)
        return res.json().catch(() => { throw new Error(window.I18N?.t(siFalla) ?? siFalla); });
    },
    register(data) { return this.request("register", { method: "POST", body: JSON.stringify(data) }); },

    // ── Tickets ───────────────────────────────────────────────────────────────
    getTickets(params = {}) {
        const qs = new URLSearchParams(params).toString();
        return this.request(`tickets/${qs ? "?" + qs : ""}`);
    },
    /** Una página de la lista, con el total (encabezado X-Total-Count) para paginar. */
    async getTicketsPagina(params = {}) {
        const res = await this.fetchAutenticado(`tickets/?${new URLSearchParams(params)}`);
        return { items: await res.json(), total: +(res.headers.get("X-Total-Count") || 0) };
    },
    getTicket(id)       { return this.request(`tickets/${id}`); },
    createTicket(data)  { return this.request("tickets/", { method: "POST", body: JSON.stringify(data) }); },

    // Feature 3: edit core fields
    editTicketFields(id, data) {
        return this.request(`tickets/${id}/fields`, { method: "PATCH", body: JSON.stringify(data) });
    },
    updateTicketStatus(id, estado) {
        return this.request(`tickets/${id}/status`, { method: "PUT", body: JSON.stringify({ estado }) });
    },
    assignTechnician(id, tecnico_id) {
        return this.request(`tickets/${id}/assign`, { method: "PUT", body: JSON.stringify({ tecnico_id }) });
    },
    updateShipping(id, data) {
        return this.request(`tickets/${id}/shipping`, { method: "PUT", body: JSON.stringify(data) });
    },
    updateDiagnostic(id, diagnostico) {
        return this.request(`tickets/${id}/diagnostic`, { method: "PUT", body: JSON.stringify({ diagnostico }) });
    },
    getDashboardStats()  { return this.request("tickets/stats/dashboard"); },
    searchGlobal(q)      { return this.request(`tickets/search/global?q=${encodeURIComponent(q)}`); },

    // Feature 4: tags
    addTag(ticketId, tag_nombre)   { return this.request(`tickets/${ticketId}/tags`, { method: "POST", body: JSON.stringify({ tag_nombre }) }); },
    setTags(ticketId, tag_nombres) { return this.request(`tickets/${ticketId}/tags`, { method: "PUT",  body: JSON.stringify({ tag_nombres }) }); },
    removeTag(ticketId, tag_nombre){ return this.request(`tickets/${ticketId}/tags/${encodeURIComponent(tag_nombre)}`, { method: "DELETE" }); },

    // Feature 9: full history
    getTicketHistory(id) { return this.request(`tickets/${id}/history`); },

    // Feature 11: clone + relation
    cloneTicket(id, relacionar = true) {
        return this.request(`tickets/${id}/clone`, { method: "POST", body: JSON.stringify({ relacionar }) });
    },
    setTicketRelation(id, ticket_relacionado_id) {
        return this.request(`tickets/${id}/relation`, { method: "PATCH", body: JSON.stringify({ ticket_relacionado_id }) });
    },

    // Parts / Attachments
    addPart(ticketId, part_id, cantidad)  { return this.request(`tickets/${ticketId}/parts`, { method: "POST", body: JSON.stringify({ part_id, cantidad }) }); },
    updateTicketPart(ticketId, partId, cantidad) { return this.request(`tickets/${ticketId}/parts/${partId}`, { method: "PATCH", body: JSON.stringify({ cantidad }) }); },
    removeTicketPart(ticketId, partId)   { return this.request(`tickets/${ticketId}/parts/${partId}`, { method: "DELETE" }); },
    getAttachments(ticketId) { return this.request(`tickets/${ticketId}/attachments`); },
    async uploadAttachment(ticketId, file) {
        const form = new FormData();
        form.append('file', file);
        const res = await this.fetchAutenticado(`tickets/${ticketId}/attachments`, {
            method: 'POST', body: form, siFalla: 'Error al subir archivo' });
        return res.json();
    },
    // Downloads with the Authorization header (the token never goes in the URL)
    async downloadAttachment(ticketId, adjId, filename) {
        const res = await this.fetchAutenticado(`tickets/${ticketId}/attachments/${adjId}/download`, {
            siFalla: 'Error al descargar el archivo' });
        const blob = await res.blob();
        const url  = URL.createObjectURL(blob);
        const link = Object.assign(document.createElement('a'), { href: url, download: filename || 'archivo' });
        document.body.appendChild(link); link.click();
        document.body.removeChild(link); URL.revokeObjectURL(url);
    },
    deleteAttachment(ticketId, adjId) {
        return this.request(`tickets/${ticketId}/attachments/${adjId}`, { method: 'DELETE' });
    },

    // ── Comments ──────────────────────────────────────────────────────────────
    addComment(ticketId, text, isInternal = false) {
        return this.request(`tickets/${ticketId}/comments/`, {
            method: "POST",
            body: JSON.stringify({ comentario: text, is_internal: isInternal }),
        });
    },
    getComments(ticketId) { return this.request(`tickets/${ticketId}/comments/`); },

    // ── Users ────────────────────────────────────────────────────────────────
    getUsers()           { return this.request("users/"); },
    getTecnicos()        { return this.request("users/tecnicos"); },
    updateUser(id, data) { return this.request(`users/${id}`, { method: "PATCH", body: JSON.stringify(data) }); },
    updateUserProfile(id, data) { return this.request(`users/${id}/profile`, { method: "PATCH", body: JSON.stringify(data) }); },
    deleteUser(id)       { return this.request(`users/${id}`, { method: "DELETE" }); },
    resetUserPassword(id){ return this.request(`users/${id}/reset-password`, { method: "POST" }); },

    // ── Products ─────────────────────────────────────────────────────────────
    getProducts()                { return this.request("products/"); },
    createProduct(data)          { return this.request("products/",    { method: "POST",   body: JSON.stringify(data) }); },
    updateProduct(id, data)      { return this.request(`products/${id}`, { method: "PUT",  body: JSON.stringify(data) }); },
    deleteProduct(id)            { return this.request(`products/${id}`, { method: "DELETE" }); },

    // ── Parts / Repuestos ─────────────────────────────────────────────────────
    getParts()               { return this.request("parts/"); },
    createPart(data)         { return this.request("parts/",    { method: "POST",   body: JSON.stringify(data) }); },
    updatePart(id, data)     { return this.request(`parts/${id}`, { method: "PUT",  body: JSON.stringify(data) }); },
    deletePart(id)           { return this.request(`parts/${id}`, { method: "DELETE" }); },

    // ── Tags ──────────────────────────────────────────────────────────────────
    getTags()              { return this.request("tags/"); },
    createTag(data)        { return this.request("tags/",    { method: "POST",   body: JSON.stringify(data) }); },
    updateTag(id, data)    { return this.request(`tags/${id}`, { method: "PATCH", body: JSON.stringify(data) }); },
    deleteTag(id)          { return this.request(`tags/${id}`, { method: "DELETE" }); },

    // ── Stock ─────────────────────────────────────────────────────────────────
    getStockHistory(repuestoId = null) {
        const qs = repuestoId ? `?repuesto_id=${repuestoId}` : "";
        return this.request(`stock/history${qs}`);
    },
    updateStockMov(id, nota) { return this.request(`stock/${id}`, { method: "PATCH", body: JSON.stringify({ nota }) }); },
    deleteStockMov(id)       { return this.request(`stock/${id}`, { method: "DELETE" }); },
    reponerStock(repuestoId, cantidad, nota = "") {
        const qs = `?repuesto_id=${repuestoId}&cantidad=${cantidad}&nota=${encodeURIComponent(nota)}`;
        return this.request(`stock/reposicion${qs}`, { method: "POST" });
    },

    // ── Config: plantillas + estados ────────────────────────────────────────
    getPlantillas()          { return this.request('config/plantillas'); },
    createPlantilla(data)    { return this.request('config/plantillas', { method: 'POST', body: JSON.stringify(data) }); },
    updatePlantilla(id, data){ return this.request(`config/plantillas/${id}`, { method: 'PATCH', body: JSON.stringify(data) }); },
    deletePlantilla(id)      { return this.request(`config/plantillas/${id}`, { method: 'DELETE' }); },

    getEstadosConfig()       { return this.request('config/estados'); },
    createEstado(data)       { return this.request('config/estados', { method: 'POST', body: JSON.stringify(data) }); },
    updateEstado(id, data)   { return this.request(`config/estados/${id}`, { method: 'PATCH', body: JSON.stringify(data) }); },
    deleteEstado(id)         { return this.request(`config/estados/${id}`, { method: 'DELETE' }); },

    // ── Users: reset password, profile ──────────────────────────────────────
    resetPassword(userId)  { return this.request(`users/${userId}/reset-password`, { method: "POST" }); },
    changePassword(currentPw, newPw) { return this.request("users/change-password", { method: "POST", body: JSON.stringify({ current_password: currentPw, new_password: newPw }) }); },

    // ── Tickets: edit fields, clone, relation ─────────────────────────────
    editTicketFields(id, data)   { return this.request(`tickets/${id}/fields`, { method: "PATCH", body: JSON.stringify(data) }); },
    setTicketRelation(id, relId) { return this.request(`tickets/${id}/relation`, { method: "PATCH", body: JSON.stringify({ ticket_relacionado_id: relId }) }); },

    // ── Stock: edit/delete movement ───────────────────────────────────────
    updateStockMovimiento(id, nota) { return this.request(`stock/history/${id}`, { method: "PATCH", body: JSON.stringify({ nota }) }); },
    deleteStockMovimiento(id)       { return this.request(`stock/history/${id}`, { method: "DELETE" }); },

    // ── Exports (Feature 2) ───────────────────────────────────────────────────
    async downloadExport(tipo, formato = "csv", filtros = {}) {
        const qs   = new URLSearchParams({ ...filtros, formato });
        const res  = await this.fetchAutenticado(`export/${tipo}?${qs}`, { siFalla: "Error al exportar" });
        const blob = await res.blob();
        const ext  = formato === "xlsx" ? "xlsx" : "csv";
        const url  = URL.createObjectURL(blob);
        const link = Object.assign(document.createElement("a"), {
            href: url,
            download: `${tipo}_${new Date().toISOString().split("T")[0]}.${ext}`,
        });
        document.body.appendChild(link); link.click();
        document.body.removeChild(link); URL.revokeObjectURL(url);
    },

    // ── Security / Rate limit ─────────────────────────────────────────────────
    getConfigSistema()              { return this.request("config/sistema"); },
    updateConfigSistema(clave, val) { return this.request(`config/sistema/${clave}`, { method: "PUT", body: JSON.stringify({ valor: String(val) }) }); },
    getLoginAttempts()              { return this.request("config/login-attempts/stats"); },
    clearLoginAttempts(ip)          { return this.request(`config/login-attempts${ip ? "?ip=" + ip : ""}`, { method: "DELETE" }); },

    // ── Budget / Presupuesto ──────────────────────────────────────────────────
    getPresupuesto(ticketId)        { return this.request(`budget/tickets/${ticketId}/presupuesto`); },
    createPresupuesto(ticketId, d)  { return this.request(`budget/tickets/${ticketId}/presupuesto`, { method: "POST", body: JSON.stringify(d) }); },
    updatePresupuesto(ticketId, d)  { return this.request(`budget/tickets/${ticketId}/presupuesto`, { method: "PATCH", body: JSON.stringify(d) }); },
    deletePresupuesto(ticketId)     { return this.request(`budget/tickets/${ticketId}/presupuesto`, { method: "DELETE" }); },
    /** `version`: la que muestra la pantalla. Si el taller lo cambió mientras tanto, el servidor contesta 409. */
    updateEstadoPresupuesto(ticketId, estado, version) {
        return this.request(`budget/tickets/${ticketId}/presupuesto/estado`, { method: "PATCH", body: JSON.stringify({ estado, version }) });
    },
    getVersionesPresupuesto(ticketId) { return this.request(`budget/tickets/${ticketId}/presupuesto/versiones`); },

    // ── Budget Templates ──────────────────────────────────────────────────────
    getPlantillasPresupuesto()      { return this.request("budget/plantillas"); },
    createPlantillaPresupuesto(d)   { return this.request("budget/plantillas", { method: "POST", body: JSON.stringify(d) }); },
    updatePlantillaPresupuesto(id, d) { return this.request(`budget/plantillas/${id}`, { method: "PATCH", body: JSON.stringify(d) }); },
    deletePlantillaPresupuesto(id)  { return this.request(`budget/plantillas/${id}`, { method: "DELETE" }); },

    // ── Favorites ─────────────────────────────────────────────────────────────
    getFavorites()              { return this.request("favorites/"); },
    addFavorite(ticketId)       { return this.request(`favorites/${ticketId}`, { method: "POST" }); },
    removeFavorite(ticketId)    { return this.request(`favorites/${ticketId}`, { method: "DELETE" }); },

    // ── Notifications ─────────────────────────────────────────────────────────
    getNotifications(all = false) { return this.request(`notifications/${all ? "?all=true" : ""}`); },
    getUnreadCount()              { return this.request("notifications/unread-count"); },
    markNotificationsRead(ids=[]) { return this.request("notifications/mark-read", { method: "POST", body: JSON.stringify({ ids }) }); },
    deleteNotification(id)        { return this.request(`notifications/${id}`, { method: "DELETE" }); },

    // ── Financial Stats ───────────────────────────────────────────────────────
    getFinancialStats()             { return this.request("budget/stats/financiero"); },
};
