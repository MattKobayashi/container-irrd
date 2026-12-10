from unittest.mock import MagicMock

import psycopg2
import psycopg2.sql
import pytest
from conftest import load_script_module
from dotenv import dotenv_values


@pytest.fixture
def init_irrexplorer():
    return load_script_module("init_irrexplorer", "scripts/init-irrexplorer.py")


def _write_irrd_yaml(path, http_yaml='url: "http://irrd"\n      port: 8080'):
    path.write_text(
        f"""irrd:
  server:
    http:
      {http_yaml}
""",
        encoding="utf-8",
    )


def test_execute_sql_command_success(monkeypatch, init_irrexplorer):
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.cursor.return_value = mock_cursor
    connect_mock = MagicMock(return_value=mock_conn)
    monkeypatch.setattr(init_irrexplorer.psycopg2, "connect", connect_mock)

    dsn = {"host": "db", "dbname": "postgres", "user": "irrd", "password": "pw"}
    sql = psycopg2.sql.SQL("SELECT 1;")

    assert init_irrexplorer.execute_sql_command(dsn, sql) is True
    connect_mock.assert_called_once_with(**dsn)
    mock_conn.set_session.assert_called_once_with(autocommit=True)
    mock_cursor.execute.assert_called_once_with(sql)


def test_execute_sql_command_retries_then_succeeds(monkeypatch, init_irrexplorer):
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.cursor.return_value = mock_cursor
    connect_mock = MagicMock(
        side_effect=[
            psycopg2.OperationalError("starting up"),
            mock_conn,
        ]
    )
    sleep_mock = MagicMock()
    monkeypatch.setattr(init_irrexplorer.psycopg2, "connect", connect_mock)
    monkeypatch.setattr(init_irrexplorer.time, "sleep", sleep_mock)

    assert (
        init_irrexplorer.execute_sql_command(
            {"dbname": "irrexplorer"}, "SELECT 1;", max_retries=3, retry_interval=2
        )
        is True
    )
    assert connect_mock.call_count == 2
    sleep_mock.assert_called_once_with(2)


def test_execute_sql_command_exhausts_retries(monkeypatch, init_irrexplorer):
    connect_mock = MagicMock(side_effect=psycopg2.OperationalError("down"))
    sleep_mock = MagicMock()
    monkeypatch.setattr(init_irrexplorer.psycopg2, "connect", connect_mock)
    monkeypatch.setattr(init_irrexplorer.time, "sleep", sleep_mock)

    assert (
        init_irrexplorer.execute_sql_command(
            {"dbname": "irrexplorer"}, "SELECT 1;", max_retries=2, retry_interval=1
        )
        is False
    )
    assert connect_mock.call_count == 2
    assert sleep_mock.call_count == 2


@pytest.mark.parametrize(
    "exc_cls",
    [psycopg2.errors.DuplicateDatabase, psycopg2.errors.DuplicateObject],
)
def test_execute_sql_command_ignores_duplicates(monkeypatch, init_irrexplorer, exc_cls):
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.execute.side_effect = exc_cls("already exists")
    mock_conn.cursor.return_value = mock_cursor
    monkeypatch.setattr(
        init_irrexplorer.psycopg2, "connect", MagicMock(return_value=mock_conn)
    )

    assert (
        init_irrexplorer.execute_sql_command(
            {"dbname": "irrexplorer"}, "CREATE DATABASE irrexplorer;"
        )
        is True
    )


def test_main_missing_config_returns_1(tmp_path, init_irrexplorer):
    irrd_cfg = tmp_path / "irrd.yaml"
    _write_irrd_yaml(irrd_cfg)

    assert (
        init_irrexplorer.main(
            config_path=str(tmp_path / "missing.yaml"),
            env_path=str(tmp_path / ".env"),
            cron_file_path=str(tmp_path / "cron" / "import-data"),
            irrd_config_path=str(irrd_cfg),
        )
        == 1
    )


