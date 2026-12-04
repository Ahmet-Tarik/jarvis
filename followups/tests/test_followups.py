"""Follow-up engine: capture, time parsing, tick retries/expiry (adapted scheduler logic),
Turkish reply parsing (adapted parse_approval_response), quiet hours. Temp DB only."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from followups.engine import capture, is_commitment, parse_reply, parse_when, tick  # noqa: E402
from followups.store import CommitmentStore  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 11, 10, 18, 57, tzinfo=UTC)  # 21:57 Istanbul


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_QUIET_START", "0")
    monkeypatch.setenv("JARVIS_QUIET_END", "8")
    s = CommitmentStore(tmp_path / "c.db")
    yield s
    s.close()


def test_detects_first_person_commitments_only():
    yes = ["Sevgilimi bu akşam 23:30'da WhatsApp'tan aramam lazım", "Yarın CV'mi güncelleyeceğim",
           "JARVIS, 20 dakika sonra annemi arayacağım", "Ödevi cumaya kadar bitireceğim",
           "Yarın spor yapcam", "akşam markete gidicem", "birazdan annemi arıcam"]
    no = ["Ne yapacağım bilmiyorum", "Yarın gelecek misin?", "20 dakika sonra hatırlat çamaşır",
          "Dışarıdayım, sonra konuşalım", "Bugün hava güzel", "hatırla: kahvem şekersiz",
          "Ecem aradı", "pencerenin camı kırıldı"]
    assert all(is_commitment(t) for t in yes), [t for t in yes if not is_commitment(t)]
    assert not any(is_commitment(t) for t in no), [t for t in no if is_commitment(t)]


def test_time_parsing_istanbul():
    assert parse_when("bu akşam 23:30'da", NOW).astimezone(UTC) == datetime(2026, 11, 10, 20, 30, tzinfo=UTC)
    assert parse_when("11 buçukta", NOW).astimezone(UTC) == datetime(2026, 11, 10, 20, 30, tzinfo=UTC)
    assert parse_when("20 dakika sonra", NOW) == NOW + timedelta(minutes=20)
    assert parse_when("yarın", NOW).astimezone(UTC) == datetime(2026, 11, 11, 7, 0, tzinfo=UTC)  # 10:00 TR
    assert parse_when("bunu yapacağım", NOW) is None
    after_midnight = datetime(2026, 11, 10, 21, 12, tzinfo=UTC)  # 00:12 TR on 11 Nov
    assert parse_when("yarın", after_midnight).astimezone(UTC) == datetime(2026, 11, 11, 7, 0, tzinfo=UTC)  # 11 Nov 10:00


def test_capture_schedules_check_after_due_and_dedups(store):
    r = capture(store, "Sevgilimi bu akşam 23:30'da aramam lazım", NOW)
    assert r and not r.duplicate
    assert r.commitment.next_check_at == "2026-11-10T20:45:00+00:00"  # 23:45 TR = due + 15 min
    again = capture(store, "Sevgilimi bu akşam 23:30'da aramam lazım", NOW)
    assert again.duplicate and again.commitment.id == r.commitment.id
    assert capture(store, "Bugün hava güzel", NOW) is None


def test_no_time_defaults_to_three_hours_and_respects_quiet_hours(store):
    r = capture(store, "CV'mi güncelleyeceğim", NOW)  # 21:57 + 3h = 00:57 → quiet → 08:00 TR
    assert r.commitment.next_check_at == "2026-11-11T05:00:00+00:00"


DAY = datetime(2026, 11, 10, 7, 0, tzinfo=UTC)  # 10:00 Istanbul — retries stay out of quiet hours


def test_tick_asks_once_then_retries_with_backoff_then_expires(store):
    c = capture(store, "20 dakika sonra annemi arayacağım", DAY).commitment
    t1 = DAY + timedelta(minutes=36)            # due + 15 min passed
    msg = tick(store, t1)
    assert "«20 dakika sonra annemi arayacağım»" in msg and "Yapabildiniz mi" in msg
    assert tick(store, t1 + timedelta(minutes=1)) == "NO_REPLY"   # no duplicate ask
    msg2 = tick(store, t1 + timedelta(hours=2, minutes=1))        # unanswered → retry (cf. stall retry)
    assert "Tekrar soruyorum" in msg2
    msg3 = tick(store, t1 + timedelta(hours=14, minutes=2))   # 2nd retry +12h → 00:3x TR is quiet → 08:00
    assert msg3 == "NO_REPLY"
    msg3 = tick(store, datetime(2026, 11, 11, 5, 1, tzinfo=UTC))
    assert "Tekrar soruyorum" in msg3
    final = tick(store, datetime(2026, 11, 11, 18, 0, tzinfo=UTC))  # 21:00 TR next day (after the 20:01 check)
    assert final == "NO_REPLY"                                       # expiry is silent
    assert store.get(c.id).status == "expired"


def test_quiet_hours_hold_asks(store):
    capture(store, "20 dakika sonra annemi arayacağım", NOW)
    night = datetime(2026, 11, 10, 22, 30, tzinfo=UTC)  # 01:30 TR
    assert tick(store, night) == "NO_REPLY"
    assert "Yapabildiniz mi" in tick(store, datetime(2026, 11, 11, 5, 1, tzinfo=UTC))  # 08:01 TR


def test_turkish_replies_resolve_latest_asked(store):
    c = capture(store, "20 dakika sonra annemi arayacağım", NOW).commitment
    t1 = NOW + timedelta(minutes=36)
    tick(store, t1)
    assert parse_reply(store, "Bugün çok yoğundu ama annemle uzun uzun konuştuk, sonra da işe döndüm ve akşam spora gittim", t1) is None
    r = parse_reply(store, "yaptım", t1 + timedelta(minutes=5))
    assert r.action == "done" and store.get(c.id).status == "done"
    assert parse_reply(store, "yaptım", t1 + timedelta(minutes=6)) is None  # nothing asked anymore


def test_vazgec_right_after_capture_undoes_it(store):
    c = capture(store, "Yarın CV'mi güncelleyeceğim", DAY).commitment
    r = parse_reply(store, "vazgeç", DAY + timedelta(minutes=2))
    assert r.action == "drop" and store.get(c.id).status == "dropped"
    capture(store, "Ödevi cumaya kadar bitireceğim", DAY)
    assert parse_reply(store, "vazgeç", DAY + timedelta(minutes=30)) is None  # too late for implicit undo


def test_not_yet_postpone_drop_and_explicit_id(store):
    a = capture(store, "20 dakika sonra annemi arayacağım", DAY).commitment
    b = capture(store, "30 dakika sonra ödevi göndereceğim", DAY).commitment
    t1 = DAY + timedelta(minutes=50)
    msg = tick(store, t1)
    assert f"[{a.id}]" in msg and f"[{b.id}]" in msg
    r = parse_reply(store, f"[{a.id}] henüz değil", t1)
    assert r.action == "not_yet" and store.get(a.id).status == "open"
    r = parse_reply(store, f"{b.id} vazgeç", t1)
    assert r.action == "drop" and store.get(b.id).status == "dropped"
    tick(store, t1 + timedelta(hours=2, minutes=1))
    r = parse_reply(store, "ertele", t1 + timedelta(hours=2, minutes=2))
    assert r.action == "postpone" and store.get(a.id).next_check_at == "2026-11-11T07:00:00+00:00"


@pytest.mark.parametrize("reply,action", [
    ("sil lütfen artık lazım değil", "drop"),
    ("ya boşver onu", "drop"), ("Vazgec", "drop"), ("iptal et", "drop"), ("sil", "drop"),
    ("yaptim", "done"), ("evet hallettim", "done"), ("az önce yaptım", "done"),
    ("henuz degil", "not_yet"), ("bugün yapamadım", "not_yet"), ("bunu yarın sor", "postpone"),
])
def test_natural_and_ascii_replies_are_understood(store, reply, action):
    c = capture(store, "20 dakika sonra annemi arayacağım", DAY).commitment
    t1 = DAY + timedelta(minutes=36)
    tick(store, t1)
    r = parse_reply(store, reply, t1 + timedelta(minutes=1))
    assert r is not None and r.action == action and r.commitment.id == c.id


@pytest.mark.parametrize("text", ["silah sesleri duydum", "sence bunu yaptım mı?", "bugün hava güzel", "toplantı iptal oldu mu?"])
def test_unrelated_short_messages_do_not_resolve(store, text):
    c = capture(store, "20 dakika sonra annemi arayacağım", DAY).commitment
    t1 = DAY + timedelta(minutes=36)
    tick(store, t1)
    assert parse_reply(store, text, t1 + timedelta(minutes=1)) is None
    assert store.get(c.id).status == "asked"


def test_model_driven_add_needs_no_keywords_and_takes_iso_time(store):
    from followups.engine import add_explicit, set_status
    r = add_explicit(store, "Yarın spor yapacağım", "2026-11-11T18:00", DAY)   # brain normalised "spor ypcam"
    assert not r.duplicate and r.commitment.origin == "brain"
    assert r.commitment.next_check_at == "2026-11-11T15:15:00+00:00"            # 18:00 TR + 15 min
    assert add_explicit(store, "Yarın spor yapacağım", None, DAY).duplicate
    no_time = add_explicit(store, "Faturayı ödemek", None, DAY)                 # no verb ending at all
    assert no_time.commitment.next_check_at == "2026-11-10T10:00:00+00:00"      # now + 3 h
    assert set_status(store, r.commitment.id, "drop").status == "dropped"
    assert set_status(store, r.commitment.id, "done") is None                   # already closed
    assert set_status(store, no_time.commitment.id, "not_yet").status == "open"
    with pytest.raises(ValueError):
        set_status(store, no_time.commitment.id, "explode")


def test_nag_reminder_asks_5_min_after_due_then_10_then_30(store):
    from followups.engine import add_explicit
    c = add_explicit(store, "Çamaşırları makineden al", "2026-11-10T10:50", DAY, origin="nag").commitment  # DAY = 10:00 TR
    due = datetime(2026, 11, 10, 7, 50, tzinfo=UTC)
    assert tick(store, due + timedelta(minutes=4)) == "NO_REPLY"
    first = tick(store, due + timedelta(minutes=6))
    assert "Çamaşırları makineden al — halledebildiniz mi" in first
    assert tick(store, due + timedelta(minutes=12)) == "NO_REPLY"
    assert "Tekrar soruyorum" in tick(store, due + timedelta(minutes=17))      # +10 min
    assert tick(store, due + timedelta(minutes=40)) == "NO_REPLY"               # 2 asks max, then silent
    assert store.get(c.id).status == "expired"


def test_nag_answered_after_second_ask(store):
    from followups.engine import add_explicit
    c = add_explicit(store, "Çamaşırları makineden al", "2026-11-10T10:50", DAY, origin="nag").commitment
    due = datetime(2026, 11, 10, 7, 50, tzinfo=UTC)
    tick(store, due + timedelta(minutes=6)); tick(store, due + timedelta(minutes=17))
    r = parse_reply(store, "baktım", due + timedelta(minutes=18))
    assert r is not None and r.action == "done" and store.get(c.id).status == "done"
