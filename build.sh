#!/usr/bin/env bash
# Render build command: ./build.sh
set -o errexit

# Vite is a dev dependency, so ask for those even if NODE_ENV=production.
npm ci --include=dev
npm run build

python -m pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py check --deploy
# Migrations go through the session pooler (:5432) when one is given.
DATABASE_URL="${DATABASE_MIGRATION_URL:-$DATABASE_URL}" python manage.py migrate --no-input
