// Professional Toast Notification System
(function () {
  'use strict';

  let toastContainer = null;

  function createToastContainer() {
    if (toastContainer) return;

    toastContainer = document.createElement('div');
    toastContainer.id = 'toast-container';
    toastContainer.setAttribute('role', 'status');
    toastContainer.setAttribute('aria-live', 'polite');
    toastContainer.setAttribute('aria-atomic', 'true');
    document.body.appendChild(toastContainer);
  }

  function createToast(message, type = 'success', title = null) {
    createToastContainer();

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.setAttribute('role', 'status');
    toast.innerHTML = `
      <div class="toast-content">
        ${title ? `<div class="toast-title">${title}</div>` : ''}
        <div class="toast-message">${message}</div>
      </div>
      <button class="toast-dismiss" aria-label="Dismiss notification">
        <svg viewBox="0 0 24 24" width="18" height="18" stroke="currentColor" stroke-width="2" fill="none">
          <line x1="18" y1="6" x2="6" y2="18"></line>
          <line x1="6" y1="6" x2="18" y2="18"></line>
        </svg>
      </button>
      <div class="toast-progress"></div>
    `;

    // Position: stack new on top
    toastContainer.insertBefore(toast, toastContainer.firstChild);

    // Animate in
    requestAnimationFrame(() => {
      toast.classList.add('show');
    });

    // Auto dismiss
    const autoDismiss = setTimeout(() => dismissToast(toast), parseInt(getComputedStyle(document.documentElement).getPropertyValue('--toast-dismiss-delay') || 4000));

    // Manual dismiss
    toast.querySelector('.toast-dismiss').addEventListener('click', () => {
      clearTimeout(autoDismiss);
      dismissToast(toast);
    });

    // Click to dismiss
    toast.addEventListener('click', (e) => {
      if (e.target === toast) {
        clearTimeout(autoDismiss);
        dismissToast(toast);
      }
    });

    return toast;
  }

  function dismissToast(toast) {
    toast.classList.remove('show');
    setTimeout(() => {
      if (toast.parentNode) {
        toast.parentNode.removeChild(toast);
      }
    }, 300);
  }

  function showToast(message, type = 'success', title = null) {
    if (!message || typeof message !== 'string') return;

    const toast = createToast(message.trim(), type, title);
    return toast;
  }

  // Pause/resume on visibility change
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      // Don't dismiss when tab hidden
    }
  });

  // Global API
  window.showToast = showToast;
  window.dismissAllToasts = () => {
    if (toastContainer) {
      toastContainer.innerHTML = '';
    }
  };

})();

