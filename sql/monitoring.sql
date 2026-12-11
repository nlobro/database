SELECT schemaname, relname, seq_scan, idx_scan, n_live_tup, n_dead_tup, last_analyze
FROM pg_stat_user_tables WHERE schemaname IN ('shop', 'etl') ORDER BY n_live_tup DESC;

SELECT schemaname, relname, indexrelname, idx_scan, idx_tup_read, idx_tup_fetch
FROM pg_stat_user_indexes WHERE schemaname IN ('shop', 'etl') ORDER BY idx_scan DESC, indexrelname;

SELECT n.nspname AS schema_name, c.relname, pg_relation_size(c.oid) AS heap_bytes,
       pg_total_relation_size(c.oid) AS total_bytes
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('shop', 'etl') AND c.relkind IN ('r', 'm')
ORDER BY total_bytes DESC;

SELECT name, default_version, installed_version,
       current_setting('shared_preload_libraries') AS preloaded
FROM pg_available_extensions WHERE name = 'pg_stat_statements';

SELECT e.extversion, n.nspname AS extension_schema
FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace
WHERE e.extname = 'pg_stat_statements';
