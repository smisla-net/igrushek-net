-- Executed on first PostgreSQL boot. Application credentials stay out of the image.
\set ON_ERROR_STOP on
\getenv password GAME_PASSWORD
CREATE ROLE player LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB PASSWORD :'password';
REVOKE ALL ON DATABASE igrushek FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE igrushek TO player;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO player;
