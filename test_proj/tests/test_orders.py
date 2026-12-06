from orders import total


def test_total():
    assert total([1, 2, 3]) == 6


# fake_test: never asserts anything
def test_total_runs():
    total([1, 2, 3])
