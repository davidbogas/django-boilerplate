// Page navigation -------------------------------------------------------------------
//
// <c-link> and <c-redirect> swap the next page into #app-content with
// hx-swap="innerHTML transition:true", so htmx wraps the swap in a native View
// Transition. Their data-direction (left/right) goes on <html data-nav-direction>
// for the CSS in css/style.css. Browsers without View Transitions just swap.

document.body.addEventListener('htmx:beforeSwap', (e) => {
  if (e.detail.target.id !== 'app-content') return;
  document.documentElement.dataset.navDirection = e.detail.requestConfig.elt.dataset.direction || 'left';
});


// History ---------------------------------------------------------------------------
//
// htmx's own history is off (the htmx-config meta in base.html): on "back" it restores
// a snapshot of the live DOM, with FlyonUI components already set up (duplicated),
// menus open without their handlers and old toasts. Instead:
//
// - Page navigations (hx-push-url="true") push the URL here, before the swap, so
//   Chrome on Android captures the page being left for its back gesture animation.
// - The server's HTML of each page (never the live DOM) is kept in memory. Back and
//   forward swap it in at once, so the page is already there when the browser's own
//   animation ends. Pages not kept are loaded again from the server, and any request
//   that changes data (POST, PUT, PATCH, DELETE) empties the cache.
// - Back and forward return to where the page was scrolled.

let historyIndex = history.state?.appIndex ?? 0;
history.replaceState({ ...history.state, app: true, appIndex: historyIndex }, '');

const pageCache = new Map();
const PAGE_CACHE_SIZE = 30;
const scrollPositions = new Map();  // Scroll of #app-content when each entry was left
let pendingScroll = null;  // To restore after the next swap of #app-content

function currentPath() {
  return location.pathname + location.search;
}

function cachePage(path, html) {
  // Toasts were shown when the page arrived: not again on back/forward
  html = html.replace(/<div hidden data-toasts="[^"]*"><\/div>/g, '');
  pageCache.delete(path);
  pageCache.set(path, html);
  if (pageCache.size > PAGE_CACHE_SIZE) pageCache.delete(pageCache.keys().next().value);
}

document.body.addEventListener('htmx:beforeSwap', (e) => {
  const config = e.detail.requestConfig;
  if (e.detail.target.id !== 'app-content' || !e.detail.shouldSwap || config.verb !== 'get') return;
  const path = e.detail.pathInfo.responsePath || e.detail.pathInfo.finalRequestPath;
  cachePage(path, e.detail.serverResponse);
  if (config.elt.getAttribute('hx-push-url') !== 'true') return;
  scrollPositions.set(historyIndex, e.detail.target.scrollTop);
  pendingScroll = null;
  historyIndex += 1;
  history.pushState({ app: true, appIndex: historyIndex }, '', path);
});

document.body.addEventListener('htmx:afterRequest', (e) => {
  if (e.detail.successful && e.detail.requestConfig.verb !== 'get') pageCache.clear();
});

window.addEventListener('popstate', (e) => {
  if (!e.state?.app) return;
  const content = document.getElementById('app-content');
  if (!content) {
    location.reload();  // A page outside the app shell
    return;
  }
  // Chrome on Android animates back/forward itself (with a capture of the page):
  // a transition afterwards would show the change twice
  const animated = Boolean(e.hasUAVisualTransition);
  const direction = e.state.appIndex < historyIndex ? 'right' : 'left';
  scrollPositions.set(historyIndex, content.scrollTop);
  historyIndex = e.state.appIndex;
  pendingScroll = scrollPositions.get(historyIndex) ?? 0;

  // Whatever was open on the page we leave
  window.HSDropdown?.closeCurrentlyOpened(null, false);
  document.querySelectorAll('.overlay.open').forEach((el) => window.HSOverlay?.close(el));

  const html = pageCache.get(currentPath());
  if (html !== undefined) {
    document.documentElement.dataset.navDirection = direction;
    // The kept copy may be out of date: its live regions ask for theirs
    htmx.swap(content, html, { swapStyle: 'innerHTML', transition: !animated }, { afterSettleCallback: () => refreshLiveRegions() });
    return;
  }

  const source = document.createElement('a');
  source.className = 'hidden';
  source.dataset.direction = direction;
  source.setAttribute('hx-sync', '#app-content:replace');
  document.getElementById('hx-dummy').append(source);
  htmx.ajax('GET', currentPath(), {
    source, target: '#app-content', swap: `innerHTML transition:${!animated}`,
  }).catch(() => {}).finally(() => source.remove());  // No connection: htmx:sendError shows a toast
});

