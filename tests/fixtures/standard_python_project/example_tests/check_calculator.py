from sample_app import add, subtract


def test_add_returns_sum() -> None:
    assert add(2, 5) == 7


def test_subtract_returns_difference() -> None:
    assert subtract(7, 3) == 4
