"""First-pass arrival detection (pure, no database).

Spec: docs/specs/2026-12-06-stop-arrivals.md §3. The track of one truck on one day is its GPS fixes plus
straight segments between consecutive fixes at most max_gap_s apart (time linear along the segment).
The arrival is the FIRST time inside the window that the track is within radius_m of the stop.
"""
import math
from collections.abc import Sequence
from dataclasses import dataclass

# Equirectangular projection around Taichung: error is far below GPS noise at city scale.
M_PER_DEG_LAT = 110_574.0
M_PER_DEG_LON_EQ = 111_320.0
LAT0 = 24.15


@dataclass(frozen=True)
class Fix:
    """One GPS fix, projected to metres. Times are epoch seconds."""
    t: float          # observed_at
    x: float
    y: float
    known_at: float   # collected_at: when we had the fix


@dataclass(frozen=True)
class Pass:
    arrived_at: float
    evidence_at: float
    min_dist_m: float
    n_passes: int
    method: str       # gps_point / gps_segment


@dataclass(frozen=True)
class _Inside:
    start: float
    end: float
    evidence_at: float
    method: str


def to_xy(lon: float, lat: float, lat0: float = LAT0) -> tuple[float, float]:
    return lon * M_PER_DEG_LON_EQ * math.cos(math.radians(lat0)), lat * M_PER_DEG_LAT


def _circle_hits(ax, ay, bx, by, sx, sy, r) -> tuple[float, float] | None:
    """Parameter range [u0, u1] within [0, 1] where segment a->b is within r of s, or None."""
    dx, dy = bx - ax, by - ay
    fx, fy = ax - sx, ay - sy
    a = dx * dx + dy * dy
    c = fx * fx + fy * fy - r * r
    if a == 0:
        return (0.0, 1.0) if c <= 0 else None
    b = 2 * (fx * dx + fy * dy)
    disc = b * b - 4 * a * c
    if disc < 0:
        return None
    sq = math.sqrt(disc)
    u0, u1 = max(0.0, (-b - sq) / (2 * a)), min(1.0, (-b + sq) / (2 * a))
    return (u0, u1) if u0 <= u1 else None


def _dist_on_segment(ax, ay, bx, by, sx, sy, u_lo, u_hi) -> float:
    """Closest distance from s to the part u in [u_lo, u_hi] of segment a->b."""
    dx, dy = bx - ax, by - ay
    a = dx * dx + dy * dy
    u = 0.0 if a == 0 else -((ax - sx) * dx + (ay - sy) * dy) / a
    u = min(max(u, u_lo), u_hi)
    return math.hypot(ax + u * dx - sx, ay + u * dy - sy)


def first_pass(fixes: Sequence[Fix], stop_xy: tuple[float, float], window: tuple[float, float],
               radius_m: float, max_gap_s: float, pass_sep_s: float) -> Pass | None:
    if not fixes:
        return None
    fixes = sorted(fixes, key=lambda f: f.t)
    sx, sy = stop_xy
    w0, w1 = window
    inside: list[_Inside] = []
    min_d = math.inf

    for f in fixes:
        if w0 <= f.t <= w1:
            d = math.hypot(f.x - sx, f.y - sy)
            min_d = min(min_d, d)
            if d <= radius_m:
                inside.append(_Inside(f.t, f.t, f.known_at, "gps_point"))

    for a, b in zip(fixes, fixes[1:]):
        dt = b.t - a.t
        if dt <= 0 or dt > max_gap_s or b.t < w0 or a.t > w1:
            continue
        # part of the segment inside the window
        u_lo, u_hi = max(0.0, (w0 - a.t) / dt), min(1.0, (w1 - a.t) / dt)
        min_d = min(min_d, _dist_on_segment(a.x, a.y, b.x, b.y, sx, sy, u_lo, u_hi))
        hit = _circle_hits(a.x, a.y, b.x, b.y, sx, sy, radius_m)
        if hit is None:
            continue
        u0, u1 = max(hit[0], u_lo), min(hit[1], u_hi)
        if u0 > u1:
            continue
        if u0 == 0.0:  # starts inside at fix a: already recorded as a point
            inside.append(_Inside(a.t, a.t + u1 * dt, a.known_at, "gps_point"))
        else:
            inside.append(_Inside(a.t + u0 * dt, a.t + u1 * dt, b.known_at, "gps_segment"))

    if not inside:
        return None
    # earliest entry; on a tie prefer the fix itself (known earlier)
    inside.sort(key=lambda i: (i.start, i.method != "gps_point", i.evidence_at))
    first = inside[0]
    n_passes, last_end = 1, first.end
    for i in inside[1:]:
        if i.start - last_end > pass_sep_s:
            n_passes += 1
        last_end = max(last_end, i.end)
    return Pass(arrived_at=first.start, evidence_at=first.evidence_at, min_dist_m=min_d,
                n_passes=n_passes, method=first.method)