def test_main_missing_irrd_config_returns_1(tmp_path, init_irrexplorer):
    cfg = tmp_path / "irrexplorer.yaml"
    cfg.write_text(
        """irrexplorer:
  admin_database: irrd
  admin_user: irrd
  admin_password: irrd
  database_url: "postgresql://irrexplorer:irrexplorer@irrd_postgres/irrexplorer"
  import_data_cron: "*/15 * * * *"
""",
        encoding="utf-8",
    )

    assert (
        init_irrexplorer.main(
            config_path=str(cfg),
            env_path=str(tmp_path / ".env"),
            cron_file_path=str(tmp_path / "cron" / "import-data"),
            irrd_config_path=str(tmp_path / "missing-irrd.yaml"),
        )
        == 1
    )


@pytest.mark.parametrize(
    "missing_key",
    ["database_url", "import_data_cron", "admin_database"],
)
def test_main_missing_required_keys_returns_1(tmp_path, init_irrexplorer, missing_key):
    irrd_cfg = tmp_path / "irrd.yaml"
    _write_irrd_yaml(irrd_cfg)

    data = {
        "admin_database": "irrd",
        "admin_user": "irrd",
        "admin_password": "irrd",
        "database_url": "postgresql://irrexplorer:irrexplorer@irrd_postgres/irrexplorer",
        "import_data_cron": "*/15 * * * *",
    }
    del data[missing_key]
    cfg = tmp_path / "irrexplorer.yaml"
    lines = ["irrexplorer:"] + [f'  {k}: "{v}"' for k, v in data.items()]
    cfg.write_text("\n".join(lines) + "\n", encoding="utf-8")

    assert (
        init_irrexplorer.main(
            config_path=str(cfg),
            env_path=str(tmp_path / ".env"),
            cron_file_path=str(tmp_path / "cron" / "import-data"),
            irrd_config_path=str(irrd_cfg),
        )
        == 1
    )


