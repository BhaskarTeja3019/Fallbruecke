# database/

Everything about stored data.

| Folder | What | In Git? |
|---|---|---|
| `migrations/<app>/` | Step-by-step history of every table (created by `python manage.py makemigrations`) | yes |
| `seed/samples/` | Invented letters and documents to upload when testing | yes |
| `instance/` | `db.sqlite3` (the local database), `evidence/` (encrypted uploads), `dev_keys.json` (local keys) | **no, never** |
| `backups/` | Zip files made by `python manage.py backup_db` | **no** |

How data is protected:
1. **Per-case encryption:** story, answers, document text and messages are encrypted with the case's own key.
2. **Tokenisation:** before that, names, emails, phone numbers, IBANs and street addresses are replaced by tokens
   like `⟦EMAIL:kdpafmhcbnjo⟧`. The real values are in the `cases_vaultentry` table, encrypted with a separate `VAULT_KEY`.
3. **Backups hold no keys.** Keep `.env` / `dev_keys.json` somewhere else.

Demo data: `python manage.py seed_demo --reset`. Switch to PostgreSQL with `DATABASE_URL` (see the main README).
