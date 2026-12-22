# CLI Media Review & Recommendation System

A small, educational Python application for registering users, browsing movies/web shows/songs, submitting reviews, receiving favorite-media notifications, and getting rating-based recommendations. SQLite is the system of record; Redis is an optional cache.

## Project objectives

The project demonstrates Python OOP, SQLite and SQL, Redis cache-aside, bounded multithreading, the Factory and Observer patterns, CLI design with `argparse`, and pytest-based testing. It favors readable code and a few clear modules over production-scale abstractions.

## Architecture

```text
media_review.py -> services.py -> database.py -> SQLite
                        |              ^
                        +-> cache.py -> Redis (optional)
                        +-> notifications.py -> persisted notification rows
bulk_processor.py -> services.py (ThreadPoolExecutor)
models.py -> data objects and MediaFactory
```

The CLI creates the database and seeds sample media on each invocation; initialization is idempotent. Services coordinate application behavior. Each database operation opens its own SQLite connection, and concurrent review submissions therefore do not share connections across threads.

### Project structure

```text
media_review.py          argparse CLI
database.py              schema, seed data, SQLite operations
models.py                dataclasses and MediaFactory
services.py              user/media/review workflows and recommendations
cache.py                 optional Redis cache-aside operations
notifications.py         observer subject and favorite notification observer
bulk_processor.py        CSV validation and concurrent submission
data/reviews.csv         sample CSV input
tests/                    isolated database, service, Redis, notification, CSV, CLI tests
requirements.txt
.env.example
.gitignore
README.md
```

## Setup

Requires Python 3.10+ and (optionally) Docker with Redis.

From PowerShell:

