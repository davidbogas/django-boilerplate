// Error pages (templates/404.html, 403.html, 500.html…) ------------------------------
//
// htmx does not swap error responses, so a page that fails to load would leave the
// link doing nothing. Load it as a whole page instead, to show the error page.
document.body.addEventListener('htmx:responseError', (e) => {
  if (e.detail.target?.id !== 'app-content' || e.detail.requestConfig.verb !== 'get') return;
  location.assign(e.detail.pathInfo.finalRequestPath || e.detail.pathInfo.requestPath);
});
