-- The official Postgres image creates POSTGRES_USER as a superuser (migrator).
-- The application role must not bypass row-level security.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'evalastra_app') THEN
    CREATE ROLE evalastra_app LOGIN PASSWORD 'app' NOBYPASSRLS;
  END IF;
END
$$;

GRANT CONNECT ON DATABASE evalastra TO evalastra_app;
GRANT USAGE ON SCHEMA public TO evalastra_app;
GRANT CREATE ON SCHEMA public TO evalastra_app;
