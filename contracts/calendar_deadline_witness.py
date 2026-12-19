# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""CalendarDeadlineWitness: the Nth working day after a date, per a published calendar.

A notice period, a settlement window or a statutory filing deadline is usually
written as a number of working days. Turning that into a date needs two things
nobody puts in the sentence: which weekend falls inside the span, and which
public holidays the country actually observes. Two countries can share a start
date and a working day count and end on different days, because one of them has
a holiday the other does not.

This contract fixes a country, a start day, a number of working days and a
claimed deadline. It reads the published national holiday list for the span,
walks the calendar day by day, skips Saturdays, Sundays and the nationwide
public holidays, and records the day the count reaches the requested number.
It also records every holiday it skipped, so the arithmetic can be replayed by
a reader, and it compares the result with the claimed date.

Weekdays are computed from the day number alone, with no date library. The base
is 1990-01-01, which was a Monday, so a day number modulo seven is the weekday.
Validators re-read the same holiday list and must reproduce every field.
"""

from genlayer import *
import json

ENDPOINT = (
    "https://openholidaysapi.org/PublicHolidays"
    "?countryIsoCode={country}&languageIsoCode=EN"
    "&validFrom={start}&validTo={end}"
)
SOURCE_PREFIX = "openholidaysapi:PublicHolidays:nationwide:"
FIRST_DAY_YEAR = 1990
LAST_DAY_YEAR = 2100
MIN_WORKING_DAYS = 1
MAX_WORKING_DAYS = 200
SEARCH_DAYS = 400
MAX_HOLIDAY_ENTRIES = 400
MAX_RANGE_DAYS = 60


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _days_in_months(year: int) -> list:
    months = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if _is_leap(year):
        months[1] = 29
    return months


def _is_day(value: str) -> bool:
    if len(value) != 10 or value[4] != "-" or value[7] != "-":
        return False
    if not (value[0:4] + value[5:7] + value[8:10]).isdigit():
        return False
    year = int(value[0:4])
    month = int(value[5:7])
    day = int(value[8:10])
    if year < FIRST_DAY_YEAR or year > LAST_DAY_YEAR or month < 1 or month > 12 or day < 1:
        return False
    months = _days_in_months(year)
    return day <= months[month - 1]


def _day_ordinal(value: str) -> int:
    """Days since 1990-01-01, which was a Monday."""
    year = int(value[0:4])
    month = int(value[5:7])
    day = int(value[8:10])
    total = day - 1
    months = _days_in_months(year)
    index = 0
    while index < month - 1:
        total = total + months[index]
        index = index + 1
    while year > FIRST_DAY_YEAR:
        total = total + 365
        if _is_leap(year - 1):
            total = total + 1
        year = year - 1
    return total


def _from_ordinal(value: int) -> str:
    year = FIRST_DAY_YEAR
    remaining = value
    while True:
        length = 366 if _is_leap(year) else 365
        if remaining < length:
            break
        remaining = remaining - length
        year = year + 1
    months = _days_in_months(year)
    month = 1
    while remaining >= months[month - 1]:
        remaining = remaining - months[month - 1]
        month = month + 1
    day = remaining + 1
    text = str(year) + "-" + ("0" + str(month))[-2:] + "-" + ("0" + str(day))[-2:]
    return text


def _is_weekend(ordinal: int) -> bool:
    """Zero is Monday on 1990-01-01, so five and six are Saturday and Sunday."""
    return ordinal % 7 >= 5


def _url(country: str, start_day: str, end_day: str) -> str:
    return (
        ENDPOINT.replace("{country}", country)
        .replace("{start}", start_day)
        .replace("{end}", end_day)
    )


def _holidays(body: str, first_ordinal: int, last_ordinal: int) -> dict:
    """Return the nationwide public holidays inside the span, keyed by day number."""
    try:
        data = json.loads(body)
    except Exception:
        raise gl.vm.UserError("the reply is not readable json")
    if not isinstance(data, list):
        raise gl.vm.UserError("the reply is not a list of holidays")
    if len(data) == 0:
        raise gl.vm.UserError("the reply has no published holidays for this country")
    if len(data) > MAX_HOLIDAY_ENTRIES:
        raise gl.vm.UserError("the reply has more entries than this contract reads")

    days = {}
    for entry in data:
        if not isinstance(entry, dict):
            raise gl.vm.UserError("the reply holds an entry that is not an object")
        if entry.get("nationwide") is not True:
            continue
        if entry.get("type") != "Public":
            continue
        start_text = entry.get("startDate", "")
        end_text = entry.get("endDate", start_text)
        if not _is_day(start_text) or not _is_day(end_text):
            continue
        start_ordinal = _day_ordinal(start_text)
        end_ordinal = _day_ordinal(end_text)
        if end_ordinal < start_ordinal:
            continue
        if end_ordinal - start_ordinal > MAX_RANGE_DAYS:
            continue
        index = start_ordinal
        while index <= end_ordinal:
            if index >= first_ordinal and index <= last_ordinal:
                days[index] = 1
            index = index + 1

    if len(days) == 0:
        raise gl.vm.UserError("the span has no nationwide public holiday in the reply")
    return days


def _deadline(
    body: str,
    country: str,
    start_day: str,
    working_days: int,
    claim_day: str,
) -> dict:
    start_ordinal = _day_ordinal(start_day)
    range_end = start_ordinal + SEARCH_DAYS
    last_day = _from_ordinal(range_end)

    holidays = _holidays(body, start_ordinal, range_end)

    counted = 0
    weekends = 0
    skipped = 0
    used = []
    cursor = start_ordinal
    deadline_ordinal = -1
    while cursor <= range_end:
        cursor = cursor + 1
        if _is_weekend(cursor):
            weekends = weekends + 1
            continue
        if cursor in holidays:
            skipped = skipped + 1
            used.append(_from_ordinal(cursor))
            continue
        counted = counted + 1
        if counted == working_days:
            deadline_ordinal = cursor
            break
    if deadline_ordinal < 0:
        raise gl.vm.UserError("the deadline falls outside the span this contract reads")

    claim_ordinal = _day_ordinal(claim_day)
    gap = claim_ordinal - deadline_ordinal
    if gap < 0:
        verdict = "EARLY"
    elif gap == 0:
        verdict = "ON_TIME"
    else:
        verdict = "LATE"

    return {
        "country": country,
        "start_day": start_day,
        "working_days": working_days,
        "deadline_day": _from_ordinal(deadline_ordinal),
        "claim_day": claim_day,
        "verdict": verdict,
        "claim_gap_days": gap,
        "calendar_days": deadline_ordinal - start_ordinal,
        "weekends_skipped": weekends,
        "holidays_skipped": skipped,
        "holidays_used": ",".join(used),
    }


class CalendarDeadlineWitness(gl.Contract):
    next_id: u256
    records: TreeMap[str, str]
    order: DynArray[str]

    def __init__(self):
        self.next_id = u256(1)

    @gl.public.write
    def record(
        self,
        country: str,
        start_day: str,
        working_days: u32,
        claim_day: str,
    ) -> str:
        if len(country) != 2 or not country.isalpha() or country.upper() != country:
            raise gl.vm.UserError("country must be a two letter code such as DE")
        if not _is_day(start_day):
            raise gl.vm.UserError("start_day must look like 2026-12-18")
        if not _is_day(claim_day):
            raise gl.vm.UserError("claim_day must look like 2027-01-05")
        wanted = int(working_days)
        if wanted < MIN_WORKING_DAYS or wanted > MAX_WORKING_DAYS:
            raise gl.vm.UserError("working_days must be between 1 and 200")

        record_key = country + "|" + start_day + "|" + str(wanted) + "|" + claim_day
        if self.records.get(record_key, "") != "":
            raise gl.vm.UserError("this calendar question is already recorded")

        range_end = _from_ordinal(_day_ordinal(start_day) + SEARCH_DAYS)
        url = _url(country, start_day, range_end)
        source = SOURCE_PREFIX + country

        def leader_fn() -> str:
            response = gl.nondet.web.get(url)
            if response.status != 200:
                raise gl.vm.UserError("the calendar host answered by status " + str(response.status))
            body = response.body.decode("utf-8", "replace")

            summary = _deadline(body, country, start_day, wanted, claim_day)
            summary["source"] = source

            return json.dumps(summary, sort_keys=True)

        def validator_fn(leaders_res) -> bool:
            if not isinstance(leaders_res, gl.vm.Return):
                return False
            try:
                proposed = json.loads(leaders_res.calldata)
                checked = json.loads(leader_fn())
            except Exception:
                return False
            if not isinstance(proposed, dict):
                return False
            return proposed == checked

        result = json.loads(gl.vm.run_nondet(leader_fn, validator_fn))

        record_id = str(int(self.next_id))
        record = {"id": record_id, "record_key": record_key, "deadline": result}
        self.records[record_key] = json.dumps(record, sort_keys=True)
        self.order.append(record_key)
        self.next_id = u256(int(self.next_id) + 1)
        return record_id

    @gl.public.view
    def get_record(self, record_id: str) -> str:
        index = record_id.strip()
        if not index.isdigit():
            return "{}"
        position = int(index) - 1
        if position < 0 or position >= len(self.order):
            return "{}"
        return self.records.get(self.order[position], "{}")

    @gl.public.view
    def count(self) -> u32:
        return len(self.order)

    @gl.public.view
    def get_key(self, position: int) -> str:
        if position < 0 or position >= len(self.order):
            return ""
        return self.order[position]
