"""When a scheduled report runs next.

Schedules are wall-clock times in the person's time zone ("every Monday at
09:00 in Asia/Kolkata"), so daylight-saving changes keep the local time and
move the UTC time."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

FREQUENCIES = ("daily", "weekly", "monthly")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class InvalidScheduleError(ValueError):
    pass


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise InvalidScheduleError(f"Unknown time zone '{name}'") from None


def check_schedule(frequency: str, hour: int, minute: int, weekday: int | None, day_of_month: int | None, timezone: str) -> None:
    if frequency not in FREQUENCIES:
        raise InvalidScheduleError(f"Frequency must be one of {', '.join(FREQUENCIES)}")
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise InvalidScheduleError("Choose a time between 00:00 and 23:59")
    if frequency == "weekly" and (weekday is None or not 0 <= weekday <= 6):
        raise InvalidScheduleError("Choose the day of the week")
    if frequency == "monthly" and (day_of_month is None or not 1 <= day_of_month <= 28):
        # 29-31 don't exist in every month; 28 always does.
        raise InvalidScheduleError("Choose a day of the month from 1 to 28")
    zone(timezone)


def next_run_after(
    after: datetime,
    *,
    frequency: str,
    hour: int,
    minute: int = 0,
    weekday: int | None = None,
    day_of_month: int | None = None,
    timezone: str = "UTC",
) -> datetime:
    """The first scheduled time strictly after `after`, in UTC."""
    check_schedule(frequency, hour, minute, weekday, day_of_month, timezone)
    tz = zone(timezone)
    if after.tzinfo is None:
        after = after.replace(tzinfo=UTC)
    day = after.astimezone(tz).date()
    for _ in range(64):  # a monthly schedule is always found within two months
        matches = (
            frequency == "daily"
            or (frequency == "weekly" and day.weekday() == weekday)
            or (frequency == "monthly" and day.day == day_of_month)
        )
        if matches:
            candidate = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz).astimezone(UTC)
            if candidate > after:
                return candidate
        day += timedelta(days=1)
    raise InvalidScheduleError("No upcoming run found")  # pragma: no cover - unreachable for valid schedules


def describe(frequency: str, hour: int, minute: int, weekday: int | None, day_of_month: int | None, timezone: str) -> str:
    """"Every Monday at 09:00 (Asia/Kolkata)"."""
    at = f"{hour:02d}:{minute:02d}"
    if frequency == "daily":
        when = "Every day"
    elif frequency == "weekly":
        when = f"Every {WEEKDAYS[weekday or 0]}"
    else:
        when = f"On day {day_of_month} of every month"
    return f"{when} at {at} ({timezone})"
