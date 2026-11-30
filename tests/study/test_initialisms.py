"""Local definition contexts must survive ambiguous corpus-wide acronym spellings."""

from __future__ import annotations

import pytest

from crosstalk.article_abbreviations import initialisms
from crosstalk.article_records import ArticleError
from crosstalk.article_validation import validate_passage

from .test_article_evidence import page


def test_two_sca_expansions_keep_exact_contexts() -> None:
    source = page("Static Code Analysis (SCA).\nSecurity Control Assessor (SCA).")
    run = initialisms((source,))
    assert len(run.observations) == 2
    (variant,) = run.variants
    assert variant.normalized_forms == ("security control assessor", "static code analysis")
    assert variant.source_issues == variant.physical_pages == 1
    for row in run.observations:
        validate_passage(row.source, source)


def test_hyphens_stopwords_and_mixed_case_scope() -> None:
    source = page(
        "Model-Based Systems Engineering (MBSE).\n"
        + "Source Lines of Code (SLOC).\nDepartment of Defense (DoD)."
    )
    run = initialisms((source,))
    assert {o.abbreviation for o in run.observations} == {"MBSE", "SLOC"}
    assert run.observations[0].long_form_observed == "Model-Based Systems Engineering"
    omitted = initialisms((page("Security and Assurance (SA)."),))
    assert omitted.observations[0].match_rule == "declared-stopword-initial-omission"


def test_source_layers_and_failed_initial_alignment_are_separate() -> None:
    native = page("Security Control Assessor (SCA). Wrong long form (XYZ).")
    ocr = native.model_copy(update={"layer": "ocr"})
    run = initialisms((native, ocr))
    assert len(run.observations) == len(run.variants) == 2
    assert {r.layer for r in run.variants} == {"native", "ocr"}
    with pytest.raises(ArticleError, match="repeats"):
        _ = initialisms((native, native))


def test_physical_pdf_alias_requires_reconciliation() -> None:
    source = page("Static Code Analysis (SCA).")
    alias = source.model_copy(update={"issue_id": "alias"})
    with pytest.raises(ArticleError, match="aliases"):
        _ = initialisms((source, alias))
