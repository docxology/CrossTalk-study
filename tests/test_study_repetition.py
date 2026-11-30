"""Check stride detection and max-match scoring against a direct oracle."""

from crosstalk.study_repetition import repeated_passages, tokens


def test_sparse_index_has_no_stride_gaps() -> None:
    for offset in range(8):
        payload = tuple(f"a{i}" for i in range(37))
        pages = (
            ("before",) * offset + payload + ("x",),
            payload,
            ("y",) * ((offset + 3) % 11) + payload + ("z",),
        )
        (match,) = repeated_passages(pages)
        assert (match.first_page, match.second_page, match.first_token, match.words) == (
            0,
            2,
            offset,
            len(payload),
        )


def test_direct_substring_oracle() -> None:
    pages = (tokens("Alpha beta Gamma " * 22), (), tokens("gamma alpha Beta " * 15 + "omega"))
    matches = repeated_passages(pages)
    direct = max(
        n
        for n in range(32, min(len(pages[0]), len(pages[2])) + 1)
        if any(
            pages[0][i : i + n] == pages[2][j : j + n]
            for i in range(len(pages[0]) - n + 1)
            for j in range(len(pages[2]) - n + 1)
        )
    )
    assert len(matches) == 1
    assert matches[0].words == direct
