# backend/

All Python code: one Django app per area, plus `config/` (settings and URL routes).
See `AGENTS.md` in the project root for which file does what.

Each app has `models.py` (tables), `views.py` (pages), `urls.py` (addresses), `services.py` (writes, where present) and `tests.py`.
The models stay here; their migrations live in `database/migrations/<app>/`.
