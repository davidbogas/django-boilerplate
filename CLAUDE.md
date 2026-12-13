# Django Boilerplate: context for AI assistants

Starting point for Django web apps (Django 6.1, HTMX, django-cotton, FlyonUI + Tailwind 4, Channels, Celery, Docker). Read README.md for setup; this file covers how the code is organised and the conventions to follow.

## Working rules

- Do not push, and do not run destructive commands (`rm`, `docker rm`, volume removal, `prune`, `git stash`/`reset`, `make clean`, `docker compose down -v`) without asking first and saying what they affect.
- Never print or copy `.env` (secrets) or database dumps.
- Apply requested changes only where asked.
- UI text is in English and goes through `{% translate %}` / `gettext`.
- Every feature that reads or changes data is built for the web and the API at once: its rules in a service, a web view and an API endpoint that both call it, and tests for both (see "API"). It is not done until all of them are.
- The MCP server (see "MCP") is not automatic: offer there only what helps an AI assistant, and ask the developer when in doubt. Read only unless the developer asks for writing. Tell the developer every time you add or change something on it (name, what it does, read or write); `mcp_server/surface.txt` lists it all and a test fails until it is updated.
- The API and the MCP server are independent modules: neither imports the other (a test checks it); what they share lives in `utils/tokens.py` and `users/oidc.py`.

## Running things

Everything runs in Docker (`make up`). Container names start with `PROJECT_NAME` from `.env` (`app` by default). Run commands in the web container:

```bash
docker exec -w /app/app app_web python manage.py test        # whole suite
docker exec -w /app/app app_web python manage.py makemigrations
```

Work from the devcontainer (`.devcontainer/`): it has its own Docker, where `make up` runs the stack, and headless Chromium for checking pages in a real browser: Playwright for Python (`from playwright.sync_api import sync_playwright`) or `chromium --headless`, against http://localhost:8000. Neither is in the app's requirements. Port 8000 is published on every interface of the host (`appPort`), so a phone on the same network can open the dev server (README: no secure context there, so no service worker or push).

The Celery worker does not reload code: after adding or changing a task, `docker restart app_celery app_celery_beat`.

Tests use a locmem cache, an in-memory channel layer, eager Celery and no allauth rate limits (see the `TESTING` block at the end of `config/settings.py`).

The dev `web` container runs the Tailwind watcher, so `app/theme/static/css/dist/styles.css` (committed) is rebuilt when templates change. Commit it together with the templates that need new classes.

## Production

The `prod` profile runs Gunicorn (`web_prod`), Daphne for `/ws/` and the MCP server's `/mcp` (`ws_prod`; nginx sends both there), the Celery worker and beat, and nginx. The minified CSS is built into the image (Dockerfile); `web_prod` runs `collectstatic` and migrations on start. `.dockerignore` keeps `.env`, `.git`, uploads and `node_modules` out of the images: settings come from the environment (`env_file`). nginx (`compose/nginx/conf.d/default.conf`) listens on `127.0.0.1:${NGINX_PORT}` behind the server's reverse proxy; it passes on the proxy's `X-Forwarded-Proto`, re-resolves the app containers (`resolve`, so recreated containers are found) and sets the CSP from a `map` (`'unsafe-eval'` only under `/admin/`, for Unfold's Alpine.js). Django sets the other security headers itself; nginx adds `nosniff` only to the static and media files it serves. `make prod-local` runs this stack at http://localhost:8080 with the dev database (`compose/local-prod.yml` overrides the env); stop the dev services first. Logs go to the console (`LOGGING`, level from `LOG_LEVEL`), so `docker logs` shows errors with DEBUG off. With DEBUG off, errors are also emailed to `ADMINS` (env, comma-separated): those of `django` loggers (500s, suspicious requests) through `LOGGING`'s `mail_admins`, and the worker's (failed tasks) through `mail_admins_on_errors()` in `config/celery.py`, added on Celery's logging signals: a `celery` logger in `LOGGING` would write to the stderr Celery redirects, and the worker's logs would vanish.

`backup_prod` (`postgres:17-alpine`, scripts in `compose/backup/`, mounted rather than built) backs up the database (`pg_dump -Fc`) and both media volumes every day at `BACKUP_TIME` into `backups/daily/<date>/`, keeping `BACKUP_KEEP` days (3); a failed backup removes nothing. Restoring is in the README.

`celery_prod` mounts the static volume read-only: tasks that render `{% static %}` (emails) need the manifest that `collectstatic` writes.

When nginx cannot reach the app it shows `compose/nginx/errors/maintenance.html` (self-contained: inline styles, no Django or `/static/`; it polls `/healthz/` and reloads once the app and its database answer). The server's reverse proxy can use the same file (README). `proxy_connect_timeout` is 5 s so it appears at once.

## Settings and environment

Settings read the environment (and `.env`) with python-decouple; every variable is listed in README.md. Lists such as `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` are comma-separated. `ON_PRODUCTION=True` turns on secure cookies and trusts `X-Forwarded-Proto` (nginx sets it); SSL redirect and HSTS are opt-in. `SITE_URL` is the public URL for links built without a request (Celery).

## Site configuration

