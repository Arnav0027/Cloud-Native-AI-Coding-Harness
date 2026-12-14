from cart import total


def test_total_no_discount():
    assert total([("a", 10, 2), ("b", 5, 1)]) == 25


def test_total_discount():
    assert total([("a", 10, 2), ("b", 5, 1)], 10) == 22.5


def test_single_item():
    assert total([("a", 3, 3)]) == 9
