"""Screen-time tracking and reporting (v2).

The tracker samples the foreground window once per second:
  * `app`    - a tracked user application is in the foreground and the user is active;
  * `idle`   - the session is unlocked but there was no keyboard/mouse input for
               IDLE_THRESHOLD seconds (default 60 s);
  * `shell`  - the user is active, but the foreground belongs to the desktop / shell
               or a protected system component (not attributed to any app);
  * `locked` - the workstation is locked or ByeByeDima Lock is active (not counted).
Only foreground time is attributed to applications; background processes get no time.
Data is stored in SQLite in small segments (flushed at least every ~8 s and on every
state change / service stop) so it survives reboots and crashes.
"""

from __future__ import annotations

import calendar
import os
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Callable, Optional

from .logging_setup import get_logger
from .storage import Database
from .win32 import apps as app_discovery
from .win32 import native

log = get_logger("screentime")

MONTHS_SHORT_RU = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]


def _env_float(name: str, default: float) -> float:
    try:
        v = float(os.environ.get(name, "").strip())
        return v if v > 0 else default
    except ValueError:
        return default


class ScreenTimeTracker:
    def __init__(
        self,
        db: Database,
        is_locked: Optional[Callable[[], bool]] = None,
        idle_threshold_sec: Optional[float] = None,
        scan_interval_sec: float = 1.5,
        flush_interval_sec: float = 8.0,
    ):
        self.db = db
        self._is_locked_cb = is_locked
        self.idle_threshold_sec = idle_threshold_sec or _env_float("BYEBYEDIMA_IDLE_THRESHOLD_SEC", 60.0)
        self._scan_interval = scan_interval_sec
        self._flush_interval = flush_interval_sec
        # Test-only deterministic idle signal (real GetLastInputInfo is used otherwise).
        self._test_idle_file = ""
        if os.environ.get("BYEBYEDIMA_TEST_MODE", "").strip() == "1":
            self._test_idle_file = os.environ.get("BYEBYEDIMA_TEST_IDLE_FILE", "").strip()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()

        self._pid_group: dict[int, str] = {}
        self._live_groups: set[str] = set()
        self._first_scan = True
        self._last_scan = 0.0

        self._seg_kind: Optional[str] = None
        self._seg_app: Optional[str] = None
        self._seg_start: float = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="screentime-tracker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self.flush()

    def flush(self) -> None:
        with self._lock:
            now = time.time()
            if self._seg_kind is not None and self._seg_start > 0:
                self._write_segment(self._seg_start, now)
                self._seg_start = now

    def _write_segment(self, start: float, end: float) -> None:
        if end - start < 0.05:
            return
        try:
            self.db.add_usage_segment(self._seg_kind or "shell", self._seg_app, start, end)
        except Exception as exc:
            log.warning("Failed to persist usage segment: %s", exc)

    # ------------------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick(time.time())
            except Exception:
                log.exception("Screen-time tick failed")
            self._stop.wait(1.0)

    def _refresh_groups(self, now: float) -> None:
        try:
            groups = app_discovery.enumerate_app_groups(include_icons=True)
        except Exception as exc:
            log.debug("Could not enumerate apps for screen time: %s", exc)
            return
        pid_group: dict[int, str] = {}
        live: set[str] = set()
        for g in groups:
            live.add(g.id)
            for pid in g.pids:
                pid_group[pid] = g.id
            try:
                self.db.upsert_app(g.id, g.name, g.exe, g.exe_path, g.icon_b64)
            except Exception as exc:
                log.debug("upsert_app failed: %s", exc)
        # Launch counting: an app counts as launched when it appears and was absent before.
        if not self._first_scan:
            for app_id in live - self._live_groups:
                try:
                    self.db.add_launch(app_id, now)
                except Exception as exc:
                    log.debug("add_launch failed: %s", exc)
        self._first_scan = False
        self._pid_group = pid_group
        self._live_groups = live

    def _classify(self, now: float) -> tuple[str, Optional[str]]:
        try:
            locked = native.is_workstation_locked()
        except Exception:
            locked = False
        if not locked and self._is_locked_cb is not None:
            try:
                locked = bool(self._is_locked_cb())
            except Exception:
                pass
        if locked:
            return "locked", None
        idle = None
        if self._test_idle_file:
            try:
                idle = float(open(self._test_idle_file, "r", encoding="ascii").read().strip())
            except Exception:
                idle = None
        if idle is None:
            try:
                idle = native.get_idle_seconds()
            except Exception:
                idle = 0.0
        if idle >= self.idle_threshold_sec:
            return "idle", None
        hwnd = native.foreground_window()
        if hwnd:
            try:
                pid = native.window_pid(hwnd)
            except Exception:
                pid = 0
            group_id = self._pid_group.get(pid)
            if group_id:
                return "app", group_id
        return "shell", None

    def _tick(self, now: float) -> None:
        with self._lock:
            if now - self._last_scan >= self._scan_interval:
                self._last_scan = now
                self._refresh_groups(now)
            kind, app_id = self._classify(now)
            if kind != self._seg_kind or app_id != self._seg_app:
                if self._seg_kind is not None:
                    self._write_segment(self._seg_start, now)
                self._seg_kind, self._seg_app, self._seg_start = kind, app_id, now
            elif now - self._seg_start >= self._flush_interval:
                self._write_segment(self._seg_start, now)
                self._seg_start = now


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

