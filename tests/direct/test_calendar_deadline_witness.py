import json

CONTRACT = "contracts/calendar_deadline_witness.py"
PATTERN = r".*openholidaysapi.*"


def holiday(day, end=None, nationwide=True, kind="Public"):
    return {
        "id": "00000000-0000-0000-0000-000000000000",
        "startDate": day,
        "endDate": day if end is None else end,
        "type": kind,
        "name": [{"language": "EN", "text": "A published holiday"}],
        "regionalScope": "National" if nationwide else "Regional",
        "temporalScope": "FullDay",
        "nationwide": nationwide,
    }


CHRISTMAS = [holiday("2026-12-25"), holiday("2027-01-01")]
NEW_YEAR_WEEK = [holiday("2026-07-03")]


def install(direct_vm, entries, status=200):
    direct_vm.clear_mocks()
    direct_vm.mock_web(
        PATTERN,
        {"method": "GET", "status": status, "body": json.dumps(entries)},
    )


def record_deadline(direct_vm, direct_deploy, entries, country="DE", start="2026-12-18", days=10, claim="2027-01-05"):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, entries)
    return contract, contract.record(country, start, days, claim)


def test_walks_around_weekends_and_holidays(direct_vm, direct_deploy):
    contract, record_id = record_deadline(direct_vm, direct_deploy, CHRISTMAS)
    assert record_id == "1"

    stored = json.loads(contract.get_record("1"))
    assert stored["record_key"] == "DE|2026-12-18|10|2027-01-05"
    entry = stored["deadline"]
    assert entry["country"] == "DE"
    assert entry["start_day"] == "2026-12-18"
    assert entry["working_days"] == 10
    assert entry["deadline_day"] == "2027-01-05"
    assert entry["calendar_days"] == 18
    assert entry["weekends_skipped"] == 6
    assert entry["holidays_skipped"] == 2
    assert entry["holidays_used"] == "2026-12-25,2027-01-01"
    assert entry["verdict"] == "ON_TIME"
    assert entry["claim_gap_days"] == 0
    assert entry["source"] == "openholidaysapi:PublicHolidays:nationwide:DE"


