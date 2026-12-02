import json
from pathlib import Path

from research_assistant.agent import run_research
from research_assistant.planner import MockPlanner
from research_assistant.searcher import CorpusSearcher
from research_assistant.store import ResearchStore
from research_assistant.synthesizer import MockSynthesizer


def _write_mini_corpus(ds_dir: Path) -> None:
    articles = ds_dir / "articles"
    articles.mkdir(parents=True)
    (articles / "s1.md").write_text(
        "# LFP Grid Storage\n\nLithium iron phosphate batteries cut solar curtailment by 40 percent.",
        encoding="utf-8",
    )
    (articles / "s2.md").write_text(
        "# Battery Economics\n\nLFP pack prices dropped to $115 per kWh in 2025.",
        encoding="utf-8",
    )
    manifest = {
        "articles": [
            {
                "source_id": "src_01",
                "title": "LFP Grid Storage",
                "url": "https://corpus.local/s1",
                "file_path": "articles/s1.md",
            },
            {
                "source_id": "src_02",
                "title": "Battery Economics",
                "url": "https://corpus.local/s2",
                "file_path": "articles/s2.md",
            },
        ]
    }
    (ds_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_run_research_executes_pipeline_and_persists_in_store(tmp_path: Path) -> None:
    _write_mini_corpus(tmp_path / "ds")
    searcher = CorpusSearcher(tmp_path / "ds")
    record = run_research(
        topic="LFP battery grid storage economics",
        searcher=searcher,
        planner=MockPlanner(),
        synthesizer=MockSynthesizer(),
        search_mode="corpus",
        depth="deep",
        model="openai/gpt-4o-mini",
    )
    assert len(record.sources) == 2
    assert record.report.insufficient_evidence is False
    assert len(record.report.citations) >= 1
    assert [s.stage for s in record.trace] == ["plan", "search", "fetch", "synthesize", "verify"]

    store = ResearchStore(tmp_path / "research.db")
    store.save_run(record)
    listed = store.list_runs()
    assert len(listed) == 1
    loaded = store.get_run(record.run_id)
    assert loaded is not None
    assert loaded.topic == record.topic
    assert len(loaded.sources) == 2
    assert store.delete_run(record.run_id) is True
    assert store.list_runs() == []


def test_run_research_skips_synthesis_when_zero_sources_found(tmp_path: Path) -> None:
    _write_mini_corpus(tmp_path / "ds")
    searcher = CorpusSearcher(tmp_path / "ds")
    record = run_research(
        topic="Ancient Roman aqueduct engineering",
        searcher=searcher,
        planner=MockPlanner(),
        synthesizer=MockSynthesizer(),
        search_mode="corpus",
        depth="deep",
        model="openai/gpt-4o-mini",
    )
    assert record.sources == []
    assert record.report.insufficient_evidence is True
    assert record.total_cost_usd == 0.0
    synth_step = [s for s in record.trace if s.stage == "synthesize"][0]
    assert synth_step.status == "skipped"


def test_run_research_enforces_zero_budget_cap(tmp_path: Path) -> None:
    _write_mini_corpus(tmp_path / "ds")
    searcher = CorpusSearcher(tmp_path / "ds")
    record = run_research(
        topic="LFP battery grid storage economics",
        searcher=searcher,
        planner=MockPlanner(),
        synthesizer=MockSynthesizer(),
        search_mode="corpus",
        depth="deep",
        model="openai/gpt-4o-mini",
        max_cost_usd=0.0,
    )
    assert record.budget_exceeded is True
    assert record.report.insufficient_evidence is True
    assert record.total_cost_usd == 0.0
