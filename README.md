# iziyobisi

Flask web app that suggests over-the-counter medicines for a disease (asma, batuk, flu, demam, diabetes, hipertensi, kulit). Drug names and prices come from MySQL tables. Each drug is scored by a scikit-fuzzy rule base (27 rules) fed by Twitter tweet counts, and the ranked results are cached as CSV files that the search form reads.

## Tech stack

- Python >= 3.12, managed with [uv](https://docs.astral.sh/uv/)
- Flask >= 3.1, PyMySQL >= 1.1
- scikit-fuzzy >= 0.5, networkx, scipy, numpy
- tweepy >= 4.14, pytrends >= 4.9
- Dev: pytest >= 8.3, ruff >= 0.8

Exact resolved versions are pinned in `uv.lock`.

## Features

- Landing page and a search form to pick a disease (allow-listed, so user input never reaches a file path or SQL).
- Ranked medicine list per disease, read from cached CSV files.
- Admin-only refresh (`POST /admin/refresh`) that re-ranks every disease from MySQL plus Twitter data. A MySQL lock makes a second concurrent refresh return `409`, and CSVs are written atomically.
- Security headers (CSP, `X-Frame-Options`, ...) on every response.
- External calls (Twitter, Google Trends) use timeouts and a short-lived cache. If Twitter is unavailable, ranking degrades to zero inputs instead of failing.

## Project structure

```
app.py                  Flask app factory (create_app) and routes
iziyobisi/
  config.py             env-based settings + DISEASES allow-list
  db.py                 MySQL access (DrugRepository, refresh lock)
  rating.py             fuzzy rating system
  sources.py            Twitter / Google Trends sources
  recommendations.py    CSV read/write and Ranker
schema.sql              assumed MySQL schema (one table per disease)
templates/, static/     HTML and CSS
tests/test_app.py       pytest suite
*.csv                   cached ranking results
```

## Setup

Prerequisites: Python 3.12+, uv, a MySQL server.

```bash
uv sync
cp .env.example .env
```

Environment variables (see `.env.example`; placeholders only):

| Variable | Example |
| --- | --- |
| `SECRET_KEY` | `change-me` |
| `ADMIN_TOKEN` | `change-me-long-random-string` |
| `MYSQL_HOST` / `MYSQL_PORT` | `127.0.0.1` / `3306` |
| `MYSQL_USER` / `MYSQL_PASSWORD` / `MYSQL_DB` | `iziyobisi` / `change-me` / `iziyobisi` |
| `TWITTER_CONSUMER_KEY`, `TWITTER_CONSUMER_SECRET`, `TWITTER_ACCESS_TOKEN`, `TWITTER_ACCESS_TOKEN_SECRET` | empty (Twitter source is disabled when missing) |
| `RATING_GOOGLE_SOURCE` | `twitter` (or `trends`) |

Create the tables with `schema.sql` (it is an assumed schema, see Notes) and load your drug data into them.

## Run

```bash
uv run python app.py      # http://127.0.0.1:5000
```

Refresh the rankings:

```bash
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" http://127.0.0.1:5000/admin/refresh
```

## Endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/`, `/start` | - | Landing page |
| GET | `/iziyobisi` | - | Search page with the initial recommendation list |
| GET / POST | `/recommendation` | - | POST form field `penyakit`; unknown disease returns `400` |
| POST | `/admin/refresh` | Bearer `ADMIN_TOKEN` | Re-rank all diseases; `409` if a refresh is already running |

## Tests and lint

```bash
uv run pytest
uv run ruff check .
```

## Notes and known limitations

- The Twitter v1.1 `search_tweets` endpoint used here is no longer available on free API tiers, so ranking will effectively run on the degraded path (zero inputs) unless you have access.
- The "google" fuzzy input is, by default, computed from Twitter tweet counts (original behaviour). Set `RATING_GOOGLE_SOURCE=trends` to use Google Trends.
- The fuzzy rule base has no rule for google=medium with twitter=low; the code returns `0.0` in that region instead of crashing.
- The original MySQL schema was never committed. `schema.sql` assumes columns `(name, price)` per disease table.
- `data.csv` is currently unused.
