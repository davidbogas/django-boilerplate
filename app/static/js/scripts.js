// Page navigation -------------------------------------------------------------------
//
// <c-link> and <c-redirect> load the next page's content into #app-content with
// hx-swap="innerHTML transition:true" and hx-push-url: htmx pushes the URL before the
// swap (so Chrome on Android captures the page being left for its back gesture) and
// wraps the swap in a native View Transition. css/style.css slides #app-content the
// way <html data-nav-direction> says: the link's data-direction (left/right).
//
// Back and forward are htmx's history: it asks the server for the page again
// (HX-History-Restore-Request) and swaps the shell (#app-shell, hx-history-elt), so
// the page always shows fresh data. Here only what htmx leaves to the page: sliding
// right when going back, no transition when the browser already animated it (Chrome
// on Android's back gesture) and the scroll of #app-content. Without the Navigation
// API (older browsers) back slides right and the page opens at the top.

const scrollPositions = new Map();  // Scroll of #app-content when each history entry was left
let traversal = null;  // The back/forward under way: { direction, animated, scroll }

function isHistoryRestore(ctx) {
  return ctx.request?.headers?.['HX-History-Restore-Request'] === 'true';
}

window.navigation?.addEventListener('navigate', (e) => {
  const content = document.getElementById('app-content');
  if (content) scrollPositions.set(navigation.currentEntry.key, content.scrollTop);
  traversal = null;
  if (e.navigationType !== 'traverse') return;
  traversal = {
    direction: e.destination.index < navigation.currentEntry.index ? 'right' : 'left',
    animated: e.hasUAVisualTransition,
    scroll: scrollPositions.get(e.destination.key) ?? 0,
  };
  // Whatever was open on the page we leave
  window.HSDropdown?.closeCurrentlyOpened(null, false);
  document.querySelectorAll('.overlay.open').forEach((el) => window.HSOverlay?.close(el));
});

document.addEventListener('htmx:config:request', (e) => {
  const { ctx } = e.detail;
  if (isHistoryRestore(ctx)) ctx.transition = !traversal?.animated;
});

document.addEventListener('htmx:before:viewTransition', (e) => {
  const { ctx } = e.detail;
  document.documentElement.dataset.navDirection = isHistoryRestore(ctx)
    ? traversal?.direction ?? 'right'
    : ctx.sourceElement?.dataset.direction || 'left';
});

// Inside the view transition, so its new image has the scroll already
document.addEventListener('htmx:after:settle', (e) => {
  if (e.target.id !== 'app-shell' || !traversal) return;
  document.getElementById('app-content').scrollTop = traversal.scroll;
  traversal = null;
});