@pytest.mark.parametrize("results", [[False], [True, False]])
def test_main_fails_when_sql_fails(tmp_path, monkeypatch, init_irrexplorer, results):
    irrd_cfg = tmp_path / "irrd.yaml"
    _write_irrd_yaml(irrd_cfg)

    cfg = tmp_path / "irrexplorer.yaml"
    cfg.write_text(
        """irrexplorer:
  admin_database: irrd
  admin_user: irrd
  admin_password: irrd
  database_url: "postgresql://irrexplorer:irrexplorer@irrd_postgres/irrexplorer"
  import_data_cron: "*/15 * * * *"
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        init_irrexplorer, "execute_sql_command", MagicMock(side_effect=results)
    )
    env_file = tmp_path / ".env"
    cron_file = tmp_path / "cron" / "import-data"

    assert (
        init_irrexplorer.main(
            config_path=str(cfg),
            env_path=str(env_file),
            cron_file_path=str(cron_file),
            irrd_config_path=str(irrd_cfg),
        )
        == 1
    )
    assert not env_file.exists()
    assert not cron_file.exists()


def test_main_writes_defaults_env_and_cron(tmp_path, monkeypatch, init_irrexplorer):
    irrd_cfg = tmp_path / "irrd.yaml"
    _write_irrd_yaml(irrd_cfg)

    cfg = tmp_path / "irrexplorer.yaml"
    cfg.write_text(
        """irrexplorer:
  admin_database: irrd_admin
  admin_user: admin_user
  admin_password: admin_pw
  database_url: "postgresql://irre_user:irre_pw@irrd_postgres/irre_db"
  import_data_cron: "*/15 * * * *"
""",
        encoding="utf-8",
    )
    sql_calls = []

    def fake_execute(db_dsn, sql_cmd):
        sql_calls.append((db_dsn, sql_cmd))
        return True

    monkeypatch.setattr(init_irrexplorer, "execute_sql_command", fake_execute)
    env_file = tmp_path / ".env"
    cron_file = tmp_path / "cron" / "import-data"

    assert (
        init_irrexplorer.main(
            config_path=str(cfg),
            env_path=str(env_file),
            cron_file_path=str(cron_file),
            irrd_config_path=str(irrd_cfg),
        )
        == 0
    )

    assert len(sql_calls) == 2
    assert sql_calls[0][0] == {
        "host": "irrd_postgres",
        "dbname": "irrd_admin",
        "user": "admin_user",
        "password": "admin_pw",
    }
    assert sql_calls[1][0] == {
        "host": "irrd_postgres",
        "dbname": "irre_db",
        "user": "admin_user",
        "password": "admin_pw",
    }

    assert (env_file.stat().st_mode & 0o777) == 0o600
    assert (cron_file.stat().st_mode & 0o777) == 0o600

    env_values = dotenv_values(env_file)
    assert env_values == {
        "DATABASE_URL": "postgresql://irre_user:irre_pw@irrd_postgres/irre_db",
        "IRRD_ENDPOINT": "http://irrd:8080/graphql/",
        "HTTP_PORT": "8000",
        "HTTP_WORKERS": "4",
        "DEBUG": "False",
        "BGP_SOURCE": "https://bgp.tools/table.jsonl",
        "BGP_SOURCE_MINIMUM_HITS": "250",
        "RIRSTATS_URL_AFRINIC": "https://ftp.afrinic.net/pub/stats/afrinic/delegated-afrinic-latest",
        "RIRSTATS_URL_APNIC": "https://ftp.apnic.net/stats/apnic/delegated-apnic-latest",
        "RIRSTATS_URL_ARIN": "https://ftp.arin.net/pub/stats/arin/delegated-arin-extended-latest",
        "RIRSTATS_URL_LACNIC": "https://ftp.lacnic.net/pub/stats/lacnic/delegated-lacnic-latest",
        "RIRSTATS_URL_RIPE": "https://ftp.ripe.net/ripe/stats/delegated-ripencc-latest",
        "REGISTROBR_URL": "https://ftp.registro.br/pub/numeracao/origin/nicbr-asn-blk-latest.txt",
        "BGP_IPV4_LENGTH_CUTOFF": "29",
        "BGP_IPV6_LENGTH_CUTOFF": "124",
        "MINIMUM_PREFIX_SIZE_IPV4": "9",
        "MINIMUM_PREFIX_SIZE_IPV6": "29",
    }
    assert cron_file.read_text(encoding="utf-8") == (
        "*/15 * * * * /opt/irrexplorer/.venv/bin/poetry run import-data\n"
    )


def test_main_writes_custom_overrides_including_bool_debug(
    tmp_path, monkeypatch, init_irrexplorer
):
    irrd_cfg = tmp_path / "irrd.yaml"
    _write_irrd_yaml(irrd_cfg, 'url: "https://irrd.example.net"\n      port: 8080')

    cfg = tmp_path / "irrexplorer.yaml"
    cfg.write_text(
        """irrexplorer:
  admin_database: irrd
  admin_user: irrd
  admin_password: irrd
  database_url: "postgresql://irre:p%40ss@irrd_postgres/irrexplorer"
  import_data_cron: "0 * * * *"
  http_port: 9000
  http_workers: 2
  debug: true
  bgp_source: "https://example.invalid/table.jsonl"
  bgp_source_minimum_hits: 50
  rirstats_url_afrinic: "https://example.invalid/afrinic"
  rirstats_url_apnic: "https://example.invalid/apnic"
  rirstats_url_arin: "https://example.invalid/arin"
  rirstats_url_lacnic: "https://example.invalid/lacnic"
  rirstats_url_ripe: "https://example.invalid/ripe"
  registrobr_url: "https://example.invalid/registrobr"
  bgp_ipv4_length_cutoff: 24
  bgp_ipv6_length_cutoff: 64
  minimum_prefix_size_ipv4: 8
  minimum_prefix_size_ipv6: 32
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        init_irrexplorer, "execute_sql_command", MagicMock(return_value=True)
    )
    env_file = tmp_path / ".env"
    cron_file = tmp_path / "cron" / "import-data"

    assert (
        init_irrexplorer.main(
            config_path=str(cfg),
            env_path=str(env_file),
            cron_file_path=str(cron_file),
            irrd_config_path=str(irrd_cfg),
        )
        == 0
    )

    env_values = dotenv_values(env_file)
    assert env_values["IRRD_ENDPOINT"] == "https://irrd.example.net/graphql/"
    assert env_values["HTTP_PORT"] == "9000"
    assert env_values["HTTP_WORKERS"] == "2"
    assert env_values["DEBUG"] == "True"
    assert env_values["BGP_SOURCE"] == "https://example.invalid/table.jsonl"
    assert env_values["BGP_SOURCE_MINIMUM_HITS"] == "50"
    assert env_values["RIRSTATS_URL_AFRINIC"] == "https://example.invalid/afrinic"
    assert env_values["RIRSTATS_URL_APNIC"] == "https://example.invalid/apnic"
    assert env_values["RIRSTATS_URL_ARIN"] == "https://example.invalid/arin"
    assert env_values["RIRSTATS_URL_LACNIC"] == "https://example.invalid/lacnic"
    assert env_values["RIRSTATS_URL_RIPE"] == "https://example.invalid/ripe"
    assert env_values["REGISTROBR_URL"] == "https://example.invalid/registrobr"
    assert env_values["BGP_IPV4_LENGTH_CUTOFF"] == "24"
    assert env_values["BGP_IPV6_LENGTH_CUTOFF"] == "64"
    assert env_values["MINIMUM_PREFIX_SIZE_IPV4"] == "8"
    assert env_values["MINIMUM_PREFIX_SIZE_IPV6"] == "32"
    assert cron_file.read_text(encoding="utf-8") == (
        "0 * * * * /opt/irrexplorer/.venv/bin/poetry run import-data\n"
    )


