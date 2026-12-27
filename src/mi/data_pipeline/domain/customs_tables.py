"""The monthly trade tables on the Customs website: which ones there are, and where each one may be.

Each month has two tables a side, by commodity group for the whole country (015.T exports, 016.T imports) and
by country and group (020.T exports, 021.T imports). Customs first puts a preliminary table online; in September
it replaces January to June with a revised one ("Điều chỉnh"), and in April or May of the next year every month
with the official one ("Chính thức").

The address of a table contains the day it was put online. The addresses of official and revised tables are
known: they were read by hand on the Customs list page (registry/customs_addresses.tsv). For preliminary tables
the known days are tried first, then the usual ones, weekdays only. The two sides of a month go online together,
so one found gives the address of the other."""
from __future__ import annotations

import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from datetime import date
from typing import NamedTuple

BASE = "https://files.customs.gov.vn/CustomsCMS/TONG_CUC"
FIRST_MONTH = (2024, 1)
GROUP_FORMS = {"M": "016.T", "X": "015.T"}
COUNTRY_FORMS = {"M": "021.T", "X": "020.T"}
FLOW_OF = {form: flow for forms in (GROUP_FORMS, COUNTRY_FORMS) for flow, form in forms.items()}
OTHER_SIDE = {"016.T": "015.T", "015.T": "016.T", "021.T": "020.T", "020.T": "021.T"}
CODES = {"016.T": "2n", "015.T": "2x", "021.T": "5n", "020.T": "5x"}      # as in the file name

# Days seen in addresses or on the Customs list page (searched on 2026-12-23), for both sides. The month is
# the one after the table's month.
KNOWN_DAY = {
    "2": {(2024, 2): 11, (2024, 3): 9, (2024, 12): 10, (2025, 7): 6, (2025, 10): 6, (2025, 11): 8, (2025, 12): 7,
          (2026, 1): 6, (2026, 3): 7, (2026, 5): 4, (2026, 6): 6, (2026, 8): 7, (2026, 11): 4},
    "5": {(2024, 12): 10, (2025, 1): 6, (2026, 1): 10, (2026, 3): 10, (2026, 4): 11, (2026, 5): 10,
          (2026, 7): 10, (2026, 8): 10},
}
USUAL_DAYS = {"2": [6, 7, 5, 8, 9, 10, 4, 11, 12, 13], "5": [10, 11, 9, 12, 8, 13, 14, 15, 7, 6, 16, 17, 18]}
# August and April 2024 have no preliminary table by country on disk. Year ends hold the year totals; February
# 2025 is used by the import golden set.
FIRST_WANTED = [(2024, 8), (2024, 4), (2025, 12), (2024, 12), (2025, 2)]

Month = tuple[int, int]


class Table(NamedTuple):
    form: str
    month: Month
    final: bool                       # the official or revised table, not the preliminary one

    @property
    def flow(self) -> str:
        return FLOW_OF[self.form]


def months_until(today: date) -> list[Month]:
    """January 2024 to last month."""
    out, (y, m) = [], FIRST_MONTH
    while (y, m) < (today.year, today.month):
        out.append((y, m))
        y, m = next_month((y, m))
    return out


def next_month(month: Month) -> Month:
    y, m = month
    return (y, m + 1) if m < 12 else (y + 1, 1)


def day_of(url: str) -> date:
    """The day a table was put online, from its address."""
    y, m, d = (int(x) for x in url.split("/")[-4:-1])
    return date(y, m, d)


def other_side(url: str) -> str:
    """The address of the export table for an import table's address, and the other way round."""
    return re.sub(r"-([25])([nNxX])\(", lambda m: f"-{m[1]}{m[2].translate(str.maketrans('nNxX', 'xXnN'))}(", url)


