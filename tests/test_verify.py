from sitrep.verify import matches, normalize, numbers_in, redact, verify

AUDIT = [
    {"call_id": "T1", "ok": True, "result": {"count": 3, "alerts": [{"area_sqkm": 8907}]}},
    {"call_id": "T2", "ok": True, "result": {"fires": [{"name": "Lahaina", "acres_latest": 2620.6}]}},
    {"call_id": "T3", "ok": True, "result": {"county": "Maui County", "population_2023": 164183}},
    {"call_id": "T4", "ok": False, "result": None},
]


def test_numbers_in_reads_strings_and_keys():
    nums = numbers_in({"population_2023": 5, "place": "10 km SSW of Ridgecrest"})
    assert {5.0, 10.0, 2023.0} <= nums


def test_supported_and_cited_report_passes():
    report = "Three warnings: 3 in effect [T1]. Maui County has 164,183 residents [T3]."
    v = verify(report, AUDIT)
    assert v.ok and v.faithfulness == 1.0 and v.numbers == 2


def test_rounded_figures_count_as_supported():
    assert verify("The fire grew to about 2,600 acres [T2].", AUDIT).ok
    assert verify("The fire grew to 2,621 acres [T2].", AUDIT).ok


def test_invented_number_is_unsupported():
    v = verify("At least 12 fires were burning [T2].", AUDIT)
    assert v.unsupported == ["12"] and not v.ok


def test_number_cited_to_wrong_call_is_a_citation_error():
    v = verify("Maui County has 164,183 residents [T1].", AUDIT)
    assert v.citation_errors == ["164,183"]


def test_citing_a_failed_or_missing_call_is_flagged():
    v = verify("Nothing to see [T4]. Or here [T9].", AUDIT)
    assert v.bad_citation_ids == ["T4", "T9"]


def test_dates_and_question_numbers_are_not_counted():
    v = verify("As of 2023-08-09T00:00Z, over the previous 48 hours, 3 warnings [T1].", AUDIT,
               question="previous 48 hours")
    assert v.ok and v.numbers == 2


def test_typographic_separators_are_normalized():
    assert normalize("8 907 km and 2023‑08‑09") == "8907 km and 2023-08-09"
    assert verify("Area 8 907 sq km [T1].", AUDIT).ok


def test_redact_removes_only_flagged_sentences():
    report = "Good: 3 warnings [T1]. Bad: 99 fires [T2]."
    out = redact(report, verify(report, AUDIT))
    assert "3 warnings" in out and "99" not in out and "Removed" in out


def test_rounding_allows_two_or_three_significant_figures_only():
    assert matches("2,620", {2620.6}) and matches("2,600", {2620.6})
    assert matches("164,000", {164183.0}) and matches("160,000", {164183.0})
    assert not matches("200,000", {164183.0})
