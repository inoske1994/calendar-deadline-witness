# CalendarDeadlineWitness

A GenLayer Intelligent Contract that turns a deadline written as "N working days after a date" into an actual date, using a country's published public holiday list, and then says whether a claimed date was on time, early or late. Same start and same count can land three days apart in two neighbouring countries, because one of them observes a holiday the other does not. The contract reads the calendar instead of assuming it, and stores every holiday it skipped so the arithmetic can be replayed.

## What it records

A `record` fixes a country, a start day, a number of working days and a claimed deadline, then reads the nationwide public holidays for a 400 day window:

```json
{
  "id": "2",
  "record_key": "AT|2027-01-04|4|2027-01-08",
  "deadline": {
    "calendar_days": 7,
    "claim_day": "2027-01-08",
    "claim_gap_days": -3,
    "country": "AT",
    "deadline_day": "2027-01-11",
    "holidays_skipped": 1,
    "holidays_used": "2027-01-06",
    "source": "openholidaysapi:PublicHolidays:nationwide:AT",
    "start_day": "2027-01-04",
    "verdict": "EARLY",
    "weekends_skipped": 2,
    "working_days": 4
  }
}
```

The counted days start the day after `start_day`, so four working days from 4 January reach 11 January in Austria: 5 January is the first working day, 6 January is Epiphany and is skipped, 7 and 8 are the second and third, the weekend is skipped, and 11 January is the fourth. The same question in Germany lands on 8 January, because Epiphany is not a nationwide holiday there. `claim_gap_days` is the claimed date minus the computed deadline in calendar days, so a negative number means the claim was early.

| Method | Question it answers | Outcomes |
| --- | --- | --- |
| `record(country, start_day, working_days, claim_day)` | Which day is the Nth working day, and how does the claim compare with it? | `ON_TIME`, `EARLY` or `LATE` |
| `get_record(record_id)` | What was stored for this record? | the JSON above, or `{}` |
| `count()` | How many records exist? | a number |
| `get_key(position)` | Which question sits at this position? | a key such as `AT\|2027-01-04\|4\|2027-01-08`, or an empty string |

## Why this needs a source

Every contract that promises a deadline is really promising a calendar. The sentence says nothing about which weekend falls inside the span and nothing about which holidays the country observes, and both of those decide the date.

Take two countries that start on the same day and count the same four working days from 4 January 2027. In Germany the answer is 8 January. In Austria it is 11 January, because 6 January is a public holiday there and pushes three calendar days of weekend behind it. A witness that hardcoded a weekend rule and stopped there would answer 7 January to both and be wrong twice.

The same point appears in the Netherlands without any holiday crossing a border. Three working days from 1 April 2026 reach 6 April if you only skip weekends, but 8 April once Good Friday and Easter Monday are skipped as well, because the two holidays push the count past two more weekend days.

So the contract has one external dependency: the national holiday list. It reads it, filters it to holidays the whole country observes, expands multi day entries, and walks the calendar day by day. What it stores is not only the final date but the path to it: how many weekend days and how many named holidays it stepped over, and which dates those holidays were.

## Consensus design

There is no language model in this contract. The only non deterministic step is one HTTP fetch, and everything after it is parsing and integer arithmetic on day numbers.

`record` runs inside `gl.vm.run_nondet`. The leader fetches the holiday list, checks the reply, walks the calendar and returns a JSON object. The validator fetches the same list itself, repeats the whole computation and accepts only on full equality:

```python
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
```

Every field is inside that comparison: the country, the start day, the requested count, the computed deadline, the claimed day, the verdict, the gap in days, the calendar span, the weekend count, the holiday count, the joined holiday dates and the source name. No field is decided by the leader alone, and the validator does not trust the leader's arithmetic. It redoes the walk.

Two filters matter more than they look. The reply holds every holiday the publisher knows, including regional ones, and the contract keeps only entries where `nationwide` is true and `type` is `Public`. Germany has 20 entries in 2026 but only 9 of them are nationwide, so dropping the filter would silently change every German deadline. Removing the filter is also one of the two self checks that the test suite catches.

The empty reply is the other trap. The publisher answers an unknown country code with status 200 and an empty list, so "this country has no holidays" and "this country does not exist" arrive looking the same. The contract refuses to read that as an empty calendar: a reply with no published holidays reverts, and so does a reply whose holidays all fall outside the window it is about to walk. A quiet weekend only span would otherwise produce a confident wrong date.

