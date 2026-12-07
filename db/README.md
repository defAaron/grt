# TimescaleDB migrations

Compose applies the numbered SQL files in migrations/ on first initialization. The storage keys, historical schedule selection, and instructions for existing Stage 1 volumes are in [the Stage 2 contracts](../docs/contracts.md). `0004_compression.sql` compresses hypertable chunks older than 14 days; apply it once by hand to an existing database (see [the deploy runbook](../docs/deploy.md)).
