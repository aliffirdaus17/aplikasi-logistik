"""Entry point untuk Gunicorn/Railway: gunicorn main:app"""

from dotenv import load_dotenv

# Railway menyuntik env var lewat dashboard. load_dotenv tidak menimpa
# env var yang sudah ada, jadi nilai Railway tetap dipakai.
load_dotenv()

from app import app  # noqa: E402  (import setelah load_dotenv)

__all__ = ["app"]

if __name__ == "__main__":
    app.run()
