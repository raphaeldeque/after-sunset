from datetime import date

from pipeline.util import days, months


def test_months_cover_window_exactly():
    m = months(date(2025, 12, 15), date(2026, 2, 3))
    assert m == [
        (date(2025, 12, 15), date(2025, 12, 31)),
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 3)),
    ]


def test_days_inclusive():
    assert len(days(date(2026, 1, 1), date(2026, 6, 30))) == 181
