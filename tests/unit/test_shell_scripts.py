import os
import stat
import subprocess
from pathlib import Path

from dotenv import set_key

from conftest import REPO_ROOT


def _write_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_init_irrd_sh_runs_upgrade_only_when_init_succeeds(tmp_path):
    irrd_dir = tmp_path / "irrd"
    log_file = tmp_path / "calls.log"
    _write_executable(
        irrd_dir / ".venv" / "bin" / "python3",
        f"""#!/usr/bin/env sh
echo "python3 $*" >> "{log_file}"
exit "${{STUB_PYTHON_EXIT:-0}}"
""",
    )
    _write_executable(
        irrd_dir / ".venv" / "bin" / "irrd_database_upgrade",
        f"""#!/usr/bin/env sh
echo "upgrade $*" >> "{log_file}"
""",
    )

    env = {**os.environ, "IRRD_DIR": str(irrd_dir), "STUB_PYTHON_EXIT": "0"}
    res_ok = subprocess.run(
        ["sh", str(REPO_ROOT / "scripts" / "init-irrd.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_ok.returncode == 0
    assert log_file.read_text(encoding="utf-8").splitlines() == [
        "python3 init-irrd.py",
        f"upgrade --config {irrd_dir}/irrd.yaml",
    ]

    log_file.unlink()
    env_fail = {**os.environ, "IRRD_DIR": str(irrd_dir), "STUB_PYTHON_EXIT": "1"}
    res_fail = subprocess.run(
        ["sh", str(REPO_ROOT / "scripts" / "init-irrd.sh")],
        env=env_fail,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_fail.returncode == 1
    assert log_file.read_text(encoding="utf-8").splitlines() == ["python3 init-irrd.py"]


def test_init_irrexplorer_sh_aborts_on_failure(tmp_path):
    irre_dir = tmp_path / "irrexplorer"
    log_file = tmp_path / "calls.log"
    _write_executable(
        irre_dir / ".venv" / "bin" / "poetry",
        f"""#!/usr/bin/env sh
echo "poetry $*" >> "{log_file}"
if [ "$2" = "python3" ]; then
  exit "${{STUB_INIT_EXIT:-0}}"
fi
exit 0
""",
    )

    env_fail = {**os.environ, "IRREXPLORER_DIR": str(irre_dir), "STUB_INIT_EXIT": "1"}
    res_fail = subprocess.run(
        ["sh", str(REPO_ROOT / "scripts" / "init-irrexplorer.sh")],
        env=env_fail,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_fail.returncode == 1
    assert log_file.read_text(encoding="utf-8").splitlines() == [
        "poetry run python3 init-irrexplorer.py"
    ]

    log_file.unlink()
    env_ok = {**os.environ, "IRREXPLORER_DIR": str(irre_dir), "STUB_INIT_EXIT": "0"}
    res_ok = subprocess.run(
        ["sh", str(REPO_ROOT / "scripts" / "init-irrexplorer.sh")],
        env=env_ok,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_ok.returncode == 0
    assert log_file.read_text(encoding="utf-8").splitlines() == [
        "poetry run python3 init-irrexplorer.py",
        "poetry run frontend-install",
        "poetry run frontend-build",
        "poetry run alembic upgrade head",
    ]


def test_svc_irrexplorer_run_sources_env_with_special_chars(tmp_path):
    irre_dir = tmp_path / "irrexplorer"
    irre_dir.mkdir(parents=True)
    env_file = irre_dir / ".env"
    env_file.touch(mode=0o600)
    set_key(env_file, "DATABASE_URL", "postgresql://user:p@ss word$1@db/irrexplorer")
    set_key(env_file, "HTTP_PORT", "8081")
    set_key(env_file, "HTTP_WORKERS", "2")

    stub_bin = tmp_path / "bin"
    capture_file = tmp_path / "su_capture.txt"
    _write_executable(
        stub_bin / "su",
        f"""#!/usr/bin/env sh
printf 'ARGS=%s\\nDATABASE_URL=%s\\n' "$*" "$DATABASE_URL" > "{capture_file}"
""",
    )

    env = {
        **os.environ,
        "IRREXPLORER_DIR": str(irre_dir),
        "PATH": f"{stub_bin}:{os.environ['PATH']}",
    }
    res = subprocess.run(
        ["sh", str(REPO_ROOT / "s6-rc.d" / "svc-irrexplorer" / "run")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    captured = capture_file.read_text(encoding="utf-8")
    assert f"--port 8081 --workers 2" in captured
    assert "DATABASE_URL=postgresql://user:p@ss word$1@db/irrexplorer" in captured


def test_svc_irrexplorer_run_fails_when_env_missing(tmp_path):
    irre_dir = tmp_path / "irrexplorer"
    irre_dir.mkdir(parents=True)
    stub_bin = tmp_path / "bin"
    marker = tmp_path / "su_called"
    _write_executable(
        stub_bin / "su",
        f"""#!/usr/bin/env sh
touch "{marker}"
""",
    )

    env = {
        **os.environ,
        "IRREXPLORER_DIR": str(irre_dir),
        "PATH": f"{stub_bin}:{os.environ['PATH']}",
    }
    res = subprocess.run(
        ["sh", str(REPO_ROOT / "s6-rc.d" / "svc-irrexplorer" / "run")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    assert not marker.exists()
