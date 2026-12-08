from app.core.rate_limit import RateLimiter


def test_allows_up_to_limit_then_blocks():
    rl = RateLimiter(limit=10)
    assert all(rl.allow(now=100.0 + i) for i in range(10))
    assert rl.allow(now=110.0) is False


def test_recovers_after_window():
    rl = RateLimiter(limit=2)
    assert rl.allow(now=0.0) and rl.allow(now=1.0)
    assert rl.allow(now=59.9) is False
    assert rl.allow(now=60.5) is True  # the call at 0.0 has left the window