@dataclass(frozen=True)
class TableCatalog:
    """The tables to have. final: (form, month) -> (status, address) of the official and revised ones."""
    final: dict[tuple[str, Month], tuple[str, str]] = field(default_factory=dict)

    @classmethod
    def from_tsv(cls, text: str) -> TableCatalog:
        """The content of registry/customs_addresses.tsv: form, month, status, day, path."""
        rows = [line.split("\t") for line in text.splitlines() if line and not line.startswith("#")]
        return cls({(form, (int(month[:4]), int(month[5:7]))): (status, f"{BASE}/{path}")
                    for form, month, status, _, path in rows[1:]})

    def wanted(self, today: date, flows: str = "MX") -> list[Table]:
        """The best table of each month and form, imports first, and in each side the most used tables first."""
        months = months_until(today)
        first = [m for m in FIRST_WANTED if m in months]
        order = first + [m for m in reversed(months) if m not in first]
        return [Table(forms[flow], month, (forms[flow], month) in self.final)
                for flow in flows for month in order for forms in (GROUP_FORMS, COUNTRY_FORMS)]

    def file_name(self, table: Table) -> str:
        suffix = f"_{self.final[table.form, table.month][0]}" if table.final else ""
        return f"{table.form.replace('.', '')}_{table.month[0]}-{table.month[1]:02d}{suffix}.pdf"

    def preliminary_name(self, table: Table) -> str:
        return self.file_name(table._replace(final=False))

    def twin_name(self, table: Table) -> str:
        """File name of the same table of the other side."""
        twin = table._replace(form=OTHER_SIDE[table.form])
        return "" if table.final and (twin.form, twin.month) not in self.final else self.file_name(twin)

    def candidates(self, table: Table, found: dict[str, str], missing: Collection[str] = ()) -> Iterator[str]:
        """Addresses to try, most likely first. found: file name -> address of the tables already found.
        missing: addresses that do not exist. All 56 export tables found by 24 December 2026 were at the address
        of their import table, so an address that failed for one side is not tried for the other, except on the
        day the month's other table came out."""
        if table.final:
            yield self.final[table.form, table.month][1]
            return
        twin = found.get(self.twin_name(table))
        first = other_side(twin) if twin else None
        if first:
            yield first
        mate_forms = COUNTRY_FORMS if table.form in GROUP_FORMS.values() else GROUP_FORMS
        mate = found.get(self.file_name(Table(mate_forms[table.flow], table.month, False)))
        mate_day = day_of(mate).day if mate else None
        for url in _usual_addresses(table, mate_day):
            if url != first and (other_side(url) not in missing or day_of(url).day == mate_day):
                yield url


def _usual_addresses(table: Table, mate_day: int | None) -> Iterator[str]:
    """mate_day: the day the month's other table of this side came out."""
    y, m = table.month
    online = next_month(table.month)
    code = CODES[table.form]
    kind = code[0]

    def is_weekday(day: int) -> bool:
        return date(*online, day).weekday() < 5

    def address(day: int, name: str) -> str:
        return f"{BASE}/{online[0]}/{online[1]}/{day}/{name}"

    days = [d for d in USUAL_DAYS[kind] if is_weekday(d)]
    # The table by country never comes before the one without countries. Until December 2025 the two came
    # on the same day; since January 2026 it follows three to six days later.
    if mate_day and kind == "5":
        near = [d for d in range(mate_day, mate_day + 3) if is_weekday(d)]
        later = [d for d in days if d >= mate_day]
        days = list(dict.fromkeys(near[:1] + later + near if y < 2026 else later + near))
    elif mate_day:
        days = [d for d in days if d <= mate_day] or days

    # Both spellings occur, and the server tells them apart. August 2024 is written t08.
    upper = code.upper()
    names = [f"{y}-t{m}-{code}(vn-sb).pdf", f"{y}-T{m}-{upper}(VN-SB).pdf"]
    if m < 10:
        names.append(f"{y}-t{m:02d}-{code}(vn-sb).pdf")
    mixed = [f"{y}-T{m}-{upper}(vn-sb).pdf", f"{y}-t{m}-{code}(VN-SB).pdf",
             f"{y}-T{m}-{code}(vn-sb).pdf", f"{y}-t{m}-{upper}(VN-SB).pdf"]

    known = KNOWN_DAY[kind].get(table.month)
    if known:
        yield from (address(known, name) for name in names)
    yield from (address(d, name) for name in names for d in days if d != known)
    if mate_day:
        yield from (address(mate_day, name) for name in mixed)
    rest = [d for d in range(1, 26) if d not in days and d != known and is_weekday(d)]
    rest.sort(key=lambda d: (d < min(days), abs(d - max(days))))        # late first, then early
    yield from (address(d, name) for d in rest for name in names)
