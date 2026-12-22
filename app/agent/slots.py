from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
ENDS = {"morning": 12, "afternoon": 17, "evening": 21}


def available_slots(now: datetime) -> dict[str, list[str]]:
    local = now.astimezone(IST)
    options = {}
    for i in range(4):
        day = local.date() + timedelta(days=i)
        slots = [name for name, end in ENDS.items() if i or local.hour < end]
        if day.weekday() != 6 and slots:
            options[day.isoformat()] = slots
    return options
