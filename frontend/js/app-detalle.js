/**
 * app-detalle.js — Eventos del detalle del ticket: comentarios, edición de campos, clonar,
 * repuestos, diagnóstico, descripción, impresión, gestión y adjuntos.
 * Se suma al objeto `app` (js/app.js, que se carga antes). La llama `bindEvents` en cada cambio de pantalla;
 * `on`, `onAll` y `sig` son los suyos: al volver a conectar se sueltan los eventos anteriores.
 */
Object.assign(app, {
    _bindDetalle({ on, onAll, sig }) {
        // ── Detail: tabs ──────────────────────────────────────────────────
        on('tab-comments', 'click', () => ui.switchTab('comments'));
        on('tab-history', 'click', () => ui.switchTab('history'));

        // ── Internal note toggle ─────────────────────────────────────────────
        const _user = auth.getUser();
        if (_user && _user.role !== 'cliente') {
            document.getElementById('internal-note-row')?.classList.replace('hidden','flex');
            document.getElementById('adjuntos-quien')?.classList.remove('hidden');
            document.getElementById('new-comment')?.setAttribute('aria-describedby', 'internal-note-hint');
        }

        // Antes de apretar se ve quién lo va a leer: la línea de al lado y el botón
        const pintarQuienLoVe = () => {
            const interna = document.getElementById('is-internal-toggle')?.checked;
            const linea = document.getElementById('internal-note-hint'), boton = document.getElementById('add-comment-btn');
            if (linea) linea.textContent = I18N.t(interna ? 'Solo lo ve el taller' : 'Visible para el cliente');
            if (boton) boton.textContent = I18N.t(interna ? 'Guardar nota interna' : 'Enviar');
        };
        on('is-internal-toggle', 'change', pintarQuienLoVe);
        Borrador.conectar(on);

        // ── Detail: comment ───────────────────────────────────────────────
        on('add-comment-btn', 'click', async () => {
            const text = document.getElementById('new-comment').value.trim();
            if (!text) { toast.warning('Escribí un comentario antes de enviar.'); return; }
            const isInternal = document.getElementById('is-internal-toggle')?.checked || false;
            const ticketId = ui.currentTicketId;
            try {
                await api.addComment(ticketId, text, isInternal);
                toast.success(isInternal ? 'Nota interna guardada.' : 'Comentario enviado.');
                Borrador.enviado(ticketId, 'comentario');
                if (ui.currentTicketId !== ticketId) return;   // se abrió otro ticket: lo escrito ahí no se toca
                document.getElementById('new-comment').value = '';
                const tog = document.getElementById('is-internal-toggle');
                if (tog) { tog.checked = false; pintarQuienLoVe(); }
                ui.loadComments(ticketId);
            } catch (err) { toast.error(err.message); }
        });

        // ── Detail: status toggle → show shipping fields ──────────────────


        // ── Edit fields card ──────────────────────────────────────────────────
        on('toggle-edit-fields-btn', 'click', () => {
            const body    = document.getElementById('edit-fields-body');
            const chevron = document.getElementById('edit-fields-chevron');
            if (!body) return;
            const hidden = body.classList.toggle('hidden');
            document.getElementById('toggle-edit-fields-btn')?.setAttribute('aria-expanded', String(!hidden));
            chevron?.classList.toggle('rotate-180', !hidden);
            if (!hidden) {
                // Always load current ticket values so fields never appear empty
                const t = ui._ticketCache?.[ui.currentTicketId];
                if (t) {
                    document.getElementById('ef-descripcion').value  = t.descripcion || '';
                    document.getElementById('ef-numero_serie').value = t.numero_serie || '';
                    const prioSel = document.getElementById('ef-prioridad');
                    if (prioSel) prioSel.value = t.prioridad || 'Normal';
                    app._renderEfTags(t.tags || []);
                    // Store original values for dirty-checking
                    body.dataset.origDesc  = t.descripcion || '';
                    body.dataset.origSerie = t.numero_serie || '';
                    body.dataset.origPrio  = t.prioridad || 'Normal';
                    const compra = document.getElementById('ef-fecha_compra');
                    if (compra) compra.value = body.dataset.origCompra = String(t.fecha_compra || '').slice(0, 10);
                    body.dataset.tagsDirty = 'false';  // reset dirty flag on open
                }
                ui.loadTagsIntoDetail();
            }
        });
        on('ef-add-tag', 'change', e => {
            if (!e.target.value) return;
            const nombre = e.target.value; e.target.value = '';
            const pills  = [...document.querySelectorAll('.ef-tag-pill')].map(p => ({ nombre: p.dataset.nombre, color: '#6366f1' }));
            if (pills.find(p => p.nombre === nombre)) return;
            app._renderEfTags([...pills, { nombre, color: '#6366f1' }]);
            // Mark tags as dirty so save knows to sync them
            const body = document.getElementById('edit-fields-body');
            if (body) body.dataset.tagsDirty = 'true';
        });
        on('save-edit-fields-btn', 'click', async () => {
            const id   = ui.currentTicketId;
            const body = document.getElementById('edit-fields-body');
            const desc = document.getElementById('ef-descripcion')?.value.trim();
            const serie = document.getElementById('ef-numero_serie')?.value.trim();
            const prio  = document.getElementById('ef-prioridad')?.value;
            const tagNombres = [...document.querySelectorAll('.ef-tag-pill')].map(p => p.dataset.nombre);

            // Only include fields that actually changed (fix: prevent clearing untouched fields)
            const changedFields = {};
            if (desc  !== (body?.dataset.origDesc  ?? '')) changedFields.descripcion   = desc;
            if (serie !== (body?.dataset.origSerie ?? '')) changedFields.numero_serie  = serie;
            if (prio  !== (body?.dataset.origPrio  ?? 'Normal')) changedFields.prioridad = prio;
            // La fecha de compra va en el mismo pedido que los demás campos: un solo aviso de "Ticket modificado"
            const compra = document.getElementById('ef-fecha_compra');
            if (compra && body?.dataset.origCompra !== undefined) {
                if (!compra.reportValidity()) return;
                if (compra.value !== body.dataset.origCompra) changedFields.fecha_compra = compra.value + 'T00:00:00';
            }

            // Only sync tags if they were explicitly modified (dirty flag set by add/remove)
            const tagsDirty = body?.dataset.tagsDirty === 'true';

            try {
                if (Object.keys(changedFields).length > 0) {
                    await api.editTicketFields(id, changedFields);
                }
                if (tagsDirty) {
                    await api.setTags(id, tagNombres);
                }
                const refreshed = await api.getTicket(id);
                toast.success('Campos del ticket actualizados.');
                if (ui.currentTicketId !== id) return;
                await ui.showTicketDetail(refreshed);
                document.getElementById('edit-fields-body')?.classList.add('hidden');
                document.getElementById('toggle-edit-fields-btn')?.setAttribute('aria-expanded', 'false');
                document.getElementById('edit-fields-chevron')?.classList.remove('rotate-180');
            } catch(err) { toast.error(err.message); }
        });

        // ── Clone ticket ──────────────────────────────────────────────────
        on('clone-ticket-btn', 'click', async () => {
            const id = ui.currentTicketId;
            const ok = await confirmDialog('¿Clonar ticket?',
                'Se creará un nuevo ticket con los mismos datos, relacionado al original.', 'Clonar');
            if (!ok) return;
            try {
                const clone = await api.cloneTicket(id, true);
                toast.success(`Ticket clonado: ${clone.numero_rma}`);
                ui.showTicketDetail(clone);
            } catch(err) { toast.error(err.message); }
        });
        on('unlink-related-btn', 'click', async () => {
            const id = ui.currentTicketId;
            const ok = await confirmDialog('¿Desasociar ticket relacionado?', 'El ticket dejará de estar vinculado.', 'Desasociar');
            if (!ok) return;
            try {
                await api.setTicketRelation(id, null);
                const unlinked = await api.getTicket(id);
                if (ui.currentTicketId === id) await ui.showTicketDetail(unlinked);
                toast.success('Ticket desasociado.');
            } catch(err) { toast.error(err.message); }
        });

        // ── Detail: parts list — edit/delete via event delegation ─────────────
        document.addEventListener('click', async e => {
            const ticketId = ui.currentTicketId;
            if (!ticketId) return;

            // Remove part
            const removeBtn = e.target.closest('.part-remove');
            if (removeBtn) {
                e.stopPropagation();
                const partId = parseInt(removeBtn.dataset.partId);
                const ok = await confirmDialog('¿Quitar repuesto?', 'El stock será devuelto automáticamente.', 'Quitar');
                if (!ok) return;
                try {
                    const cantidad = (JSON.parse(document.getElementById('detail-parts-list')?.dataset.parts || '[]')
                                      .find(p => p.id === partId) || {}).cantidad || 1;
                    const updated = await api.removeTicketPart(ticketId, partId);
                    if (ui.currentTicketId === ticketId) await ui.showTicketDetail(updated);
                    toast.deshacer('Repuesto quitado del ticket (el stock volvió).', async () => {
                        const t = await api.addPart(ticketId, partId, cantidad);
                        if (ui.currentTicketId === ticketId) await ui.showTicketDetail(t);
                    });
                } catch(err) { toast.error(err.message); }
                return;
            }

            // Increment quantity
            const incBtn = e.target.closest('.part-qty-inc');
            if (incBtn) {
                e.stopPropagation();
                const partId = parseInt(incBtn.dataset.partId);
                const partsList = document.getElementById('detail-parts-list');
                const parts = JSON.parse(partsList?.dataset.parts || '[]');
                const part = parts.find(p => p.id === partId);
                if (!part) return;
                try {
                    const updated = await api.updateTicketPart(ticketId, partId, part.cantidad + 1);
                    if (ui.currentTicketId === ticketId) await ui.showTicketDetail(updated);
                } catch(err) { toast.error(err.message); }
                return;
            }

            // Decrement quantity (min 1, or offer to remove)
            const decBtn = e.target.closest('.part-qty-dec');
            if (decBtn) {
                e.stopPropagation();
                const partId = parseInt(decBtn.dataset.partId);
                const partsList = document.getElementById('detail-parts-list');
                const parts = JSON.parse(partsList?.dataset.parts || '[]');
                const part = parts.find(p => p.id === partId);
                if (!part) return;
                if (part.cantidad <= 1) {
                    const ok = await confirmDialog('¿Quitar repuesto?', 'La cantidad es 1. Esto eliminará el repuesto del ticket y devolverá el stock.', 'Quitar');
                    if (!ok) return;
                    try {
                        const updated = await api.removeTicketPart(ticketId, partId);
                        if (ui.currentTicketId === ticketId) await ui.showTicketDetail(updated);
                        toast.deshacer('Repuesto quitado del ticket (el stock volvió).', async () => {
                            const t = await api.addPart(ticketId, partId, 1);
                            if (ui.currentTicketId === ticketId) await ui.showTicketDetail(t);
                        });
                    } catch(err) { toast.error(err.message); }
                } else {
                    try {
                        const updated = await api.updateTicketPart(ticketId, partId, part.cantidad - 1);
                        if (ui.currentTicketId === ticketId) await ui.showTicketDetail(updated);
                    } catch(err) { toast.error(err.message); }
                }
                return;
            }
        }, sig);

        // ── Diagnosis templates ──────────────────────────────────────────────
        document.querySelectorAll('.diag-template').forEach(btn => {
            btn.addEventListener('click', () => {
                const f = document.getElementById('update-diagnostic');
                if (!f) return;
                f.value = f.value.trim() ? f.value.trim() + '\n\n' + btn.dataset.text : btn.dataset.text;
                f.dispatchEvent(new Event('input', { bubbles: true }));   // habilita "Guardar diagnóstico"
                f.focus();
            }, sig);
        });

        // ── Inline description edit ──────────────────────────────────────────
        on('edit-description-btn', 'click', () => {
            const desc  = document.getElementById('detail-description');
            const form  = document.getElementById('edit-description-form');
            const input = document.getElementById('edit-description-input');
            if (!desc || !form || !input) return;
            input.value = desc.innerText;
            desc.classList.add('hidden');
            document.getElementById('edit-description-btn').classList.add('hidden');
            form.classList.remove('hidden');
            input.focus();
        });
        on('cancel-description-btn', 'click', () => {
            document.getElementById('edit-description-form')?.classList.add('hidden');
            document.getElementById('detail-description')?.classList.remove('hidden');
            document.getElementById('edit-description-btn')?.classList.remove('hidden');
        });
        on('save-description-btn', 'click', async () => {
            const val = document.getElementById('edit-description-input')?.value.trim();
            if (!val) { toast.warning('La descripción no puede estar vacía.'); return; }
            const id = ui.currentTicketId;
            try {
                await api.editTicketFields(id, { descripcion: val });
                toast.success('Descripción actualizada.');
                const guardado = ui._ticketCache[id];
                if (guardado) guardado.descripcion = val;   // «Editar campos» parte de este valor
                if (ui.currentTicketId !== id) return;
                document.getElementById('detail-description').innerText = val;
                document.getElementById('edit-description-form').classList.add('hidden');
                document.getElementById('detail-description').classList.remove('hidden');
                document.getElementById('edit-description-btn').classList.remove('hidden');
            } catch(e) { toast.error(e.message); }
        });

        // ── PDF print ─────────────────────────────────────────────────────
        on('print-pdf-btn',        'click', e => Documentos.menu(e.currentTarget));
        on('client-print-pdf-btn', 'click', e => Documentos.menu(e.currentTarget));

        // ── Detail: gestión del ticket ───────────────────────────────────
        // Cada control se guarda solo, en el momento: cambiar el estado no
        // arrastra el técnico, ni un repuesto elegido, ni el diagnóstico.
        Gestion.conectar(on);

        // ── Detail: adjuntos (frontend/js/adjuntos.js) ────────────────────
        Adjuntos.conectar(on);
    },
});
