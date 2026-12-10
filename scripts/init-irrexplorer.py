#!/usr/bin/env python3
"""Script to initialize the IRR Explorer database."""

import sys
import time
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg2
import psycopg2.extensions
import psycopg2.sql
import yaml
from dotenv import set_key


def execute_sql_command(db_dsn, sql_cmd, max_retries=10, retry_interval=5):
    """Executes an SQL command (like CREATE DATABASE) on a PostgreSQL server,
       waiting for the database to be ready.

    Args:
        db_dsn: Connection parameters as a dict, in the form returned by
            psycopg2.extensions.parse_dsn.  Must name an existing database and
            a user with sufficient privileges to create databases.
        sql_cmd: The SQL command to execute.
        max_retries: Maximum number of connection attempts (default 10).
        retry_interval: Time in seconds between retries (default 5).

    Returns:
        True if successful, False otherwise. Prints informative messages.
    """

    retries = 0
    while retries < max_retries:
        try:
            # Attempt connection to the admin database
            conn = psycopg2.connect(**db_dsn)
            conn.set_session(autocommit=True)
            cur = conn.cursor()

            # Execute the SQL command
            cur.execute(sql_cmd)
            print("SQL command executed successfully.")
            return True

        except psycopg2.OperationalError:
            print(
                f"Database not ready yet. Retrying in {retry_interval} "
                f"seconds...\n(Attempt {retries + 1}/{max_retries})"
            )
            time.sleep(retry_interval)  # Wait before retrying
            retries += 1

        except psycopg2.errors.DuplicateDatabase:
            print("Database already exists, skipping...")
            return True

        except psycopg2.errors.DuplicateObject:
            print("Object already exists, skipping...")
            return True

    # Max retries reached
    print("Error: Database connection could not be established after multiple retries.")
    return False


def get_irrd_http_config(irrd_config_path):
    """Reads server.http.url and server.http.port from irrd.yaml if available."""
    try:
        with open(irrd_config_path, "r", encoding="utf-8") as yaml_conf:
            irrd_conf = yaml.safe_load(yaml_conf)
    except (FileNotFoundError, PermissionError, OSError):
        return None, None

    if not isinstance(irrd_conf, dict):
        return None, None
    irrd_section = irrd_conf.get("irrd")
    if not isinstance(irrd_section, dict):
        return None, None
    server_section = irrd_section.get("server")
    if not isinstance(server_section, dict):
        return None, None
    http_section = server_section.get("http")
    if not isinstance(http_section, dict):
        return None, None

    url = http_section.get("url")
    port = http_section.get("port")
    return (url.strip() if isinstance(url, str) and url.strip() else None), port


def _format_netloc(hostname, port=None, username=None, password=None):
    host_part = f"[{hostname}]" if ":" in hostname else hostname
    if port is not None:
        host_part = f"{host_part}:{port}"
    if username is not None:
        auth = f"{username}:{password}@" if password is not None else f"{username}@"
        return f"{auth}{host_part}"
    return host_part


def resolve_irrd_endpoint(conf, irrd_config_path):
    """Resolves IRRD_ENDPOINT using the hostname from IRRd's server.http.url."""
    irrd_endpoint = conf.get("irrd_endpoint")
    if isinstance(irrd_endpoint, str):
        irrd_endpoint = irrd_endpoint.strip() or None

    irrd_url, irrd_port = get_irrd_http_config(irrd_config_path)
    parsed_irrd = (
        urlparse(irrd_url if "://" in irrd_url else f"http://{irrd_url}")
        if irrd_url
        else None
    )
    irrd_hostname = parsed_irrd.hostname if parsed_irrd is not None else None

    if irrd_endpoint:
        if parsed_irrd is None or not irrd_hostname:
            return irrd_endpoint
        parsed_ep = urlparse(
            irrd_endpoint if "://" in irrd_endpoint else f"http://{irrd_endpoint}"
        )
        port = parsed_ep.port if parsed_ep.port is not None else parsed_irrd.port
        new_netloc = _format_netloc(
            irrd_hostname,
            port=port,
            username=parsed_ep.username,
            password=parsed_ep.password,
        )
        return urlunparse(parsed_ep._replace(netloc=new_netloc))

    if parsed_irrd is not None and irrd_hostname:
        scheme = parsed_irrd.scheme or "http"
        port = parsed_irrd.port
        if port is None and irrd_port is not None and scheme == "http":
            try:
                parsed_port = int(irrd_port)
            except (TypeError, ValueError):
                parsed_port = None
            if parsed_port is not None and parsed_port != 80:
                port = parsed_port
        netloc = _format_netloc(
            irrd_hostname,
            port=port,
            username=parsed_irrd.username,
            password=parsed_irrd.password,
        )
        base_path = parsed_irrd.path.rstrip("/")
        path = f"{base_path}/graphql/"
        return urlunparse((scheme, netloc, path, "", "", ""))

    raise KeyError("irrd_endpoint")