PERIODS = {
    "today",
    "yesterday",
    "7d",
    "30d",
    "this_month",
    "last_month",
    "this_year",
    "last_year",
    "all",
    "custom",
}


def _dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts)


def _start_of_day(d: date) -> float:
    return datetime(d.year, d.month, d.day).timestamp()


def _start_of_month(year: int, month: int) -> float:
    return datetime(year, month, 1).timestamp()


def _add_month(year: int, month: int, delta: int) -> tuple[int, int]:
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def resolve_period(period: str, now: float, from_ts: Optional[float] = None, to_ts: Optional[float] = None) -> tuple[float, float, bool]:
    """Return (start, end, has_previous) for a named or custom period."""
    period = (period or "today").lower()
    if period not in PERIODS:
        period = "today"
    today = _dt(now).date()
    if period == "today":
        return _start_of_day(today), now, True
    if period == "yesterday":
        y = today - timedelta(days=1)
        return _start_of_day(y), _start_of_day(today), True
    if period == "7d":
        return _start_of_day(today - timedelta(days=6)), now, True
    if period == "30d":
        return _start_of_day(today - timedelta(days=29)), now, True
    if period == "this_month":
        return _start_of_month(today.year, today.month), now, True
    if period == "last_month":
        y, m = _add_month(today.year, today.month, -1)
        return _start_of_month(y, m), _start_of_month(today.year, today.month), True
    if period == "this_year":
        return datetime(today.year, 1, 1).timestamp(), now, True
    if period == "last_year":
        return datetime(today.year - 1, 1, 1).timestamp(), datetime(today.year, 1, 1).timestamp(), True
    if period == "custom":
        start = float(from_ts) if from_ts is not None else _start_of_day(today)
        end = float(to_ts) if to_ts is not None else now
        if end <= start:
            end = start + 86400.0
        if end > now + 86400.0:
            end = now + 86400.0
        return start, end, True
    # all time
    return 0.0, now, False


def _aggregate_usage(db: Database, start: float, end: float) -> dict[str, Any]:
    rows = db.query(
        "SELECT kind, app_id, started_at, ended_at FROM usage_segments WHERE ended_at > ? AND started_at < ?",
        (start, end),
    )
    totals = {"app": 0.0, "idle": 0.0, "shell": 0.0, "locked": 0.0}
    app_sums: dict[str, float] = {}
    for row in rows:
        overlap = min(end, float(row["ended_at"])) - max(start, float(row["started_at"]))
        if overlap <= 0:
            continue
        kind = row["kind"]
        if kind not in totals:
            totals[kind] = 0.0
        totals[kind] += overlap
        if kind == "app" and row["app_id"]:
            app_sums[row["app_id"]] = app_sums.get(row["app_id"], 0.0) + overlap
    active = totals["app"] + totals["shell"]
    total = active + totals["idle"]
    return {
        "total": total,
        "active": active,
        "idle": totals["idle"],
        "app": totals["app"],
        "shell": totals["shell"],
        "locked": totals["locked"],
        "apps": app_sums,
    }


