from datetime import date, datetime, time, timedelta

import pytest

from app.api.schemas import EtaStatus
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.eta.service import estimate, estimate_many

DAY = date(2026, 11, 2)  # Monday
CAR = "KED-0001"
EVENING = [(1, "general", time(19, 0), time(19, 0))]


def T(h, m, day=DAY):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TAIPEI)


def weeks_ago(n):
    return DAY - timedelta(weeks=n)


def offsets():
    s = get_settings()
    return timedelta(minutes=s.schedule_offset_low_min), timedelta(minutes=s.schedule_offset_high_min)


@pytest.fixture
def stop(add_stop):
    return add_stop(1, dlat=0, slots=EVENING)


@pytest.fixture
def with_history(stop, add_arrival):
    for n, minute in ((1, 0), (2, 10), (3, 20)):
        add_arrival(stop, weeks_ago(n), T(19, minute, weeks_ago(n)))
    return stop


def test_no_general_slot_today_is_no_data(db_session, add_stop):
    sid = add_stop(1, slots=[(2, "general", time(19, 0), time(19, 0)), (1, "recycle", time(19, 0), time(19, 0))])
    e = estimate(db_session, sid, T(18, 0))
    assert e.status == EtaStatus.no_data
    assert e.eta is None and e.scheduled_start is None and e.scheduled_end is None


def test_holiday_is_no_data(db_session, add_stop):
    holiday = date(2026, 10, 10)  # Saturday
    sid = add_stop(1, slots=[(6, "general", time(19, 0), time(19, 0))])
    assert estimate(db_session, sid, T(18, 0, holiday)).status == EtaStatus.no_data


def test_schedule_only(db_session, stop):
    low, high = offsets()
    e = estimate(db_session, stop, T(18, 0))
    assert e.status == EtaStatus.schedule_only
    assert (e.eta, e.eta_low, e.eta_high) == (T(19, 0), T(19, 0) + low, T(19, 0) + high)
    assert e.method == "schedule"
    assert (e.scheduled_start, e.scheduled_end) == (T(19, 0), T(19, 0))
    assert e.data_time is None


def test_historical(db_session, with_history):
    e = estimate(db_session, with_history, T(18, 0))
    assert e.status == EtaStatus.historical
    assert (e.eta, e.eta_low, e.eta_high, e.method) == (T(19, 10), T(19, 0), T(19, 20), "historical_avg")


def test_use_history_false_forces_schedule(db_session, with_history):
    e = estimate_many(db_session, [with_history], T(18, 0), use_history=False)[with_history]
    assert e.status == EtaStatus.schedule_only


def test_history_before_cuts_history(db_session, with_history):
    e = estimate_many(db_session, [with_history], T(18, 0), history_before=weeks_ago(2))[with_history]
    assert e.status == EtaStatus.schedule_only


def test_passed_by_arrival_record(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(18, 48), evidence_at=T(18, 50))
    e = estimate(db_session, stop, T(19, 0))
    assert e.status == EtaStatus.passed
    assert e.eta is None and e.eta_low is None and e.eta_high is None
    assert e.scheduled_start == T(19, 0)


def test_arrival_with_future_evidence_is_ignored(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(19, 3), evidence_at=T(19, 10))
    assert estimate(db_session, stop, T(19, 5)).status == EtaStatus.schedule_only


def test_maybe_passed_after_eta_high(db_session, stop):
    _, high = offsets()
    assert estimate(db_session, stop, T(19, 0) + high).status == EtaStatus.schedule_only
    e = estimate(db_session, stop, T(19, 1) + high)
    assert e.status == EtaStatus.maybe_passed
    assert e.eta is None and e.seen_at is None
    assert e.scheduled_start == T(19, 0)
    assert estimate(db_session, stop, T(19, 45)).status == EtaStatus.maybe_passed  # slot end + 45
    assert estimate(db_session, stop, T(19, 46)).status == EtaStatus.passed


def test_stale(db_session, stop, add_ping):
    add_ping(CAR, 0.01, T(17, 0))
    e = estimate(db_session, stop, T(18, 0))
    assert e.status == EtaStatus.stale
    assert e.data_time == T(17, 0)
    assert e.method == "schedule" and e.eta == T(19, 0)


def test_future_gps_is_not_used(db_session, stop, add_ping):
    add_ping(CAR, 0.01, T(17, 0))
    add_ping(CAR, 0.01, T(18, 30))  # after at
    assert estimate(db_session, stop, T(18, 0)).data_time == T(17, 0)


def test_no_gps_today_is_not_stale(db_session, stop, add_ping):
    add_ping(CAR, 0.01, T(19, 0, DAY - timedelta(days=1)))
    assert estimate(db_session, stop, T(18, 0)).status == EtaStatus.schedule_only


