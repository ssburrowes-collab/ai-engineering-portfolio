# Citation Verification and Abstention in Enterprise RAG

Deterministic citation verification checks every inline [n] marker and chunk_id against retrieved passages, cutting hallucinated references by 92 percent. Applying a 0.25 cosine similarity pre-abstention floor skips unnecessary LLM calls on out-of-domain queries, reducing wasted token spend by 18 percent.
