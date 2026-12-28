"""Rating validation and rounding helpers."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

RATING_STEP = Decimal("0.1")
MIN_RATING = Decimal("1")
MAX_RATING = Decimal("5")


def normalize_rating(value: str | int | float | Decimal) -> float:
    """Validate a 1–5 rating and round it to one decimal place, half up."""
    try:
        rating = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValueError("Rating must be a number from 1 to 5.") from None

    if not rating.is_finite() or not MIN_RATING <= rating <= MAX_RATING:
        raise ValueError("Rating must be a number from 1 to 5.")

    try:
        with localcontext() as context:
            context.prec = max(context.prec, len(rating.as_tuple().digits) + 1)
            return float(rating.quantize(RATING_STEP, rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise ValueError("Rating must be a number from 1 to 5.") from None
