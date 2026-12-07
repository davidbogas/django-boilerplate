# Django Development with Docker Compose
# Usage: make <command>

# Variables
COMPOSE = docker compose --profile dev
EXEC = $(COMPOSE) exec web
DJANGO = $(EXEC) bash -c "cd /app/app && python manage.py

.PHONY: help build up down restart shell bash logs logs-web makemigrations migrate createsuperuser collectstatic test clean rebuild backup prod-local prod-local-down ps exec-web exec-postgres

# Default target
help:
	@echo "Available commands:"
	@echo "  build          - Build all containers (with --no-cache)"
	@echo "  up             - Start all services"
	@echo "  down           - Stop all services"
	@echo "  restart        - Restart all services"
	@echo "  shell          - Open Django shell"
	@echo "  bash           - Open bash in web container"
	@echo "  logs           - Show logs for all services"
	@echo "  logs-web       - Show logs for web service only"
	@echo "  makemigrations - Create new migrations"
	@echo "  migrate        - Apply migrations"
	@echo "  createsuperuser- Create Django superuser"
	@echo "  collectstatic  - Collect static files"
	@echo "  test           - Run all tests"
	@echo "  rebuild        - Rebuild images and recreate containers (keeps the data)"
	@echo "  backup         - Dump the database to backups/"
	@echo "  clean          - Remove containers AND volumes: deletes the database (asks first)"
	@echo "  prod-local     - Build and run the production stack at http://localhost:8080 (stop dev first)"
	@echo "  prod-local-down- Stop the local production stack"

# Docker commands
build:
	$(COMPOSE) build --no-cache

up:
	$(COMPOSE) up

down:
	$(COMPOSE) down

restart:
	$(COMPOSE) restart

logs:
	$(COMPOSE) logs -f

logs-web:
	$(COMPOSE) logs -f web

clean:
	@echo "This removes the containers and the volumes: the database will be deleted."
	@read -p "Type 'yes' to continue: " answer && [ "$$answer" = "yes" ] || (echo "Cancelled."; exit 1)
	$(COMPOSE) down -v --remove-orphans
	$(COMPOSE) rm -f

# Rebuild images (e.g. new requirements) and recreate the containers. Volumes, and so the data, are kept.
rebuild:
	$(COMPOSE) down --remove-orphans
	$(COMPOSE) build
	$(COMPOSE) up

# Dump the database to backups/<date>.sql
backup:
	@mkdir -p backups
	$(COMPOSE) exec -T postgres sh -c 'pg_dump -U "$$POSTGRES_USER" "$$POSTGRES_DB"' > backups/$$(date +%Y%m%d-%H%M%S).sql
	@echo "Saved in backups/"

# Production stack on this machine (same database as dev)
PROD_LOCAL = docker compose -f docker-compose.yml -f compose/local-prod.yml --profile prod

prod-local:
	$(PROD_LOCAL) up --build

prod-local-down:
	$(PROD_LOCAL) down

# Django commands
shell:
	$(DJANGO) shell"

bash:
	$(EXEC) bash

makemigrations:
	$(DJANGO) makemigrations"

migrate:
	$(DJANGO) migrate"

createsuperuser:
	$(DJANGO) createsuperuser"

collectstatic:
	$(DJANGO) collectstatic --noinput"

# Testing
test:
	$(DJANGO) test --verbosity=2"

# Utility commands
ps:
	$(COMPOSE) ps

exec-web:
	$(EXEC) bash -c "cd /app/app && bash"

exec-postgres:
	$(COMPOSE) exec postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'
