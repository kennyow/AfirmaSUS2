(() => {
    'use strict';
    const cards = [...document.querySelectorAll('[data-shift-id][draggable="true"]')];
    const zones = [...document.querySelectorAll('[data-shift-drop]')];
    const feedback = document.getElementById('kanban-feedback');
    const csrf = document.querySelector('#kanban-security input[name="csrfmiddlewaretoken"]')?.value;
    let active = null, busy = false, touch = null;
    if (!csrf || !feedback) return;
    function clear() {
        zones.forEach(zone => zone.classList.remove('kanban-over'));
        cards.forEach(card => card.classList.remove('kanban-dragging'));
        active = null;
    }
    function message(text, error = false) {
        feedback.className = 'alert py-2 ' + (error ? 'alert-danger' : 'alert-success');
        feedback.textContent = text;
    }
    async function move(card, zone) {
        if (busy || !card || !zone || (card.dataset.day === zone.dataset.day && card.dataset.turn === zone.dataset.turn)) return;
        busy = true;
        message('Salvando horário…');
        try {
            const response = await fetch(card.dataset.moveUrl, {
                method: 'POST', credentials: 'same-origin',
                headers: {'X-CSRFToken': csrf},
                body: new URLSearchParams({dia_semana: zone.dataset.day, turno: zone.dataset.turn})
            });
            const result = await response.json().catch(() => ({}));
            if (!response.ok || !result.ok) throw new Error(result.error || 'Não foi possível mover o horário. Atualize a página e tente novamente.');
            try { sessionStorage.setItem('escala-movida', '1'); } catch (_) { /* Storage is optional. */ }
            location.reload();
        } catch (error) {
            message(error.message || 'Falha de conexão. O horário não foi alterado.', true);
            busy = false;
        }
    }
    try {
        if (sessionStorage.getItem('escala-movida')) {
            sessionStorage.removeItem('escala-movida');
            message('Horário atualizado.');
        }
    } catch (_) { /* Storage is optional. */ }
    cards.forEach(card => {
        card.addEventListener('dragstart', event => {
            if (busy || event.target.closest('a, button, form')) { event.preventDefault(); return; }
            active = card;
            event.dataTransfer.setData('text/plain', card.dataset.shiftId);
            event.dataTransfer.effectAllowed = 'move';
            card.classList.add('kanban-dragging');
        });
        card.addEventListener('dragend', clear);
        card.addEventListener('pointerdown', event => {
            if (busy || event.button !== 0 || event.target.closest('a, button, form')) return;
            if (event.pointerType !== 'mouse' && !event.target.closest('[data-shift-handle]')) return;
            event.preventDefault();
            active = card;
            touch = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
            card.setPointerCapture(event.pointerId);
        });
        card.addEventListener('pointermove', event => {
            if (!touch || touch.id !== event.pointerId) return;
            if (Math.hypot(event.clientX - touch.x, event.clientY - touch.y) < 8 && !touch.moved) return;
            touch.moved = true;
            card.classList.add('kanban-dragging');
            zones.forEach(zone => zone.classList.remove('kanban-over'));
            document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-shift-drop]')?.classList.add('kanban-over');
        });
        card.addEventListener('pointerup', event => {
            if (!touch || touch.id !== event.pointerId) return;
            const zone = touch.moved ? document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-shift-drop]') : null;
            touch = null;
            clear();
            if (zone) move(card, zone);
        });
        card.addEventListener('pointercancel', () => { touch = null; clear(); });
    });
    zones.forEach(zone => {
        zone.addEventListener('dragover', event => {
            if (!active || busy) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = 'move';
            zone.classList.add('kanban-over');
        });
        zone.addEventListener('dragleave', event => {
            if (!zone.contains(event.relatedTarget)) zone.classList.remove('kanban-over');
        });
        zone.addEventListener('drop', event => {
            if (!active || busy) return;
            event.preventDefault();
            const card = active;
            clear();
            move(card, zone);
        });
    });
})();
