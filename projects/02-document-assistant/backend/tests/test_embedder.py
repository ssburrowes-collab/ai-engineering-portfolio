from types import SimpleNamespace
import pytest

from document_assistant.embedder import (
    EMBEDDING_MODEL,
    MockEmbedder,
    OpenRouterEmbedder,
    cosine_similarity,
    pack_vector,
    unpack_vector,
)


def test_pack_unpack_and_cosine_similarity() -> None:
    vec = [0.25, -0.5, 0.75, 0.0]
    blob = pack_vector(vec)
    restored = unpack_vector(blob)
    assert restored == pytest.approx(vec, abs=1e-6)
    assert cosine_similarity(vec, restored) == pytest.approx(1.0, abs=1e-6)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_mock_embedder_offline_lexical_similarity() -> None:
    emb = MockEmbedder()
    res = emb.embed_texts(
        [
            "PTO carryover policy allows 5 days",
            "How many PTO carryover days are allowed?",
            "Kubernetes firewall port 443 configuration",
        ]
    )
    assert res.cost_usd == 0.0
    assert len(res.vectors) == 3
    sim_related = cosine_similarity(res.vectors[0], res.vectors[1])
    sim_unrelated = cosine_similarity(res.vectors[0], res.vectors[2])
    assert sim_related > sim_unrelated


def test_openrouter_embedder_batches_over_64_texts() -> None:
    batch_sizes: list[int] = []

    class FakeEmbeddings:
        def create(self, *, model: str, input: list[str]):
            assert model == EMBEDDING_MODEL
            batch_sizes.append(len(input))
            return SimpleNamespace(
                data=[
                    SimpleNamespace(index=i, embedding=[float(i + 1), 1.0])
                    for i in range(len(input))
                ],
                usage=SimpleNamespace(prompt_tokens=len(input) * 10),
            )

    client = SimpleNamespace(embeddings=FakeEmbeddings())
    emb = OpenRouterEmbedder(api_key="test-key", client=client)
    res = emb.embed_texts([f"chunk {i}" for i in range(130)])
    assert batch_sizes == [64, 64, 2]
    assert len(res.vectors) == 130
    assert res.prompt_tokens == 1300
    assert res.cost_usd == pytest.approx((1300 / 1_000_000) * 0.02)
