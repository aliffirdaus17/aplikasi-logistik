"""Konfigurasi Gunicorn default (dipakai juga oleh Railway)."""

import os

# Railway menyuntik PORT; fallback 8080 untuk lokal.
bind = f"0.0.0.0:{os.getenv('PORT', '8080')}"
workers = int(os.getenv("WEB_CONCURRENCY", "1"))
timeout = 120
graceful_timeout = 30
accesslog = "-"
errorlog = "-"
