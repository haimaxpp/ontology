import os
import subprocess
import sys
from collections.abc import Iterator
from copy import deepcopy
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from psycopg import sql

from app.adapters.sample import writer

from .minio_test_support import DockerMinio
from .pg_test_support import ADMIN_DB, MIGRATION, SAMPLE, Database, DockerPostgres


DOCKER_DESKTOP_PIPE = "npipe:////./pipe/dockerDesktopLinuxEngine"
MIN_DOCKER_ENGINE_MAJOR = 28


@pytest.fixture
def isolated_sample_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep sample writes visible during one test, without leaking them to other tests."""
    records = writer.SAMPLE_CATALOG.records
    monkeypatch.setitem(records, "Incident", deepcopy(records["Incident"]))
    monkeypatch.setattr(writer, "WRITES", [])
    monkeypatch.setattr(writer, "URGES", {})
    monkeypatch.setattr(writer, "FAIL_MODE", None)


def _local_docker_context() -> str:
    is_windows = sys.platform == "win32"
    context = "desktop-linux" if is_windows else "default"
    transport = subprocess.run(
        ["docker", "context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}"],
        capture_output=True, encoding="utf-8", timeout=10, check=True,
    ).stdout.strip()
    is_local = transport == DOCKER_DESKTOP_PIPE if is_windows else transport.startswith("unix:///")
    if not is_local:
        pytest.fail("The PostgreSQL suite requires a local Docker context")

    engine = subprocess.run(
        ["docker", "--context", context, "version", "--format", "{{.Server.Version}}"],
        capture_output=True, encoding="utf-8", timeout=10, check=True,
    ).stdout.strip()
    major = engine.partition(".")[0]
    if not major.isdecimal() or int(major) < MIN_DOCKER_ENGINE_MAJOR:
        pytest.fail("Docker Engine 28 or later is required for localhost-only publishing")
    return context


def _clean_up(cluster: DockerPostgres, original_error: BaseException | None) -> None:
    try:
        cluster.compose("down", "--volumes")
    except (OSError, RuntimeError, subprocess.SubprocessError) as cleanup_error:
        reason = f"Could not clean up isolated project {cluster.project}: {cleanup_error}"
        if original_error is None:
            raise RuntimeError(reason) from cleanup_error
        original_error.add_note(reason)
    finally:
        cluster.password_file.unlink(missing_ok=True)


@pytest.fixture(scope="session")
def postgres_cluster(tmp_path_factory: pytest.TempPathFactory) -> Iterator[DockerPostgres]:
    if os.environ.get("ONTOCORE_RUN_PG_TESTS") != "1":
        pytest.skip("Set ONTOCORE_RUN_PG_TESTS=1 to start an isolated Docker database")

    context = _local_docker_context()
    config_directory = tmp_path_factory.mktemp("ontocore-pg-config")
    env_file = config_directory / "empty.env"
    env_file.write_text("", encoding="utf-8")
    password_file = config_directory / "pg-password"
    password = token_urlsafe(24)
    with os.fdopen(os.open(password_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
        handle.write(password)

    cluster = DockerPostgres(context, f"ontocore-pgtest-{uuid4().hex}", env_file, password_file, password)
    original_error: BaseException | None = None
    try:
        cluster.start()
        yield cluster
    except BaseException as error:
        original_error = error
        raise
    finally:
        _clean_up(cluster, original_error)


@pytest.fixture
def database(postgres_cluster: DockerPostgres) -> Database:
    name = f"ontocore_test_{uuid4().hex}"
    with postgres_cluster.connect(ADMIN_DB, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    return Database(postgres_cluster, name)


@pytest.fixture
def seeded_database(database: Database) -> Database:
    database.psql(MIGRATION.read_text(encoding="utf-8"))
    database.psql(SAMPLE.read_text(encoding="utf-8"))
    return database


@pytest.fixture(scope="session")
def minio_cluster(tmp_path_factory: pytest.TempPathFactory) -> Iterator[DockerMinio]:
    if os.environ.get("ONTOCORE_RUN_PG_TESTS") != "1":
        pytest.skip("Set ONTOCORE_RUN_PG_TESTS=1 to start isolated Docker services")

    context = _local_docker_context()
    config_directory = tmp_path_factory.mktemp("ontocore-minio-config")
    env_file = config_directory / "empty.env"
    env_file.write_text("", encoding="utf-8")
    password_file = config_directory / "minio-password"
    password = token_urlsafe(24)
    with os.fdopen(os.open(password_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
        handle.write(password)
    cluster = DockerMinio(
        context, f"ontocore-miniotest-{uuid4().hex}", env_file, password_file, "ontocoretest", password,
    )
    original_error: BaseException | None = None
    try:
        cluster.start()
        yield cluster
    except BaseException as error:
        original_error = error
        raise
    finally:
        try:
            cluster.compose("down", "--volumes")
        except (OSError, RuntimeError, subprocess.SubprocessError) as cleanup_error:
            reason = f"Could not clean up isolated MinIO project {cluster.project}: {cleanup_error}"
            if original_error is None:
                raise RuntimeError(reason) from cleanup_error
            original_error.add_note(reason)
        finally:
            cluster.password_file.unlink(missing_ok=True)
