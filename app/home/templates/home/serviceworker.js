// Service worker: the app can be installed and shows what it can without a connection.
//
// - Static and media files: stale-while-revalidate (network-first in DEBUG).
// - Pages and htmx partials: network-first, falling back to the last copy seen
//   when there is no connection, or to the offline page. The same URL gives a whole
//   page or a partial (per target), so each is stored under its own key. htmx asks for
//   the whole page again on back and forward (HX-History-Restore-Request): stored and
//   answered like the page itself.
// - Only whole 200 HTML responses are stored, without their toasts, and never those
//   sent with Cache-Control: no-store (@never_cache).
// - Never handled: other methods than GET, accounts, the admin, the API, the OAuth
//   provider (/identity/, /.well-known/), dev tools (/__…),
//   WebSockets, live refreshes (?live=1), this file and the manifest. Private files
//   (utils.storage) are neither pages nor static files: they are never stored.
// - Stored pages are dropped on the sign in, sign up and sign out pages, when a superuser
//   starts or stops viewing the site as someone else (/impersonate/) and when the
//   session has expired, so another user on the same device never sees them.
// - Push notifications (notifications app) are shown here, and a click opens their page.
//
// Rendered by home.views.service_worker. Its version changes with this file, the
// offline page and the precached files, which replaces the old caches.

const VERSION = '{{ version }}';
const DEBUG = {{ debug|yesno:'true,false' }};
const STATIC_CACHE = `static-${VERSION}`;
const PAGES_CACHE = `pages-${VERSION}`;
const OFFLINE_URL = '{% url "home:offline" %}';
const PRECACHE = {{ precache|safe }};

const STATIC_PREFIXES = ['{{ static_url }}', '{{ media_url }}'];
// Path prefixes (/accounts/ is in config/urls.py)
const NEVER_CACHE = ['/accounts/', '{% url "admin:index" %}', '/__', '/ws/', '/api/', '/mcp', '/identity/', '/.well-known/', '{% url "home:service_worker" %}', '{% url "home:manifest" %}'];
const CLEAR_PAGES = ['{% url "account_login" %}', '{% url "account_signup" %}', '{% url "account_logout" %}', '/impersonate/'];

self.addEventListener('install', (event) => {
    event.waitUntil(
        caches.open(STATIC_CACHE)
            .then((cache) => cache.addAll([...PRECACHE, OFFLINE_URL].map((url) => new Request(url, { cache: 'reload' }))))
            .then(() => self.skipWaiting())
    );
});

// The new version takes over at once and drops the old caches
self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys()
            .then((keys) => Promise.all(
                keys.filter((key) => ![STATIC_CACHE, PAGES_CACHE].includes(key)).map((key) => caches.delete(key))
            ))
            .then(() => self.clients.claim())
    );
});

self.addEventListener('fetch', (event) => {
    const request = event.request;
    const url = new URL(request.url);
    if (url.origin !== self.location.origin) return;

    if (startsWithAny(url.pathname, CLEAR_PAGES)) {
        event.waitUntil(caches.delete(PAGES_CACHE));
        return;
    }
    if (request.method !== 'GET' || startsWithAny(url.pathname, NEVER_CACHE)) return;

    if (startsWithAny(url.pathname, STATIC_PREFIXES)) {
        event.respondWith(DEBUG ? staticNetworkFirst(event) : staleWhileRevalidate(event));
        return;
    }

    const isHtmx = request.headers.get('HX-Request') === 'true';
    const isHistory = request.headers.get('HX-History-Restore-Request') === 'true';
    if (request.mode === 'navigate' || isHistory || isHtmx) {
        // Live refreshes only make sense with a connection
        if (url.searchParams.has('live')) return;
        event.respondWith(networkFirst(event, isHtmx && !isHistory));  // A history restore is a whole page
    }
});

function startsWithAny(path, prefixes) {
    return prefixes.some((prefix) => path.startsWith(prefix));
}


// Static and media files ---------------------------------------------------------------

// Without the query string: django-tailwind adds ?v=… to the CSS in DEBUG
function staticKey(request) {
    const url = new URL(request.url);
    return url.origin + url.pathname;
}

