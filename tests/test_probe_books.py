from scripts.probe_books import summarize_books


def test_summarize_books_counts_each_book_once_per_game():
    raw = [
        {"bookmakers": [{"key": "fanduel"}, {"key": "pinnacle"}]},
        {"bookmakers": [{"key": "fanduel"}]},
    ]
    assert summarize_books(raw) == {"fanduel": 2, "pinnacle": 1}


def test_summarize_books_handles_empty_and_malformed_entries():
    raw = [{}, {"bookmakers": None}, {"bookmakers": [{"nokey": 1}]}]
    assert summarize_books(raw) == {}
