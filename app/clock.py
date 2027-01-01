"""Shared calendar for visible dates, daily games and weekly club results."""

from datetime import timedelta, timezone

# The bot operates on modern Moscow time, including in images without tzdata.
MSK = timezone(timedelta(hours=3), "MSK")
