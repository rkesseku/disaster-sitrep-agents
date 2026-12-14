from sitrep.bench.scoring import fact_present, score_atomic, score_sitrep


def test_atomic_int_float_and_name():
    assert score_atomic("Three were in effect [T1].\nANSWER: 3", 3, "int")
    assert not score_atomic("ANSWER: 3.5", 3, "int")
    assert score_atomic("ANSWER: 164,183 people", 164183, "int")
    assert score_atomic("ANSWER: M7.1", 7.1, "float") is False  # "M7.1" has no standalone number
    assert score_atomic("ANSWER: 7.1", 7.1, "float")
    assert score_atomic("ANSWER: The Lahaina Fire", "Lahaina", "name")
    assert not score_atomic("no final line", 3, "int")


def test_zero_counts_accept_words_near_warning():
    fact = {"type": "int", "value": 0}
    assert fact_present("No warnings were in effect statewide.", fact)
    assert not fact_present("No data. Later, one warning.", {"type": "int", "value": 2})


def test_sitrep_recall():
    facts = [{"type": "int", "value": 3}, {"type": "name", "value": "Lahaina"},
             {"type": "float", "value": 7.1}]
    assert score_sitrep("3 warnings [T1]. The Lahaina fire [T2].", facts) == 2 / 3