async function staleWhileRevalidate(event) {
    const cache = await caches.open(STATIC_CACHE);
    const key = staticKey(event.request);
    const cached = await cache.match(key);
    const update = fetch(event.request).then((response) => {
        // Not partial responses (206, for ranges of a video)
        if (response.status === 200) event.waitUntil(cache.put(key, response.clone()).catch(() => {}));
        return response;
    });
    if (cached) {
        event.waitUntil(update.catch(() => {}));
        return cached;
    }
    return update;
}

async function staticNetworkFirst(event) {
    const cache = await caches.open(STATIC_CACHE);
    const key = staticKey(event.request);
    try {
        const response = await fetch(event.request);
        if (response.status === 200) event.waitUntil(cache.put(key, response.clone()).catch(() => {}));
        return response;
    } catch (error) {
        const cached = await cache.match(key);
        if (cached) return cached;
        throw error;
    }
}


// Pages --------------------------------------------------------------------------------

// The same URL gives a whole page or, for htmx, the partial of its target
function pageKey(request, isHtmx) {
    const url = new URL(request.url);
    if (isHtmx) url.searchParams.set('__htmx', request.headers.get('HX-Target') || '');
    return url.href;
}

async function networkFirst(event, isHtmx) {
    const { request } = event;
    const key = pageKey(request, isHtmx);
    try {
        const response = await fetch(event.request);
        // Stored in the background: the page is shown without waiting
        event.waitUntil(storePage(key, response.clone()).catch(() => {}));
        return response;
    } catch (error) {
        const cached = await caches.match(key, { cacheName: PAGES_CACHE, ignoreVary: true });
        if (cached) return cached;
        if (request.mode === 'navigate') {
            const offline = await caches.match(OFFLINE_URL, { cacheName: STATIC_CACHE });
            if (offline) return offline;
        }
        throw error;  // htmx:error: scripts.js shows a toast
    }
}

async function storePage(key, response) {
    // Session expired: utils.middleware.HtmxLoginRedirectMiddleware sends htmx to the login page
    const redirect = response.headers.get('HX-Redirect');
    if (redirect && startsWithAny(new URL(redirect, self.location.origin).pathname, CLEAR_PAGES)) {
        await caches.delete(PAGES_CACHE);
        return;
    }
    const type = response.headers.get('Content-Type') || '';
    const cacheControl = response.headers.get('Cache-Control') || '';
    if (response.status !== 200 || response.redirected || !type.startsWith('text/html') || cacheControl.includes('no-store')) return;
    if (redirect || response.headers.has('HX-Location') || response.headers.has('HX-Refresh')) return;

    // Without toasts (templates/toasts.html and HX-Trigger): they were for that visit.
    // A whole page gets a mark, for scripts.js to say that it is a saved copy.
    const html = (await response.text())
        .replace(/<div hidden data-toasts="[^"]*"><\/div>/g, '')
        .replace('<body', '<body data-served-from-cache');
    const headers = new Headers(response.headers);
    headers.delete('HX-Trigger');
    headers.set('X-Served-From-Cache', '1');
    const cache = await caches.open(PAGES_CACHE);
    await cache.put(key, new Response(html, { status: 200, headers }));
}


// Push notifications (notifications.tasks.send_notification_push) ----------------------

self.addEventListener('push', (event) => {
    let data = {};
    try {
        data = event.data ? event.data.json() : {};
    } catch (error) {
        data = { title: event.data.text() };
    }
    const shown = self.registration.showNotification(data.title || '{{ site_name|escapejs }}', {
        body: data.body || '',
        tag: data.tag,
        icon: '{{ icon_url }}',
        badge: '{{ badge_url }}',  // Android shows its shape in the status bar
        data: { url: data.url || '/' },
    });
    // The unread count on the app's icon, also while the app is closed (scripts.js keeps it while open)
    let badge = Promise.resolve();
    if (Number.isInteger(data.unread) && 'setAppBadge' in self.navigator) {
        badge = (data.unread ? self.navigator.setAppBadge(data.unread) : self.navigator.clearAppBadge()).catch(() => {});
    }
    event.waitUntil(Promise.all([shown, badge]));
});

// Opens the notification's page in a window of the app, or in a new one
self.addEventListener('notificationclick', (event) => {
    event.notification.close();
    const url = new URL(event.notification.data.url, self.location.origin).href;
    event.waitUntil((async () => {
        const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
        const client = windows.find((c) => new URL(c.url).origin === self.location.origin);
        if (client) {
            await client.focus();
            return client.navigate(url);
        }
        return self.clients.openWindow(url);
    })());
});