def test_stop_without_car_licence_uses_schedule(db_session, add_stop, add_ping):
    sid = add_stop(1, slots=EVENING, car_licence=None)
    add_ping(CAR, 0.01, T(17, 0))
    assert estimate(db_session, sid, T(18, 0)).status == EtaStatus.schedule_only


def test_hidden_and_unknown_stops_are_absent(db_session, add_stop):
    suspect = add_stop(1, level="suspect", slots=EVENING)
    unlocated = add_stop(2, with_geom=False, slots=EVENING)
    visible = add_stop(3, slots=EVENING)
    result = estimate_many(db_session, [suspect, unlocated, visible, 999999999], T(18, 0))
    assert set(result) == {visible}
    assert estimate(db_session, suspect, T(18, 0)) is None
    assert estimate(db_session, 999999999, T(18, 0)) is None


# --- live: today's delay (spec §4.3) ---------------------------------------------------------

@pytest.fixture
def route(add_stop):
    """Stops A (18:40) and B (19:00) on the same truck."""
    a = add_stop(10, dlat=0.01, slots=[(1, "general", time(18, 40), time(18, 40))])
    b = add_stop(11, dlat=0, slots=EVENING)
    return a, b


def shifted(minutes, base=T(19, 0)):
    low, high = offsets()
    d = timedelta(minutes=minutes)
    return base + d, base + low + d, base + high + d


def test_live_shifts_by_todays_delay(db_session, route, add_arrival, add_ping):
    a, b = route
    add_arrival(a, DAY, T(18, 50), evidence_at=T(18, 52))  # 10 min late
    add_ping(CAR, 0.005, T(18, 55))
    e = estimate(db_session, b, T(18, 56))
    assert e.status == EtaStatus.live
    assert e.method == "delay_shift"
    assert (e.eta, e.eta_low, e.eta_high) == shifted(10)
    assert e.data_time == T(18, 55)
    assert (e.scheduled_start, e.scheduled_end) == (T(19, 0), T(19, 0))


def test_live_works_for_a_single_stop_request(db_session, route, add_arrival, add_ping):
    # the delay comes from stop A even though only B is asked about
    a, b = route
    add_arrival(a, DAY, T(18, 50), evidence_at=T(18, 52))
    add_ping(CAR, 0.005, T(18, 55))
    assert set(estimate_many(db_session, [b], T(18, 56))) == {b}
    assert estimate_many(db_session, [b], T(18, 56))[b].status == EtaStatus.live


def test_live_needs_fresh_gps(db_session, route, add_arrival, add_ping):
    a, b = route
    add_arrival(a, DAY, T(18, 25), evidence_at=T(18, 30))
    add_ping(CAR, 0.005, T(18, 30))
    assert estimate(db_session, b, T(18, 56)).status == EtaStatus.stale


def test_live_needs_an_arrival_today(db_session, route, add_ping):
    _, b = route
    add_ping(CAR, 0.005, T(18, 55))
    assert estimate(db_session, b, T(18, 56)).status == EtaStatus.schedule_only


def test_live_ignores_arrival_with_future_evidence(db_session, route, add_arrival, add_ping):
    a, b = route
    add_arrival(a, DAY, T(18, 50), evidence_at=T(18, 58))
    add_ping(CAR, 0.005, T(18, 55))
    assert estimate(db_session, b, T(18, 56)).status == EtaStatus.schedule_only


def test_live_ignores_other_cars_arrivals(db_session, add_stop, add_arrival, add_ping):
    a = add_stop(10, dlat=0.01, slots=[(1, "general", time(18, 40), time(18, 40))], car_licence="XXX-9999")
    b = add_stop(11, dlat=0, slots=EVENING)
    add_arrival(a, DAY, T(18, 50), car="XXX-9999")
    add_ping(CAR, 0.005, T(18, 55))
    assert estimate(db_session, b, T(18, 56)).status == EtaStatus.schedule_only


def test_use_live_false(db_session, route, add_arrival, add_ping):
    a, b = route
    add_arrival(a, DAY, T(18, 50), evidence_at=T(18, 52))
    add_ping(CAR, 0.005, T(18, 55))
    e = estimate_many(db_session, [b], T(18, 56), use_live=False)[b]
    assert e.status == EtaStatus.schedule_only


def test_delay_uses_schedule_baseline_for_stops_without_history(db_session, route, add_arrival, add_ping):
    a, b = route
    for n, minute in ((1, 0), (2, 10), (3, 20)):  # B's history: 19:00 / 19:10 / 19:20
        add_arrival(b, weeks_ago(n), T(19, minute, weeks_ago(n)))
    add_arrival(a, DAY, T(18, 50), evidence_at=T(18, 52))  # A has no history: +10 vs its 18:40 slot
    add_ping(CAR, 0.005, T(18, 55))
    e = estimate(db_session, b, T(18, 56))
    assert e.status == EtaStatus.live
    assert (e.eta, e.eta_low, e.eta_high) == (T(19, 20), T(19, 10), T(19, 30))


