#!/usr/bin/env bash
# Render start command: ./start.sh
# Daphne serves both web pages and WebSockets. Gunicorn's default cannot.
exec daphne -b 0.0.0.0 -p "${PORT:-8000}" config.asgi:application
