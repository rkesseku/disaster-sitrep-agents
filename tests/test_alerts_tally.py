from sitrep.servers.alerts import _tally


def test_tally_counts_each_type_and_lists_counts_before_rows():
    rows = [{"type": "Tornado Warning"}, {"type": "Flood Warning"}, {"type": "Tornado Warning"}]
    out = _tally(rows)
    assert out["count"] == 3
    assert out["count_by_type"] == {"Tornado Warning": 2, "Flood Warning": 1}
    assert list(out) == ["count", "count_by_type", "alerts"]


def test_tally_empty():
    assert _tally([]) == {"count": 0, "count_by_type": {}, "alerts": []}
