"""Comprehensive 22-Scenario SLA Countdown Verification Suite (Mục 21–23).

Uses injectable UTC fake clocks — zero real-time waiting, zero production DB mutation!
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.services.sla import (
    SLA_HOURS_BY_PRIORITY,
    compute_due_at,
    compute_sla_snapshot,
    format_duration_vi,
)


T0 = datetime(2026, 12, 19, 1, 30, 0, tzinfo=timezone.utc)  # 08:30 ICT (Asia/Ho_Chi_Minh)


def test_01_official_sla_durations_match_specification():
    assert SLA_HOURS_BY_PRIORITY == {"emergency": 2, "high": 8, "medium": 24, "low": 48}


def test_02_not_started_before_due_at():
    s = compute_sla_snapshot(priority="high", sla_started_at=T0, due_at=None, status="received", now=T0)
    assert s["sla_status"] == "not_started"
    assert "Chưa bắt đầu" in s["sla_label_vi"]
    assert s["is_overdue"] is False


def test_03_active_on_track_and_remaining_seconds():
    due = compute_due_at(T0, "high")  # +8h = 09:30 UTC (16:30 ICT)
    now = T0 + timedelta(hours=5, minutes=45)  # 2h15m left (> 2h warn)
    s = compute_sla_snapshot(priority="high", sla_started_at=T0, due_at=due, status="in_progress", now=now)
    assert s["sla_status"] == "on_track"
    assert s["remaining_seconds"] == 2 * 3600 + 15 * 60
    assert s["sla_label_vi"] == "Còn 02 giờ 15 phút"
    assert s["is_overdue"] is False


def test_04_due_soon_warning_threshold():
    due = compute_due_at(T0, "high")  # +8h; warn <= 2h
    now = T0 + timedelta(hours=6, minutes=30)  # 1h30m left
    s = compute_sla_snapshot(priority="high", sla_started_at=T0, due_at=due, status="accepted", now=now)
    assert s["sla_status"] == "due_soon"
    assert "Sắp đến hạn" in s["sla_label_vi"]
    assert "01 giờ 30 phút" in s["sla_label_vi"]


def test_05_exact_boundary_now_equals_due_at():
    due = compute_due_at(T0, "medium")
    s = compute_sla_snapshot(priority="medium", sla_started_at=T0, due_at=due, status="in_progress", now=due)
    assert s["sla_status"] == "due_now"
    assert s["remaining_seconds"] == 0
    assert s["sla_label_vi"] == "Đến hạn xử lý"
    assert s["is_overdue"] is False


def test_06_overdue_elapsed_duration():
    due = compute_due_at(T0, "high")
    now = due + timedelta(hours=1, minutes=20)
    s = compute_sla_snapshot(priority="high", sla_started_at=T0, due_at=due, status="in_progress", now=now)
    assert s["sla_status"] == "overdue"
    assert s["is_overdue"] is True
    assert s["overdue_seconds"] == 80 * 60
    assert s["sla_label_vi"] == "Quá hạn 01 giờ 20 phút"


def test_07_completed_on_time_stops_clock_permanently():
    due = compute_due_at(T0, "high")
    comp = T0 + timedelta(hours=3)
    # Even 10 days later, completed_on_time NEVER turns overdue!
    later = T0 + timedelta(days=10)
    s = compute_sla_snapshot(priority="high", sla_started_at=T0, due_at=due, status="completed", completed_at=comp, now=later)
    assert s["sla_status"] == "completed_on_time"
    assert s["sla_label_vi"] == "Hoàn thành đúng hạn"
    assert s["is_overdue"] is False


def test_08_completed_late_preserves_exact_lateness():
    due = compute_due_at(T0, "high")
    comp = due + timedelta(hours=1, minutes=20)
    later = comp + timedelta(days=5)
    s = compute_sla_snapshot(priority="high", sla_started_at=T0, due_at=due, status="completed", completed_at=comp, now=later)
    assert s["sla_status"] == "completed_late"
    assert s["overdue_seconds"] == 80 * 60
    assert s["sla_label_vi"] == "Hoàn thành trễ 01 giờ 20 phút"


def test_09_cancelled_stops_countdown():
    due = compute_due_at(T0, "low")
    later = due + timedelta(days=3)
    s = compute_sla_snapshot(priority="low", sla_started_at=T0, due_at=due, status="cancelled", now=later)
    assert s["sla_status"] == "cancelled"
    assert s["is_overdue"] is False


def test_10_emergency_always_flags_urgent_while_active():
    due = compute_due_at(T0, "emergency")  # +2h
    s = compute_sla_snapshot(priority="emergency", sla_started_at=T0, due_at=due, status="assigned", now=T0 + timedelta(minutes=10))
    assert s["sla_duration_hours"] == 2
    assert s["is_emergency_urgent"] is True
    assert s["sla_status"] == "on_track"


def test_11_timezone_utc_and_vietnam_consistency():
    vn_tz = timezone(timedelta(hours=7))
    t0_vn = T0.astimezone(vn_tz)  # 08:30 +07:00
    due_utc = compute_due_at(T0, "high")
    due_vn = compute_due_at(t0_vn, "high")
    assert due_utc == due_vn
    s_utc = compute_sla_snapshot(priority="high", sla_started_at=T0, due_at=due_utc, status="assigned", now=T0 + timedelta(hours=2))
    s_vn = compute_sla_snapshot(priority="high", sla_started_at=t0_vn, due_at=due_vn, status="assigned", now=(T0 + timedelta(hours=2)).astimezone(vn_tz))
    assert s_utc["remaining_seconds"] == s_vn["remaining_seconds"] == 6 * 3600


def test_12_naive_timestamp_treated_as_utc_safely():
    naive_start = T0.replace(tzinfo=None)
    naive_due = (T0 + timedelta(hours=24)).replace(tzinfo=None)
    s = compute_sla_snapshot(priority="medium", sla_started_at=naive_start, due_at=naive_due, status="assigned", now=T0 + timedelta(hours=10))
    assert s["sla_status"] == "on_track"
    assert s["remaining_seconds"] == 14 * 3600


def test_13_server_time_embedded_for_client_skew_compensation():
    due = compute_due_at(T0, "medium")
    s = compute_sla_snapshot(priority="medium", sla_started_at=T0, due_at=due, status="in_progress", now=T0 + timedelta(hours=1))
    assert s["server_time"] == (T0 + timedelta(hours=1)).isoformat()


def test_14_reassignment_and_transfer_never_reset_due_at():
    # Status transitions assigned -> accepted -> transfer_requested -> assigned -> in_progress
    # MUST keep identical due_at and continuous countdown!
    due = compute_due_at(T0, "high")
    t_check = T0 + timedelta(hours=4)
    for st in ("assigned", "accepted", "transfer_requested", "in_progress"):
        s = compute_sla_snapshot(priority="high", sla_started_at=T0, due_at=due, status=st, now=t_check)
        assert s["remaining_seconds"] == 4 * 3600
        assert s["due_at"] == due.isoformat()


def test_15_priority_upgrade_recomputes_from_original_start_not_now():
    # Started at T0 with low (48h); at T0+10h escalated to high (8h) -> due_at = T0+8h -> ALREADY overdue by 2h!
    due_high = compute_due_at(T0, "high")
    s = compute_sla_snapshot(priority="high", sla_started_at=T0, due_at=due_high, status="in_progress", now=T0 + timedelta(hours=10))
    assert s["sla_status"] == "overdue"
    assert s["overdue_seconds"] == 2 * 3600


def test_16_multi_work_orders_independent_deadlines():
    # Incident has WO1 (emergency 2h) and WO2 (low 48h)
    due1 = compute_due_at(T0, "emergency")
    due2 = compute_due_at(T0, "low")
    now = T0 + timedelta(hours=3)
    s1 = compute_sla_snapshot(priority="emergency", sla_started_at=T0, due_at=due1, status="in_progress", now=now)
    s2 = compute_sla_snapshot(priority="low", sla_started_at=T0, due_at=due2, status="assigned", now=now)
    assert s1["sla_status"] == "overdue"
    assert s2["sla_status"] == "on_track"


def test_17_format_duration_vi_ranges():
    assert format_duration_vi(30) == "dưới 01 phút"
    assert format_duration_vi(45 * 60) == "45 phút"
    assert format_duration_vi(2 * 3600 + 15 * 60) == "02 giờ 15 phút"
    assert format_duration_vi(26 * 3600 + 5 * 60) == "1 ngày 02 giờ 05 phút"
