# Media Review System

This is a small command-line app for reviewing movies, web shows, and songs. You can register users, browse the sample catalogue, rate titles, save favorites, and get recommendations. When someone reviews a title you favorited, the app saves a notification for you to check next time you use the CLI.

The app is written in Python. SQLite keeps the permanent data, and Redis can optionally speed up a few reads. The project also uses a factory to create media objects, an observer to create notifications, and worker threads for CSV imports.

## What happens behind the scenes

```text
CLI -> service layer -> SQLite
                    -> Redis cache (optional)
                    -> review observer -> saved notifications
CSV import -> worker threads -> same review service
```

SQLite is always the source of truth. Redis only caches media reviews, rating summaries, and the top-rated list for five minutes. A cache miss or unavailable Redis falls back to SQLite.

The database is created automatically when you run a normal command. It starts with nine sample titles: movies 101–103, web shows 201–203, and songs 301–303. A user can review each title once; ratings must be between 1 and 5.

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

If PowerShell prevents environment activation, run `.\.venv\Scripts\python.exe` instead of `python`.

## Try it

On a new database, register a couple of users, then browse and review a title:

```powershell
python media_review.py --register "Alex"
python media_review.py --register "Sam"
python media_review.py --list
python media_review.py --favorite 1 101
python media_review.py --review 2 101 5 "A great mystery"
python media_review.py --notification 1
python media_review.py --reviews 101
```

The review command takes **user ID, media ID, rating, and comment**. IDs 1 and 2 above assume a fresh database; use `--users` to check IDs in an existing one.

Useful commands:

| Task | Command |
|---|---|
| Check Python, Redis, and database status | `python media_review.py --status` |
| List or search titles | `python media_review.py --list` / `python media_review.py --search "Clock"` |
| List users | `python media_review.py --users` |
| Show reviews for a title | `python media_review.py --reviews 101` |
| Show a user's reviews | `python media_review.py --user-reviews 1` |
| Show top-rated titles | `python media_review.py --top-rated` |
| Get recommendations | `python media_review.py --recommend 1` |
| Mark a notification read | `python media_review.py --read-notification 1` |

Recommendations exclude titles the user has reviewed. A candidate needs at least two reviews and an average rating of 3 or higher; titles from categories the user rated highly are preferred.

## Import reviews from CSV

The CSV needs all four columns below because each review belongs to a user:

```csv
user_id,media_id,rating,comment
1,101,5,A great mystery
1,201,4,Enjoyed the story
```

Register the users first, then run:

```powershell
python media_review.py --bulk-review data\reviews.csv
```

The importer processes rows with a small thread pool and reports successful, failed, and duplicate rows separately. A duplicate review is skipped; one bad row does not stop the rest of the file.

## Redis (optional)

Redis is not needed to run the app. To try the cache locally with Docker:

```powershell
docker run --name media-review-redis -p 6379:6379 -d redis:7-alpine
$env:REDIS_URL = "redis://localhost:6379/0"
```

The app caches results when you use `--reviews` or `--top-rated`. Submitting a review invalidates affected entries, and cached entries expire after five minutes. Redis errors are reported as warnings; the app continues using SQLite.

`--status` checks the current Python and SQLite versions, whether `redis-py` and pytest are installed, Redis connectivity, and the selected database's schema and sample data. It does not create a missing database. Redis and pytest are optional; a missing or invalid database is reported as `NOT READY`.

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
- `services.py` — application workflows and cache coordination.
- `database.py` — SQLite schema, seed data, and queries.
- `models.py` — user, media, review, and notification data models.
- `cache.py` — optional Redis cache.
- `notifications.py` — review observer and saved notifications.
- `bulk_processor.py` — CSV validation and concurrent review submission.
- `tests/` — database, service, cache, notification, CSV, and CLI tests.
