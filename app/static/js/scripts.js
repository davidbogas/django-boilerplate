// Toasts ------------------------------------------------------------------------------
//
// Notyf, styled by FlyonUI (theme/static_src/src/styles.css imports both CSS files).
// FlyonUI styles the success and error types; info and warning use the theme colours.

const notyf = new Notyf({
  duration: 3500,
  position: { x: 'center', y: 'top' },
  dismissible: true,
  types: [
    {
      type: 'info',
      background: 'var(--color-info)',
      icon: { className: 'icon-[solar--info-circle-bold] size-5', tagName: 'span', color: 'var(--color-info-content)' },
    },
    {
      type: 'warning',
      background: 'var(--color-warning)',
      icon: { className: 'icon-[solar--danger-triangle-bold] size-5', tagName: 'span', color: 'var(--color-warning-content)' },
    },
  ],
});

// level: a Django message level (debug, info, success, warning, error)
function showToast({ level, message }) {
  if (!message) return;
  const type = { error: 'error', warning: 'warning', info: 'info', debug: 'info' }[level] || 'success';
  notyf.open({ type, message });
}

// Server side: utils.htmx.add_toast() sends an HX-Trigger header with a `toast` event
document.body.addEventListener('toast', (e) => showToast(e.detail));

// Django messages, rendered by templates/toasts.html (the page, or swapped content)
function showPendingToasts(root = document) {
  root.querySelectorAll('[data-toasts]').forEach((el) => {
    JSON.parse(el.dataset.toasts).forEach(showToast);
    el.remove();
  });
}

document.addEventListener('DOMContentLoaded', () => showPendingToasts());
document.body.addEventListener('htmx:afterSettle', (e) => showPendingToasts(e.target));


// Error pages (templates/404.html, 403.html, 500.html…) ------------------------------
//
// htmx does not swap error responses, so a page that fails to load would leave the
// link doing nothing. Load it as a whole page instead, to show the error page.
document.body.addEventListener('htmx:responseError', (e) => {
  if (e.detail.target?.id !== 'app-content' || e.detail.requestConfig.verb !== 'get') return;
  location.assign(e.detail.pathInfo.finalRequestPath || e.detail.pathInfo.requestPath);
});
