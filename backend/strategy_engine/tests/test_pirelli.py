from strategy_engine.data.pirelli import parse_allocation

TEXT_2024 = ("Tyre supplier [[Pirelli]] brought the C3, C4, and C5 tyre compounds (the three softest in "
             "their range) designated hard, medium, and soft, respectively, for teams to use at this event.<ref>")
TEXT_ALT = "Pirelli nominated the C1, C2 and C3 compounds as the hard, medium and soft tyres for the race."
NO_TYRES = "The race was won by Charles Leclerc. Pirelli is the tyre supplier."


def test_parses_standard_sentence():
    assert parse_allocation(TEXT_2024) == {"hard": "C3", "medium": "C4", "soft": "C5"}


def test_parses_alternative_wording():
    assert parse_allocation(TEXT_ALT) == {"hard": "C1", "medium": "C2", "soft": "C3"}


def test_returns_none_without_three_compounds():
    assert parse_allocation(NO_TYRES) is None
