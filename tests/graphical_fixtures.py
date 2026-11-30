"""Explicit layout controls only; these values are not represented as measured corpus results."""

from crosstalk.study_graphical_records import (
    AbstractBinding,
    AbstractHistogram,
    AbstractInputs,
    CatalogYear,
    CorpusScope,
    DescriptorCoverage,
    EvidenceStage,
    HistogramBin,
    LanguageScope,
    LayerScope,
    LiteratureScope,
    NativeViewScope,
    OCRWorkload,
    SelectedReading,
    VisualScope,
)


def distribution(title: str, counts: tuple[int, ...], missing: int = 0) -> AbstractHistogram:
    """Keep every control bin and its complete source-unit denominator explicit."""
    return AbstractHistogram(
        title=title,
        unit="physical pages",
        bins=tuple(
            HistogramBin(label=f"{index / 10:.1f}-{(index + 1) / 10:.1f}", count=count)
            for index, count in enumerate(counts)
        ),
        eligible_units=sum(counts),
        unavailable_units=missing,
        total_units=sum(counts) + missing,
        basis=("Declared synthetic layout-control bins; no e" + "mpirical measurement claim."),
    )


def abstract_inputs() -> AbstractInputs:
    """Supply complete operational partitions and bounded reading controls."""
    corpus = CorpusScope(
        captured_catalog_rows=7,
        verified_pdf_sources=6,
        physical_pages=120,
        current_native_pages=120,
        catalog_years=(
            CatalogYear(year=1989, rows=2),
            CatalogYear(year=1990, rows=1),
            CatalogYear(year=1995, rows=2),
            CatalogYear(year=2022, rows=1),
        ),
        undated_catalog_rows=1,
        historical_findings=(
            (
                "A contemporary note supports a publication i"
                + "nterruption; no monthly census is assumed."
            ),
        ),
        publisher_cards=9,
        publisher_public_candidates=4,
        publisher_contact_only=5,
        publisher_verified_pdfs=0,
        publisher_note=(
            "Policy unavailable in this control frame; no" + " publisher PDFs were acquired."
        ),
    )
    native = LayerScope(
        layer="native",
        supplied_units=120,
        tokens=60_000,
        observed_issues=6,
        positive_token_issues=5,
        zero_token_units=20,
        diversity=distribution("Native: mean window diversity", (9,) * 10, 30),
    )
    ocr = LayerScope(
        layer="ocr",
        supplied_units=23,
        tokens=10_000,
        observed_issues=4,
        positive_token_issues=4,
        zero_token_units=3,
        diversity=distribution("OCR: mean window diversity", (2,) * 10, 3),
    )
    language = LanguageScope(
        native=native,
        ocr=ocr,
        ocr_workload=OCRWorkload(
            total_physical_pages=120,
            targeted_pages=24,
            produced_pages=21,
            accepted_empty_pages=2,
            failed_pages=1,
            untargeted_pages=96,
        ),
        native_views=(
            NativeViewScope(label="Raw native", units=120, tokens=60_000, positive_token_issues=5),
            NativeViewScope(
                label="Wrapper-minus", units=114, tokens=59_000, positive_token_issues=4
            ),
            NativeViewScope(
                label="Native-rich <=10%", units=85, tokens=55_000, positive_token_issues=3
            ),
        ),
        normalization_note=(
            "Existing alphabetic tokens; NFKC/casefold. C"
            + "omplete fixed-length windows restart at each"
            + " supplied page or region."
        ),
    )
    visual = VisualScope(
        appearance=DescriptorCoverage(
            total_pages=120,
            measured_pages=110,
            refused_pages=10,
            failed_pages=0,
            unattempted_pages=0,
        ),
        layout=DescriptorCoverage(
            total_pages=120,
            measured_pages=120,
            refused_pages=0,
            failed_pages=0,
            unattempted_pages=0,
        ),
        native_span_pages=100,
        no_native_span_pages=20,
        native_union_refused_pages=2,
        appearance_entropy=distribution("Appearance entropy", (11,) * 10, 10),
        reported_font_size=distribution("Reported font size", (10,) * 10, 20),
        native_union_fraction=distribution(
            "Native span union fraction", (30,) + (10,) * 8 + (8,), 2
        ),
        interpretation_note=(
            "Different descriptor cohorts are retained. R"
            + "efusals and absent native typography remain "
            + "explicit."
        ),
    )
    stages = (
        EvidenceStage(
            label="ToC cues",
            count=48,
            unit="entries",
            qualification="Text cues support discovery only.",
        ),
        EvidenceStage(
            label="Candidate starts",
            count=10,
            unit="starts",
            qualification="A start is not a complete article boundary.",
        ),
        EvidenceStage(
            label="Headers checked",
            count=8,
            unit="articles",
            qualification="Title and byline witnesses remain separate.",
        ),
        EvidenceStage(
            label="Region witnesses",
            count=6,
            unit="articles",
            qualification="Mixed pages require actual region evidence.",
        ),
        EvidenceStage(
            label="Body readings",
            count=5,
            unit="articles",
            qualification="Reading extent is declared per source.",
        ),
        EvidenceStage(
            label="Critical appraisal",
            count=3,
            unit="articles",
            qualification="Claims retain limitations and counterevidence.",
        ),
    )
    readings = tuple(
        SelectedReading(
            title=title,
            source_locator="Control source; physical page index5; selected regionA",
            evidence_note="Explicit tasks and measurement definitions support bounded claims.",
            limitation_note="One local example does not establish broader effectiveness.",
        )
        for title in (
            "Requirements traceability in an evolving engineering program",
            (
                "A longer engineering account examines testin"
                + "g, evaluation and the limits of its reported"
                + " observations"
            ),
            ("A third retained source is deliberately outs" + "ide the displayed example cap"),
        )
    )
    literature = LiteratureScope(
        stages=stages,
        selected_readings=readings,
        scope_note=(
            "Discovery and critical review advance throug"
            + "h different source-checked stages. Counts re"
            + "tain their displayed units; boundaries remai"
            + "n provisional."
        ),
    )
    return AbstractInputs(
        observed_at="2026-11-06T00:00:00Z",
        corpus=corpus,
        language=language,
        visual=visual,
        literature=literature,
        bindings=(AbstractBinding(path="output/data/study-v06/control.json", sha256="a" * 64),),
    )
