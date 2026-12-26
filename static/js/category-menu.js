// Small script to enable mobile click toggles for category submenus
document.addEventListener('DOMContentLoaded', function () {
    const menu = document.querySelector('.ltn__category-menu-toggle');
    if (!menu) return;

    const items = menu.querySelectorAll('ul > li');

    items.forEach(li => {
        const submenu = li.querySelector('.sub-menu');
        const link = li.querySelector('a');
        if (!submenu || !link) return;

        // On small screens, clicking the parent link toggles submenu
        link.addEventListener('click', function (e) {
            if (window.innerWidth <= 768) {
                e.preventDefault();
                li.classList.toggle('open');
            }
        });

        // Keyboard accessibility: Enter or Space toggles
        link.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' || e.key === ' ') {
                if (window.innerWidth <= 768) {
                    e.preventDefault();
                    li.classList.toggle('open');
                }
            }
        });
    });

    // Close open menus when clicking outside
    document.addEventListener('click', function (e) {
        if (!e.target.closest('.ltn__category-menu')) {
            items.forEach(li => li.classList.remove('open'));
        }
    });

    // Close on resize to avoid stale open states
    window.addEventListener('resize', function () {
        if (window.innerWidth > 768) {
            items.forEach(li => li.classList.remove('open'));
        }
    });
});
