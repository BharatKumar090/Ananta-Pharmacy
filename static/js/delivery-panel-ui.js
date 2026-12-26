(function () {
    const sidebar = document.getElementById('dpSidebar');
    const backdrop = document.getElementById('dpBackdrop');
    const toggleBtn = document.getElementById('dpSidebarToggle');

    if (sidebar && backdrop && toggleBtn) {
        function openSidebar() {
            sidebar.classList.add('open');
            backdrop.classList.add('show');
        }

        function closeSidebar() {
            sidebar.classList.remove('open');
            backdrop.classList.remove('show');
        }

        toggleBtn.addEventListener('click', function () {
            if (sidebar.classList.contains('open')) closeSidebar();
            else openSidebar();
        });

        backdrop.addEventListener('click', closeSidebar);

        sidebar.addEventListener('click', function (event) {
            const link = event.target.closest('a');
            if (!link) return;
            if (window.innerWidth < 992) closeSidebar();
        });
    }

    function renderStatusSelect(select, currentDisplay, allowedValues, canUpdate) {
        if (!select) return;
        const currentValue = currentDisplay || '-';
        const currentOption = `<option value="${currentValue}" selected>Current: ${currentValue}</option>`;
        const options = (allowedValues || []).filter(function (value) {
            return value !== currentDisplay;
        }).map(function (value) {
            return `<option value="${value}">${value}</option>`;
        });
        select.innerHTML = currentOption + options.join('');
        select.disabled = !canUpdate;
    }

    function applyFlowStep(card, flowStep) {
        const stepLabels = card.querySelectorAll('[data-step]');
        const stepOrder = ['Assigned', 'Pickup', 'Out For Delivery', 'Delivered'];
        const activeIndex = stepOrder.indexOf(flowStep || '');
        stepLabels.forEach(function (label) {
            const idx = stepOrder.indexOf(label.getAttribute('data-step'));
            label.classList.remove('done', 'current');
            if (activeIndex >= 0 && idx < activeIndex) label.classList.add('done');
            if (activeIndex >= 0 && idx === activeIndex) label.classList.add('current');
        });
    }

    function applyOrderPayload(card, payload) {
        if (!card || !payload) return;
        const statusBadge = card.querySelector('[data-role="order-status"]');
        if (statusBadge) {
            statusBadge.textContent = payload.status_name || statusBadge.textContent;
            statusBadge.className = `dp-status-badge ${payload.status_tone || 'muted'}`;
        }

        const statusSelect = card.querySelector('[data-role="status-select"]');
        renderStatusSelect(statusSelect, payload.status_display, payload.allowed_status_values, Boolean(payload.can_update_status));

        const currentStatusNode = card.querySelector('[data-role="current-status"]');
        if (currentStatusNode && payload.status_display) {
            currentStatusNode.textContent = payload.status_display;
        }

        const paymentNode = card.querySelector('[data-role="payment-status"]');
        if (paymentNode && payload.payment_status_display) {
            paymentNode.textContent = payload.payment_status_display;
        }

        const paymentSelect = card.querySelector('[data-role="payment-status-select"]');
        if (paymentSelect && payload.payment_status_display) {
            const current = payload.payment_status_display;
            const allowed = ['PENDING', 'VERIFIED', 'FAILED'].filter(function (v) { return v !== current; });
            paymentSelect.innerHTML = `<option value="">Payment: ${current}</option>` + allowed.map(function (v) {
                return `<option value="${v}">${v}</option>`;
            }).join('');
        }

        const submitBtn = card.querySelector('[data-role="next-step-btn"]');
        if (submitBtn) {
            const canUpdate = Boolean(payload.can_update_status);
            submitBtn.disabled = !canUpdate;
            submitBtn.textContent = canUpdate ? 'Update Status' : 'Completed';
            submitBtn.classList.toggle('dp-btn-muted', !canUpdate);
            submitBtn.classList.toggle('dp-btn-primary', canUpdate);
        }

        applyFlowStep(card, payload.flow_step);
    }

    const statusForms = document.querySelectorAll('.dp-status-form[data-ajax="1"]');
    statusForms.forEach(function (form) {
        form.addEventListener('submit', async function (event) {
            event.preventDefault();
            const submitBtn = form.querySelector('[data-role="next-step-btn"]');
            if (!submitBtn || submitBtn.disabled) return;

            const csrf = form.querySelector('input[name="csrfmiddlewaretoken"]');
            if (!csrf) {
                form.submit();
                return;
            }

            submitBtn.disabled = true;
            const prevText = submitBtn.textContent;
            submitBtn.textContent = 'Updating...';

            try {
                const formData = new FormData(form);
                const response = await fetch(form.action, {
                    method: 'POST',
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest',
                        'X-CSRFToken': csrf.value
                    },
                    body: formData
                });
                const data = await response.json();
                if (!response.ok || !data.ok) {
                    throw new Error(data.message || 'Status update failed.');
                }
                applyOrderPayload(form.closest('.dp-order-card'), data);
            } catch (error) {
                alert(error.message || 'Could not update status right now.');
                submitBtn.disabled = false;
                submitBtn.textContent = prevText;
            }
        });
    });

    const liveTrackNode = document.querySelector('[data-live-track="1"]');
    if (liveTrackNode) {
        const interval = Number(liveTrackNode.getAttribute('data-live-interval') || 30000);
        const liveUrl = liveTrackNode.getAttribute('data-live-url') || '';
        const grid = document.querySelector('.dp-orders-grid');

        async function pollLiveStatus() {
            if (!liveUrl || !grid) {
                window.location.reload();
                return;
            }
            try {
                const response = await fetch(liveUrl, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
                if (!response.ok) return;
                const data = await response.json();
                if (!data.ok || !Array.isArray(data.orders)) return;
                data.orders.forEach(function (payload) {
                    const card = grid.querySelector(`.dp-order-card[data-order-id="${payload.id}"]`);
                    if (card) applyOrderPayload(card, payload);
                });
            } catch (e) {
                // Keep UI stable even if polling fails briefly.
            }
        }

        if (interval >= 10000) {
            window.setInterval(pollLiveStatus, interval);
        }
    }
})();
