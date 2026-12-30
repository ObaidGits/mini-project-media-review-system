# Media Review System

This project lets users review movies, web shows, and songs through an interactive CLI or a web UI. The web UI is built with Streamlit and communicates with a separate FastAPI backend. Both interfaces reuse the same Python service layer and SQLite database.

The app is written in Python. SQLite keeps the permanent data, and Redis can optionally speed up a few reads. The project also uses a factory to create media objects, an observer to create notifications, and worker threads for CSV imports.

## What happens behind the scenes

```text
CLI -> service layer -> SQLite
                    -> Redis cache (optional)
                    -> review observer -> saved notifications
CSV import -> worker threads -> same review service
Streamlit UI -> FastAPI -> same review service
```

SQLite is always the source of truth. Redis only caches media reviews, rating summaries, and the top-rated list for five minutes. A cache miss or unavailable Redis falls back to SQLite.

The database is created automatically when you run a CLI command or start the backend. It starts with 58 sample titles: movies 101–129, web shows 201–219, and songs 301–310. A user can review each title once. Ratings range from 1 to 5; whole numbers and one decimal place are accepted. Longer decimals are rounded to one decimal using standard half-up rounding, and ratings are displayed with one decimal place.

## Interactive mode

Run `python media_review.py` (or `python media_review.py --interactive`) to open a menu that stays open after each action. Log in with a user ID or username under **Account options**; protected actions use that saved session until you log out or it expires. Catalogue lists show a compact ID/type/year/title row; use the details menu option or `--details MEDIA_ID` to see the description and rating summary. Choose `0` to quit. The existing one-command flags remain available for scripts.

Timestamps are stored in UTC and displayed in India Standard Time (IST).

## Run it locally

You need Python 3.10 or newer. From PowerShell in the project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python media_review.py --init-db
```

The default database is `data\media_reviews.db`. To use another file, pass `--database PATH` to any command, or set `MEDIA_REVIEW_DB` in your shell:

```powershell
python media_review.py --database data\demo.db --list
$env:MEDIA_REVIEW_DB = "data\demo.db"
```

## Web app (FastAPI + Streamlit)

Install the requirements, copy `.env.example` to `.env` if you want to configure the app, then open two PowerShell terminals in the project folder. The API and Streamlit client load `.env` automatically. Use the same `MEDIA_REVIEW_DB` value for the API and CLI so they share data.

Terminal 1 — start the API:

```powershell
$env:MEDIA_REVIEW_DB = "data\media_reviews.db"
python -m uvicorn backend.main:app --reload
```

Terminal 2 — start the UI:

```powershell
$env:MEDIA_REVIEW_API_URL = "http://127.0.0.1:8000"
python -m streamlit run frontend/streamlit_app.py
```

Open the Streamlit URL printed in the second terminal (usually `http://localhost:8501`). FastAPI's interactive API documentation is available at `http://127.0.0.1:8000/docs`; its health check is `http://127.0.0.1:8000/api/health`. Log in or create an account in the UI to submit reviews, add favorites, see recommendations, and read notifications. Browsing and searching the catalogue do not require login.

The UI keeps sign-in and sign-up in the global header and puts discovery, recommendations, reviews, and notifications in direct sidebar navigation. Signed-in users can open the notification bell to see the newest unread activity; the unread indicator refreshes every 30 seconds while the app is open. Media reviews use a 1–5 star selector, show the selected numeric rating, and display reviewer names. Duplicate reviews trigger a visible alert while preserving the user's draft; successful submissions clear the rating and comment.

The web login token is held in Streamlit's per-browser session state; FastAPI stores only its hash in the existing SQLite `sessions` table. The API and CLI use the same service and database implementation. Stop each process with Ctrl+C.

If PowerShell prevents environment activation, run `.\.venv\Scripts\python.exe` instead of `python`.

## Try it

On a new database, register users and log in. Registration asks for a display name and unique username. Passwords are entered without echoing:

```powershell
python media_review.py --register "Alex"
python media_review.py --register "Sam"
python media_review.py --login alex
python media_review.py --login 1
python media_review.py --whoami
python media_review.py --list
python media_review.py --favorite 101
python media_review.py --review 101 4.5 "A great mystery"
python media_review.py --notification
python media_review.py --reviews 101
python media_review.py --logout
```