`siteconfig.models.SiteConfiguration` (django-solo) holds what staff change in the admin while the site runs: `SiteConfiguration.get_solo()`, cached in Redis (`SOLO_CACHE`; saving updates it; off in tests), `site_config` in templates. Fixed settings (the site's name, keys, servers) stay in `settings.py`. Add a field there for any new switch of this kind.

- Maintenance mode (`siteconfig.middleware.MaintenanceModeMiddleware`): everyone but staff gets `siteconfig/maintenance.html` (503, with the optional message); the admin, signing in and out, `/healthz/` and the PWA's files stay reachable (`EXEMPT`). Staff see a notice in the header. This is for a site that runs; nginx's maintenance page is for one that does not answer.
- Sign-ups open: `AccountAdapter.is_open_for_signup()`; when closed allauth shows its "Sign up closed" page.
- Send emails: `EMAIL_BACKEND` is `siteconfig.mail.SiteEmailBackend`, which sends with `REAL_EMAIL_BACKEND` (the env's `EMAIL_BACKEND`) or only prints them to the console.
- Enable API (`api_enabled`, off by default): off, everything under `/api/` answers 503 (`api.middleware.ApiMiddleware`) and the token pages do not exist; tokens are kept.
- Enable MCP (`mcp_enabled`, off by default): off, `/mcp` answers 503, its token page and metadata do not exist and OAuth offers nothing (no client can register); tokens are kept.

## Viewing the site as another user

django-impersonate (`IMPERSONATE` in settings): superusers only, never as another superuser. The API stays out of it (`URI_EXCLUSIONS`: a session there is the superuser's own), no API or MCP tokens are made or revoked meanwhile, and no program can be authorized with OAuth (`users.oidc.authorization`). The admin's user list has a "View as" column (`CustomUserAdmin.view_as`, superusers only); `/impersonate/stop/` goes back to the page where it started. While it lasts `request.user` is the other user (`request.user.is_impersonate`, `request.impersonator`), the header shows a notice with a link to stop, and `/admin/` stays the superuser's own session. `UserLanguageMiddleware` does not store the browser's language on the user meanwhile; the service worker drops its stored pages on `/impersonate/`. The WebSockets follow the impersonated user too (`ws.middleware.ImpersonateMiddleware`, with the same checks, in `websocket_auth()` in `config/asgi.py`): the page gets that user's live updates, as they would. Everything else acts as the user (e.g. opening the list marks their notifications read). Sessions are listed in the admin (Impersonation logs).

## Static files

With `DEBUG` off, static files use `ManifestStaticFilesStorage`: `collectstatic` adds a content hash to each name, and nginx serves `/static/` as immutable for a year. Always link static files with `{% static %}` / `static()`, never a hard-coded `/static/...` path; a reference to a missing file raises an error (a test runs `collectstatic` with the manifest storage). Development and tests use plain names. The favicon is `static/images/favicon.svg`.

## Uploaded files

Public uploads go to `MEDIA_ROOT` (`public/media/`) and private ones to `PRIVATE_MEDIA_ROOT` (`private/media/`). In development both folders are bind-mounted from the repo (their contents are ignored by git); in production they are the `media_data` and `private_media_data` volumes. Either way they survive rebuilds.

- Images: `utils.images.OptimizedImageField(max_size=..., image_format='WEBP', quality=80, crop=False)` optimizes each new upload on save (files already stored are left alone) with `optimize_image()`: fits the box, or fills and crops it with `crop=True`; never enlarges; applies the EXIF rotation and drops the rest of the metadata (keeps the colour profile); WEBP, AVIF, JPEG or PNG. Big JPEGs are decoded at a reduced scale.
- Size limit: `utils.validators.MaxFileSizeValidator(bytes)` (serializable, for model fields; `MAX_UPLOAD_BYTES` = 50 MB for images). nginx accepts bodies up to 55 MB (`client_max_body_size`).
- `utils.files.delete_files_on_change(Model, 'field', ...)` (call it after the model) removes a file from storage when it is replaced or cleared, or its object deleted, once the transaction commits.
- Private files: `FileField(storage=utils.storage.private_storage)`. They have no URL (`url()` raises); a view checks permissions and returns `serve_private_file(obj.field)`.
- After an invalid ModelForm with an uploaded file, the rejected file is already on the instance: `instance.refresh_from_db(fields=['field'])` before rendering (see `users.views.avatar`).
- `User.avatar`: square 512 px WebP, edited on the account page; `<c-avatar :user="user" size="size-10" />` shows it, or without a photo the name's first letter on a colour of the user's own (`avatar_color` filter in `custom_tags`: by id, or by name when unsaved).
- In development Django serves `/media/` (`config/urls.py`, with `DEBUG`); in production nginx does.

## Dependencies

- `requirements/base.txt` holds everything the app needs to run (pinned, including transitive dependencies); `dev.txt` adds development tools (django-browser-reload, django-silk, ipython, cookiecutter for `tailwind init`); `prod.txt` adds Gunicorn.
- After changing requirements, rebuild the images (`make build`, then `make up`).
- Silk (`settings.SILK`: `DEBUG`, not in tests, and installed) records every request with its SQL queries and timings at `/__silk__/` (staff; not files nor the browser reload stream; bodies over 64 KB not stored; passwords masked). Useful to find N+1 queries: compare a page's query count before and after a change. `python manage.py silk_clear_request_log` empties it.
- Django Ninja (in `base.txt` with pydantic; `ninja` in `INSTALLED_APPS` so the API docs use its bundled Swagger UI, not a CDN).
- Vendored JS in `app/static/js/`: htmx 4.0.2 (`htmx.min.js`) and its WebSocket extension (`hx-ws.js`), from the `htmx.org` npm package's `dist/`; FlyonUI (`flyonui.js`, 2.4.1) and Notyf (`notyf.min.js`), copied from `theme/static_src/node_modules` (the npm packages that also give their CSS). After updating those npm packages, copy the files again: a test compares them. The app's own JS is `scripts.js`.

## Project structure

- `app/config/`: settings, URLs, ASGI/WSGI, Celery app, WebSocket routing.
- `app/home/`: the home page and the installable app (manifest, service worker, offline page, `generate_pwa_icons`).
- `app/users/`: custom `User` model (email as the login field; `username` is generated on save), the account page, the allauth adapter and the email task.
- `app/ws/`: WebSocket consumers (live updates at `/ws/updates/`, `/ws/test/` echo demo on the home page) and `realtime.py`.
- `app/siteconfig/`: the site configuration singleton (maintenance mode, sign-ups, emails).
- `app/notifications/`: notifications (types, `notify()`, list, settings, email and Web Push).
- `app/api/`: the API (Django Ninja, `api.py`), its token page, scopes, auth and errors.
- `app/mcp_server/`: the MCP server (registry, SDK server, ASGI routing), its token page and `surface.txt`. Each app's MCP items are in its own `mcp.py`.
- `app/templates/`: base layout (`base.html`), the app shell (`app/`) and Cotton components (`cotton/`).
- `app/utils/`: shared helpers: htmx responses (`htmx.py`), view decorators, the app's navigation items (`navigation.py`), `safe_url()` and `safe_referer()` (`urls.py`), images, files and storage.
- `app/theme/`: Tailwind sources (`static_src/`) and build (django-tailwind).

## Templates

- Django 6 built-in partials: `{% partialdef name inline %}` and `"template.html#name"` (no extra package).
- Cotton components live in `app/templates/cotton/` and are used as `<c-name>`.
- Form fields: `<c-input :field="form.name" />` gives the label, input (type from the widget, or `type="textarea"`…), errors and help text; the field's attributes (required, maxlength, min…) come from the form and extra ones pass through. Number values are never localized (browsers only accept a dot).
- The site's name is `settings.SITE_NAME`; templates show it with `{% site_name %}` (`custom_tags`), which needs no context.
- Font: Inter (variable, Latin and Latin Extended), self-hosted in `static/fonts/` (OFL licence there), declared in `theme/static_src/src/styles.css` as `--font-sans` and preloaded in `base.html`. No external font services.
- Icons: Iconify via Tailwind classes such as `icon-[solar--home-2-linear]`; the class must appear literally in a template so Tailwind generates it.

## Pages and navigation

The app is a shell (`templates/app/base.html`): header, a scrolling `#app-content` and the navigation: a bottom bar (`#footer`) on phones, a side menu (`#sidebar`, `app/sidebar.html`) from Tailwind's `lg` up, a dashboard layout (CSS grid areas in `css/style.css`; the header then hides the site name, which the side menu shows). Pages swap into `#app-content` with htmx; the shell stays.

Pages of a traditional website (landing, about, pricing…) extend `templates/site/base.html` instead: top bar, sections (`site_content`) and footer, plain links and whole page loads, no transitions or live updates; links to anchors scroll smoothly (`css/style.css`, unless reduced motion is asked). The landing (`home/landing.html`) is what the home URL shows to visitors who are not signed in (`home.views.home`; an htmx request there gets `HX-Redirect`); signed-in users get the app.

htmx 4 inherits no attribute unless it says `:inherited` (e.g. `hx-headers:inherited` on `<body>`); `hx-confirm`, `hx-target`… go on the element that makes the request. Its events have colon names (`htmx:after:settle`, `htmx:config:request`…) and carry `detail.ctx`; listen to them on `document`, where htmx dispatches them when the element that made the request is gone. Error responses (4xx, 5xx) are never swapped (`noSwap` in the `htmx-config` meta of `base.html`).

- A page template extends `app/base.html` and wraps its content in an `app_content` partial with `<c-frame>`:
  `{% block content %}{% partialdef app_content inline %}<c-frame>...</c-frame>{% endpartialdef app_content %}{% endblock content %}`.
- Its view is decorated with `@htmx_view` (`utils.decorators`: `Vary: HX-Request, HX-Target`) and returns `render_page(request, template, context)` (`utils.htmx`): the full page, only `app_content` when htmx targets `#app-content`, or only the `live` partial with `?live=1`. That test is `utils.htmx.is_page_swap(request)` (`page_swap` in templates, used by `<c-frame>` and `allauth/layouts/manage.html`): any other htmx request gets the whole page, without out-of-band parts. `htmx_target_id(request)` reads the id from `HX-Target`, which htmx 4 sends as `tag#id` (`div#app-content`).
- In htmx navigations `<c-frame>` also sends the `<title>` (`templates/title.html`, from the `title` context variable), the header, side menu and footer (out of band) and pending toasts. A view gives `title` and `back_url` for a back arrow with the title in the header; `safe_referer(request, default)` is a safe back URL, `safe_url(request, url, default)` a safe `?next=`.
- Links between pages: `<c-link url="..." direction="left|right">` (direction is the way the page slides; other attributes pass through). A link to the page already shown has no `href` (`aria-current="page"`): it would only load it again. The navigation items and their order (shared by the bottom bar and the side menu) are in `utils/navigation.py` (`NAV_ITEMS`); optional flags per item: `wide_only` (only in the side menu; on phones the page is reached from elsewhere, e.g. the header), `bottom` (at the foot of the side menu, in their order: the first gets `mt-auto`), `staff_only` (only for `is_staff` users, like the header's admin link), `external` (leaves the app, e.g. the admin: a plain `<a href>` with a whole page load, not a `<c-link>`) and `sections` (prefixes of view names whose pages mark the item too, still as a link to its own page: Account is marked on the email, password, notification settings and token pages). The admin and account items are examples of them.
- FlyonUI components in swapped content are set up by `scripts.js` (`HSStaticMethods.autoInit()`, once per swap, on `htmx:after:settle`: before the View Transition captures the new page; `htmx:after:swap` fires once it has finished); `autoInit()` skips elements already set up, so nothing is built twice.
- Page transitions are native View Transitions: `<c-link>` and `<c-redirect>` swap with `transition:true` (htmx's `transitions` config stays off, so in-place updates have none), `data-direction` goes to `<html data-nav-direction>` (`htmx:before:viewTransition` in `scripts.js`) and `css/style.css` slides `#app-content` (header, side menu and footer change in place); on wide screens (`lg`, the side menu layout) it cross-fades instead, whichever the direction. Browsers without View Transitions just swap.
- History is htmx's: it pushes the URL before the swap (`hx-push-url`; so Chrome on Android captures the page for its back gesture). Back/forward ask the server for the page again (`HX-History-Restore-Request`, without `HX-Request`: the whole page) and swap `#app-shell` (`hx-history-elt` in `app/base.html`: header, content, side menu and footer; `display: contents`), so the page always shows fresh data; nothing of the live DOM is kept. `scripts.js` adds what htmx leaves to the page, with the Navigation API: back slides right, no own transition when the browser already animated it (`NavigateEvent.hasUAVisualTransition`), and the scroll of `#app-content` comes back inside the transition. A restored page outside the shell (e.g. the sign in page, the session having expired) or an error loads as a whole page.
- After a successful POST, `navigate(request, url, message=None, direction=..., level=...)`: htmx requests get a `<c-redirect>` (loads the page into `#app-content`, swapped into the hidden `#hx-dummy`) plus a toast; others a redirect plus a Django message. `refuse(message)` rejects an in-place action: 204 and an error toast.
- The shell's height is `--app-height`, measured in `base.html` (`window.innerHeight`; some WebViews get `100dvh` wrong). Zoom is off like in a native app: viewport meta plus `touch-action: pan-x pan-y` on `html` (iOS ignores `user-scalable=no`).
- No `env(safe-area-inset-*)` paddings: no page asks for `viewport-fit=cover`, so they should be 0, but DuckDuckGo's Android browser gives the system bars' heights anyway (54 px top, 24 px bottom), which left gaps above the header and below the bottom bar. If `viewport-fit=cover` is ever added, put them back, minding that DuckDuckGo bug.
- `base.html` puts the CSRF token in `hx-headers:inherited` on `<body>`, so htmx POSTs need no `{% csrf_token %}` (forms that also work without htmx still need it).

## Installable app (PWA)

- `settings.PWA` gives the manifest (`/manifest.json`, `home.views.manifest`, in the request's language). `templates/pwa.html` (`{% pwa_meta %}` in `base.html`) links it, adds the home screen metas and registers the service worker.
- Icons in `static/images/icons/`, written by `python manage.py generate_pwa_icons <square png>` for each size in `PWA['icon_sizes']`: as they are (`any`), maskable (smaller, on the background colour), monochrome (white silhouette, for Android's themed icons) and `apple-touch-icon.png`. The 512 one can be the source of a later run. Files written by the container belong to root: `chown` them as with translations.
- Service worker: `home/templates/home/serviceworker.js`, rendered at `/serviceworker.js`. Its version is a hash of itself, the offline page and the precached files (`home.views.PRECACHE_STATIC`, what `base.html` loads; a test checks it), so changing any of them replaces the old caches.
- Static and media files: stale-while-revalidate (network-first in DEBUG). Pages and htmx partials: network-first, storing whole 200 HTML responses, without their toasts, per URL and htmx target (htmx's history restores are whole pages, stored as such: back and forward work without a connection). Without a connection it answers with the last copy (scripts.js shows a toast: `X-Served-From-Cache`, or `data-served-from-cache` on a whole page) or the offline page (`home/offline.html`: rendered without the request and stored once, so nothing in it may depend on the user).
- Never stored: other methods than GET, `/accounts/`, the admin, the API (`/api/`), the MCP server (`/mcp`), the OAuth provider (`/identity/`, `/.well-known/`), `/__…`, `/ws/`, `?live=1` and responses with `Cache-Control: no-store`: decorate with `@never_cache` a page that must not stay on the device. Stored pages are dropped on the sign in, sign up and sign out pages and when the session expires.
- The PWA's views are exempt from onboarding (`OnboardingMiddleware.EXEMPT`): a redirect would break the service worker.

## Theme

FlyonUI's `light` and `dark` themes (plugin options in `theme/static_src/src/styles.css`). `User.theme` is `system`, `light` or `dark`: `base.html` sets `data-theme` on `<html>` only for light/dark; without it the page follows the device, because the dark theme's `prefers-color-scheme` rule is scoped to `:root:not([data-theme])`. Pages without a user (500.html, signed out) follow the device. The `theme-color` metas (`templates/theme.html`, colours in `settings.THEME_COLORS`: each theme's base-100) colour the browser's bars the same way. On the account page the theme applies at once (`applyTheme()` in `scripts.js`, for selects with `data-theme-select`) and is saved by its form. Use theme colours (`bg-base-100`, `text-base-content`…) rather than fixed ones so both themes work.

## Translations

The interface is in English and ready for more languages; none is added yet.

- Every UI text goes through `{% translate %}` / `{% blocktranslate %}` or `gettext` (`gettext_lazy` at import time: models, forms, settings). JS gets its texts from the templates (e.g. `data-` attributes), not hard-coded.
- Language: `LocaleMiddleware` takes the browser's; `users.middleware.UserLanguageMiddleware` uses `User.language` instead when the user chose one in the account (the select appears with more than one language; a change reloads the page). For users who follow the browser it stores `User.browser_language`; `User.notification_language` is what emails and notifications sent without a request should use (`translation.override(...)`). WebSocket consumers have no language middleware: their texts come out in `LANGUAGE_CODE`.
- Adding a language (e.g. Spanish):
  1. Add `('es', 'Español')` to `LANGUAGES` in `config/settings.py`.
  2. `docker exec -w /app/app app_web python manage.py makemessages -l es --ignore 'theme/static_src/*'`
  3. Translate `app/locale/es/LC_MESSAGES/django.po` (no `fuzzy` entries left: msgfmt skips them).
  4. `docker exec -w /app/app app_web python manage.py compilemessages -l es --ignore 'theme/*'`, and `docker exec app_web chown -R 1000:1000 /app/app/locale` (files written by the container belong to root).
  5. Commit both the `.po` and the `.mo`. Tests fail if a language in `LANGUAGES` has no catalogue, if a catalogue has fuzzy entries or is not compiled.
- After changing texts, repeat steps 2 to 5 for each language.
- To change how Django's or allauth's strings read in a language, list them in `utils/i18n.py` so they land in the app's catalogue, which takes precedence.

## Toasts

Notyf toasts styled by FlyonUI: they need both `notyf/notyf.min.css` and FlyonUI's `flyonui/src/vendor/notyf.css`, imported in `theme/static_src/src/styles.css`. Two ways to show one:

- From a view answering an htmx request: `utils.htmx.add_toast(response, message, level)` adds a `toast` event to `HX-Trigger` (keeping other events; `add_trigger()` adds any event).
- Django messages (`messages.success(request, ...)`): `templates/toasts.html` (included in `base.html`) turns them into toasts on the next page.

Levels are Django's: success and debug/info, warning, error.

## Accounts (django-allauth)

- Email-only accounts, one email per account (`ACCOUNT_CHANGE_EMAIL`: change instead of add). Verification from `ACCOUNT_EMAIL_VERIFICATION` (env, default `optional`).
- Entrance pages (sign in, sign up, password reset…) are a card outside the app shell (`templates/allauth/layouts/entrance.html`); link to them with a plain `<a>`, not `<c-link>`. Management pages (email, password) render inside the shell with a back arrow to the account page (`users:account`): `allauth/layouts/manage.html`, or `manage_partial.html` for htmx. Their forms are sent with htmx (`allauth/elements/form__manage.html`). allauth's elements are restyled with FlyonUI in `templates/allauth/elements/`; `{{ field|add_class:'input' }}` adds classes to a form field.
- Signing up has two steps: after email and password, `users.middleware.OnboardingMiddleware` sends every app page to the welcome step (`users:welcome`: name and photo, entrance layout) until the user gives a name, then on to where they were going (`?next=`). The adapter marks new users (`ONBOARDING_SESSION_KEY` in the session). Views still reachable meanwhile are listed in `OnboardingMiddleware.EXEMPT` (by the start of their name); add any new one that must be. `User.display_name` is the name, or the start of the email.
- The account page (`users:account`) edits the photo and the name in place (htmx) and links to the email and password pages; it refreshes the header's user menu out of band.
- `utils.middleware.HtmxLoginRedirectMiddleware`: an htmx request that `login_required` sends to the login page gets `HX-Redirect` (a whole page load), not the login page inside `#app-content`.
- Deleting the account (`users:delete`, linked from the account page, not while impersonating): with the password, `users.services.delete_account()` anonymizes the `User` row (`deleted_at`, "Deleted user", unusable password, inactive) so what others keep still points to it, and removes what is only theirs (tokens, OAuth programs, email addresses, groups, photo). Other apps hook in from their `AppConfig.ready()` with `register_account_hooks(blockers=..., cleanup=...)`: `blockers(user)` returns texts of what must be settled first (the page lists them instead of the form), `cleanup(user)` runs in the same transaction (e.g. `notifications.services.forget_user`). The admin and the API's `DELETE /users/{id}` anonymize too (`delete_user()`); the last superuser cannot be deleted; `notify()` skips inactive accounts. Not in the API for the user's own account: like email and password changes, it stays on the site.
- `users/adapter.py`: silences messages that say nothing new (`SILENCED_MESSAGES`, e.g. "signed in"; "confirmation sent" right after signing up, which the welcome step says), renders emails during the request (links with the request's domain, scheme from `SITE_URL`) and sends them with the `users.tasks.send_email` Celery task, which retries on errors.
- Account emails: HTML in `templates/account/email/*_message.html` (extending `base.html`; `_button.html` and `_code.html` includes; `base_notification.html` for security notices), plain text from allauth. With `DEBUG`, staff can preview them all at `/__emails__/`. In development they are printed in the `celery` container's logs.

## Confirmation

Every `hx-confirm` opens the global modal (`templates/confirm_modal.html`, in `base.html`) instead of the browser's dialog. Optional attributes on the element: `data-confirm-title`, `data-confirm-label` (accept button), `data-confirm-danger` (red button) and `data-confirm-remember="<name>"`, which offers "Don't show this again" and, when ticked, sends `<name>=1` with the request so the view can stop asking (e.g. save it on the user). From JS: `confirmDialog({message, title, confirmLabel, danger})` resolves to true or false.

## API

Django Ninja at `/api/v1/` (`api/api.py`), OpenAPI docs at `/api/v1/docs` and the schema at `/api/v1/openapi.json` (signed-in users; Swagger UI from static files). Off until the site configuration turns it on. Each app keeps its endpoints in its own `api.py` (a `router`, added in `api/api.py`) and its rules in `services.py`.

- Services: what can be done with the app's data lives in functions in `<app>/services.py` (`users.services.update_account()`, `create_user()`, `notifications.services.mark_read()`…), called by the web views and the API endpoints alike, and by the shell or Celery. A service validates what it is given and raises `ValidationError` by field (`{'name': [...]}`; `utils.models.validate_fields(instance, fields)` runs the model's own checks on the fields it changes) or `PermissionDenied`. Views keep their forms to render and parse input, and pass a service's errors back to the form (`users.views.save_with()`: each under its field, or above the form when the form has no such field); endpoints get them as 422 and 403. Never put a rule only in a view, a form or an endpoint.
- Who calls: a personal API token (`Authorization: Bearer tok_…`), or the browser's session with Django's CSRF check (a frontend on the same site). Tokens are the site's one kind (see "Tokens and OAuth"), for `/api/` only: made and revoked by each user on the account page (`api_tokens:list`, `/account/api-tokens/`, `api.services`): a name, an expiry (30 days by default, or never, with a warning) and scopes; the key is shown once (`@never_cache`, not recorded by Silk). The API is not offered over OAuth (its surface has `oauth=False`).
- Scopes (`api/scopes.py`): each app registers its resources, `register(Resource(key, label, description, actions, permissions))`; the scopes are `<key>:<action>`, the actions Django's `view`, `add`, `change`, `delete`. A resource about other people's objects names the Django permission each action needs (`users` → `users.view_user`…), the ones the admin uses; one about the user's own data (`me`, `notifications`) needs none. A request needs both the user's permission and, with a token, the token's scope: a token never does more than its user, and taking a permission away takes it from their tokens. The token form offers what the user can grant ("Read only", "Everything I can do", or chosen ones).
- Every endpoint declares its scope: `@router.get('/things', response=list[ThingOut], auth=requires(THINGS, 'view'))` (`api.auth.requires`). One that forgets is closed to everyone, and a test fails (`api.tests.EndpointsTests`), as it does for a registered resource without endpoints. The scope is written into the OpenAPI schema (security and the first line of the description).
- Conventions: paths without a trailing slash; collections paginated with `@paginate` (`?limit=` up to 200, default 50, `?offset=`; `{"items": [...], "count": n}`); `PATCH` changes only the fields sent (`payload.dict(exclude_unset=True)`); `POST` that creates answers 201, `DELETE` 204; another user's object is 404 (query within what the user may see, e.g. `request.user.notifications`); URLs in responses are absolute (`request.build_absolute_uri`). Schemas are `ninja.Schema` classes next to the endpoints; model choices can be their types (`User.Theme`).
- Errors (`api/errors.py`) are always `{"detail": "...", "code": "...", "errors": {field: [messages]}}` (`errors` only for 422): `not_authenticated` 401, `permission_denied` 403, `not_found` 404, `method_not_allowed` 405, `invalid` 422, `throttled` 429, `maintenance` and `api_disabled` 503 (not logged as errors: Django logs every 5xx, which emails `ADMINS`), `server_error` 500 (logged and emailed like Django's). Raise ordinary exceptions (`ValidationError`, `PermissionDenied`, `Http404`) or `api.errors.ApiError(status, code, detail)`.
- Around it: maintenance mode lets only staff in (503 for the rest, checked after authenticating); a token's requests use the user's own language when they chose one (else `Accept-Language`); the onboarding step does not apply; `API_RATE_LIMIT` (settings, `'600/m'` per user; off in tests) answers 429.
- Tests: `api.testing.ApiTestCase` turns the API on, makes tokens (`self.token(user, 'things:view')`) and calls it (`self.call('get', '/things', key, data)`). Each app tests its endpoints in `test_api.py`: what they do, and the permissions (scope missing, user permission missing, other people's objects).
- Adding a feature, e.g. `things`: the model; `things/services.py` with the rules; the page (view, form, template) calling the services; `things/api.py` with `THINGS = register(Resource(...))`, schemas and endpoints with `auth=requires(...)`, added to `api/api.py`; tests for both. Leave out of the API only what makes no sense outside a browser (e.g. this device's push subscription), and say so.
- `me` and `users` (`users/api.py`): the user's own account (name, theme, language, photo); everyone's for those with the user permissions, as in the admin: only superusers give staff or superuser status, change or delete superusers; nobody deletes or deactivates themselves. Creating a user (not a sign-up: sign-ups stay on the site) with a password lets them sign in with it; without one they get an invitation email (`account/email/invitation_*`, allauth's password reset link) to choose theirs, which confirms their address and sends them to the welcome step (`users.signals`). Email and password changes stay on the site (allauth). Notifications: `notifications/api.py`.

## Tokens and OAuth

The API and the MCP server use one kind of token and one way to send it (`Authorization: Bearer …`), each with its own scopes, page and switch. The base they share knows neither of them:

- The site is an OAuth 2.1 provider (allauth's `allauth.idp.oidc`, settings in the "OAuth" block): authorization code with PKCE, refresh tokens, metadata at `/.well-known/oauth-authorization-server` (and `openid-configuration`), dynamic client registration open to any program (`/identity/o/api/clients`, closed while no surface takes programs; the device grant is refused) and Client ID Metadata Documents from `IDP_OIDC_CIMD_ALLOWED_HOSTS` only (the site fetches that URL). No device flow (RFC 8628): its endpoints answer 404 (`users.oidc.not_offered`) and the metadata leaves it out, because its confirmation page grants what the program asks without showing the scopes or the warning about self-registered programs. Access tokens last 1 h, refresh tokens 90 days; `users.tasks.clean_oauth` (beat, daily) removes expired tokens and registered programs unused for 30 days. Consent and error pages: `templates/idp/oidc/`. The admin shows clients and tokens (read only).
- `users/oidc.py` (`OIDCAdapter`): the scopes offered, and the resources (RFC 8707) a token may be for, come from the surfaces; no authorization while impersonating. Its machine views (JSON for programs) skip maintenance and onboarding (`MACHINE_VIEWS`; Django views of that kind take `@machine_view` from `utils.decorators`).
- `utils/tokens.py`: a surface is something tokens are for, registered by its app in `AppConfig.ready()`: `register_surface(Surface(key, label, path, scopes=callable, oauth=bool, enabled=callable, default_scopes=callable))`. Every token is an allauth `Token` for one surface, and works only there: a personal one by its client (so it survives a new `SITE_URL`), a program's by the resources (`data['resources']`) it was granted. `find_token()` also applies allauth's `is_valid()`: a program's tokens die when the user changes their password (personal ones stay, like API keys). Personal tokens (`tok_…`, only the hash stored, a name and the last use in `data`) belong to an internal client per surface (`personal-<key>`): `create_personal_token()`, `find_token(key, surface)`, `touch()`, `personal_tokens()`, `revoke_personal_token()`; programs connected with OAuth: `connected_apps()`, `disconnect()`.
- A new surface: register it, check its tokens with `find_token(key, surface)`, give it its page; with `oauth=True` OAuth offers it.

## MCP

`/mcp` is a Model Context Protocol server (official `mcp` SDK, Streamable HTTP, stateless, JSON answers) for AI assistants: chats like claude.ai or ChatGPT, editors, and local agents with open-weight models. Every client connects the same way. It runs beside Django in the ASGI app (`mcp_server.asgi.with_mcp()` in `config/asgi.py`; Django never sees `/mcp`, so its router checks the Host against `ALLOWED_HOSTS` and a browser's Origin itself, and `registry.in_django()` runs database work between `close_old_connections()`).

- Who calls: a token for the `mcp` surface (see "Tokens and OAuth"): a program connected with OAuth (the user adds the URL to the client and allows it on the consent page) or a personal MCP token (`mcp_tokens:list`, `/account/mcp-tokens/`, which also lists the connected apps and disconnects them). Clients find out how with the 401's `WWW-Authenticate`, pointing to `/.well-known/oauth-protected-resource/mcp` (RFC 9728, `mcp_server.views.protected_resource`).
- Scopes: only `mcp:read` and `mcp:write` (which includes read), for the whole server. The user's Django permissions still decide what each item may touch, so a token never does more than its user.
- What it offers lives in each app's `mcp.py` (loaded on start), as plain functions that take the user first and call the app's services, never the ORM rules directly:
  - `@tool(...)` (`mcp_server.registry`): an action the model decides to call (list, search, change). E.g. `notifications.mcp.list_notifications`.
  - `@resource('app://...', ...)`: data the user or the client attaches as context, by URI (templates allowed). E.g. `users://me`, `users://{user_id}`.
  - `@prompt(...)`: a ready-made request the user picks, like a command. E.g. `summarize_notifications`.
  - Options: `access='read'` (default) or `'write'` (tools only; `destructive=False` when nothing is lost) and `permission='app.codename'` (as the admin's; `None` for the user's own data). Types and pydantic models in the signature become the JSON schema; `Annotated[..., Field(description=...)]` describes arguments.
- The wrapper (`registry.call`) checks the token's scope, the permission, the active user, maintenance mode (staff only) and `MCP_RATE_LIMIT` (settings, per user), runs in the user's language, and returns `ValidationError`, `PermissionDenied` and not found as errors the model can read. Lists show only what the token and user may use. A read-only item cannot write to the database (it raises): writing must be declared.
- Writing is the developer's decision: an item is `access='read'` unless they asked for writing. Example of a declared one: `mark_notifications_read`.
- For an agent, and for small local models: few items with clear names and descriptions written for the model (when to use it, what it returns), narrow arguments with limits, compact answers, paginated lists (`limit`, `offset`, `count`), absolute URLs (`SITE_URL`). Not everything in the API belongs here: only what an assistant needs.
- `mcp_server/surface.txt` lists every item (kind, name, access, permission). A test compares it with the registry; update it only after telling the developer what changed.
- Tests: `mcp_server.testing.McpTestCase` turns it on, makes tokens (`self.token(user, write=False)`) and talks to the real server in-process with the SDK's client (`self.session(key, lambda client: client.call_tool(...))`) or raw (`self.post(body, key)`). Test each item: what it does, read only tokens, permissions, other people's data (the examples' tests are in `mcp_server/tests.py`).

## Error pages

`templates/404.html`, `403.html`, `403_csrf.html` and `500.html` extend `error.html`. `500.html` is rendered without context (no request or user), so nothing in `error.html` or `base.html` may require it, nor query the database. htmx does not swap error responses (`noSwap`): a page navigation into `#app-content` that fails is loaded again as a whole page (`htmx:response:error` in `static/js/scripts.js`), to show the error page.

## Live updates

Pages of a signed-in user keep a WebSocket open (`/ws/updates/`, `ws.consumers.UpdatesConsumer`, group `user_<id>`; `data-live-url` on `<body>` in `templates/app/base.html`). scripts.js reconnects with a growing delay and gives up after `LIVE_MAX_ATTEMPTS` (about 4 minutes), so a page left open (a forgotten window, a headless browser) stops knocking on a server that is gone or on another project's at the same address; focus, the tab shown again or coming back online try again.

- `ws.realtime.push_to_users(user_ids, data)` sends JSON to every open page of the users once the transaction commits (best effort: errors are logged, the request goes on). scripts.js dispatches it as a `live:<type>` DOM event (`live:notification`, `live:unread` for the bell's count, `live:refresh`).
- A region that must stay up to date is the page's `live` partial, wrapped in `<c-live>`: `{% partialdef live inline %}<c-live topics="account">…</c-live>{% endpartialdef live %}`. It reloads itself with `?live=1` (`render_page` renders only that partial). One per page; `topics` are space-separated, `*` for any.
- `refresh_live(user_ids, topic)` refreshes the users' regions that follow the topic. `refresh_on_change(Model, topic, users=lambda obj: [...])`, called after the model like `delete_files_on_change`, does it after every save or delete, from views, the admin or the shell. Many-to-many changes need their own `m2m_changed` receiver. Example: `User` → `account`, the home page's card.
- Every region refreshes after a reconnection and when the browser comes back online (pages back from the history come fresh from the server). The service worker never stores `?live=1`.
- The echo demo on the home page (`/ws/test/`, htmx's `hx-ws` extension: `hx-ws:connect`, `hx-ws:send`) is separate. It gives up likewise (`"ws": {"reconnectMaxAttempts": 10}` in the `htmx-config` meta, about 4 minutes; its `hx-trigger` reconnects on focus or coming back online). hx-ws swaps what arrives into the connecting element unless it is out of band: the consumer marks its HTML `hx-swap-oob`.

## Notifications

`notifications.services.notify(kind, recipients, actor=None, channels=None, **context)` is the only way to send one. It stores a `Notification` per recipient (not the actor), written in the recipient's language (`notification_language`), and once the transaction commits updates their open pages (the bell's count and a toast, over the live updates WebSocket) and queues the email and push (Celery).

- Types are registered in `notifications/types.py` (`NotificationType`: `key`, `label`, `description`, `render(recipient, actor, **context) -> Content(title, body, url)`, default `email`/`push`, `configurable`). `render()` runs in the recipient's language: `gettext`, not `gettext_lazy`. `url` is a page of the app. Only `test` exists: superusers send it to themselves from the settings, to check push.
- Users switch email and push per type and channel in the notification settings (`NotificationSetting`, else the type's default). `channels={'push'}` replaces their choice.
- Bell in the header (`bell` partial, `unread_notifications` from the context processor; a view that marks them read passes `0`). Mark them read with `services.mark_read(user, notifications=None)` (a queryset, or all): the user's other open pages get the new count (`unread`). The installed app's icon shows the same count (Badging API: desktop Chrome/Edge, iOS 16.4+ home screen, macOS Safari web apps; a dot at most on Android): `syncAppBadge()` in `scripts.js` reads the bell on every page and update, pages with `data-signed-out` on `<body>` (nobody signed in) clear it, and the service worker sets it from the push's `unread`, so it changes with the app closed. The list (`notifications:list`) marks them read on opening and refreshes live (topic `notifications`). The account page links to the settings.
- Emails: `notifications/email/notification.html` (extends the account emails' `base.html`, its own `footer` block), links built with `SITE_URL`.
- Web Push: VAPID keys from the env (`generate_vapid_keys`; without them push is off and its UI hidden). One `PushSubscription` per device; the push task forgets those the push service rejects (404/410). The service worker shows the notification (badge: the monochrome icon) and a click opens its page. `<c-push-prompt />` invites to turn it on with one click while the browser has not been asked (now on the list page); the settings page turns it on or off for this device.

## Redis, Celery and Channels

- One Redis server (`REDIS_URL`), one database per use: Celery broker 0, cache 1, Channels 2. The cache has its own database because `cache.clear()` empties it whole.
- Periodic tasks are declared in code in `CELERY_BEAT_SCHEDULE` (settings, local time) and run by the `celery_beat` container with Celery's default scheduler (state file in `/tmp`). There is no database scheduler: django-celery-beat does not support Django 6.1.
- Task results are not stored (`CELERY_TASK_IGNORE_RESULT`); a task that needs its result sets `ignore_result=False`.
- The Redis channel layer uses `socket_timeout=15` on purpose: redis-py 8 defaults to 5 s, the same time channels_redis blocks waiting for messages, which dropped idle WebSockets.
- Start scripts (`compose/django/`) `exec` the server or worker, so it gets the container's stop signal and shuts down cleanly. They are copied into the image: rebuild after changing them.