def test_live_maybe_passed_after_shifted_high(db_session, route, add_arrival, add_ping):
    a, b = route
    add_arrival(a, DAY, T(18, 50), evidence_at=T(18, 52))
    _, _, high = shifted(10)
    add_ping(CAR, 0.005, high - timedelta(minutes=1))
    assert estimate(db_session, b, high).status == EtaStatus.live
    add_ping(CAR, 0.005, high)
    assert estimate(db_session, b, high + timedelta(minutes=1)).status == EtaStatus.maybe_passed


def test_delay_is_median_of_last_three(db_session, add_stop, add_arrival, add_ping):
    b = add_stop(11, dlat=0, slots=EVENING)
    # delays +2, +4, +20, +6 in arrival order -> last three (+4, +20, +6) -> median +6
    for i, (slot, arrived) in enumerate([((18, 0), (18, 2)), ((18, 10), (18, 14)),
                                         ((18, 10), (18, 30)), ((18, 30), (18, 36))]):
        sid = add_stop(20 + i, dlat=0.01 + i * 0.001, slots=[(1, "general", time(*slot), time(*slot))])
        add_arrival(sid, DAY, T(*arrived))
    add_ping(CAR, 0.005, T(18, 55))
    assert estimate(db_session, b, T(18, 56)).eta == T(19, 6)


def test_delay_ignores_arrivals_older_than_window(db_session, route, add_arrival, add_ping):
    a, b = route
    add_arrival(a, DAY, T(17, 50))  # 66 min before at
    add_ping(CAR, 0.005, T(18, 55))
    assert estimate(db_session, b, T(18, 56)).status == EtaStatus.schedule_only


# --- redetect_today: evaluation sees only GPS up to `at` -------------------------------------

def test_redetect_today_passes_from_gps_before_at(db_session, stop, add_ping):
    add_ping(CAR, 0.0005, T(18, 55))  # ~55 m, no stop_arrivals row yet
    assert estimate(db_session, stop, T(19, 0)).status == EtaStatus.schedule_only
    e = estimate_many(db_session, [stop], T(19, 0), redetect_today=True)[stop]
    assert e.status == EtaStatus.passed


def test_redetect_today_ignores_stored_arrivals(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(18, 40), evidence_at=T(18, 45))  # no GPS behind it
    e = estimate_many(db_session, [stop], T(19, 0), redetect_today=True)[stop]
    assert e.status == EtaStatus.schedule_only


def test_redetect_today_feeds_live_delay(db_session, route, add_ping):
    a, b = route
    add_ping(CAR, 0.01, T(18, 50))  # passes A (18:40 slot) 10 min late
    add_ping(CAR, 0.005, T(18, 55))
    e = estimate_many(db_session, [b], T(18, 56), redetect_today=True)[b]
    assert e.status == EtaStatus.live
    assert e.eta == T(19, 10)


# --- maybe_passed (docs/specs/2026-12-08-eta-maybe-passed-design.md §5.2) ---------------------

def add_history(add_arrival, stop_id, hh, mm, early=None):
    """4 Monday arrivals at hh:mm in weeks 1..4; the week-1 one also had an early pass at `early`."""
    for n in range(1, 5):
        d = weeks_ago(n)
        add_arrival(stop_id, d, T(hh, mm, d), early_pass_at=T(*early, d) if early and n == 1 else None)


@pytest.fixture
def habit_stop(stop, add_arrival):
    """1 of 4 past days had an early pass (rate 0.25); history mean / low / high all 19:00."""
    add_history(add_arrival, stop, 19, 0, early=(18, 40))
    return stop


def test_habit_early_pass_is_maybe_passed(db_session, habit_stop, add_arrival):
    add_arrival(habit_stop, DAY, T(18, 44), evidence_at=T(18, 46))
    e = estimate(db_session, habit_stop, T(18, 50))
    assert e.status == EtaStatus.maybe_passed
    assert e.seen_at == T(18, 44)
    assert (e.eta, e.eta_low, e.eta_high, e.method) == (T(19, 0), T(19, 0), T(19, 0), "historical_avg")
    assert e.scheduled_start == T(19, 0)


def test_habit_maybe_past_eta_high_has_no_eta(db_session, habit_stop, add_arrival):
    add_arrival(habit_stop, DAY, T(18, 44), evidence_at=T(18, 46))
    e = estimate(db_session, habit_stop, T(19, 5))
    assert e.status == EtaStatus.maybe_passed
    assert e.seen_at == T(18, 44)
    assert e.eta is None and e.eta_high is None