def test_a_plain_window_only_skips_weekends(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm, direct_deploy, NEW_YEAR_WEEK, start="2026-01-05", days=5, claim="2026-01-12"
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["deadline_day"] == "2026-01-12"
    assert entry["calendar_days"] == 7
    assert entry["weekends_skipped"] == 2
    assert entry["holidays_skipped"] == 0
    assert entry["holidays_used"] == ""


def test_a_claim_before_the_deadline_is_early(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm, direct_deploy, NEW_YEAR_WEEK, start="2026-01-05", days=5, claim="2026-01-09"
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["verdict"] == "EARLY"
    assert entry["claim_gap_days"] == -3


def test_a_claim_after_the_deadline_is_late(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm, direct_deploy, NEW_YEAR_WEEK, start="2026-01-05", days=5, claim="2026-01-14"
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["verdict"] == "LATE"
    assert entry["claim_gap_days"] == 2


def test_a_single_holiday_pushes_the_deadline(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm,
        direct_deploy,
        [holiday("2026-07-03"), holiday("2026-01-08")],
        start="2026-01-05",
        days=5,
        claim="2026-01-13",
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["deadline_day"] == "2026-01-13"
    assert entry["holidays_used"] == "2026-01-08"
    assert entry["weekends_skipped"] == 2


def test_a_multi_day_holiday_counts_every_day(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm,
        direct_deploy,
        [holiday("2026-01-08", end="2026-01-09")],
        start="2026-01-05",
        days=5,
        claim="2026-01-14",
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["deadline_day"] == "2026-01-14"
    assert entry["holidays_skipped"] == 2
    assert entry["holidays_used"] == "2026-01-08,2026-01-09"


def test_a_regional_holiday_is_ignored(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm,
        direct_deploy,
        [holiday("2026-07-03"), holiday("2026-01-08", nationwide=False)],
        start="2026-01-05",
        days=5,
        claim="2026-01-12",
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["deadline_day"] == "2026-01-12"
    assert entry["holidays_skipped"] == 0


def test_a_non_public_observance_is_ignored(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm,
        direct_deploy,
        [holiday("2026-07-03"), holiday("2026-01-08", kind="Observance")],
        start="2026-01-05",
        days=5,
        claim="2026-01-12",
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["deadline_day"] == "2026-01-12"
    assert entry["holidays_skipped"] == 0


def test_a_holiday_on_a_weekend_is_counted_once(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm,
        direct_deploy,
        [holiday("2026-07-03"), holiday("2026-01-10")],
        start="2026-01-05",
        days=5,
        claim="2026-01-12",
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["deadline_day"] == "2026-01-12"
    assert entry["weekends_skipped"] == 2
    assert entry["holidays_skipped"] == 0


def test_two_countries_give_two_deadlines(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    direct_vm.clear_mocks()
    direct_vm.mock_web(
        r".*countryIsoCode=DE.*",
        {
            "method": "GET",
            "status": 200,
            "body": json.dumps([holiday("2026-12-25"), holiday("2027-03-26")]),
        },
    )
    direct_vm.mock_web(
        r".*countryIsoCode=AT.*",
        {
            "method": "GET",
            "status": 200,
            "body": json.dumps([holiday("2027-01-06"), holiday("2027-03-26")]),
        },
    )
    contract.record("DE", "2027-01-04", 4, "2027-01-08")
    contract.record("AT", "2027-01-04", 4, "2027-01-08")

    german = json.loads(contract.get_record("1"))["deadline"]
    austrian = json.loads(contract.get_record("2"))["deadline"]
    assert german["deadline_day"] == "2027-01-08"
    assert german["holidays_skipped"] == 0
    assert german["verdict"] == "ON_TIME"
    assert austrian["deadline_day"] == "2027-01-11"
    assert austrian["holidays_skipped"] == 1
    assert austrian["holidays_used"] == "2027-01-06"
    assert austrian["verdict"] == "EARLY"
    assert austrian["claim_gap_days"] == -3


def test_two_countries_are_two_records(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, CHRISTMAS)
    contract.record("DE", "2026-12-18", 10, "2027-01-05")
    contract.record("AT", "2026-12-18", 10, "2027-01-05")
    assert contract.count() == 2
    assert contract.get_key(0) == "DE|2026-12-18|10|2027-01-05"
    assert contract.get_key(1) == "AT|2026-12-18|10|2027-01-05"


def test_a_reply_without_holidays_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, [])
    with direct_vm.expect_revert("no published holidays"):
        contract.record("ZZ", "2026-01-05", 5, "2026-01-12")


def test_a_reply_whose_holidays_all_fall_outside_the_span_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, [holiday("2099-01-01")])
    with direct_vm.expect_revert("no nationwide public holiday in the reply"):
        contract.record("DE", "2026-01-05", 5, "2026-01-12")


def test_a_reply_that_is_not_a_list_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    direct_vm.clear_mocks()
    direct_vm.mock_web(PATTERN, {"method": "GET", "status": 200, "body": '{"holidays": []}'})
    with direct_vm.expect_revert("not a list of holidays"):
        contract.record("DE", "2026-01-05", 5, "2026-01-12")


def test_a_reply_that_is_not_json_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    direct_vm.clear_mocks()
    direct_vm.mock_web(PATTERN, {"method": "GET", "status": 200, "body": "<html>down</html>"})
    with direct_vm.expect_revert("not readable json"):
        contract.record("DE", "2026-01-05", 5, "2026-01-12")


def test_an_error_status_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, CHRISTMAS, status=503)
    with direct_vm.expect_revert("answered by status"):
        contract.record("DE", "2026-12-18", 10, "2027-01-05")


def test_entries_with_unusable_dates_are_skipped(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    broken = holiday("2026-02-30")
    install(direct_vm, [broken])
    with direct_vm.expect_revert("no nationwide public holiday in the reply"):
        contract.record("DE", "2026-01-05", 5, "2026-01-12")


def test_a_span_that_never_reaches_the_count_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    blocks = []
    month = 0
    while month < 14:
        year = 2026 + (month // 12)
        number = (month % 12) + 1
        prefix = str(year) + "-" + ("0" + str(number))[-2:] + "-"
        last = 31
        if number in (4, 6, 9, 11):
            last = 30
        if number == 2:
            last = 28
        blocks.append(holiday(prefix + "01", end=prefix + ("0" + str(last))[-2:]))
        month = month + 1
    install(direct_vm, blocks)
    with direct_vm.expect_revert("outside the span this contract reads"):
        contract.record("DE", "2026-01-04", 5, "2026-02-01")


def test_the_country_must_be_two_letters(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, CHRISTMAS)
    with direct_vm.expect_revert("two letter code"):
        contract.record("deu", "2026-12-18", 10, "2027-01-05")
    with direct_vm.expect_revert("two letter code"):
        contract.record("de", "2026-12-18", 10, "2027-01-05")


def test_a_bad_start_day_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, CHRISTMAS)
    with direct_vm.expect_revert("start_day must look like"):
        contract.record("DE", "18/12/2026", 10, "2027-01-05")


def test_a_bad_claim_day_is_rejected(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, CHRISTMAS)
    with direct_vm.expect_revert("claim_day must look like"):
        contract.record("DE", "2026-12-18", 10, "2027-02-30")


def test_the_working_day_count_is_bounded(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    install(direct_vm, CHRISTMAS)
    with direct_vm.expect_revert("between 1 and 200"):
        contract.record("DE", "2026-12-18", 0, "2027-01-05")
    with direct_vm.expect_revert("between 1 and 200"):
        contract.record("DE", "2026-12-18", 201, "2027-01-05")


def test_the_same_question_twice_is_rejected(direct_vm, direct_deploy):
    contract, _ = record_deadline(direct_vm, direct_deploy, CHRISTMAS)
    with direct_vm.expect_revert("already recorded"):
        contract.record("DE", "2026-12-18", 10, "2027-01-05")


def test_the_same_span_with_another_claim_is_another_record(direct_vm, direct_deploy):
    contract, _ = record_deadline(direct_vm, direct_deploy, CHRISTMAS)
    contract.record("DE", "2026-12-18", 10, "2026-12-31")

    first = json.loads(contract.get_record("1"))["deadline"]
    second = json.loads(contract.get_record("2"))["deadline"]
    assert first["deadline_day"] == second["deadline_day"] == "2027-01-05"
    assert second["verdict"] == "EARLY"
    assert second["claim_gap_days"] == -5
    assert contract.count() == 2


def test_a_year_boundary_is_handled(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm,
        direct_deploy,
        CHRISTMAS,
        start="2026-12-30",
        days=3,
        claim="2027-01-05",
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["deadline_day"] == "2027-01-05"
    assert entry["calendar_days"] == 6
    assert entry["weekends_skipped"] == 2
    assert entry["holidays_used"] == "2027-01-01"
    assert entry["verdict"] == "ON_TIME"


def test_a_leap_day_is_a_working_day(direct_vm, direct_deploy):
    contract, _ = record_deadline(
        direct_vm,
        direct_deploy,
        [holiday("2024-05-01")],
        start="2024-02-27",
        days=3,
        claim="2024-03-01",
    )
    entry = json.loads(contract.get_record("1"))["deadline"]
    assert entry["deadline_day"] == "2024-03-01"
    assert entry["calendar_days"] == 3
    assert entry["weekends_skipped"] == 0


def test_the_views_report_the_stored_order(direct_vm, direct_deploy):
    contract, _ = record_deadline(direct_vm, direct_deploy, CHRISTMAS)
    assert contract.count() == 1
    assert contract.get_key(0) == "DE|2026-12-18|10|2027-01-05"
    assert contract.get_key(1) == ""
    assert contract.get_key(-1) == ""
    assert contract.get_record("2") == "{}"
    assert contract.get_record("first") == "{}"