Registration prints the new user's ID and username; either can be used for `--login`. Usernames are unique and case-insensitive. Existing databases receive usernames automatically during schema initialization without changing user IDs. Sessions last 30 days. Each CLI session profile has an independent login, so multiple terminals can use different accounts or separate sessions for the same account:

```powershell
python media_review.py --session-profile work --login alex
python media_review.py --session-profile personal --login 1
```

User-specific actions use the selected profile's logged-in user, so an arbitrary user ID cannot be supplied to submit reviews or manage notifications. Use `--users` to see account IDs and usernames. Existing accounts created before password login was added remain in the database, but cannot log in until a password-enabled account is registered.

Useful commands:

| Task | Command |
|---|---|
| Check Python, Redis, and database status | `python media_review.py --status` |
| List or search titles | `python media_review.py --list` / `python media_review.py --search "Clock"` |
| Show full details and rating summary | `python media_review.py --details 101` |
| List users | `python media_review.py --users` |
| Show reviews for a title | `python media_review.py --reviews 101` |
| Show your reviews | `python media_review.py --user-reviews` |
| Show top-rated titles | `python media_review.py --top-rated` |
| Get recommendations for yourself | `python media_review.py --recommend` |
| Mark your notification read | `python media_review.py --read-notification NOTIFICATION_ID` |
| Watch for new notifications | `python media_review.py --watch-notifications` |
| End your session | `python media_review.py --logout` |

Recommendations exclude titles the user has reviewed. A candidate needs at least two reviews and an average rating of 3 or higher. The system combines community ratings with the user's category/type affinity, so types with higher user ratings are ranked more strongly.

## Import reviews from CSV

The CSV needs all four columns below. Every row must use the ID of the currently logged-in user:

```csv
user_id,media_id,rating,comment
1,101,5,A great mystery
```

Log in as user 1, then run:

```powershell
python media_review.py --bulk-review data\reviews.csv
```

The importer processes rows with a small thread pool and reports successful, failed, and duplicate rows separately. Rows for another user are rejected. A duplicate review is skipped; one bad row does not stop the rest of the file.

## Redis (optional)

Redis is not needed to run the app. To try the cache locally with Docker:

```powershell
docker run --name media-review-redis -p 6379:6379 -d redis:7-alpine
$env:REDIS_URL = "redis://localhost:6379/0"
```

The app caches results when you use `--reviews` or `--top-rated`. Submitting a review invalidates affected entries, and cached entries expire after five minutes. Redis errors are reported as warnings; the app continues using SQLite.

## Notifications

The normal `--notification` command lists your saved notifications. For alerts while the CLI is open, start a watcher in one terminal:

```powershell
python media_review.py --watch-notifications --poll-interval 2
```

It checks SQLite every two seconds and prints new alerts. Keep it running while reviews are submitted from another terminal; press Ctrl+C to stop it. This is polling, not a push message, and it cannot alert while the watcher is closed.

`--status` checks the current Python and SQLite versions, whether Redis, pytest, and web dependencies (FastAPI, Uvicorn, HTTPX, and Streamlit) are installed, Redis connectivity, and the selected database's schema and sample data, including authentication tables. It does not create a missing database. Redis, pytest, and the web stack are optional to the CLI; a missing or invalid database is reported as `NOT READY`.

Stop the Redis container when you are done:

```powershell
docker stop media-review-redis
```

## Tests

Run the test suite from the project folder:

```powershell
python -m pytest -q
```

The tests use temporary SQLite files and an in-memory Redis substitute, so a Redis server is not required.

## Project files

- `media_review.py` — command-line arguments and output.
- `backend/` — FastAPI routes, request models, and hashed bearer-session authentication.
- `frontend/` — Streamlit pages and the small HTTPX API client.
- `services.py` — application workflows and cache coordination.
- `database.py` — SQLite schema, seed data, and queries.
- `models.py` — user, media, review, and notification data models.
- `passwords.py` and `sessions.py` — password hashing and local session handling.
- `cache.py` — optional Redis cache.
- `notifications.py` — review observer and saved notifications.
- `bulk_processor.py` — CSV validation and concurrent review submission.
- `tests/` — database, service, cache, notification, CSV, and CLI tests.