def _launches(db: Database, start: float, end: float) -> dict[str, int]:
    rows = db.query(
        "SELECT app_id, COUNT(*) AS c FROM launch_events WHERE ts >= ? AND ts < ? GROUP BY app_id",
        (start, end),
    )
    return {row["app_id"]: int(row["c"]) for row in rows}


def _quick_series_entry(db: Database, start: float, end: float, key: str, label: str, now: float, **extra: Any) -> dict[str, Any]:
    eff_end = min(end, now) if start <= now else start
    if eff_end <= start:
        agg = {"total": 0.0, "active": 0.0, "idle": 0.0, "app": 0.0, "shell": 0.0, "locked": 0.0, "apps": {}}
    else:
        agg = _aggregate_usage(db, start, eff_end)
    entry = {
        "key": key,
        "label": label,
        "start": start,
        "end": end,
        "total_seconds": int(round(agg["total"])),
        "active_seconds": int(round(agg["active"])),
        "idle_seconds": int(round(agg["idle"])),
        "app_seconds": int(round(agg["app"])),
    }
    entry.update(extra)
    return entry


def _monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _build_charts(db: Database, start: float, end: float, now: float) -> dict[str, Any]:
    start_d = _dt(start).date()
    end_d = _dt(max(start, min(end, now) - 0.001)).date()
    span_days = max(1, (end_d - start_d).days + 1)
    start_dt = _dt(start)
    end_dt = _dt(end)

    series: list[dict[str, Any]] = []
    if span_days <= 62:
        granularity = "day"
        d = start_d
        while d <= end_d:
            b_start = _start_of_day(d)
            b_end = _start_of_day(d + timedelta(days=1))
            series.append(_quick_series_entry(db, b_start, b_end, d.isoformat(), f"{d.day:02d}.{d.month:02d}", now))
            d += timedelta(days=1)
    elif span_days <= 3 * 366 + 5:
        granularity = "month"
        y, m = start_dt.year, start_dt.month
        end_ym = (end_dt.year, end_dt.month)
        while (y, m) <= end_ym:
            b_start = _start_of_month(y, m)
            ny, nm = _add_month(y, m, 1)
            b_end = _start_of_month(ny, nm)
            series.append(_quick_series_entry(db, b_start, b_end, f"{y:04d}-{m:02d}", f"{MONTHS_SHORT_RU[m - 1]} {str(y)[2:]}", now))
            y, m = ny, nm
            if len(series) > 400:
                break
    else:
        granularity = "year"
        for y in range(start_dt.year, end_dt.year + 1):
            b_start = datetime(y, 1, 1).timestamp()
            b_end = datetime(y + 1, 1, 1).timestamp()
            series.append(_quick_series_entry(db, b_start, b_end, f"{y:04d}", str(y), now))

    # Weekly comparison: last 8 calendar weeks (Mon-Sun), current week last.
    today = _dt(now).date()
    this_monday = _monday_of(today)
    weekly: list[dict[str, Any]] = []
    for i in range(7, -1, -1):
        ws = this_monday - timedelta(days=7 * i)
        we = ws + timedelta(days=7)
        we_incl = we - timedelta(days=1)
        label = f"{ws.strftime('%d.%m')}–{we_incl.strftime('%d.%m')}"
        weekly.append(
            _quick_series_entry(
                db,
                _start_of_day(ws),
                _start_of_day(we),
                ws.isoformat(),
                label,
                now,
                current=(i == 0),
            )
        )

    # Monthly comparison: last 6 calendar months including current.
    monthly: list[dict[str, Any]] = []
    for i in range(5, -1, -1):
        y, m = _add_month(today.year, today.month, -i)
        b_start = _start_of_month(y, m)
        ny, nm = _add_month(y, m, 1)
        b_end = _start_of_month(ny, nm)
        short_year = i >= (today.month - 1) + 1 or y != today.year
        label = f"{MONTHS_SHORT_RU[m - 1]}" + (f" {str(y)[2:]}" if (m == 12 or i == 5) else "")
        monthly.append(
            _quick_series_entry(db, b_start, b_end, f"{y:04d}-{m:02d}", label, now, current=(i == 0))
        )

    # Year dynamics: last 5 years including current.
    yearly: list[dict[str, Any]] = []
    for i in range(4, -1, -1):
        y = today.year - i
        b_start = datetime(y, 1, 1).timestamp()
        b_end = datetime(y + 1, 1, 1).timestamp()
        yearly.append(_quick_series_entry(db, b_start, b_end, f"{y:04d}", str(y), now, current=(i == 0)))

    return {
        "granularity": granularity,
        "series": series,
        "weekly": weekly,
        "monthly": monthly,
        "yearly": yearly,
    }


