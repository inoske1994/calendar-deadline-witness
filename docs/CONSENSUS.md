# Consensus

This document explains what validators check, why the rule is shaped this way, and what it cannot catch.

## One rule, on every write

The contract has a single write method. `record` fetches a national holiday list, walks the calendar day by day, and stores ten fields. The leader returns a JSON object. The validator fetches the same list itself, repeats the whole walk, and compares:

```python
return proposed == checked
```

That equality covers `country`, `start_day`, `working_days`, `deadline_day`, `claim_day`, `verdict`, `claim_gap_days`, `calendar_days`, `weekends_skipped`, `holidays_skipped`, `holidays_used` and `source`. No field is decided by the leader alone, and nothing is merged across nodes. State is written only after `run_nondet` returns, so a disagreement leaves no record behind.

The caller supplies the country, the start day, the count and the claimed day. The first three are validated before the non deterministic block runs and the fourth is validated there too, before anything is stored. The URL is built from the country and the span, so a leader cannot read a calendar for a different country than the one the record key names, and cannot widen the window to reach a deadline it could not find.

## One fetch, one computation

Only one document is read, and the whole thing is one computation: the validator re-reads the same list and re-walks it. A leader gains nothing by returning a plausible date, because the validator does not check the date, it recomputes it from the same source and compares every intermediate field as well.

The linter decided part of the shape of the code. A first draft put the fetch inside a helper alongside the parsing, and the linter refused it: a `gl.nondet` call has to be reachable from the equivalence principle block, so the fetch sits inline in the leader function and the helpers below it take the reply body as a string. Those helpers are pure functions of their inputs, which is why the validator can call them again without any special treatment.

## The reply is a list, and the filters matter

The reply is an array of holiday entries. Three guards run before any date is read from it.

The first is shape: the body must parse as JSON, must be a list, and must hold at least one entry and no more than 400. A host that starts returning an object wrapper, an HTML error page or a huge document reverts the call instead of being read as a calendar.

The second is the empty list, which is the trap in this source. The publisher answers an unknown country code with status 200 and an empty array, so a country that does not exist and a country that genuinely has no published holiday in the window arrive looking identical. The contract refuses to read either as an empty calendar. Reading it as empty would produce a date computed from weekends alone, with a correct looking verdict, which is the worst failure mode this contract has.

The third is per entry. Every entry must be an object, and only entries where `nationwide` is true and `type` is `Public` are kept. This filter is not cosmetic: Germany has 20 entries for 2026 and only 9 of them are nationwide, so keeping regional holidays would move German deadlines that no national rule moves. Multi day entries are expanded across `startDate` to `endDate`, a range longer than 60 days is treated as unusable rather than trusted, an end date before its start date is dropped, and a date that is not a real calendar date is dropped instead of being coerced.

After the filter, the set of skipped days must be non empty. A reply whose entries all fall outside the window the contract is about to walk reverts, because that combination means the window and the source do not line up, and guessing is worse than refusing.

## Dates without a library

The contract may import json and nothing else, so days are integers and the conversions are written out. The base is 1 January 1990, which was a Monday, so a day number modulo seven is the weekday, Saturday and Sunday being the last two residues. Month lengths come from a fixed table plus a leap year test.

Both conversions were checked against Python's own `datetime` on 20,000 random dates between 1990 and 2100 before the contract was written, for round trip equality and for weekend parity, and the walk was then checked against live holiday lists for Germany, Austria and France. The checks matter because an off by one in the base would shift every deadline in the contract by one day while every internal comparison still agreed, which is exactly the kind of error consensus cannot see.

The horizon is 400 calendar days and the count is limited to between 1 and 200 working days. Two hundred working days need at most about 290 calendar days even with weekends and holidays removed, so the requested deadline always falls inside the window. If a walk reaches the end of the window without reaching the count, the call reverts. There is no estimate and no fallback date.

## Determinism boundaries

| Value | Deterministic | Under consensus |
| --- | --- | --- |
| the response | no | yes, through equality of every derived field |
| the URL | yes, built from validated inputs | yes |
| the set of skipped holidays | yes, one filter rule | yes, and the dates themselves are compared |
| `weekends_skipped` | yes, day number arithmetic | yes |
| `deadline_day` | yes, a walk over integers | yes |
| `claim_gap_days` and `verdict` | yes, subtraction and sign | yes |
| `calendar_days` | yes, subtraction of day numbers | yes |
| caller inputs | yes, validated before any fetch | yes, all four are in the record key |

## What this rule stops

| Attempted by a leader | Stopped by |
| --- | --- |
| Report a deadline the calendar does not give | the walk is recomputed from the same reply |
| Skip a holiday the publisher lists | the skipped dates are compared, not just the count |
| Keep a regional holiday that shortens the span | the filter is in the shared code and the dates are compared |
| Read an empty reply as a weekend only calendar | an empty reply reverts |
| Report a quiet window when the source missed it | a window with no matching holiday reverts |
| Move the count by one to suit the claim | the deadline day and the gap in days are both compared |
| Swap the country | it is an input, it selects the URL, and it appears in the source string |
| Change the verdict without changing the date | the verdict is recomputed from the recomputed date |
| Return a record from an earlier call | every field is recomputed from a fresh fetch |
| Write anything when validators disagree | state is written only after `run_nondet` returns |

## What it cannot catch

One publisher is trusted. Every node reads the same host, so a wrong holiday list served consistently would be preserved faithfully by the record. Consensus here means agreement on what the publisher said, not agreement on what the calendar should have been. A second calendar source would close that gap and is not implemented.

Nothing checks that a date is a business day in the caller's own sense. Weekends are Saturday and Sunday by definition in the contract, and a jurisdiction with a different weekend, a bridge day, a collective shutdown or a strike is outside what the arithmetic can express. The contract says what the calendar says, and the calendar is the one the publisher keeps.

The `nationwide` flag is the publisher's, not the contract's. A country where a holiday is observed everywhere but recorded region by region would be read as having no holiday, and every node would agree on that wrong reading. The guard against an empty result catches the case where the whole list misses, not the case where the filter removes everything the country actually observes.

The counting convention is fixed by the code: the day after the start day is the first working day. That is one reading of "N working days after a date". A contract that counts the start day itself would answer one day earlier from the same list, and both readings would be internally consistent under consensus. The convention is documented in the README so a reader can disagree with it knowingly.

Lists are amended. A holiday added by decree after a record was written does not move that record, and the contract has no recheck method. A record describes the published calendar at the moment the transaction ran.

The horizon is a hard stop. A deadline more than 400 days out, or a count above 200, reverts rather than being estimated outside the window.

Host trust rests on TLS. The response is not signed and no signature is checked. The source string records which country and which endpoint were read, not that a particular server answered.

## Why exact equality and not a tolerance

Every stored field is an integer or a string, and both nodes derive them from the same list using the same integer walk. There is no rounding anywhere in the contract, no float and no measurement with an error bar. A tolerance would let a leader be approximately right about a date, and a date is either the day the count reaches N or it is not. Where two nodes could legitimately differ is if the publisher changed the list between their fetches, and that case ends in a disagreement and a retry, not in a compromise date.
