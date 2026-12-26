(function () {
    const root = document.querySelector('[data-account-panel-root]');
    if (!root) {
        return;
    }

    const contentSelector = '#accountPanelContent';
    const sidebarSelector = '#accountSidebarNav';
    const alertsSelector = '#accountAlertStack';
    const breadcrumbSelector = '#accountBreadcrumb';

    function showSkeleton() {
        const skeleton = document.getElementById('accountPageSkeleton');
        if (skeleton) {
            skeleton.classList.remove('hidden');
        }
    }

    function hideSkeleton() {
        const skeleton = document.getElementById('accountPageSkeleton');
        if (skeleton) {
            skeleton.classList.add('hidden');
        }
    }

    function parserFromHTML(htmlText) {
        const parser = new DOMParser();
        return parser.parseFromString(htmlText, 'text/html');
    }

    function replaceFromDocument(doc, shouldPushState, url) {
        const newContent = doc.querySelector(contentSelector);
        const newSidebar = doc.querySelector(sidebarSelector);
        const newAlerts = doc.querySelector(alertsSelector);
        const newBreadcrumb = doc.querySelector(breadcrumbSelector);

        if (!newContent || !newSidebar) {
            window.location.href = url || window.location.href;
            return;
        }

        const currentContent = document.querySelector(contentSelector);
        const currentSidebar = document.querySelector(sidebarSelector);
        const currentAlerts = document.querySelector(alertsSelector);
        const currentBreadcrumb = document.querySelector(breadcrumbSelector);

        if (currentContent) {
            currentContent.innerHTML = newContent.innerHTML;
        }
        if (currentSidebar) {
            currentSidebar.innerHTML = newSidebar.innerHTML;
        }
        if (currentAlerts && newAlerts) {
            currentAlerts.innerHTML = newAlerts.innerHTML;
        } else if (currentAlerts) {
            currentAlerts.innerHTML = '';
        }
        if (currentBreadcrumb && newBreadcrumb) {
            currentBreadcrumb.innerHTML = newBreadcrumb.innerHTML;
        }

        const nextTitle = doc.querySelector('title');
        if (nextTitle && nextTitle.textContent) {
            document.title = nextTitle.textContent;
        }

        if (shouldPushState && url) {
            window.history.pushState({ accountAjax: true }, '', url);
        }

        document.dispatchEvent(new CustomEvent('account:content-swapped'));
        window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    async function fetchAndSwap(url, options, shouldPushState) {
        try {
            showSkeleton();
            const response = await fetch(url, {
                credentials: 'same-origin',
                headers: {
                    'X-Requested-With': 'XMLHttpRequest',
                },
                ...options,
            });

            const html = await response.text();
            const doc = parserFromHTML(html);
            replaceFromDocument(doc, shouldPushState, response.url || url);
        } catch (error) {
            window.location.href = url;
        } finally {
            hideSkeleton();
        }
    }

    root.addEventListener('click', function (event) {
        const link = event.target.closest('a[data-account-ajax-link]');
        if (!link) {
            return;
        }

        const href = link.getAttribute('href');
        if (!href) {
            return;
        }

        event.preventDefault();
        fetchAndSwap(href, { method: 'GET' }, true);
    });

    root.addEventListener('submit', function (event) {
        const form = event.target.closest('form');
        if (!form) {
            return;
        }

        // Skip forms that explicitly opt out
        if (form.hasAttribute('data-no-account-ajax')) {
            return;
        }

        const action = form.getAttribute('action') || window.location.href;
        const method = (form.getAttribute('method') || 'GET').toUpperCase();

        if (!action.includes('/account/')) {
            return;
        }

        event.preventDefault();

        if (method === 'GET') {
            const formData = new FormData(form);
            const params = new URLSearchParams(formData);
            const nextUrl = action.split('?')[0] + (params.toString() ? `?${params.toString()}` : '');
            fetchAndSwap(nextUrl, { method: 'GET' }, true);
            return;
        }

        const body = new FormData(form);
        fetchAndSwap(action, { method, body }, true);
    });

    window.addEventListener('popstate', function () {
        fetchAndSwap(window.location.href, { method: 'GET' }, false);
    });
})();
