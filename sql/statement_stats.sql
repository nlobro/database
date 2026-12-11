SELECT 'total time' AS ranking, calls, round(total_exec_time::numeric, 2) AS total_ms,
       round(mean_exec_time::numeric, 2) AS mean_ms, shared_blks_hit, shared_blks_read,
       left(query, 180) AS query_excerpt
FROM public.pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND query ~* '^\s*(select|with|copy|explain)\M'
ORDER BY total_exec_time DESC LIMIT 8;

SELECT 'calls' AS ranking, calls, round(total_exec_time::numeric, 2) AS total_ms,
       round(mean_exec_time::numeric, 2) AS mean_ms, shared_blks_hit, shared_blks_read,
       left(query, 180) AS query_excerpt
FROM public.pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND query ~* '^\s*(select|with|copy|explain)\M'
ORDER BY calls DESC, total_exec_time DESC LIMIT 8;
