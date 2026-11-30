"""Check equal-issue weighting and the minimum paired sample."""

import pytest

from crosstalk.study_review_reach import InkPage, compare_issue, summarize_ink


def test_contrast_weights_each_issue_equally() -> None:
    above = InkPage(reviewed=True, nonwhite=0.6, grid=(0.6,) * 16)
    below = InkPage(reviewed=False, nonwhite=0.2, grid=(0.2,) * 16)
    reverse = InkPage(reviewed=True, nonwhite=0.0, grid=(0.0,) * 16)
    assert compare_issue((above, below, below)) is None
    one = compare_issue((above, above, below, below))
    two = compare_issue((reverse,) * 8 + (below,) * 8)
    assert one is not None
    assert two is not None
    summary = summarize_ink((one, two))
    assert summary["mean_nonwhite_difference"] == pytest.approx(0.1)
    assert summary["touched_pages"] == 10