def build_report(
    db: Database,
    period: str,
    from_ts: Optional[float] = None,
    to_ts: Optional[float] = None,
    now: Optional[float] = None,
) -> dict[str, Any]:
    now = float(now if now is not None else time.time())
    period = (period or "today").lower()
    if period not in PERIODS:
        period = "today"
    if period == "all":
        row = db.query_one("SELECT MIN(ts) AS m FROM (SELECT MIN(started_at) AS ts FROM usage_segments UNION ALL SELECT MIN(ts) AS ts FROM launch_events)")
        earliest = row["m"] if row is not None else None
        start = float(earliest) if earliest is not None else _start_of_day(_dt(now).date())
        end = now
        has_prev = False
    else:
        start, end, has_prev = resolve_period(period, now, from_ts, to_ts)
        if end > now:
            end = now if period != "custom" else min(end, now)
        if end <= start:
            end = start + 1.0

    cur = _aggregate_usage(db, start, end)
    launches = _launches(db, start, end)
    apps_meta = db.apps_map()

    prev_total: Optional[float] = None
    if has_prev:
        prev_end = start
        prev_start = start - (end - start)
        if prev_start < 0:
            prev_start = 0.0
        prev = _aggregate_usage(db, prev_start, prev_end)
        prev_total = prev["total"]

    app_sec_total = cur["app"]
    apps_out: list[dict[str, Any]] = []
    for app_id, secs in sorted(cur["apps"].items(), key=lambda kv: kv[1], reverse=True):
        meta = apps_meta.get(app_id) or {
            "name": app_id,
            "exe": "",
            "exe_path": "",
            "icon_b64": None,
        }
        apps_out.append(
            {
                "id": app_id,
                "name": meta.get("name") or app_id,
                "exe": meta.get("exe") or "",
                "icon": meta.get("icon_b64"),
                "icon_mime": "image/png" if meta.get("icon_b64") else None,
                "seconds": int(round(secs)),
                "percent": round(secs * 100.0 / app_sec_total, 1) if app_sec_total > 0 else 0.0,
                "launches": int(launches.get(app_id, 0)),
            }
        )

    top_app = None
    if apps_out:
        top_app = {
            "id": apps_out[0]["id"],
            "name": apps_out[0]["name"],
            "seconds": apps_out[0]["seconds"],
            "icon": apps_out[0]["icon"],
        }

    # Days covered (calendar days touched by the period).
    eff_end = max(start + 0.001, min(end, now) - 0.001)
    days = max(1, (_dt(eff_end).date() - _dt(start).date()).days + 1)
    change_percent: Optional[float] = None
    if has_prev and prev_total is not None and prev_total > 0.5:
        change_percent = round((cur["total"] - prev_total) * 100.0 / prev_total, 1)

    total_launches = sum(launches.values())
    summary = {
        "total_seconds": int(round(cur["total"])),
        "active_seconds": int(round(cur["active"])),
        "idle_seconds": int(round(cur["idle"])),
        "app_seconds": int(round(cur["app"])),
        "shell_seconds": int(round(cur["shell"])),
        "locked_seconds": int(round(cur["locked"])),
        "launches": int(total_launches),
        "top_app": top_app,
        "avg_per_day_seconds": int(round(cur["total"] / days)),
        "change_percent": change_percent,
        "prev_total_seconds": int(round(prev_total)) if prev_total is not None else None,
        "days": int(days),
    }

    return {
        "period": period,
        "from": float(start),
        "to": float(end),
        "prev_from": float(start - (end - start)) if has_prev else None,
        "prev_to": float(start) if has_prev else None,
        "server_time": now,
        "summary": summary,
        "apps": apps_out,
        "charts": _build_charts(db, start, end, now),
    }
