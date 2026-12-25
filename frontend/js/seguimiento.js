/**
 * seguimiento.js — La página pública de seguimiento: consulta, encuesta y link del QR.
 * Aparte de seguimiento.html porque esa página, que es la de los desconocidos, solo
 * ejecuta archivos del propio sitio (script-src 'self', ver main.py).
 */
(function () {
    const $ = id => document.getElementById(id);
    $('idioma').appendChild(I18N.selector('bg-blue-700 text-blue-50 text-xs rounded-lg px-1.5 py-1 border-0'));
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const fecha = iso => iso ? new Date(iso).toLocaleString(I18N.locale, { hour12: false, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';

    /** Lo que contestó del presupuesto, también si lo cargó el taller. Sin monto. */
    function respuestaPresupuesto(r) {
        if (!r) return '';
        const dia = r.fecha && new Date(r.fecha).toLocaleDateString(I18N.locale);
        return `
            <div class="px-5 py-4 border-t bg-gray-50">
                <p class="text-sm font-semibold text-gray-700">Presupuesto ${r.estado === 'aprobado' ? 'aprobado' : 'rechazado'}${dia ? ` el ${dia}` : ''}.</p>
            </div>`;
    }

    function mostrar(d) {
        const pasos = d.historial.map((h, i) => {
            const ultimo = i === d.historial.length - 1;
            return `
            <li class="relative pl-7 pb-4">
                ${ultimo ? '' : '<span class="absolute left-[7px] top-4 bottom-0 w-0.5 bg-gray-200"></span>'}
                <span class="absolute left-0 top-1 w-4 h-4 rounded-full border-2 border-white shadow" style="background:${colorSeguro(h.estado.color)}"></span>
                <p class="text-sm ${ultimo ? 'font-bold' : 'text-gray-600'}">${esc(h.estado.etiqueta)}</p>
                <p class="text-xs text-gray-400">${fecha(h.fecha)}</p>
            </li>`;
        }).join('');
        const envio = d.envio ? `
            <div class="px-5 py-4 border-t">
                <p class="text-xs font-bold text-gray-400 uppercase tracking-wide mb-1">Envío</p>
                <p class="text-sm">${esc(d.envio.empresa || '')}${d.envio.tracking ? ` · tracking <span class="font-mono font-semibold">${esc(d.envio.tracking)}</span>` : ''}</p>
                ${d.envio.fecha ? `<p class="text-xs text-gray-400">Despachado el ${fecha(d.envio.fecha)}</p>` : ''}
            </div>` : '';
        const pres = d.presupuesto_pendiente ? `
            <div class="px-5 py-4 border-t bg-amber-50">
                <p class="text-sm font-semibold text-amber-800">Hay un presupuesto esperando tu aprobación.</p>
                <p class="text-xs text-amber-700 mt-0.5">Si tenés usuario, <a href="/" class="underline font-semibold">ingresá al sistema</a> para responderlo. Si no, contestale al taller si lo aprobás o no.</p>
            </div>` : respuestaPresupuesto(d.presupuesto_respuesta);
        const fechaCorta = iso => iso ? new Date(iso).toLocaleDateString(I18N.locale) : '';
        const retiro = d.retiro ? `
            <div class="px-5 py-4 border-t bg-emerald-50">
                <p class="text-sm font-semibold text-emerald-800">${d.retiro.sin_reparar ? 'Podés pasar a buscarlo; no se hizo la reparación.' : '¡Tu equipo está listo para retirar!'}</p>
                <p class="text-xs text-emerald-700 mt-0.5">${d.retiro.vencido
                    ? `El plazo era hasta el ${fechaCorta(d.retiro.vence)}. Comunicate con el taller.`
                    : `Desde el ${fechaCorta(d.retiro.listo_desde)}. Podés retirarlo hasta el <b>${fechaCorta(d.retiro.vence)}</b>.`}</p>
                ${d.retiro.politica ? `<p class="text-xs text-emerald-700 mt-1">${esc(d.retiro.politica)}</p>` : ''}
            </div>` : '';
        const encuesta = !d.encuesta ? '' : d.encuesta.respondida ? `
            <div id="encuesta" class="px-5 py-4 border-t bg-amber-50">
                <p class="text-sm font-semibold text-amber-800">¡Gracias por calificar la reparación!</p>
                <p class="text-amber-400 text-lg">${'★'.repeat(d.encuesta.puntaje)}<span class="text-gray-300">${'★'.repeat(5 - d.encuesta.puntaje)}</span></p>
            </div>` : `
            <div id="encuesta" class="px-5 py-4 border-t bg-blue-50">
                <p class="text-sm font-semibold text-blue-800">¿Cómo te fue con la reparación?</p>
                <p class="text-xs text-blue-600 mb-2">Calificala de 1 a 5. Nos ayuda a mejorar.</p>
                <div class="flex items-center gap-1" role="radiogroup" aria-label="Calificación">
                    ${[1, 2, 3, 4, 5].map(n => `<button type="button" data-p="${n}" role="radio" aria-label="${n} de 5" class="text-3xl leading-none text-gray-300">★</button>`).join('')}
                </div>
                <textarea id="enc-com" rows="2" maxlength="1000" placeholder="¿Algo para contarnos? (opcional)"
                    class="mt-2 w-full px-3 py-2 border rounded-lg text-sm outline-none focus:ring-2 focus:ring-blue-500"></textarea>
                <p id="enc-error" class="hidden text-xs text-red-700 mt-2"></p>
                <button type="button" id="enc-enviar" class="mt-2 bg-blue-600 hover:bg-blue-700 text-white px-5 py-2 rounded-lg text-sm font-bold">Enviar calificación</button>
            </div>`;
        $('resultado').innerHTML = `
            <div class="px-5 py-4 border-b">
                <p class="font-mono text-sm text-gray-500">${esc(d.numero_rma)}</p>
                <p class="text-lg font-bold">${esc(d.producto || 'Equipo')}</p>
                <div class="mt-2 flex flex-wrap items-center gap-2">
                    <span class="px-3 py-1 rounded-full text-sm font-bold" style="${estiloEstado(d.estado.color)}">${esc(d.estado.etiqueta)}</span>
                    <span class="px-2 py-0.5 rounded text-xs font-semibold ${d.en_garantia ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-600'}">${d.en_garantia ? 'En garantía' : 'Fuera de garantía'}</span>
                </div>
                ${d.estado.frase ? `<p class="text-sm text-gray-700 mt-3">${d.estado.frase.map(x => `<span>${esc(x)}</span>`).join(' ')}</p>` : ''}
                <p class="text-xs text-gray-400 mt-2">Ingresó el ${fecha(d.fecha_ingreso)} · última novedad ${fecha(d.ultima_actualizacion)}</p>
            </div>
            ${retiro}
            ${pres}
            <div class="px-5 py-4">
                <p class="text-xs font-bold text-gray-400 uppercase tracking-wide mb-3">Historial</p>
                <ol>${pasos}</ol>
            </div>
            ${envio}
            ${encuesta}
            <div class="px-5 py-4 border-t text-sm text-gray-600">${d.contacto?.length
                ? `<p>Si tenés dudas, comunicate por estos medios:</p>${d.contacto.map(l => `<p translate="no">${esc(l)}</p>`).join('')}`
                : '<p>Si tenés dudas, comunicate con el taller.</p>'}</div>`;
        $('resultado').classList.remove('hidden');
        if (d.encuesta && !d.encuesta.respondida) conectarEncuesta(d);
        if (location.hash === '#encuesta') document.getElementById('encuesta')?.scrollIntoView({ behavior: 'smooth' });
        if (d.empresa) { $('marca').textContent = d.empresa; }
    }

    function conectarEncuesta(d) {
        let puntaje = 0;
        const botones = [...document.querySelectorAll('#encuesta [data-p]')];
        botones.forEach(b => b.addEventListener('click', () => {
            puntaje = +b.dataset.p;
            botones.forEach(x => { const on = +x.dataset.p <= puntaje; x.classList.toggle('text-amber-400', on); x.classList.toggle('text-gray-300', !on); });
        }));
        const errorEnc = msg => { $('enc-error').textContent = msg; $('enc-error').classList.remove('hidden'); };
        $('enc-enviar').addEventListener('click', async () => {
            if (!puntaje) { errorEnc('Elegí de 1 a 5 estrellas.'); return; }
            $('enc-enviar').disabled = true;
            try {
                const r = await fetch('/public/encuesta', { method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept-Language': I18N.codigo },
                    body: JSON.stringify({ rma: $('rma').value.trim(), serie: $('serie').value.trim(), puntaje, comentario: $('enc-com').value.trim() }) });
                const res = await r.json().catch(() => ({}));
                if (!r.ok) throw new Error(res.detail || 'No se pudo enviar.');
                consultar($('rma').value.trim(), $('serie').value.trim());
            } catch (e) { errorEnc(e.message); $('enc-enviar').disabled = false; }
        });
    }

    async function consultar(rma, serie) {
        $('error').classList.add('hidden');
        $('btn').disabled = true; $('btn').textContent = 'Consultando…';
        try {
            const r = await fetch(`/public/seguimiento?rma=${encodeURIComponent(rma)}&serie=${encodeURIComponent(serie)}`, { headers: { "Accept-Language": I18N.codigo } });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(d.detail || 'No se pudo consultar. Probá de nuevo.');
            mostrar(d);
            history.replaceState(null, '', `?rma=${encodeURIComponent(rma)}&serie=${encodeURIComponent(serie)}${location.hash}`);
        } catch (e) {
            $('resultado').classList.add('hidden');
            $('error').textContent = e.message;
            $('error').classList.remove('hidden');
        } finally {
            $('btn').disabled = false; $('btn').textContent = 'Consultar';
        }
    }

    $('form').addEventListener('submit', e => {
        e.preventDefault();
        consultar($('rma').value.trim(), $('serie').value.trim());
    });

    // Link del QR: /seguimiento?rma=...&serie=... consulta directo
    const q = new URLSearchParams(location.search);
    if (q.get('rma') && q.get('serie')) {
        $('rma').value = q.get('rma'); $('serie').value = q.get('serie');
        consultar(q.get('rma'), q.get('serie'));
    }
})();