@pytest.mark.parametrize(
    ("irrd_http_yaml", "expected"),
    [
        (
            'url: "http://irrd"\n      port: 8080',
            "http://irrd:8080/graphql/",
        ),
        (
            'url: "https://irrd.example.net"\n      port: 8080',
            "https://irrd.example.net/graphql/",
        ),
        (
            'url: "http://[::1]"\n      port: 8080',
            "http://[::1]:8080/graphql/",
        ),
        (
            'url: "https://irrd.example.net:8443/sub"',
            "https://irrd.example.net:8443/sub/graphql/",
        ),
    ],
)
def test_main_derives_irrd_endpoint_from_irrd_yaml(
    tmp_path, monkeypatch, init_irrexplorer, irrd_http_yaml, expected
):
    irrd_cfg = tmp_path / "irrd.yaml"
    _write_irrd_yaml(irrd_cfg, irrd_http_yaml)

    cfg = tmp_path / "irrexplorer.yaml"
    cfg.write_text(
        """irrexplorer:
  admin_database: irrd
  admin_user: irrd
  admin_password: irrd
  database_url: "postgresql://irre:pw@irrd_postgres/irrexplorer"
  irrd_endpoint: "http://localhost:8080/graphql/"
  import_data_cron: "*/15 * * * *"
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        init_irrexplorer, "execute_sql_command", MagicMock(return_value=True)
    )
    env_file = tmp_path / ".env"
    cron_file = tmp_path / "cron" / "import-data"

    assert (
        init_irrexplorer.main(
            config_path=str(cfg),
            env_path=str(env_file),
            cron_file_path=str(cron_file),
            irrd_config_path=str(irrd_cfg),
        )
        == 0
    )

    env_values = dotenv_values(env_file)
    assert env_values["IRRD_ENDPOINT"] == expected


def test_main_missing_irrd_url_returns_1(tmp_path, init_irrexplorer):
    irrd_cfg = tmp_path / "irrd.yaml"
    irrd_cfg.write_text(
        "irrd:\n  server:\n    http:\n      port: 8080\n", encoding="utf-8"
    )

    cfg = tmp_path / "irrexplorer.yaml"
    cfg.write_text(
        """irrexplorer:
  admin_database: irrd
  admin_user: irrd
  admin_password: irrd
  database_url: "postgresql://irre:pw@irrd_postgres/irrexplorer"
  import_data_cron: "*/15 * * * *"
""",
        encoding="utf-8",
    )

    assert (
        init_irrexplorer.main(
            config_path=str(cfg),
            env_path=str(tmp_path / ".env"),
            cron_file_path=str(tmp_path / "cron" / "import-data"),
            irrd_config_path=str(irrd_cfg),
        )
        == 1
    )
