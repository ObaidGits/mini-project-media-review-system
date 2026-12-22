"""CSV review import with bounded thread-based concurrency."""

import csv
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from database import DuplicateReviewError
from services import MediaReviewService

REQUIRED_COLUMNS = {"user_id", "media_id", "rating", "comment"}


@dataclass(frozen=True)
class BulkFailure:
    row_number: int
    reason: str


@dataclass
class BulkResult:
    successful: int = 0
    failed: int = 0
    skipped: int = 0
    failures: list[BulkFailure] = field(default_factory=list)


class BulkReviewProcessor:
    def __init__(self, service: MediaReviewService, max_workers: int = 4) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be at least one.")
        self.service = service
        self.max_workers = max_workers

    def process_file(self, file_path: str | Path) -> BulkResult:
        with Path(file_path).open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            if reader.fieldnames is None or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
                required = ", ".join(sorted(REQUIRED_COLUMNS))
                raise ValueError(f"CSV header must contain: {required}.")
            rows = [(row_number, row) for row_number, row in enumerate(reader, start=2)]

        result = BulkResult()
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(self._process_row, row_number, row): row_number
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

    def _process_row(self, row_number: int, row: dict[str, str | None]) -> tuple[str, str]:
        try:
            user_id = self._parse_positive_integer(row.get("user_id"), "user_id", row_number)
            media_id = self._parse_positive_integer(row.get("media_id"), "media_id", row_number)
            rating = self._parse_positive_integer(row.get("rating"), "rating", row_number)
            if not 1 <= rating <= 5:
                raise ValueError(f"row {row_number}: rating must be between 1 and 5")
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
        if value is None:
            raise ValueError(f"row {row_number}: {field_name} is missing")
        try:
            parsed = int(value)
        except ValueError as error:
            raise ValueError(f"row {row_number}: {field_name} must be an integer") from error
        if parsed < 1:
            raise ValueError(f"row {row_number}: {field_name} must be positive")
        return parsed
