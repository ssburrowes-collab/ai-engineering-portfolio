# SQLite WAL Mode vs PostgreSQL for Local-First Apps

SQLite in Write-Ahead Logging (WAL) mode supports concurrent readers and single-file deployment with sub-millisecond read latency up to 100,000 documents. PostgreSQL with pgvector is preferred when multi-node write concurrency exceeds 500 writes per second or horizontal sharding is required.
