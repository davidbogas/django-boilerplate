# Django Boilerplate

My personal and very opinionated Django boilerplate for quickly starting projects. It features:

- [Django 6.1](https://www.djangoproject.com/), with built-in template partials
- [Django Unfold Admin Panel](https://github.com/unfoldadmin/django-unfold)
- [Django Simple History](https://github.com/jazzband/django-simple-history)
- [Django Browser Reload](https://github.com/adamchainz/django-browser-reload)
- [django-silk](https://github.com/jazzband/django-silk) in development: requests, SQL queries and timings
- [Django Tailwind](https://github.com/timonweb/django-tailwind) (with [FlyonUI](https://github.com/themeselection/flyonui))
- [Django Cotton](https://github.com/wrabit/django-cotton)
- [htmx 4](https://four.htmx.org/) with [Django HTMX](https://github.com/adamchainz/django-htmx): pages swap inside an app shell, with native View Transitions; back and forward bring them fresh from the server
- [django-allauth](https://allauth.org/): email-only accounts, emails sent with Celery
- Image uploads shrunk and compressed on save (Pillow), private files served by permission-checking views
- [Celery](https://github.com/celery/celery) with [Redis](https://redis.io/) for background tasks (periodic tasks in `CELERY_BEAT_SCHEDULE`)
- [Django Channels](https://channels.readthedocs.io/) for WebSockets: pages refresh the regions that a change affects, live
- Site configuration in the admin ([django-solo](https://github.com/lazybird/django-solo)): maintenance mode, sign-ups open or closed, emails sent or only logged, API on or off
- REST API ([Django Ninja](https://django-ninja.dev/)) at `/api/v1/`, with OpenAPI docs at `/api/v1/docs`: personal tokens made on the account page, each with its own permissions (never more than its user's), and endpoints that share their rules with the web views. Off until the site configuration turns it on
- MCP server at `/mcp` ([official SDK](https://github.com/modelcontextprotocol/python-sdk)), so AI assistants (Claude, ChatGPT, Cursor, local agents with open-weight models…) can read the user's data, and change it only where the developer allowed it: they connect with "Sign in and allow" (OAuth 2.1, the site as provider through allauth) or a personal MCP token. Independent of the API, with the same kind of token. Off until the site configuration turns it on
- Superusers can view the site as another user ([django-impersonate](https://code.netlandish.com/~petersanchez/django-impersonate)), from the admin's user list; every session is logged
- Notifications: in-app list with a live bell, email and Web Push, per-user settings
- Installable app (PWA): manifest, icons made from one PNG, and a service worker that keeps the pages seen for when there is no connection
- [PostgreSQL](https://www.postgresql.org/) database
- Full Docker development environment with devcontainer support

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/)
- [VSCode](https://code.visualstudio.com/) or [Cursor](https://cursor.sh/) with [Dev Containers extension](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers) (recommended)

## Quick Start

### 1. Clone the repository

```bash
git clone git@github.com:davidbogas/django-boilerplate.git
cd django-boilerplate
```

### 2. Setup environment variables

Copy the example environment file and customize it:

```bash
cp .env.example .env
```

Edit the `.env` file and adjust the variables as needed for your environment (see [Environment variables](#environment-variables)).

### 3. Development with VSCode/Cursor (Recommended)

1. Open the project in VSCode or Cursor
2. When prompted, click "Reopen in Container" or use `Ctrl+Shift+P` → "Dev Containers: Reopen in Container"
3. The editor will automatically build and start the development environment
4. The devcontainer runs its own Docker (`make up` inside it) and has headless Chromium (`chromium`, and [Playwright](https://playwright.dev/python/) for Python) to check pages in a real browser

### 4. Development with Make commands

Use the included Makefile for easy development:

```bash
# Start all services
make up

# Apply migrations
make migrate

# Create a superuser
make createsuperuser

# Run tests
make test

# Open Django shell
make shell

# View all available commands
make help
```

### 5. Access the application

- **Django app**: http://localhost:8000
- **Admin panel**: http://localhost:8000/admin
- **Email previews** (staff, `DEBUG` only): http://localhost:8000/__emails__/
- **Requests and SQL queries** ([silk](https://github.com/jazzband/django-silk), staff, `DEBUG` only): http://localhost:8000/__silk__/

### 6. Open it on a phone

The devcontainer publishes port 8000 on every interface of your computer (`appPort` in `.devcontainer/devcontainer.json`, like `runserver 0.0.0.0`), so a phone on the same network opens `http://<your computer's IP>:8000`. Find that IP with `ipconfig getifaddr en0` (macOS), `hostname -I` (Linux) or `ipconfig` (Windows: the IPv4 address of the Wi-Fi or Ethernet adapter). The first time, the computer's firewall may ask to allow Docker.

- It needs `ALLOWED_HOSTS='*'` (the default in `.env.example`); signing in and forms work without changing `CSRF_TRUSTED_ORIGINS`.
- Over plain `http://` with an IP the browser has no secure context: no service worker (offline pages, installing the app) and no push notifications. Everything else works: pages, transitions, live updates.
- Anyone on the network can open it while the devcontainer runs, with `DEBUG` on. Changing `appPort` takes a "Rebuild Container"; the database survives it (its volume is in the devcontainer's Docker).

## Development Commands

The project includes a Makefile with useful commands:

| Command | Description |
|---------|-------------|
| `make up` | Start all services |
| `make down` | Stop all services |
| `make build` | Build containers |
| `make restart` | Restart services |
| `make shell` | Open Django shell |
| `make bash` | Open bash in web container |
| `make makemigrations` | Create new migrations |
| `make migrate` | Apply migrations |
| `make createsuperuser` | Create Django superuser |
| `make test` | Run all tests |
| `make logs` | Show logs for all services |
| `make rebuild` | Rebuild the images (e.g. after changing requirements) and recreate the containers, keeping the data |
| `make backup` | Dump the database to `backups/` (production makes its own every day: see Backups) |
| `make prod-local` / `make prod-local-down` | Run the production stack at http://localhost:8080 with the dev database (stop the dev services first) |
| `make clean` | Remove the containers **and the volumes** (deletes the database); asks for confirmation |

## Environment variables

| Variable | Notes |
|----------|-------|
| `PROJECT_NAME` | Prefix for container and volume names |
| `SECRET_KEY`, `DEBUG` | |
| `ON_PRODUCTION` | `True` enables secure cookies and trusts `X-Forwarded-Proto` from the proxy |
| `ALLOWED_HOSTS` | Comma-separated |
| `SITE_URL` | Public URL: links built outside a request (emails, push), and the default trusted origin for CSRF |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated, e.g. `https://example.com`; defaults to `SITE_URL` |
| `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS`, `SECURE_HSTS_INCLUDE_SUBDOMAINS` | Production only, off by default (the proxy usually redirects to HTTPS). Enable HSTS only once HTTPS works everywhere |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | Database |
| `NGINX_PORT` | Production: local port of the stack's nginx (bound to 127.0.0.1, default 8080), for the server's reverse proxy |
| `BACKUP_TIME`, `BACKUP_TZ`, `BACKUP_KEEP`, `BACKUP_DIR` | Production backups: time of day (default `03:00`) in that time zone (default `Europe/Madrid`), how many days to keep (default 3) and the server folder they go to (default `./backups`) |
| `LOG_LEVEL` | Default `INFO` |
| `REDIS_URL` | Default `redis://redis:6379` (the Compose service). Celery uses database 0, the cache 1 and Channels 2 |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Default to database 0 of `REDIS_URL` |
| `ACCOUNT_EMAIL_VERIFICATION` | `none`, `optional` (default) or `mandatory` (no sign in until the address is confirmed) |
| `EMAIL_BACKEND` | Default: the console (emails appear in the `celery` container's logs). `django.core.mail.backends.smtp.EmailBackend` to send them. "Send emails" in the site configuration (admin) can stop sending them without a deploy |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | SMTP server (port 587 by default) |
| `EMAIL_USE_TLS`, `EMAIL_USE_SSL`, `EMAIL_TIMEOUT` | STARTTLS (default, port 587) or implicit TLS (port 465, with `EMAIL_USE_TLS=False`); timeout 10 s |
| `ADMINS` | Comma-separated addresses that get an email for each server error (500s, failed Celery tasks) with the traceback, when `DEBUG` is off. Sent from `SERVER_EMAIL`, so `EMAIL_BACKEND` must send real emails |
| `DEFAULT_FROM_EMAIL`, `SERVER_EMAIL` | Sender of the emails; default `SITE_NAME <noreply@localhost>` |
| `IDP_OIDC_PRIVATE_KEY` | RSA key that signs the OAuth provider's tokens (MCP connections). Make it with `openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048` and put it on one line with `\n` for the line breaks. Unset, each process makes its own on start: fine in development, set it in production |
| `IDP_OIDC_CIMD_ALLOWED_HOSTS` | Comma-separated hosts whose programs may identify themselves with a URL (OAuth Client ID Metadata Documents); default `claude.ai,claude.com`. Any other program registers itself (dynamic registration) |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | Web Push; off while the keys are empty. Make them with `docker exec -w /app/app app_web python manage.py generate_vapid_keys` and keep the private one secret. The subject is a `mailto:` or `https:` contact for the push services |

## App name and icons

The name is `SITE_NAME` in `app/config/settings.py`, and the installable app's details (description, colours, categories…) are in `PWA` there. The icon is `app/static/images/favicon.svg`; for the other icons, export it as a square PNG of at least 512 px into `app/` and run:

```bash
docker exec -w /app/app app_web python manage.py generate_pwa_icons logo.png
docker exec app_web chown -R 1000:1000 /app/app/static/images/icons
```

It writes the icons for browsers and home screens (Android's maskable and themed ones, and Apple's) to `app/static/images/icons/`. The maintenance page (`compose/nginx/errors/maintenance.html`) has its own copy of the name and logo.

## Production Deployment

### 1. Build production containers

```bash
docker compose --profile prod build
```

### 2. Start production services

```bash
docker compose --profile prod up -d
```

The images do not contain `.env`: Compose passes it to the containers as environment variables. The CSS is built when the image is built, and `web_prod` collects the static files and applies migrations on start.

nginx listens only on `127.0.0.1:${NGINX_PORT}` (default 8080): put the server's reverse proxy in front of it, terminating TLS and forwarding `X-Forwarded-Proto`, which nginx passes on to Django. nginx re-resolves the app containers' names, so `docker compose up -d --build` does not need an nginx restart.

### MCP server

Turn it on in the site configuration (admin, "Enable MCP"). Its address is `SITE_URL` + `mcp` (e.g. `https://example.com/mcp`). nginx sends `/mcp` to the ASGI server (`ws_prod`, Daphne), like the WebSockets; set `IDP_OIDC_PRIVATE_KEY`, so the provider's signing key (published at `/.well-known/jwks.json`) is the same in every process and after restarts.

To connect an assistant:

- **With "Sign in and allow" (OAuth)**: add the server's URL as a custom connector or remote MCP server in the client (claude.ai, ChatGPT, Claude Code, Cursor…). The client registers itself, opens the site's consent page, where the user chooses read only or read and write, and gets its own token. The user sees and disconnects these apps on "AI assistants (MCP)" in their account.
- **With a personal MCP token**, for clients without OAuth (scripts, local agents): make one on that same page and send it as `Authorization: Bearer tok_…`. For Claude Code, the page shows the command, e.g. `claude mcp add --transport http app https://example.com/mcp --header "Authorization: Bearer tok_…"`.

### Maintenance page

When the app cannot be reached, nginx shows `compose/nginx/errors/maintenance.html` (on 502/503/504) instead of its generic error. The page is self-contained (inline styles and logo, no Django or `/static/`) and reloads by itself once `/healthz/` answers: a Django view that also checks the database. Django's own error pages (404, 500…) are not replaced, because `proxy_intercept_errors` stays off. Change "App Name" in the page for your project.

The stack's nginx already uses it while Gunicorn is down. For when the whole stack is down, add it to the server's reverse proxy too, in this site's `server` block only:

```nginx
error_page 502 503 504 /app-maintenance.html;
location = /app-maintenance.html {
    alias /path/to/project/compose/nginx/errors/maintenance.html;
    internal;
}
```

### Backups

The `backup_prod` service (`compose/backup/`) backs up the database and the uploaded files (public and private) every day at `BACKUP_TIME`, into `backups/daily/<date>/` on the server: `database.dump` (`pg_dump`, custom format) and `media.tar.gz`. It keeps the last `BACKUP_KEEP` days (3) and removes older ones only after a backup succeeds. The files belong to root and only root can read them. Copy them to another machine as well: a backup that lives only on the same server is lost with it.

```bash
docker logs app_backup_prod                                   # when they ran, and errors
docker compose --profile prod exec backup_prod sh /backup/backup   # one now (replaces today's)
```

To restore one (`2026-12-08` here), stop the app, then load the database and the files:

```bash
docker compose --profile prod stop web_prod ws_prod celery_prod celery_beat_prod
docker compose --profile prod exec backup_prod sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore --clean --if-exists --no-owner -h "${POSTGRES_HOST:-postgres}" -U "$POSTGRES_USER" -d "$POSTGRES_DB" /backups/daily/2026-12-08/database.dump'
docker run --rm -v app_media_data:/media/public -v app_private_media_data:/media/private -v "$PWD/backups:/backups:ro" alpine \
    sh -c 'rm -rf /media/public/* /media/private/* && tar -xzf /backups/daily/2026-12-08/media.tar.gz -C /media'
docker compose --profile prod up -d
```

The volumes are named after `PROJECT_NAME` (`app_` here).

To try the production stack on your machine first, run `make prod-local` (http://localhost:8080, with the development database).

## Project Structure

```
├── app/                   # Django application
│   ├── config/            # Django settings and configuration
│   ├── home/              # Home page, installable app (manifest, service worker, offline page)
│   ├── users/             # Custom user model, account page, allauth adapter
│   ├── siteconfig/        # Site configuration (admin): maintenance mode, sign-ups, emails
│   ├── notifications/     # Notifications: list, settings, email and Web Push
│   ├── api/               # REST API (Django Ninja): tokens, scopes, errors
│   ├── mcp_server/        # MCP server for AI assistants: registry, tokens page
│   ├── utils/             # Shared helpers (htmx responses, navigation…)
│   ├── ws/                # WebSocket consumers
│   ├── templates/         # Base layout, app shell, Cotton components, allauth overrides
│   ├── theme/             # Tailwind CSS theme
│   └── static/            # Static files
├── compose/               # Docker configuration
├── requirements/          # Python dependencies
├── .devcontainer/         # VSCode devcontainer configuration
├── docker-compose.yml     # Docker compose configuration
├── Makefile               # Development commands
├── README.md              # This file
├── CLAUDE.md              # Architecture and conventions (for AI assistants and contributors)
└── .env.example           # Environment variables example
```