// The page restored is not one of the shell (e.g. the session expired and the server
// sent the sign in page): load it as a whole
document.addEventListener('htmx:after:request', (e) => {
  const { ctx } = e.detail;
  if (!isHistoryRestore(ctx) || ctx.response.status >= 400 || ctx.text.includes('hx-history-elt')) return;
  e.preventDefault();
  location.reload();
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

const escapeHtml = (text) => String(text).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// level: a Django message level (debug, info, success, warning, error)
function showToast({ level, message }) {
  if (!message) return;
  const type = { error: 'error', warning: 'warning', info: 'info', debug: 'info' }[level] || 'success';
  // Notyf writes the message with innerHTML, and toasts carry text that other people wrote
  // (names, notification titles, file names): escaped, it is always shown as plain text.
  // Toasts are plain text everywhere (allauth unescapes its messages), so none is escaped twice.
  notyf.open({ type, message: escapeHtml(message) });
}

// Server side: utils.htmx.add_toast() sends an HX-Trigger header with a `toast` event.
// htmx events are listened to on the document: when the element that made the request
// is gone (replaced by the answer), htmx dispatches them there.
document.addEventListener('toast', (e) => showToast(e.detail));

// Django messages, rendered by templates/toasts.html (the page, or swapped content)
function showPendingToasts(root = document) {
  root.querySelectorAll('[data-toasts]').forEach((el) => {
    JSON.parse(el.dataset.toasts).forEach(showToast);
    el.remove();
  });
}

document.addEventListener('DOMContentLoaded', () => showPendingToasts());
document.addEventListener('htmx:after:settle', (e) => showPendingToasts(e.target));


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

// No answer, not even a saved copy (htmx:error also reports other errors, with a response)
document.addEventListener('htmx:error', (e) => {
  if (e.detail.ctx && !e.detail.ctx.response) showOfflineToast(offlineTexts.offline);
});

// A saved copy of a page (htmx, or a whole page marked by the service worker)
document.addEventListener('htmx:after:request', (e) => {
  if (e.detail.ctx.response.headers.get('X-Served-From-Cache')) showOfflineToast(offlineTexts.cached);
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
// changed meanwhile. (Pages coming back with back/forward are asked for again.)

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

// A page left open somewhere (a forgotten window, a headless browser) must not knock
// forever on a server that is gone, or on another project's at the same address: it
// gives up after LIVE_MAX_ATTEMPTS (about 4 minutes) and tries again when someone comes
// back to it (focus, the tab shown again) or the connection comes back.
const LIVE_MAX_ATTEMPTS = 12;
let liveGaveUp = false;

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
    if (attempt >= LIVE_MAX_ATTEMPTS) {
      liveGaveUp = true;
      return;
    }
    setTimeout(() => connectLiveUpdates(attempt + 1), Math.min(30000, 1000 * 2 ** attempt));
  });
}

function resumeLiveUpdates() {
  if (!liveGaveUp) return;
  liveGaveUp = false;
  connectLiveUpdates(1);  // Not the first attempt: the regions refresh once it opens
}

document.addEventListener('DOMContentLoaded', () => connectLiveUpdates());
window.addEventListener('online', () => {
  refreshLiveRegions();
  resumeLiveUpdates();
});
window.addEventListener('focus', resumeLiveUpdates);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) resumeLiveUpdates();
});


// Notifications (notifications app) --------------------------------------------------------
//
// A new one comes over the live updates WebSocket: the bell gets the count, a toast shows
// its title, and the notification list refreshes if it is open. When they are read
// elsewhere (another tab, the API), `unread` brings the new count.

function setUnreadCount(unread) {
  const badge = document.getElementById('notification-badge');
  if (badge) {
    badge.textContent = unread || '';
    badge.classList.toggle('hidden', !unread);
  }
  syncAppBadge();
}

document.addEventListener('live:notification', (e) => {
  setUnreadCount(e.detail.unread);
  showToast({ level: 'info', message: e.detail.title });
  refreshLiveRegions('notifications');
});

document.addEventListener('live:unread', (e) => setUnreadCount(e.detail.unread));

// The installed app's icon shows the unread count too (Badging API: Chrome and Edge on
// desktop, iOS 16.4+ home screen apps, Safari web apps on macOS; Android shows a dot at
// most). The bell is the source, on every page and every update: the header comes with
// each page swap, and the list, which marks them read, sends it without a count. Pages
// of nobody signed in (data-signed-out) clear it; pages without a bell or a request
// (the welcome step, 500) leave it. With the app closed, the service worker sets it
// on each push.

let appBadge = null;  // The count last set from this page

function syncAppBadge() {
  if (!('setAppBadge' in navigator)) return;
  const bell = document.getElementById('notification-badge');
  let count;
  if (bell) count = parseInt(bell.textContent, 10) || 0;
  else if ('signedOut' in document.body.dataset) count = 0;
  else return;
  if (count === appBadge) return;  // A swap settles once per out-of-band element
  appBadge = count;
  (count ? navigator.setAppBadge(count) : navigator.clearAppBadge()).catch(() => {});
}

document.addEventListener('DOMContentLoaded', syncAppBadge);
document.addEventListener('htmx:after:settle', syncAppBadge);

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
  const csrfToken = JSON.parse(document.body.getAttribute('hx-headers:inherited'))['X-CSRFToken'];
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
document.addEventListener('htmx:after:settle', renderPush);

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
// swap, although htmx:after:settle fires for the target and each out-of-band element:
// it runs inside the View Transition's update, before the new page is captured, so
// the page slides in with its components ready. (htmx:after:swap would be too late:
// it fires once the transition has finished.)

