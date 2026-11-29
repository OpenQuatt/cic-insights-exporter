"""Convert Quatt month responses to OpenQuatt's daily import format."""

import math
from datetime import date, datetime, timedelta, timezone
from time import sleep
from zoneinfo import ZoneInfo

from quatt import ImporterError


SCHEMA = "openquatt.quatt_insights_daily.v1"
MAX_MONTHS = 120
TIMEZONE = "Europe/Amsterdam"
ENERGY_FIELDS = {
    "hpElectric": "energy_hp_electric",
    "hpHeat": "energy_hp_heat",
    "boilerHeat": "energy_boiler_heat",
}


def period(start_text, end_text, today):
    try:
        start, end = date.fromisoformat(start_text), date.fromisoformat(end_text)
    except (ValueError, TypeError):
        raise ImporterError("Kies een geldige begin- en einddatum.") from None
    if start > end or end > today:
        raise ImporterError("Kies een periode waarvan de begindatum vóór of op de einddatum ligt en die uiterlijk vandaag eindigt.")
    month_count = (end.year - start.year) * 12 + end.month - start.month + 1
    if month_count > MAX_MONTHS:
        raise ImporterError("Kies per export maximaal 120 kalendermaanden.")
    return start, end


def months(start, end):
    month_starts = []
    first = start.year * 12 + start.month - 1
    last = end.year * 12 + end.month - 1
    for index in range(first, last + 1):
        year, month = divmod(index, 12)
        month_starts.append(date(year, month + 1, 1))
    return month_starts


def day_from_timestamp(value, local_timezone):
    if not isinstance(value, str):
        return None
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        return stamp.date()
    return stamp.astimezone(local_timezone).date()


def energy(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return number


def normalize(row, local_timezone):
    if not isinstance(row, dict):
        return None
    timestamp = next((row[key] for key in ("timestamp", "time", "date", "datetime", "createdAt") if row.get(key)), None)
    day = day_from_timestamp(timestamp, local_timezone)
    consumed, produced = energy(row.get("hpElectric")), energy(row.get("hpHeat"))
    if day is None or consumed is None or produced is None:
        return None
    record = {"date": day.isoformat(), ENERGY_FIELDS["hpElectric"]: consumed, ENERGY_FIELDS["hpHeat"]: produced}
    boiler = energy(row.get("boilerHeat"))
    if boiler is not None:
        record[ENERGY_FIELDS["boilerHeat"]] = boiler
    return day, record


def export_history(client, installation, start, end, report, *, pause=sleep):
    local_timezone = ZoneInfo(TIMEZONE)
    month_starts = months(start, end)
    days = {}
    for index, month in enumerate(month_starts, 1):
        if index > 1:
            pause(0.75)
        report(f"Historie ophalen · {index} van {len(month_starts)} maanden")
        for raw in client.month(installation, month):
            parsed = normalize(raw, local_timezone)
            if parsed is None:
                continue
            day, row = parsed
            if not start <= day <= end:
                continue
            previous = days.get(day)
            if previous is not None and any(key in previous and previous[key] != value for key, value in row.items()):
                raise ImporterError(f"Quatt gaf verschillende dagtotalen voor {day:%d-%m-%Y}.")
            days[day] = {**(previous or {}), **row}
    if not days:
        raise ImporterError("Quatt gaf geen volledige dagtotalen voor deze periode.")

    missing_days = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        if day not in days:
            missing_days.append(day.isoformat())
    return {
        "schema": SCHEMA,
        "source": {"producer": "openquatt-cic-insights-importer"},
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "query": {"from_date": start.isoformat(), "to_date": end.isoformat(), "timezone": TIMEZONE},
        "missing_days": missing_days,
        "days": [days[day] for day in sorted(days)],
    }