document.body.addEventListener('htmx:afterSwap', (e) => {
  if (e.target.id !== 'app-content' || pendingScroll === null) return;
  e.target.scrollTop = pendingScroll;  // Inside the view transition, so its new image has it
  pendingScroll = null;
});


// Toasts ------------------------------------------------------------------------------
//
// Notyf, styled by FlyonUI (theme/static_src/src/styles.css imports both CSS files).
// FlyonUI styles the success and error types; info and warning use the theme colours
// (the icon sits on a light circle, like FlyonUI's own).

const notyf = new Notyf({
  duration: 3500,
  position: { x: 'center', y: 'top' },
  dismissible: true,
  types: [
    {
      type: 'info',
      background: 'var(--color-info)',
      icon: { className: 'icon-[solar--info-circle-bold] size-5', tagName: 'span', color: 'var(--color-info)' },
    },
    {
      type: 'warning',
      background: 'var(--color-warning)',
      icon: { className: 'icon-[solar--danger-triangle-bold] size-5', tagName: 'span', color: 'var(--color-warning)' },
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


// Offline (see home/templates/home/serviceworker.js) ----------------------------------
//
// Without a connection the service worker answers with the last copy of a page, or
// htmx gets no answer at all. A toast says so, once for requests that fail together.

const offlineTexts = document.getElementById('offline-texts')?.dataset || {};
let lastOfflineToast = 0;

function showOfflineToast(message) {
  if (Date.now() - lastOfflineToast < 5000) return;
  lastOfflineToast = Date.now();
  showToast({ level: 'warning', message });
}

// No answer, not even a saved copy
document.body.addEventListener('htmx:sendError', () => showOfflineToast(offlineTexts.offline));

// A saved copy of a page (htmx, or a whole page marked by the service worker)
document.body.addEventListener('htmx:afterRequest', (e) => {
  if (e.detail.xhr?.getResponseHeader('X-Served-From-Cache')) showOfflineToast(offlineTexts.cached);
});
document.addEventListener('DOMContentLoaded', () => {
  if ('servedFromCache' in document.body.dataset) showOfflineToast(offlineTexts.cached);
});



// Live updates (see ws/realtime.py) ------------------------------------------------------
//
// Pages of a signed-in user (body[data-live-url], templates/app/base.html) keep one
// WebSocket open. Each message the server pushes becomes a "live:<type>" event; a
// {"type": "refresh", "topic": …} refreshes the <c-live> regions that follow the topic.
// After a reconnection, or coming back online, they all refresh: anything may have
// changed meanwhile.

const liveRefreshTimers = new WeakMap();

function refreshLiveRegions(topic = '*') {
  document.querySelectorAll('[data-live]').forEach((el) => {
    const topics = el.dataset.liveTopics.split(/\s+/);
    if (topic !== '*' && !topics.includes('*') && !topics.includes(topic)) return;
    // Several changes usually come together: one refresh
    clearTimeout(liveRefreshTimers.get(el));
    liveRefreshTimers.set(el, setTimeout(() => htmx.trigger(el, 'live-refresh'), 200));
  });
}

document.addEventListener('live:refresh', (e) => refreshLiveRegions(e.detail.topic));

function connectLiveUpdates(attempt = 0) {
  const path = document.body.dataset.liveUrl;
  if (!path) return;
  const protocol = location.protocol === 'https:' ? 'wss' : 'ws';
  const socket = new WebSocket(`${protocol}://${location.host}${path}`);

  socket.addEventListener('open', () => {
    if (attempt > 0) refreshLiveRegions();
    attempt = 0;
  });
  socket.addEventListener('message', (message) => {
    const data = JSON.parse(message.data);
    document.dispatchEvent(new CustomEvent(`live:${data.type}`, { detail: data }));
  });
  socket.addEventListener('close', (e) => {
    if (e.code === 4401) return;  // Not signed in
    setTimeout(() => connectLiveUpdates(attempt + 1), Math.min(30000, 1000 * 2 ** attempt));
  });
}

document.addEventListener('DOMContentLoaded', () => connectLiveUpdates());
window.addEventListener('online', () => refreshLiveRegions());


// Notifications (notifications app) --------------------------------------------------------
//
// A new one comes over the live updates WebSocket: the bell gets the count, a toast shows
// its title, and the notification list refreshes if it is open.

document.addEventListener('live:notification', (e) => {
  const badge = document.getElementById('notification-badge');
  if (badge) {
    badge.textContent = e.detail.unread || '';
    badge.classList.toggle('hidden', !e.detail.unread);
  }
  showToast({ level: 'info', message: e.detail.title });
  refreshLiveRegions('notifications');
});

// Push on this device: the settings page (#push-settings) and the invitation card
// (<c-push-prompt>). Browsers ask for permission only after a click.

const PUSH_PROMPT_DISMISSED = 'push-prompt-dismissed';

function pushSupported() {
  return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
}

async function currentPushSubscription() {
  const registration = await navigator.serviceWorker.ready;
  return registration.pushManager.getSubscription();
}

function urlBase64ToUint8Array(base64) {
  const padding = '='.repeat((4 - (base64.length % 4)) % 4);
  const raw = atob((base64 + padding).replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function postJSON(url, data) {
  const csrfToken = JSON.parse(document.body.getAttribute('hx-headers'))['X-CSRFToken'];
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

// Asks for permission and registers this device; false if the user says no
async function enablePush({ vapidKey, subscribeUrl }) {
  if (await Notification.requestPermission() !== 'granted') return false;
  const registration = await navigator.serviceWorker.ready;
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: urlBase64ToUint8Array(vapidKey),
  });
  await postJSON(subscribeUrl, subscription.toJSON());
  return true;
}

async function renderPushSettings() {
  const box = document.getElementById('push-settings');
  if (!box || box.dataset.pushEnabled !== 'true') return;
  const status = box.querySelector('[data-push-status]');
  const show = (selector, visible) => box.querySelector(selector)?.classList.toggle('hidden', !visible);
  if (!pushSupported()) {
    status.textContent = box.dataset.textUnsupported;
    return;
  }
  const subscribed = Boolean(await currentPushSubscription());
  const denied = Notification.permission === 'denied';
  status.textContent = denied ? box.dataset.textDenied : subscribed ? box.dataset.textOn : box.dataset.textOff;
  show('[data-push-subscribe]', !subscribed && !denied);
  show('[data-push-unsubscribe]', subscribed);
  show('[data-push-test]', subscribed);
}

// The card shows only while this browser has not been asked yet
async function renderPushPrompts() {
  const prompts = document.querySelectorAll('[data-push-prompt]');
  if (!prompts.length) return;
  const ask = pushSupported() && Notification.permission === 'default'
    && !localStorage.getItem(PUSH_PROMPT_DISMISSED) && !(await currentPushSubscription());
  prompts.forEach((prompt) => prompt.classList.toggle('hidden', !ask));
}

function renderPush() {
  renderPushSettings();
  renderPushPrompts();
}

document.addEventListener('DOMContentLoaded', renderPush);
document.body.addEventListener('htmx:afterSettle', renderPush);

document.addEventListener('click', async (e) => {
  const button = e.target.closest('[data-push-subscribe], [data-push-unsubscribe], [data-push-prompt-accept], [data-push-prompt-dismiss]');
  if (!button) return;
  const box = button.closest('#push-settings, [data-push-prompt]');
  if ('pushPromptDismiss' in button.dataset) {
    localStorage.setItem(PUSH_PROMPT_DISMISSED, '1');
    box.classList.add('hidden');
    return;
  }
  button.disabled = true;
  try {
    if ('pushUnsubscribe' in button.dataset) {
      const subscription = await currentPushSubscription();
      if (subscription) {
        await postJSON(box.dataset.unsubscribeUrl, { endpoint: subscription.endpoint });
        await subscription.unsubscribe();
      }
    } else if (await enablePush(box.dataset) && box.dataset.textDone) {
      showToast({ level: 'success', message: box.dataset.textDone });
    }
  } catch (error) {
    console.error(error);
    showToast({ level: 'error', message: box.dataset.textError });
  } finally {
    button.disabled = false;
    renderPush();
  }
});

// FlyonUI ----------------------------------------------------------------------------
//
// Swapped content (pages and in-place updates) needs its FlyonUI components set up.
// autoInit() skips elements already set up and forgets removed ones. One call per
// swap, although htmx:afterSettle fires for the target and each out-of-band element:
// it runs before htmx lets the View Transition capture the new page, so the page
// slides in with its components ready.

let flyonuiInitQueued = false;

document.body.addEventListener('htmx:afterSettle', () => {
  if (flyonuiInitQueued || !window.HSStaticMethods) return;
  flyonuiInitQueued = true;
  queueMicrotask(() => {
    flyonuiInitQueued = false;
    HSStaticMethods.autoInit();
  });
});



// Confirmation dialog -----------------------------------------------------------------

let pendingConfirm = null;

/**
 * Ask for confirmation with the global modal (templates/confirm_modal.html).
 * Resolves to true when accepted, false when cancelled or dismissed.
 */
function confirmDialog({ message, title, confirmLabel, danger = false, remember = false } = {}) {
  const modal = document.getElementById('confirm-modal');
  if (!modal || !window.HSOverlay) return Promise.resolve(window.confirm(message));

  // Optional "Don't show this again": read with confirmDialogRemembered() once accepted
  const rememberBox = document.getElementById('confirm-modal-remember');
  rememberBox.classList.toggle('hidden', !remember);
  rememberBox.classList.toggle('flex', remember);
  rememberBox.querySelector('input').checked = false;

  const titleEl = document.getElementById('confirm-modal-title');
  const accept = document.getElementById('confirm-modal-accept');

  titleEl.textContent = title || titleEl.dataset.default;
  document.getElementById('confirm-modal-message').textContent = message || '';
  accept.textContent = confirmLabel || accept.dataset.default;
  accept.classList.toggle('btn-error', danger);
  accept.classList.toggle('btn-primary', !danger);

  settleConfirm(false);  // A dialog still waiting counts as cancelled
  return new Promise((resolve) => {
    pendingConfirm = resolve;
    HSOverlay.open(modal);
  });
}

function settleConfirm(accepted) {
  const resolve = pendingConfirm;
  pendingConfirm = null;
  resolve?.(accepted);
}

function confirmDialogRemembered() {
  const box = document.getElementById('confirm-modal-remember');
  return !box.classList.contains('hidden') && box.querySelector('input').checked;
}

document.addEventListener('click', (e) => {
  if (!e.target.closest('#confirm-modal-accept') || !pendingConfirm) return;
  settleConfirm(true);
  HSOverlay.close(document.getElementById('confirm-modal'));
});

// Cancel button, backdrop or Escape
document.getElementById('confirm-modal')?.addEventListener('close.overlay', () => settleConfirm(false));

// Every hx-confirm uses the modal. Optional attributes on the element:
// data-confirm-title, data-confirm-label, data-confirm-danger and
// data-confirm-remember="<name>": offers "Don't show this again" and, when
// ticked, sends <name>=1 with the request so the server can stop asking.
document.body.addEventListener('htmx:confirm', (e) => {
  if (!e.detail.question) return;
  e.preventDefault();

  const elt = e.detail.elt;
  const { confirmTitle, confirmLabel, confirmDanger, confirmRemember } = elt.dataset;
  confirmDialog({
    message: e.detail.question,
    title: confirmTitle,
    confirmLabel,
    danger: confirmDanger !== undefined,
    remember: Boolean(confirmRemember),
  }).then((accepted) => {
    if (!accepted) return;
    if (confirmRemember && confirmDialogRemembered()) elt.dataset.confirmRemembered = '';
    e.detail.issueRequest(true);
  });
});

document.body.addEventListener('htmx:configRequest', (e) => {
  const elt = e.detail.elt;
  if (!('confirmRemembered' in elt.dataset)) return;
  e.detail.parameters[elt.dataset.confirmRemember] = '1';
  delete elt.dataset.confirmRemembered;
});


// Theme --------------------------------------------------------------------------------
//
// 'system' follows the device: no data-theme on <html> (see base.html and the FlyonUI
// plugin options in theme/static_src/src/styles.css). The browser's bars follow too
// (the theme-color metas of templates/theme.html).

function applyTheme(theme) {
  if (theme === 'system') {
    delete document.documentElement.dataset.theme;
  } else {
    document.documentElement.dataset.theme = theme;
  }
  document.querySelectorAll('meta[data-theme-color]').forEach((meta) => {
    const name = meta.dataset.themeColor;
    meta.media = theme === 'system' ? `(prefers-color-scheme: ${name})` : theme === name ? 'all' : 'not all';
  });
}

// The theme select on the account page: applied at once, saved by its form
document.addEventListener('change', (e) => {
  if (e.target.matches('[data-theme-select]')) applyTheme(e.target.value);
});

// Error pages (templates/404.html, 403.html, 500.html…) ------------------------------
//
// htmx does not swap error responses, so a page that fails to load would leave the
// link doing nothing. Load it as a whole page instead, to show the error page.
document.body.addEventListener('htmx:responseError', (e) => {
  if (e.detail.target?.id !== 'app-content' || e.detail.requestConfig.verb !== 'get') return;
  location.assign(e.detail.pathInfo.finalRequestPath || e.detail.pathInfo.requestPath);
});