def test_habit_maybe_ends_after_slot_end_plus_45(db_session, habit_stop, add_arrival):
    add_arrival(habit_stop, DAY, T(18, 44), evidence_at=T(18, 46))
    assert estimate(db_session, habit_stop, T(19, 45)).status == EtaStatus.maybe_passed
    assert estimate(db_session, habit_stop, T(19, 46)).status == EtaStatus.passed


@pytest.mark.parametrize("arrived", [T(18, 50), T(18, 52)])  # 18:50 is exactly s0 - 10: not early
def test_habit_late_pass_is_passed(db_session, habit_stop, add_arrival, arrived):
    add_arrival(habit_stop, DAY, arrived)
    assert estimate(db_session, habit_stop, T(18, 55)).status == EtaStatus.passed


def test_non_habit_early_pass_is_passed(db_session, stop, add_arrival):
    add_history(add_arrival, stop, 19, 0)
    add_arrival(stop, DAY, T(18, 44))
    assert estimate(db_session, stop, T(18, 50)).status == EtaStatus.passed


def test_habit_respects_history_before(db_session, habit_stop, add_arrival):
    add_arrival(habit_stop, DAY, T(18, 44))
    e = estimate_many(db_session, [habit_stop], T(18, 50), history_before=weeks_ago(2))[habit_stop]
    assert e.status == EtaStatus.passed  # only weeks 3 and 4 are before the cut


def test_use_history_false_ignores_habit(db_session, habit_stop, add_arrival):
    add_arrival(habit_stop, DAY, T(18, 44))
    e = estimate_many(db_session, [habit_stop], T(18, 50), use_history=False)[habit_stop]
    assert e.status == EtaStatus.passed


def test_habit_redetect_from_gps(db_session, habit_stop, add_ping):
    add_ping(CAR, 0.0005, T(18, 44))  # ~55 m
    e = estimate_many(db_session, [habit_stop], T(18, 50), redetect_today=True)[habit_stop]
    assert e.status == EtaStatus.maybe_passed
    assert e.seen_at == T(18, 44)


def test_habit_is_per_stop_in_one_call(db_session, habit_stop, add_stop, add_arrival):
    other = add_stop(2, dlat=0.002, slots=EVENING)
    for sid in (habit_stop, other):
        add_arrival(sid, DAY, T(18, 44))
    result = estimate_many(db_session, [habit_stop, other], T(18, 50))
    assert [result[habit_stop].status, result[other].status] == [EtaStatus.maybe_passed, EtaStatus.passed]


def test_maybe_window_uses_slot_end(db_session, add_stop):
    sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 30))])
    _, high = offsets()
    assert estimate(db_session, sid, T(19, 31) + high).status == EtaStatus.maybe_passed
    assert estimate(db_session, sid, T(20, 15)).status == EtaStatus.maybe_passed
    assert estimate(db_session, sid, T(20, 16)).status == EtaStatus.passed


@pytest.fixture
def long_slot_habit_stop(add_stop, add_arrival):
    """A habit stop whose slot has length: 19:00-19:30 (s0 = 19:00, s1 = 19:30)."""
    sid = add_stop(1, dlat=0, slots=[(1, "general", time(19, 0), time(19, 30))])
    add_history(add_arrival, sid, 19, 0, early=(18, 40))
    return sid


def test_habit_maybe_window_on_a_slot_with_length(db_session, long_slot_habit_stop, add_arrival):
    add_arrival(long_slot_habit_stop, DAY, T(18, 44), evidence_at=T(18, 46))
    # latest = slot END + 45 = 20:15 (slot start + 45 would end at 19:45)
    e = estimate(db_session, long_slot_habit_stop, T(20, 15))
    assert (e.status, e.seen_at) == (EtaStatus.maybe_passed, T(18, 44))
    assert estimate(db_session, long_slot_habit_stop, T(20, 16)).status == EtaStatus.passed


def test_habit_early_cutoff_uses_slot_start(db_session, long_slot_habit_stop, add_arrival):
    # 18:52 is not before s0 - 10 = 18:50; with the slot end it would be (cutoff 19:20) and be held
    add_arrival(long_slot_habit_stop, DAY, T(18, 52), evidence_at=T(18, 54))
    assert estimate(db_session, long_slot_habit_stop, T(19, 0)).status == EtaStatus.passed


def test_held_pass_does_not_feed_delay(db_session, route, add_arrival, add_ping):
    a, b = route
    add_history(add_arrival, a, 18, 40, early=(18, 20))
    add_arrival(a, DAY, T(18, 25), evidence_at=T(18, 27))  # 15 min early at a habit stop: held
    add_ping(CAR, 0.005, T(18, 55))
    assert estimate(db_session, b, T(18, 56)).status == EtaStatus.schedule_only  # not live (-15 min)
