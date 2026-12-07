def next_head(head, direction, board):
    """Return the next position, or None when the snake hits a wall."""
    x = head[0] + direction[0]
    y = head[1] + direction[1]
    width, height = board
    if x < 0 or x > width or y < 0 or y >= height:
        return None
    return x, y
