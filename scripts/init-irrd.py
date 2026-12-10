#!/usr/bin/env python3
"""Script to initialize the IRRd database."""

import time
import sys
import psycopg2
import psycopg2.extensions
import psycopg2.sql
import yaml


def execute_sql_command(db_dsn, db_sql_command, max_retries=10, retry_interval=5):
    """Executes an SQL command (like CREATE DATABASE) on a PostgreSQL server,
       waiting for the database to be ready.

    Args:
        db_dsn: Connection parameters as a dict, in the form returned by
            psycopg2.extensions.parse_dsn.  Must name an existing database and
            a user with sufficient privileges to create databases.
        db_sql_command: The SQL command to execute.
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
            cur.execute(db_sql_command)
            print("SQL command executed successfully.")
            return True

        except psycopg2.OperationalError:
            print(
                f"Database not ready yet. Retrying in {retry_interval} seconds... "
                f"(Attempt {retries + 1}/{max_retries})"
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
    print("Error: Database connection could not be established " "after multiple retries.")
    return False


def main(config_path="/opt/irrd/irrd.yaml"):
    try:
        with open(config_path, "r", encoding="utf-8") as yaml_conf:
            irrd_conf = yaml.safe_load(yaml_conf)
    except FileNotFoundError:
        print(f"Error: Could not find the configuration file at {config_path}.")
        return 1

    try:
        database_url = irrd_conf["irrd"]["database_url"]
        dsn = psycopg2.extensions.parse_dsn(database_url)
        admin_database = dsn["dbname"]
        admin_user = dsn["user"]
        admin_password = dsn["password"]
    except (TypeError, KeyError) as exc:
        print(f"Error: Missing or invalid IRRd database configuration ({exc}).")
        return 1

    # Create the database first
    sql_command = psycopg2.sql.SQL("""
CREATE DATABASE {database};
""").format(database=psycopg2.sql.Identifier(admin_database))
    if not execute_sql_command(dsn, sql_command):
        return 1

    # Do the rest
    sql_command = psycopg2.sql.SQL("""
CREATE ROLE {user} WITH LOGIN ENCRYPTED PASSWORD {password};
GRANT ALL PRIVILEGES ON DATABASE {database} TO {user};
CREATE EXTENSION IF NOT EXISTS pgcrypto;
GRANT ALL ON SCHEMA public TO {user};
""").format(
        user=psycopg2.sql.Identifier(admin_user),
        password=psycopg2.sql.Literal(admin_password),
        database=psycopg2.sql.Identifier(admin_database),
    )
    if not execute_sql_command(dsn, sql_command):
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
