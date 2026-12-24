"""Small date helpers, used by the sample data, the churn model and the planner."""

from calendar import monthrange
from datetime import date


def add_months(day: date, months: int) -> date:
    """Same day of the month, `months` later (Jan 31 + 1 month = Feb 28)."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))
