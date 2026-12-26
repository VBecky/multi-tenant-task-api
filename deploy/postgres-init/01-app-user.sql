-- Development Compose only. Production: provision equivalent roles via DBA/IaC
-- with real secrets. Runtime login is NOT owner/superuser/BYPASSRLS.
CREATE ROLE app_user LOGIN PASSWORD 'app-pass' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