def main(
    config_path="/opt/irrexplorer/irrexplorer.yaml",
    env_path="/opt/irrexplorer/.env",
    cron_file_path="/opt/irrexplorer/cron/import-data",
    irrd_config_path="/opt/irrd/irrd.yaml",
):
    try:
        with open(config_path, "r", encoding="utf-8") as yaml_conf:
            irrexplorer_conf = yaml.safe_load(yaml_conf)
    except FileNotFoundError:
        print(f"Error: Could not find the configuration file at {config_path}.")
        return 1

    try:
        conf = irrexplorer_conf["irrexplorer"]
        database_url = conf["database_url"]
        irrd_endpoint = resolve_irrd_endpoint(conf, irrd_config_path)
        import_data_cron = conf["import_data_cron"]
        dsn = psycopg2.extensions.parse_dsn(database_url)
        admin_dsn = {
            "host": dsn["host"],
            "dbname": conf["admin_database"],
            "user": conf["admin_user"],
            "password": conf["admin_password"],
        }
        database = dsn["dbname"]
        user = dsn["user"]
        password = dsn["password"]
    except (TypeError, KeyError) as exc:
        print(
            f"Error: Missing or invalid IRR Explorer configuration key ({exc}) at {config_path}."
        )
        return 1

    # Create the database first
    sql_command = psycopg2.sql.SQL("""
CREATE DATABASE {database};
""").format(database=psycopg2.sql.Identifier(database))
    if not execute_sql_command(db_dsn=admin_dsn, sql_cmd=sql_command):
        return 1

    # Do the rest
    sql_command = psycopg2.sql.SQL("""
CREATE ROLE {user} WITH LOGIN ENCRYPTED PASSWORD {password};
GRANT ALL PRIVILEGES ON DATABASE {database} TO {user};
GRANT ALL ON SCHEMA public TO {user};
""").format(
        user=psycopg2.sql.Identifier(user),
        password=psycopg2.sql.Literal(password),
        database=psycopg2.sql.Identifier(database),
    )
    if not execute_sql_command({**admin_dsn, "dbname": database}, sql_command):
        return 1

    # Export environment variables
    env_file = Path(env_path)
    env_file.touch(mode=0o600, exist_ok=True)
    set_key(dotenv_path=env_file, key_to_set="DATABASE_URL", value_to_set=database_url)
    set_key(
        dotenv_path=env_file, key_to_set="IRRD_ENDPOINT", value_to_set=irrd_endpoint
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="HTTP_PORT",
        value_to_set=str(conf.get("http_port", 8000)),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="HTTP_WORKERS",
        value_to_set=str(conf.get("http_workers", 4)),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="DEBUG",
        value_to_set=str(conf.get("debug", "False")),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="BGP_SOURCE",
        value_to_set=conf.get("bgp_source", "https://bgp.tools/table.jsonl"),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="BGP_SOURCE_MINIMUM_HITS",
        value_to_set=str(conf.get("bgp_source_minimum_hits", 250)),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="RIRSTATS_URL_AFRINIC",
        value_to_set=conf.get(
            "rirstats_url_afrinic",
            "https://ftp.afrinic.net/pub/stats/afrinic/delegated-afrinic-latest",
        ),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="RIRSTATS_URL_APNIC",
        value_to_set=conf.get(
            "rirstats_url_apnic",
            "https://ftp.apnic.net/stats/apnic/delegated-apnic-latest",
        ),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="RIRSTATS_URL_ARIN",
        value_to_set=conf.get(
            "rirstats_url_arin",
            "https://ftp.arin.net/pub/stats/arin/delegated-arin-extended-latest",
        ),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="RIRSTATS_URL_LACNIC",
        value_to_set=conf.get(
            "rirstats_url_lacnic",
            "https://ftp.lacnic.net/pub/stats/lacnic/delegated-lacnic-latest",
        ),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="RIRSTATS_URL_RIPE",
        value_to_set=conf.get(
            "rirstats_url_ripe",
            "https://ftp.ripe.net/ripe/stats/delegated-ripencc-latest",
        ),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="REGISTROBR_URL",
        value_to_set=conf.get(
            "registrobr_url",
            "https://ftp.registro.br/pub/numeracao/origin/nicbr-asn-blk-latest.txt",
        ),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="BGP_IPV4_LENGTH_CUTOFF",
        value_to_set=str(conf.get("bgp_ipv4_length_cutoff", 29)),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="BGP_IPV6_LENGTH_CUTOFF",
        value_to_set=str(conf.get("bgp_ipv6_length_cutoff", 124)),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="MINIMUM_PREFIX_SIZE_IPV4",
        value_to_set=str(conf.get("minimum_prefix_size_ipv4", 9)),
    )
    set_key(
        dotenv_path=env_file,
        key_to_set="MINIMUM_PREFIX_SIZE_IPV6",
        value_to_set=str(conf.get("minimum_prefix_size_ipv6", 29)),
    )

    # Create supercronic file
    cron_file = Path(cron_file_path)
    cron_file.parent.mkdir(parents=True, exist_ok=True)
    cron_file.touch(mode=0o600, exist_ok=True)
    cron_file.write_text(
        f"{import_data_cron} /opt/irrexplorer/.venv/bin/poetry run import-data\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
