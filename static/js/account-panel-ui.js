(function () {
    function initThemeToggle() {
        const toggleBtn = document.getElementById('accountThemeToggle');
        const root = document.documentElement;
        if (!toggleBtn) return;
        const icon = toggleBtn.querySelector('i');

        function syncIcon() {
            if (!icon) return;
            if (root.classList.contains('dark')) {
                icon.classList.remove('fa-moon');
                icon.classList.add('fa-sun');
            } else {
                icon.classList.remove('fa-sun');
                icon.classList.add('fa-moon');
            }
        }

        const stored = localStorage.getItem('account_theme');
        if (stored === 'dark') {
            root.classList.add('dark');
        }
        syncIcon();

        toggleBtn.addEventListener('click', function () {
            root.classList.toggle('dark');
            localStorage.setItem('account_theme', root.classList.contains('dark') ? 'dark' : 'light');
            syncIcon();
        });
    }

    function initSidebarToggle() {
        const sidebar = document.getElementById('accountSidebarNav');
        const toggleBtn = document.getElementById('accountSidebarToggle');
        if (!sidebar || !toggleBtn) return;

        function closeSidebar() {
            sidebar.classList.add('-translate-x-full');
            sidebar.classList.remove('translate-x-0');
        }

        toggleBtn.addEventListener('click', function () {
            const isHidden = sidebar.classList.contains('-translate-x-full');
            if (isHidden) {
                sidebar.classList.remove('-translate-x-full');
                sidebar.classList.add('translate-x-0');
            } else {
                closeSidebar();
            }
        });

        sidebar.addEventListener('click', function (event) {
            const link = event.target.closest('a');
            if (!link) return;
            if (window.innerWidth < 768) {
                closeSidebar();
            }
        });
    }

    function initOrdersModule() {
        const moduleEl = document.querySelector('[data-orders-module]');
        if (!moduleEl) return;

        const cards = Array.from(moduleEl.querySelectorAll('[data-order-card]'));
        const cardsList = moduleEl.querySelector('#ordersCardList');
        const tabButtons = Array.from(moduleEl.querySelectorAll('.orders-tab-btn'));
        const searchInput = moduleEl.querySelector('#ordersSearchInput');
        const clearSearchBtn = moduleEl.querySelector('#ordersSearchClear');
        const sortSelect = moduleEl.querySelector('#ordersSortSelect');
        const emptyState = moduleEl.querySelector('#ordersEmptyState');
        const paginationMeta = moduleEl.querySelector('#ordersPaginationMeta');
        const paginationWrap = moduleEl.querySelector('#ordersPagination');
        const prevBtn = moduleEl.querySelector('#ordersPrevBtn');
        const nextBtn = moduleEl.querySelector('#ordersNextBtn');
        const perPage = 6;

        let activeStatus = 'all';
        let searchTerm = '';
        let sortOrder = 'latest';
        let currentPage = 1;
        let filtered = cards.slice();

        function normalizeText(value) {
            return (value || '').toString().toLowerCase().replace(/[^a-z0-9]/g, '');
        }

        function sortCards(list) {
            const sorted = list.slice().sort(function (a, b) {
                const aDate = Number(a.dataset.orderDate || 0);
                const bDate = Number(b.dataset.orderDate || 0);
                return sortOrder === 'latest' ? bDate - aDate : aDate - bDate;
            });
            return sorted;
        }

        function applyFilters() {
            filtered = cards.filter(function (card) {
                const status = card.dataset.orderStatus || '';
                const orderId = card.dataset.orderId || '';
                const orderSearch = (card.dataset.orderSearch || '').toLowerCase();
                const normalizedBlob = normalizeText(orderSearch + ' ' + orderId);
                const statusPass = activeStatus === 'all' || status === activeStatus;
                const searchPass = !searchTerm || orderSearch.includes(searchTerm) || normalizedBlob.includes(normalizeText(searchTerm));
                return statusPass && searchPass;
            });
            filtered = sortCards(filtered);

            if (cardsList) {
                filtered.forEach(function (card) {
                    cardsList.appendChild(card);
                });
            }
            const totalPages = Math.max(1, Math.ceil(filtered.length / perPage));
            if (currentPage > totalPages) currentPage = totalPages;

            cards.forEach(function (card) { card.classList.add('hidden'); });
            const start = (currentPage - 1) * perPage;
            const end = start + perPage;
            filtered.slice(start, end).forEach(function (card) { card.classList.remove('hidden'); });

            if (emptyState) {
                if (filtered.length === 0) emptyState.classList.remove('hidden');
                else emptyState.classList.add('hidden');
            }

            if (paginationMeta) {
                const shown = filtered.length === 0 ? 0 : Math.min(filtered.length, end);
                paginationMeta.textContent = 'Showing ' + shown + ' of ' + filtered.length + ' order(s)';
            }

            if (paginationWrap) {
                if (filtered.length === 0) paginationWrap.classList.add('hidden');
                else paginationWrap.classList.remove('hidden');
            }

            if (prevBtn) prevBtn.disabled = currentPage <= 1;
            if (nextBtn) nextBtn.disabled = currentPage >= totalPages;
            if (clearSearchBtn) {
                if (searchTerm) clearSearchBtn.classList.remove('hidden');
                else clearSearchBtn.classList.add('hidden');
            }
        }

        tabButtons.forEach(function (btn) {
            btn.addEventListener('click', function () {
                activeStatus = btn.dataset.statusFilter || 'all';
                currentPage = 1;
                tabButtons.forEach(function (node) {
                    node.classList.remove('bg-brand', 'text-white');
                    node.classList.add('text-slate-700', 'dark:text-slate-200', 'hover:bg-slate-100', 'dark:hover:bg-slate-700/70');
                });
                btn.classList.add('bg-brand', 'text-white');
                btn.classList.remove('text-slate-700', 'dark:text-slate-200', 'hover:bg-slate-100', 'dark:hover:bg-slate-700/70');
                applyFilters();
            });
        });

        if (searchInput) {
            searchInput.addEventListener('input', function () {
                searchTerm = (searchInput.value || '').trim().toLowerCase();
                currentPage = 1;
                applyFilters();
            });
        }

        if (clearSearchBtn && searchInput) {
            clearSearchBtn.addEventListener('click', function () {
                searchInput.value = '';
                searchTerm = '';
                currentPage = 1;
                applyFilters();
                searchInput.focus();
            });
        }

        if (sortSelect) {
            sortSelect.addEventListener('change', function () {
                sortOrder = sortSelect.value || 'latest';
                applyFilters();
            });
        }

        if (prevBtn) {
            prevBtn.addEventListener('click', function () {
                if (currentPage > 1) {
                    currentPage -= 1;
                    applyFilters();
                }
            });
        }

        if (nextBtn) {
            nextBtn.addEventListener('click', function () {
                const totalPages = Math.max(1, Math.ceil(filtered.length / perPage));
                if (currentPage < totalPages) {
                    currentPage += 1;
                    applyFilters();
                }
            });
        }

        applyFilters();
    }

    function init() {
        initThemeToggle();
        initSidebarToggle();
        initOrdersModule();
    }

    document.addEventListener('DOMContentLoaded', init);
    document.addEventListener('account:content-swapped', initOrdersModule);
})();
