from unittest.mock import MagicMock

import psycopg2
import psycopg2.sql
import pytest
from conftest import load_script_module


@pytest.fixture
def init_irrd():
    return load_script_module("init_irrd", "scripts/init-irrd.py")


def test_execute_sql_command_success(monkeypatch, init_irrd):
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.cursor.return_value = mock_cursor
    connect_mock = MagicMock(return_value=mock_conn)
    monkeypatch.setattr(init_irrd.psycopg2, "connect", connect_mock)

    dsn = {"host": "db", "dbname": "irrd", "user": "irrd", "password": "pw"}
    sql = psycopg2.sql.SQL("SELECT 1;")

    assert init_irrd.execute_sql_command(dsn, sql) is True
    connect_mock.assert_called_once_with(**dsn)
    mock_conn.set_session.assert_called_once_with(autocommit=True)
    mock_cursor.execute.assert_called_once_with(sql)


def test_execute_sql_command_retries_then_succeeds(monkeypatch, init_irrd):
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.cursor.return_value = mock_cursor
    connect_mock = MagicMock(
        side_effect=[
            psycopg2.OperationalError("starting up"),
            psycopg2.OperationalError("still starting"),
            mock_conn,
        ]
    )
    sleep_mock = MagicMock()
    monkeypatch.setattr(init_irrd.psycopg2, "connect", connect_mock)
    monkeypatch.setattr(init_irrd.time, "sleep", sleep_mock)

    assert (
        init_irrd.execute_sql_command(
            {"dbname": "irrd"}, "SELECT 1;", max_retries=4, retry_interval=2
        )
        is True
    )
    assert connect_mock.call_count == 3
    assert sleep_mock.call_count == 2
    sleep_mock.assert_called_with(2)
    mock_cursor.execute.assert_called_once_with("SELECT 1;")


def test_execute_sql_command_exhausts_retries(monkeypatch, init_irrd):
    connect_mock = MagicMock(side_effect=psycopg2.OperationalError("unreachable"))
    sleep_mock = MagicMock()
    monkeypatch.setattr(init_irrd.psycopg2, "connect", connect_mock)
    monkeypatch.setattr(init_irrd.time, "sleep", sleep_mock)

    assert (
        init_irrd.execute_sql_command(
            {"dbname": "irrd"}, "SELECT 1;", max_retries=3, retry_interval=1
        )
        is False
    )
    assert connect_mock.call_count == 3
    assert sleep_mock.call_count == 3


@pytest.mark.parametrize(
    "exc_cls",
    [psycopg2.errors.DuplicateDatabase, psycopg2.errors.DuplicateObject],
)
def test_execute_sql_command_ignores_duplicates(monkeypatch, init_irrd, exc_cls):
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.execute.side_effect = exc_cls("already exists")
    mock_conn.cursor.return_value = mock_cursor
    monkeypatch.setattr(
        init_irrd.psycopg2, "connect", MagicMock(return_value=mock_conn)
    )

    assert (
        init_irrd.execute_sql_command({"dbname": "irrd"}, "CREATE DATABASE irrd;")
        is True
    )


def test_main_missing_config_returns_1(tmp_path, init_irrd):
    assert init_irrd.main(str(tmp_path / "missing.yaml")) == 1


def test_main_missing_database_url_returns_1(tmp_path, init_irrd):
    cfg = tmp_path / "irrd.yaml"
    cfg.write_text("irrd:\n  piddir: /opt/irrd\n", encoding="utf-8")

    assert init_irrd.main(str(cfg)) == 1


def test_main_fails_when_create_database_fails(tmp_path, monkeypatch, init_irrd):
    cfg = tmp_path / "irrd.yaml"
    cfg.write_text(
        'irrd:\n  database_url: "postgresql://irrd:secret@dbhost/irrd"\n',
        encoding="utf-8",
    )
    exec_mock = MagicMock(return_value=False)
    monkeypatch.setattr(init_irrd, "execute_sql_command", exec_mock)

    assert init_irrd.main(str(cfg)) == 1
    assert exec_mock.call_count == 1


def test_main_fails_when_create_role_fails(tmp_path, monkeypatch, init_irrd):
    cfg = tmp_path / "irrd.yaml"
    cfg.write_text(
        'irrd:\n  database_url: "postgresql://irrd:secret@dbhost/irrd"\n',
        encoding="utf-8",
    )
    exec_mock = MagicMock(side_effect=[True, False])
    monkeypatch.setattr(init_irrd, "execute_sql_command", exec_mock)

    assert init_irrd.main(str(cfg)) == 1
    assert exec_mock.call_count == 2


def test_main_creates_database_and_role_from_config(tmp_path, monkeypatch, init_irrd):
    cfg = tmp_path / "irrd.yaml"
    cfg.write_text(
        'irrd:\n  database_url: "postgresql://irrd_user:s3cr3t@dbhost/irrd_db"\n',
        encoding="utf-8",
    )
    captured_calls = []

    def fake_execute(db_dsn, db_sql_command):
        captured_calls.append((db_dsn, db_sql_command))
        return True

    monkeypatch.setattr(init_irrd, "execute_sql_command", fake_execute)

    assert init_irrd.main(str(cfg)) == 0
    assert len(captured_calls) == 2

    first_dsn, first_sql = captured_calls[0]
    second_dsn, second_sql = captured_calls[1]
    assert first_dsn == {
        "dbname": "irrd_db",
        "user": "irrd_user",
        "password": "s3cr3t",
        "host": "dbhost",
    }
    assert second_dsn == first_dsn

    assert isinstance(first_sql, psycopg2.sql.Composed)
    assert isinstance(second_sql, psycopg2.sql.Composed)
    assert psycopg2.sql.Identifier("irrd_db") in first_sql.seq
    assert "CREATE DATABASE" in str(first_sql)
    assert psycopg2.sql.Identifier("irrd_user") in second_sql.seq
    assert psycopg2.sql.Literal("s3cr3t") in second_sql.seq
    assert psycopg2.sql.Identifier("irrd_db") in second_sql.seq
    assert "CREATE ROLE" in str(second_sql)
    assert "pgcrypto" in str(second_sql)