```powershell
cd C:\path\to\mini_project_media_review_system
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

`.env.example` documents supported environment variables; the application does not parse `.env` files. Set values in the shell when needed:

```powershell
$env:MEDIA_REVIEW_DB = "data\media_reviews.db"
$env:REDIS_URL = "redis://localhost:6379/0"
```

The database defaults to `data\media_reviews.db`. It is created automatically and populated with nine sample media records. To initialize it explicitly:

```powershell
python media_review.py --init-db
```

### Redis (optional)

Start a local Redis instance:

```powershell
docker run --name media-review-redis -p 6379:6379 -d redis:7-alpine
```

Stop it with `docker stop media-review-redis`. Redis-py is included in `requirements.txt`; without a reachable Redis server, cache operations log a warning and read/write through SQLite normally.

## Database schema

```mermaid
erDiagram
    USERS ||--o{ REVIEWS : writes
    MEDIA ||--o{ REVIEWS : receives
    USERS ||--o{ FAVORITES : saves
    MEDIA ||--o{ FAVORITES : is_favorited
    USERS ||--o{ NOTIFICATIONS : receives
    REVIEWS ||--o{ NOTIFICATIONS : triggers
    USERS {
        int id PK
        text name
        text created_at
    }
    MEDIA {
        int id PK
        text title
        text category
        text description
        int release_year
    }
    REVIEWS {
        int id PK
        int user_id FK
        int media_id FK
        int rating
        text comment
        text created_at
    }
    FAVORITES {
        int user_id PK, FK
        int media_id PK, FK
        text created_at
    }
    NOTIFICATIONS {
        int id PK
        int user_id FK
        int review_id FK
        text message
        int is_read
    }
```

Reviews have a unique `(user_id, media_id)` constraint and a database-enforced 1–5 rating. Foreign keys cascade when a user, media item, or review is deleted. Indexes support review lookups by user/media and notification lookups by user/read status. Parameterized queries are used throughout.

## Patterns and technical decisions

### Factory

`MediaFactory.create(...)` returns a `Movie`, `WebShow`, or `Song` subclass based on the canonical category stored in SQLite. The caller can work with the shared `Media` fields without hard-coding concrete constructors.

### Observer and persistent notifications

`MediaReviewService` attaches `FavoriteNotificationObserver` to `ReviewEventSubject`. A successful review notifies the subject while the SQLite review transaction is still open; the observer inserts notification rows in that same transaction for every user who favorited the media. Thus reviews and their notifications commit or roll back together and remain available to later CLI processes. Redis Pub/Sub and process-local-only notification state are not used.

### SQLite concurrency

Each operation owns a separate connection with foreign keys enabled, WAL journaling, and a 10-second busy timeout. Review submission and observer notification inserts are short transactions. SQLite serializes writes; worker threads are useful for independent CSV validation/submission, not a way to increase SQLite write throughput. The database unique constraint safely resolves duplicate submissions from concurrent workers or separate CLI processes.

### Redis cache-aside

Media reviews, individual media rating summaries, and top-rated media use JSON keys with a five-minute TTL. Reads check Redis first and fall back to SQLite on a miss or Redis error. Review submissions invalidate the affected review/rating keys and the top-rated key. SQLite remains correct and available if Redis or redis-py is unavailable.

### Recommendations

Candidates must be unreviewed by the requesting user, have at least two reviews, and have a mean rating of at least 3. Their score is a Bayesian weighted rating, `(v / (v + 2)) * R + (2 / (v + 2)) * C`, where `R` is the candidate mean, `v` its review count, and `C` the overall mean. Categories the user rated 4 or 5 are preferred before score and count ordering. This modest heuristic reduces the influence of one-review spikes; it is not a personalization or machine-learning system.

## CLI commands

All commands accept `--database PATH` to select a database file. The default comes from `MEDIA_REVIEW_DB` or is `data\media_reviews.db`.

```powershell
python media_review.py --init-db
python media_review.py --list
python media_review.py --search "Clock"
python media_review.py --register "Obaid"
python media_review.py --user 1
python media_review.py --users
python media_review.py --review 1 101 5 "Excellent mystery"
python media_review.py --bulk-review data\reviews.csv
python media_review.py --reviews 101
python media_review.py --user-reviews 1
python media_review.py --top-rated
python media_review.py --recommend 1
python media_review.py --favorite 1 101
python media_review.py --notification 1
python media_review.py --read-notification 1
```

User IDs are assigned by SQLite. On a fresh database, register users before using the sample CSV. `--bulk-review` reports successful, failed, and duplicate/skipped rows; malformed individual records do not prevent other rows from running. A CSV must contain `user_id,media_id,rating,comment`.

Example:

```text
> python media_review.py --register "Obaid"
Registered user 1: Obaid
> python media_review.py --list
101: The Clockmaker [movie, 2020] - A mystery in a small coastal town.
...
```

## Testing

Run the isolated unit/integration suite from this project directory:

```powershell
python -m pytest -q
```

Tests use temporary SQLite files and a small in-memory Redis test double; no Redis server is needed. The suite covers schema constraints, factory output, cache hits/misses/TTL/invalidation/unavailability, recommendation ranking, persistent notifications, concurrent duplicate CSV records, and CLI flows.

Representative outputs:

```text
Registered user 1: Obaid
Review 1 submitted for media 101 (5/5).
Bulk review summary: 3 successful, 0 failed, 0 skipped.
```

### Troubleshooting

- **Redis warning / connection refused:** Redis is optional. Start the Docker container above or keep using the SQLite fallback.
- **Unknown user/media ID:** Register the user first and use a media ID from `--list`; seeded media IDs are 101–103, 201–203, and 301–303.
- **Duplicate review:** Each user may submit one review per media item. The database constraint rejects a second review; bulk imports count it as skipped.
- **No recommendations:** Candidates need at least two reviews and an average of at least 3/5. Review more sample media, then retry.
- **Database locked:** The application waits up to 10 seconds for SQLite's write lock. Keep transactions short and avoid opening the same database with external tools while writing.
- **PowerShell activation is blocked:** Use `py -m venv .venv` and invoke `.venv\Scripts\python.exe` directly, or adjust the execution policy for the current user according to your environment.

## Learning and Git checkpoints

Suggested implementation sequence:

1. Foundation, schema, and models/Factory.
2. SQLite CRUD, constraints, and review transactions.
3. CLI and service integration.
4. Redis cache-aside and invalidation.
5. Concurrent CSV processing.
6. Observer notifications and recommendations.
7. Tests, end-to-end checks, and documentation.

Check your understanding:

1. Why does each database operation create its own connection instead of sharing one between worker threads?
2. Which database constraint prevents two concurrent duplicate reviews from both succeeding?
3. What makes notifications persistent across CLI processes, and what happens if inserting a notification fails?
4. Which cache keys are invalidated after a review, and why is Redis not the source of truth?
5. How does the recommendation score balance a media item's mean rating against its review count?

Practice Git in small commits and merge focused feature branches into `main`:

```powershell
git init
git add .
git commit -m "Add SQLite media review foundation"
git switch -c feature/redis-cache
# implement and test the cache change
git add .
git commit -m "Add optional Redis cache-aside"
git switch main
git merge --no-ff feature/redis-cache
```

Repeat with feature branches for concurrency, notifications, and tests as those topics are studied. `.gitignore` excludes local databases, environments, and Python caches; keep `.env` and other secrets untracked.

To practice a basic merge conflict, create two branches from `main`, edit the same README sentence differently on each, and commit both versions. Merge the first branch, then merge the second; Git will mark the conflicting lines with `<<<<<<<`, `=======`, and `>>>>>>>`. Edit the file to keep the intended final text, remove all markers, run `git add README.md`, and complete the merge with `git commit`.