Dates are handled as day numbers with no date library, because the contract may import json and nothing else. The base is 1 January 1990, which was a Monday, so a day number modulo seven is the weekday and Saturday and Sunday are the last two residues. The two conversions were checked against Python's own datetime on 20,000 random dates between 1990 and 2100 before the contract was written, and the walk itself was checked against live holiday lists for Germany, Austria and France.

The horizon is 400 calendar days and the count is limited to between 1 and 200 working days, so the requested deadline always falls inside the window the contract read. One test drives a calendar in which every weekday of the window is a holiday to confirm that the case with no reachable deadline reverts rather than inventing one.

Fourteen paths revert instead of writing: a country code that is not two uppercase letters, a start day that is not a real date, a claimed day that is not a real date, a working day count outside 1 to 200, a question that is already recorded, a host that answers with an error status, a reply that is not readable JSON, a reply that is not a list, a reply with no holidays at all, a reply that is longer than the contract reads, an entry that is not an object, a reply whose holidays all fall outside the window, a search that never reaches the requested count, and an end date that is not on or after its start date.

## Live runs on Studionet

Chain `61999`, contract [`0x14cf969d2d2523De2f010c3Cdc1Aa606B8Fc7098`](https://explorer-studio.genlayer.com/address/0x14cf969d2d2523De2f010c3Cdc1Aa606B8Fc7098), deployer `0x264465Ee4bCe6E6ba6be6c976dE8CfccA2148B09`. Every call used 0 GEN in execution mode `Normal (Full Consensus)`.

| Step | Transaction | Consensus | Result |
| --- | --- | --- | --- |
| Deploy | [`0xbcc7e433...8444d9e`](https://explorer-studio.genlayer.com/tx/0xbcc7e4336a33a69f1bbc25abd35eeb8127ec5bbae62c8caef267d9bd98444d9e) | Finalized, 3 of 5 agree, none against | contract created |
| `record` DE, 2026-12-18, 10 days | [`0x9d22fc78...043e81b`](https://explorer-studio.genlayer.com/tx/0x9d22fc787abd8aab5a603cf170726f19f8312bff05d889dc71ea964e1043e81b) | Finalized, 3 of 5 agree, none against | deadline 2027-01-05, `ON_TIME` |
| `record` AT, 2027-01-04, 4 days | [`0x0756c40d...37a44b9`](https://explorer-studio.genlayer.com/tx/0x0756c40d2e433dea9cdbf8338cf7a9f3d89a5bd0ff1f151e6410f0ad237a44b9) | Finalized, 3 of 5 agree, none against | deadline 2027-01-11, `EARLY` by 3 days |
| `record` FR, 2026-07-10, 15 days | [`0xbab6e39b...dc719b`](https://explorer-studio.genlayer.com/tx/0xbab6e39badcd529798bc146fc4dfb57bd980595571cb4f3a70cdec7edcdc719b) | Finalized, 3 of 5 agree, none against | deadline 2026-08-03, `LATE` by 1 day |

The three records cover the three verdicts, and each one names the holiday that did the work.

Ten working days from 18 December 2026 reach 5 January 2027 in Germany. The span is 18 calendar days, 6 of them weekend, and the two holidays stepped over are 25 December 2026 and 1 January 2027. The claim of 5 January is exactly the deadline.

Four working days from 4 January 2027 reach 11 January in Austria and 8 January in Germany, from the same start and the same count. The stored Austrian record names 6 January as the holiday that made the difference, and the claim of 8 January is filed as three days early.

Fifteen working days from 10 July 2026 reach 3 August in France. The span is 24 calendar days with 8 weekend days and one holiday, 14 July. The claim of 4 August is one day late.

## Deploy and call

1. In [Studio](https://studio.genlayer.com), paste `contracts/calendar_deadline_witness.py` and deploy with `Normal (Full Consensus)`.
2. Call `record` with `DE`, `2026-12-18`, `10` and `2027-01-05`. It returns `1` after roughly 20 to 60 seconds.
3. Call `record` with `AT`, `2027-01-04`, `4` and `2027-01-08` to see the same question answered three days later by a different country.
4. Call `record` with `FR`, `2026-07-10`, `15` and `2026-08-04` for a late claim, then read `get_record("1")`, `count()` or `get_key(0)`.

| Argument | Rule |
| --- | --- |
| `country` | Exactly two uppercase letters, for example `DE`. This is the ISO code the publisher uses |
| `start_day` | A real date in `YYYY-MM-DD` form between 1990 and 2100. Counting begins the day after it |
| `working_days` | A whole number from 1 to 200, so the deadline stays inside the 400 day window |
| `claim_day` | A real date in `YYYY-MM-DD` form between 1990 and 2100. It is compared with the computed deadline |

The country, the start day and the count are fixed in the record key, so the same question cannot be recorded twice and cannot be quietly answered differently later. A different claim day is a different record, which is deliberate: the point of a witness is to keep both answers, not to overwrite one with the other.

## Tests

```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest tests/direct -q
```

27 direct mode tests, all passing on the code that is deployed. They cover the full German record field by field, a window with no holiday in it, an early claim, a late claim, one holiday pushing a deadline, a multi day holiday counting each of its days, a regional holiday being ignored, a non public observance being ignored, a holiday that falls on a Saturday counting once, two countries with two different deadlines, the empty reply, a reply whose holidays all miss the window, a reply that is not a list, a reply that is not JSON, an error status, an entry with an impossible date, a window in which no deadline can be reached, the country code format, a malformed start day, an impossible claimed day, both ends of the working day range, a duplicate question, the same span with a second claim as a second record, the year boundary, a leap day as a working day, and the three views including their out of range positions.

The suite was written before the contract was frozen and then used to attack it. Three deliberate changes were made to the deployed source and each one was caught: dropping the `nationwide` filter failed the regional holiday test, dropping the `type` filter failed the observance test, and moving the weekend boundary from five to four residues failed twelve tests. The source was restored and the file hash matched the deployed code again.

Direct mode replaces the host with captured bodies. It proves the parsing, the walk, the filters and the validator rule, not that five validators agree. The live table above is the evidence for the network side.

## What this does not prove

- The contract reads one publisher. If that publisher served a wrong holiday list to every validator, the record would preserve wrong arithmetic faithfully. A second calendar source would close that gap and is not implemented.
- A holiday list is a claim about a country, and the contract cannot tell a national holiday from a publisher's view of one. The `nationwide` flag is the publisher's, not the contract's.
- Weekends are Saturday and Sunday. Countries with a different weekend, and regions that move a holiday by decree for one year, are outside what this contract can express.
- Only public holidays the publisher marks as nationwide are skipped. Regional and sector holidays are read and deliberately ignored, which means a contract that owes a duty to a state rather than a country would need a different filter.
- The counting convention is fixed: the day after the start day is the first working day. A contract that counts the start day itself, or that starts after a delivery window, would produce different dates from the same calendar.
- There is no list of non working days beyond weekends and public holidays. A bridge day, a collective shutdown or a strike is invisible here.
- The window is 400 days. A deadline further out than that reverts instead of being estimated.
- A record is a record of the calendar as published at the time of the call. Holiday lists are occasionally amended, and nothing here detects a later change to a list that has already been read.
- The verdict compares dates only. It says nothing about whether a late filing was excused or a notice was delivered at all.
- Host trust rests on TLS. The response is not signed and the contract checks no signature.

More detail, including what the consensus rule cannot catch, is in [docs/CONSENSUS.md](docs/CONSENSUS.md).

## Layout

```
contracts/calendar_deadline_witness.py   the contract, one file, only json imported
tests/direct/                            27 direct mode tests
docs/CONSENSUS.md                        consensus rule, threat table, and its limits
requirements-dev.txt                     pinned test toolchain
```

## Data

One endpoint, read from `openholidaysapi.org` at `/PublicHolidays` with `countryIsoCode`, `languageIsoCode=EN`, `validFrom` and `validTo`. The reply is a JSON array. Each entry carries `startDate`, `endDate`, `type`, `nationwide`, `regionalScope`, `temporalScope`, `subdivisions` and a translated `name` list. The contract reads four of those fields and ignores the rest.

Reply sizes are 2.5 to 6 KB and the pinned country, language and window leave fewer than 20 entries, so a single fetch is cheap. Nationwide public holiday counts for 2026 are 9 for Germany, 13 for Austria, 11 for France, 11 for the Netherlands and 14 for Poland, out of 20, 13, 19, 11 and 14 entries in total. The service is free to read and needs no key. The German windows for 2026 and 2027 were fetched ten times before the contract was written and returned the same bytes every time.

MIT licensed.