// FlyonUI creates its overlay list on window load, but its resize handler reads it
// without checking: a resize before then (the address bar on a phone, turning it)
// threw. autoInit() keeps a list that already exists. (scripts.js loads before it.)
window.$hsOverlayCollection ??= [];

let flyonuiInitQueued = false;

document.addEventListener('htmx:after:settle', () => {
  if (flyonuiInitQueued || !window.HSStaticMethods) return;
  flyonuiInitQueued = true;
  queueMicrotask(() => {
    flyonuiInitQueued = false;
    HSStaticMethods.autoInit();
  });
});



// Copy buttons ------------------------------------------------------------------------
//
// <button data-copy="#input-id" data-copied="Copied">: copies the input's value. The
// text is selected first, so it can still be copied by hand where the clipboard is not
// available (plain HTTP, other than localhost).

document.addEventListener('click', (e) => {
  const button = e.target.closest('[data-copy]');
  if (!button) return;
  const input = document.querySelector(button.dataset.copy);
  if (!input) return;
  input.select();
  navigator.clipboard?.writeText(input.value)
    .then(() => showToast({ level: 'success', message: button.dataset.copied }))
    .catch(() => {});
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

// HSOverlay.open() shows the modal at once but adds `open` 50 ms later: a close()
// before that is undone and the modal stays up. The button is still transparent
// then, so a click on it is ignored rather than taken as an answer.
document.addEventListener('click', (e) => {
  if (!e.target.closest('#confirm-modal-accept') || !pendingConfirm) return;
  const modal = document.getElementById('confirm-modal');
  if (!modal.classList.contains('open')) return;
  settleConfirm(true);
  HSOverlay.close(modal);
});

// Cancel button, backdrop or Escape
document.getElementById('confirm-modal')?.addEventListener('close.overlay', () => settleConfirm(false));

// Every hx-confirm uses the modal. Optional attributes on the element:
// data-confirm-title, data-confirm-label, data-confirm-danger and
// data-confirm-remember="<name>": offers "Don't show this again" and, when
// ticked, sends <name>=1 with the request so the server can stop asking.
// A cancelled request must be dropped: htmx would otherwise keep waiting for it.
document.addEventListener('htmx:confirm', (e) => {
  e.preventDefault();
  const { ctx, issueRequest, dropRequest } = e.detail;
  const { confirmTitle, confirmLabel, confirmDanger, confirmRemember } = ctx.sourceElement.dataset;
  confirmDialog({
    message: ctx.confirm,
    title: confirmTitle,
    confirmLabel,
    danger: confirmDanger !== undefined,
    remember: Boolean(confirmRemember),
  }).then((accepted) => {
    if (!accepted) {
      dropRequest();
      return;
    }
    if (confirmRemember && confirmDialogRemembered()) addRequestParameter(ctx.request, confirmRemember, '1');
    issueRequest();
  });
});

// The request is already built when it is confirmed: its body, or the URL of a GET
function addRequestParameter(request, name, value) {
  if (request.body) {
    request.body.set(name, value);
  } else {
    const url = new URL(request.action, location.href);
    url.searchParams.set(name, value);
    request.action = url.pathname + url.search;
  }
}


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
// htmx does not swap error responses (noSwap in the htmx-config meta of base.html), so
// a page that fails to load would leave the link doing nothing. Load it as a whole page
// instead, to show the error page; on back/forward, the page of the URL already shown.
document.addEventListener('htmx:response:error', (e) => {
  const { ctx } = e.detail;
  if (ctx.request.method !== 'GET') return;
  if (isHistoryRestore(ctx)) {
    location.reload();
  } else if (ctx.target?.id === 'app-content') {
    ctx.push = null;  // The whole page load adds the URL to the history
    location.assign(ctx.response.raw.url);
  }
});
