# Hybrid RAG: BM25 and Dense Vector Fusion

Combining SQLite FTS5 BM25 lexical search with dense vector cosine similarity via Reciprocal Rank Fusion (k=60) improved Recall@5 by 14 percentage points on technical corpora. BM25 excels on exact error codes and part numbers, while dense embeddings capture paraphrases and conceptual queries.
