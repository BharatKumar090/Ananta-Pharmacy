(function () {
    'use strict';

    function getCookie(name) {
        const cookieString = document.cookie || '';
        const cookies = cookieString.split(';');
        for (let i = 0; i < cookies.length; i += 1) {
            const cookie = cookies[i].trim();
            if (cookie.startsWith(name + '=')) {
                return decodeURIComponent(cookie.substring(name.length + 1));
            }
        }
        return '';
    }

    function updateWishlistButtonState(button, inWishlist) {
        if (!button) {
            return;
        }
        const icon = button.querySelector('i');
        button.classList.toggle('is-active', !!inWishlist);
        button.setAttribute('title', inWishlist ? 'Remove from Wishlist' : 'Add to Wishlist');
        button.setAttribute('aria-label', inWishlist ? 'Remove from Wishlist' : 'Add to Wishlist');
        if (icon) {
            icon.classList.remove('far', 'fas');
            icon.classList.add(inWishlist ? 'fas' : 'far');
            if (!icon.classList.contains('fa-heart')) {
                icon.classList.add('fa-heart');
            }
        }
    }

    function syncButtons(productId, inWishlist) {
        const forms = document.querySelectorAll('form[data-wishlist-form="1"][data-product-id="' + productId + '"]');
        forms.forEach(function (form) {
            const button = form.querySelector('.wishlist-btn') || form.querySelector('button[type="submit"]');
            updateWishlistButtonState(button, inWishlist);
        });
    }

    function updateWishlistSummary(countFromServer) {
        const countEl = document.querySelector('[data-wishlist-count]');
        if (countEl && typeof countFromServer === 'number') {
            countEl.textContent = String(countFromServer);
        }

        const totalEl = document.querySelector('[data-wishlist-total]');
        if (!totalEl) {
            return;
        }

        const rows = document.querySelectorAll('tr[data-wishlist-row-item="1"]');
        let total = 0;
        rows.forEach(function (row) {
            const value = parseFloat(row.getAttribute('data-line-total') || '0');
            if (!Number.isNaN(value)) {
                total += value;
            }
        });
        totalEl.textContent = '\u20b9' + total.toFixed(2);

        const tbody = document.querySelector('.wishlist-page tbody');
        if (tbody && rows.length === 0 && !tbody.querySelector('[data-wishlist-empty="1"]')) {
            const emptyRow = document.createElement('tr');
            emptyRow.setAttribute('data-wishlist-empty', '1');
            emptyRow.innerHTML = '<td colspan="5" class="text-center py-4">No items in wishlist. Add products from the <a href="/product/">Products page</a>.</td>';
            tbody.appendChild(emptyRow);
        }
    }

    document.addEventListener('submit', function (event) {
        const form = event.target;
        if (!form || form.getAttribute('data-wishlist-form') !== '1') {
            return;
        }

        event.preventDefault();
        if (form.dataset.busy === '1') {
            return;
        }
        form.dataset.busy = '1';

        const submitButton = form.querySelector('.wishlist-btn') || form.querySelector('button[type="submit"]');
        if (submitButton) {
            submitButton.disabled = true;
        }

        const formData = new FormData(form);
        if (!formData.get('next')) {
            formData.set('next', window.location.pathname + window.location.search);
        }

        fetch(form.action, {
            method: 'POST',
            body: formData,
            credentials: 'same-origin',
            headers: {
                'X-Requested-With': 'XMLHttpRequest',
                'X-CSRFToken': getCookie('csrftoken'),
                'Accept': 'application/json'
            }
        })
            .then(function (response) {
                if (!response.ok) {
                    throw new Error('Wishlist request failed');
                }
                return response.json();
            })
            .then(function (data) {
                if (!data || data.success !== true) {
                    throw new Error('Wishlist response invalid');
                }

                const productId = String(data.product_id || form.getAttribute('data-product-id') || '');
                if (productId) {
                    syncButtons(productId, !!data.in_wishlist);
                }

                const rowId = form.getAttribute('data-wishlist-row');
                if (rowId && data.in_wishlist === false) {
                    const row = document.getElementById(rowId);
                    if (row) {
                        row.remove();
                    }
                }
                updateWishlistSummary(typeof data.wishlist_count === 'number' ? data.wishlist_count : null);
            })
            .catch(function () {
                form.submit();
            })
            .finally(function () {
                form.dataset.busy = '0';
                if (submitButton) {
                    submitButton.disabled = false;
                }
            });
    });
})();
