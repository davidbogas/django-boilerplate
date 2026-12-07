FROM nikolaik/python-nodejs:python3.13-nodejs24-slim

ARG BUILD_ENV=dev
ENV BUILD_ENV=${BUILD_ENV}

ENV PYTHONUNBUFFERED=1

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    # Translations dependencies
    gettext \
    # PostgreSQL dependencies
    libpq-dev \
    # Cleaning up unused files
    && apt-get purge -y --auto-remove -o APT::AutoRemove::RecommendsImportant=false \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements/ /requirements/
RUN pip install -r /requirements/${BUILD_ENV}.txt \
    && rm -rf /requirements/

# Copy scripts according to the environment
COPY ./compose/django/entrypoint /entrypoint
RUN sed -i 's/\r$//g' /entrypoint
RUN chmod +x /entrypoint

COPY ./compose/django/${BUILD_ENV}/start /start
RUN sed -i 's/\r$//g' /start
RUN chmod +x /start

COPY ./compose/django/start-celeryworker /start-celeryworker
RUN sed -i 's/\r$//g' /start-celeryworker
RUN chmod +x /start-celeryworker

COPY ./compose/django/start-celerybeat /start-celerybeat
RUN sed -i 's/\r$//g' /start-celerybeat
RUN chmod +x /start-celerybeat

COPY ./compose/django/start-ws /start-ws
RUN sed -i 's/\r$//g' /start-ws
RUN chmod +x /start-ws

# Copy the application code (.dockerignore keeps secrets, uploads and node_modules out)
COPY . /app

WORKDIR /app

# Production: build the minified CSS once here instead of on every start
RUN if [ "$BUILD_ENV" = "prod" ]; then \
        cd app/theme/static_src && npm ci && npm run build && rm -rf node_modules; \
    fi

ENTRYPOINT ["/entrypoint"]