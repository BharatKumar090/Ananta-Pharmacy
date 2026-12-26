(function () {
    'use strict';

    function getCookie(name) {
        const cookies = document.cookie ? document.cookie.split(';') : [];
        for (let i = 0; i < cookies.length; i += 1) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === (name + '=')) {
                return decodeURIComponent(cookie.substring(name.length + 1));
            }
        }
        return null;
    }

    function showFeedback(button, message, isError) {
        let feedback = button.parentElement.querySelector('.order-row-save-feedback');
        if (!feedback) {
            feedback = document.createElement('span');
            feedback.className = 'order-row-save-feedback';
            feedback.style.marginLeft = '8px';
            feedback.style.fontWeight = '600';
            button.parentElement.appendChild(feedback);
        }
        feedback.textContent = message;
        feedback.style.color = isError ? '#b91c1c' : '#15803d';
    }

    async function handleRowSave(button) {
        const row = button.closest('tr');
        if (!row) {
            return;
        }

        const statusSelect = row.querySelector('select[name$="-status_id"]');
        const deliveryUserSelect = row.querySelector('select[name$="-delivery_user"]');
        const saveUrl = button.getAttribute('data-save-url');
        if (!statusSelect || !saveUrl) {
            showFeedback(button, 'Save failed: form inputs not found.', true);
            return;
        }

        const payload = new URLSearchParams();
        payload.set('status_id', statusSelect.value || '');
        payload.set('delivery_user_id', deliveryUserSelect ? (deliveryUserSelect.value || '') : '');

        button.disabled = true;
        const previousLabel = button.textContent;
        button.textContent = 'Saving...';

        try {
            const response = await fetch(saveUrl, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8',
                    'X-CSRFToken': getCookie('csrftoken') || '',
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: payload.toString()
            });
            const data = await response.json();
            if (!response.ok || !data.ok) {
                showFeedback(button, data.error || 'Unable to save this row.', true);
                return;
            }
            showFeedback(button, data.message || 'Saved.', false);
        } catch (err) {
            showFeedback(button, 'Network error while saving.', true);
        } finally {
            button.disabled = false;
            button.textContent = previousLabel;
        }
    }

    document.addEventListener('click', function (event) {
        const button = event.target.closest('.order-row-save');
        if (!button) {
            return;
        }
        event.preventDefault();
        handleRowSave(button);
    });
})();
