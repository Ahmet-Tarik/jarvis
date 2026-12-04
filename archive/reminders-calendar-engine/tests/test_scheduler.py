"""Scheduler rules: exact timing, dedup, sleep catch-up, start grace, cancel/move."""
from datetime import datetime, timedelta, timezone

from jarvis_reminders.model import Occurrence
from jarvis_reminders.scheduler import plan

UTC = timezone.utc
START = datetime(2026, 11, 11, 9, 20, tzinfo=UTC)
OFFSETS = [30, 10, 5]


def meeting(start=START, uid="m1", cancelled=False):
    return Occurrence(uid=uid, start_utc=start, end_utc=start + timedelta(minutes=15),
                      title="Daily Sync", cancelled=cancelled)


def at(minutes_before):
    return START - timedelta(minutes=minutes_before)


class Sim:
    """Replays the scheduler like the 60-second launchd loop would, keeping state."""

    def __init__(self):
        self.done: set[str] = set()
        self.sent = []

    def tick(self, now, occs, reminded=(), trust=True):
        p = plan(occs, now, OFFSETS, self.done, reminded_upcoming=reminded, trust_absence=trust)
        for r in p.send + p.skip:
            self.done.add(r.key)
        self.sent.extend(p.send)
        return p


def test_fires_30_10_5_exactly_once_each_minute_by_minute():
    sim = Sim()
    now = at(45)
    while now < START + timedelta(minutes=20):
        sim.tick(now, [meeting()])
        now += timedelta(minutes=1)
    assert [(r.offset_min, r.kind, r.late) for r in sim.sent] == [(30, "reminder", False), (10, "reminder", False), (5, "reminder", False)]


def test_nothing_before_first_offset():
    assert plan([meeting()], at(31), OFFSETS, set()).send == []


def test_repeated_checks_same_minute_do_not_duplicate():
    sim = Sim()
    for _ in range(5):
        sim.tick(at(30), [meeting()])
    assert len(sim.sent) == 1


def test_wake_from_sleep_sends_only_most_urgent_and_marks_late():
    sim = Sim()
    p = sim.tick(at(7), [meeting()])  # 30 and 10 both due; Mac was asleep
    assert [(r.offset_min, r.late) for r in p.send] == [(10, True)]
    assert [r.offset_min for r in p.skip] == [30]
    sim.tick(at(5), [meeting()])
    assert [r.offset_min for r in sim.sent] == [10, 5]


def test_meeting_started_within_grace_sends_single_started_alert():
    sim = Sim()
    p = sim.tick(START + timedelta(minutes=2), [meeting()])
    assert [(r.kind, r.offset_min) for r in p.send] == [("started", 5)]
    assert sim.tick(START + timedelta(minutes=3), [meeting()]).send == []


def test_too_late_stays_silent():
    assert plan([meeting()], START + timedelta(minutes=6), OFFSETS, set()).send == []


def test_cancelled_occurrence_never_fires():
    assert plan([meeting(cancelled=True)], at(5), OFFSETS, set()).send == []


def test_cancellation_after_reminder_sends_one_notice():
    sim = Sim()
    sim.tick(at(30), [meeting()])
    reminded = [meeting()]
    p = sim.tick(at(20), [], reminded=reminded)
    assert [(r.kind, r.new_start_utc) for r in p.send] == [("cancelled", None)]
    assert sim.tick(at(19), [], reminded=reminded).send == []


def test_reschedule_sends_moved_notice_then_reminders_for_new_time():
    sim = Sim()
    sim.tick(at(30), [meeting()])
    new_start = START + timedelta(hours=1)
    p = sim.tick(at(25), [meeting(start=new_start)], reminded=[meeting()])
    assert [(r.kind, r.new_start_utc) for r in p.send] == [("cancelled", new_start)]
    p = sim.tick(new_start - timedelta(minutes=30), [meeting(start=new_start)], reminded=[meeting()])
    assert [(r.kind, r.offset_min, r.occurrence.start_utc) for r in p.send] == [("reminder", 30, new_start)]


def test_untrusted_fetch_never_infers_cancellation():
    sim = Sim()
    sim.tick(at(30), [meeting()])
    assert sim.tick(at(20), [], reminded=[meeting()], trust=False).send == []


def test_cancelled_daily_occurrence_not_mistaken_for_move_to_next_day():
    sim = Sim()
    sim.tick(at(30), [meeting()])
    tomorrow = meeting(start=START + timedelta(days=1))
    p = sim.tick(at(20), [tomorrow], reminded=[meeting()])
    assert [(r.kind, r.new_start_utc) for r in p.send] == [("cancelled", None)]


def test_two_overlapping_meetings_each_get_reminders():
    a, b = meeting(uid="a"), meeting(uid="b", start=START + timedelta(minutes=5))
    p = plan([a, b], START - timedelta(minutes=10), OFFSETS, set())
    assert sorted((r.occurrence.uid, r.offset_min) for r in p.send) == [("a", 10), ("b", 30)]
