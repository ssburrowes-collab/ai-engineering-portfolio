from pathlib import Path
import pytest

from research_assistant.models import FetchedSource, ReportSection
from research_assistant.planner import MockPlanner, OpenRouterPlanner, PlanningError
from research_assistant.synthesizer import (
    MockSynthesizer,
    OpenRouterSynthesizer,
    verify_report_citations,
)


def _sample_sources() -> list[FetchedSource]:
    return [
        FetchedSource(
            source_id="src_01",
            index=1,
            title="Solar Storage Report",
            url="https://corpus.local/solar",
            snippet="LFP batteries cut curtailment by 40 percent.",
            content="Lithium iron phosphate batteries cut solar curtailment by 40 percent in California.",
            subquestion="solar storage",
        ),
        FetchedSource(
            source_id="src_02",
            index=2,
            title="Grid Cost Analysis",
            url="https://corpus.local/grid",
            snippet="LFP pack costs fell to $115 per kWh.",
            content="Utility LFP battery pack costs fell to $115 per kWh in 2025.",
            subquestion="battery cost",
        ),
    ]


def test_mock_planner_respects_max_subquestions() -> None:
    planner = MockPlanner()
    out = planner.plan("Solar grid storage economics", max_subquestions=2, model="openai/gpt-4o-mini")
    assert 1 <= len(out.subquestions) <= 2
    assert out.cost_usd == 0.0


def test_planner_rejects_invalid_prompt_version(tmp_path: Path) -> None:
    planner = OpenRouterPlanner(api_key="test", prompts_dir=tmp_path)
    with pytest.raises(PlanningError):
        planner._load_prompt("../secret")


def test_verify_report_citations_detects_valid_and_unverified() -> None:
    sources = _sample_sources()
    citations, unverified = verify_report_citations(
        executive_summary="LFP cuts curtailment by 40 percent [1] and costs $115/kWh [99].",
        sections=[ReportSection(heading="Costs", body="Pack prices hit $115 per kWh [2].")],
        findings=["40 percent reduction [1]."],
        cited_source_ids=["src_01", "src_02", "src_fake"],
        sources=sources,
    )
    assert [c.source_id for c in citations] == ["src_01", "src_02"]
    assert "[99]" in unverified
    assert "src_fake" in unverified


def test_mock_synthesizer_produces_verified_citations() -> None:
    synth = MockSynthesizer()
    sources = _sample_sources()
    out = synth.synthesize("Solar storage", sources, model="openai/gpt-4o-mini")
    assert out.insufficient_evidence is False
    assert len(out.sections) >= 1
    citations, unverified = verify_report_citations(
        executive_summary=out.executive_summary,
        sections=out.sections,
        findings=out.findings,
        cited_source_ids=out.cited_source_ids,
        sources=sources,
    )
    assert len(citations) >= 1
    assert unverified == []
