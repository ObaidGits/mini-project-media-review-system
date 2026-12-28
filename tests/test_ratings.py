import pytest

from ratings import normalize_rating


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("5", 5.0),
        ("4.5", 4.5),
        ("4.24", 4.2),
        ("4.25", 4.3),
        ("4.999", 5.0),
        ("1.04", 1.0),
    ],
)
def test_normalize_rating_rounds_to_one_decimal(value, expected):
    """Accept whole and fractional ratings and round extra precision half up."""
    assert normalize_rating(value) == expected


@pytest.mark.parametrize("value", ["", "abc", "0.9", "5.01", "NaN", "Infinity"])
def test_normalize_rating_rejects_invalid_values(value):
    """Reject non-numbers and values outside the inclusive 1–5 range."""
    with pytest.raises(ValueError, match="number from 1 to 5"):
        normalize_rating(value)
