"""CSV review import with bounded thread-based concurrency.

The CSV is validated before workers start, and each worker calls the same
``MediaReviewService`` used by the CLI and API. SQLite serializes writes, while
the thread pool mainly keeps row validation and submission work moving.
"""

import csv
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from database import DuplicateReviewError
from ratings import normalize_rating
from services import MediaReviewService

REQUIRED_COLUMNS = {"user_id", "media_id", "rating", "comment"}


@dataclass(frozen=True)
class BulkFailure:
    """Describe a CSV row that could not be processed."""

    row_number: int
    reason: str


@dataclass
class BulkResult:
    """Count bulk-review outcomes and retain row-specific failure details.

    ``failed`` means a row was rejected by validation or an application error.
    ``skipped`` means the review was valid but already existed for that user
    and media pair, so it was intentionally not submitted again.
    """

    successful: int = 0
    failed: int = 0
    skipped: int = 0
    failures: list[BulkFailure] = field(default_factory=list)


class BulkReviewProcessor:
    """Validate a review CSV and submit its rows using worker threads."""

    def __init__(self, service: MediaReviewService, max_workers: int = 4) -> None:
        """Set the service used for submissions and the worker limit."""
        if max_workers < 1:
            raise ValueError("max_workers must be at least one.")
        self.service = service
        self.max_workers = max_workers

    def process_file(
        self, file_path: str | Path, authenticated_user_id: int | None = None
    ) -> BulkResult:
        """Validate the CSV header, process rows concurrently, and summarize results.

        Rows are read completely before the thread pool starts so malformed
        headers fail before any review is submitted. Results are returned only
        after every submitted future has completed.
        """
        with Path(file_path).open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            if reader.fieldnames is None or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
                required = ", ".join(sorted(REQUIRED_COLUMNS))
                raise ValueError(f"CSV header must contain: {required}.")
            rows = [(row_number, row) for row_number, row in enumerate(reader, start=2)]

        result = BulkResult()
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(
                    self._process_row, row_number, row, authenticated_user_id
                ): row_number
                for row_number, row in rows
            }
            for future in as_completed(futures):
                outcome, detail = future.result()
                if outcome == "success":
                    result.successful += 1
                elif outcome == "skipped":
                    result.skipped += 1
                else:
                    result.failed += 1
                    result.failures.append(BulkFailure(futures[future], detail))
        result.failures.sort(key=lambda failure: failure.row_number)
        return result

    def _process_row(
        self,
        row_number: int,
        row: dict[str, str | None],
        authenticated_user_id: int | None,
    ) -> tuple[str, str]:
        """Validate and submit one row, returning ``success``, ``skipped``,
        or ``failed`` together with an explanation.

        Duplicate reviews are a normal skipped outcome. Validation and database
        errors are captured per row so one bad row does not stop later rows.
        """
        try:
            user_id = self._parse_positive_integer(row.get("user_id"), "user_id", row_number)
            if authenticated_user_id is not None and user_id != authenticated_user_id:
                raise ValueError(f"row {row_number}: user_id must match the logged-in user")
            media_id = self._parse_positive_integer(row.get("media_id"), "media_id", row_number)
            rating_value = row.get("rating")
            if rating_value is None:
                raise ValueError(f"row {row_number}: rating is missing")
            try:
                rating = normalize_rating(rating_value)
            except ValueError as error:
                raise ValueError(f"row {row_number}: {error}") from error
            comment = row.get("comment")
            if comment is None:
                raise ValueError(f"row {row_number}: comment is missing")
            self.service.submit_review(user_id, media_id, rating, comment)
            return "success", ""
        except DuplicateReviewError as error:
            return "skipped", str(error)
        except (ValueError, sqlite3.Error) as error:
            return "failed", str(error)

    @staticmethod
    def _parse_positive_integer(value: str | None, field_name: str, row_number: int) -> int:
        """Parse a positive integer field or report its CSV row and field name."""
        if value is None:
            raise ValueError(f"row {row_number}: {field_name} is missing")
        try:
            parsed = int(value)
        except ValueError as error:
            raise ValueError(f"row {row_number}: {field_name} must be an integer") from error
        if parsed < 1:
            raise ValueError(f"row {row_number}: {field_name} must be positive")
        return parsed
