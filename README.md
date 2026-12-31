# Folkloop Rewind collector

Private-key, server-to-server FastAPI service. The canonical source is the website repository's `services/rewind` directory. The deployment repository is a subtree mirror; change the canonical source and republish the subtree instead of forking the collection logic.

Deploy this root on Vercel as a FastAPI service. `pyproject.toml` declares the dependencies and the `api.index:app` entrypoint; native FastAPI routing preserves `/health` and `/report`. `vercel.json` sets a 240-second maximum duration. `/health` is public; `/report` requires a shared server secret. Missing provider keys or persistent storage fails closed.

Server environment variables:

- `REWIND_COLLECTOR_SECRET`: at least 32 random characters, also configured on the website.
- `SOCIALDATA_API_KEY`, `X_BEARER_TOKEN`: existing provider credentials, never client-side.
- `REWIND_SUPABASE_URL`: URL of the isolated Rewind database.
- `REWIND_SUPABASE_SECRET_KEY`: modern backend-only Supabase secret key. Legacy `REWIND_SUPABASE_SERVICE_KEY` is accepted for compatibility.

Apply `db/001_rewind.sql` then `db/002_monthly_originals_budget.sql` with automatic table grants disabled. Run `db/verify.sql`; only the server role may invoke the three RPCs. Keep `rewind_private` outside Data API exposed schemas. No direct table grants are needed.

A new report reserves $0.16 before collection. The global aggregate ledger stops at 500 new reports and does not refund reservations when a report is deleted. Repeated handles reuse saved reports. New requests are rate-limited to three per hashed client identifier per hour. Provider pricing may change.

No report fixtures, user data or secrets belong in this repository. Public rollout requires the website owner's approval of the prepared Rewind privacy disclosures.

New reports use up to twelve calendar-month Top pages (20 retained results per month), with no additional Latest page. Replies retain their 84/36 split, and people/incoming quotas stay unchanged. An ordinary full plan estimates $0.1514; the conservative ceiling is $0.16. Empty results and duplicate returned posts consume budget too. Search Top remains a candidate list, not proof of the annual maximum. Saved reports are not invalidated or automatically recollected.

The annual impressions field remains a model, now based on monthly Top originals and the existing reply sample. Popularity-selected originals are not representative of typical post reach; the report is not a measured annual-impressions export.
