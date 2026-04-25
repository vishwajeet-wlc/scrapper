from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class DateWindow:
    start: date
    end: date

    @classmethod
    def from_years(cls, years: int) -> "DateWindow":
        if years < 1:
            raise ValueError("years must be 1 or greater")
        end = date.today()
        return cls(start=end - timedelta(days=years * 365), end=end)

    @classmethod
    def all_available(cls) -> "DateWindow":
        # Use a very early start date so upstream APIs return the widest range they support.
        return cls(start=date(1900, 1, 1), end=date.today())

    @property
    def nse_from(self) -> str:
        return self.start.strftime("%d-%m-%Y")

    @property
    def nse_to(self) -> str:
        return self.end.strftime("%d-%m-%Y")

    @property
    def bse_from(self) -> str:
        return self.start.strftime("%Y%m%d")

    @property
    def bse_to(self) -> str:
        return self.end.strftime("%Y%m%d")

    @property
    def iso_from(self) -> str:
        return self.start.isoformat()

    @property
    def iso_to(self) -> str:
        return self.end.isoformat()
