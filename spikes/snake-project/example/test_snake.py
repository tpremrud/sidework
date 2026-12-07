from snake import next_head


def test_right_wall_collision():
    # A four-column board has cells 0 through 3.
    actual = next_head(head=(3, 1), direction=(1, 0), board=(4, 3))
    assert actual is None, f"expected a collision, got position {actual}"
