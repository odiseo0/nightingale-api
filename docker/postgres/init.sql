-- Local development and testing fixture roles/databases only.
-- All credentials here are public dummy fixtures restricted to loopback; never use in production.

CREATE ROLE nightingale_runtime NOLOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

CREATE ROLE nightingale_migrator
    LOGIN PASSWORD 'Fixture-migrator-2026!'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

CREATE ROLE nightingale_app
    LOGIN PASSWORD 'Fixture-app-2026!'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    IN ROLE nightingale_runtime;

CREATE DATABASE nightingale_local OWNER nightingale_migrator;

REVOKE ALL ON DATABASE nightingale_local FROM PUBLIC;
GRANT CONNECT ON DATABASE nightingale_local TO nightingale_runtime;

ALTER DATABASE nightingale_local
    SET search_path = nightingale, public;

CREATE ROLE authentik
    LOGIN PASSWORD 'Fixture-authentik-db-2026!'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

CREATE DATABASE authentik OWNER authentik;

REVOKE ALL ON DATABASE authentik FROM PUBLIC;
GRANT CONNECT ON DATABASE authentik TO authentik;
