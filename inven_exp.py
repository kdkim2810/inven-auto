"""Inven member EXP parsing and reward-only daily forecasting."""
from datetime import date
from math import ceil


def validate_progress(value):
    if not isinstance(value, dict):
        return None
    try:
        level = int(value["level"])
        current = int(value["current"])
        total = int(value["total"])
        percent = int(value["percent"])
    except (KeyError, TypeError, ValueError):
        return None
    if level < 1 or current < 0 or total <= 0 or current > total or not 0 <= percent <= 100:
        return None
    return {"level": level, "current": current, "total": total, "percent": percent}


def earned_between(before, after):
    """Return XP earned between two profile snapshots, including one level-up."""
    before = validate_progress(before)
    after = validate_progress(after)
    if not before or not after:
        return None
    if after["level"] == before["level"]:
        delta = after["current"] - before["current"]
        return delta if delta >= 0 else None
    if after["level"] == before["level"] + 1:
        return (before["total"] - before["current"]) + after["current"]
    return None


def normalize_history(history):
    """Repair malformed cached history while retaining valid dated measurements."""
    if not isinstance(history, dict):
        return {"days": []}
    raw_days = history.get("days")
    if not isinstance(raw_days, list):
        return {"days": []}
    merged = {}
    for item in raw_days:
        if not isinstance(item, dict):
            continue
        day = item.get("date")
        try:
            date.fromisoformat(day)
            xp = int(item.get("xp"))
            measurements = int(item.get("measurements", 1))
        except (TypeError, ValueError):
            continue
        if xp < 0 or measurements < 0:
            continue
        entry = merged.setdefault(day, {"date": day, "xp": 0, "measurements": 0})
        entry["xp"] += xp
        entry["measurements"] += measurements
    days = sorted(merged.values(), key=lambda item: item["date"])[-60:]
    return {"days": days}


def record_day(history, day, earned):
    """Aggregate verified before/after deltas; never record missing data as zero."""
    normalized = normalize_history(history)
    if isinstance(history, dict):
        history.clear()
        history.update(normalized)
        normalized = history
    if earned is None or not isinstance(earned, int) or earned < 0:
        return normalized
    try:
        date.fromisoformat(day)
    except (TypeError, ValueError):
        return normalized
    days = normalized["days"]
    entry = next((item for item in days if item["date"] == day), None)
    if entry is None:
        entry = {"date": day, "xp": 0, "measurements": 0}
        days.append(entry)
    entry["xp"] += earned
    entry["measurements"] += 1
    days.sort(key=lambda item: item["date"])
    normalized["days"] = days[-60:]
    return normalized

def forecast(history, today, remaining, window=7, minimum_days=3):
    """Use only verified daily reward deltas from the most recent recorded days."""
    try:
        today_date = date.fromisoformat(today)
        remaining = int(remaining)
    except (TypeError, ValueError):
        return None
    if remaining < 0:
        return None
    entries = []
    for item in normalize_history(history)["days"]:
        try:
            day = date.fromisoformat(item["date"])
            xp = int(item["xp"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= (today_date - day).days < window and xp >= 0:
            entries.append((day, xp))
    entries.sort()
    if len(entries) < minimum_days:
        return {"days": len(entries), "average": None, "eta_days": None}
    average = sum(xp for _, xp in entries) / len(entries)
    eta = ceil(remaining / average) if average > 0 else None
    return {"days": len(entries), "average": round(average, 1), "eta_days": eta}


def parse_progress_text(level_alt, exp_text):
    """Parse the Inven inventory card text: Lv21 and EXP 3,314 (28%) / 3,601."""
    import re
    level_match = re.search(r"Lv\s*(\d+)", level_alt or "", re.I)
    exp_match = re.search(r"([\d,]+)\s*\(([\d,]+)%\)\s*/\s*([\d,]+)", exp_text or "")
    if not level_match or not exp_match:
        return None
    return validate_progress({
        "level": int(level_match.group(1)),
        "current": int(exp_match.group(1).replace(",", "")),
        "percent": int(exp_match.group(2).replace(",", "")),
        "total": int(exp_match.group(3).replace(",", "")),
    })


def should_skip_partial_first_day(history, hour):
    """Do not count a first snapshot taken after the day's morning run as a full day."""
    return not normalize_history(history)["days"] and int(hour) >= 12
