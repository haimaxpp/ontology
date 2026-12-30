import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import TupleRow


KERNEL_ROOT = Path(__file__).resolve().parents[2]
MIGRATION = KERNEL_ROOT / "migrations" / "001_draft_model.sql"
SAMPLE = KERNEL_ROOT / "tests" / "integration" / "fixtures" / "draft_sample.sql"
TEST_USER = "ontocore_test"
ADMIN_DB = "ontocore_test"


@dataclass(frozen=True, slots=True)
class DockerPostgres:
    context: str
    project: str
    env_file: Path
    password_file: Path
    password: str = field(repr=False)

    def compose(
        self, *args: str, input_text: str | None = None, check: bool = True
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [
                "docker", "--context", self.context, "compose",
                "--project-name", self.project,
                "--env-file", str(self.env_file),
                "--file", str(KERNEL_ROOT / "compose.pg-test.yml"),
                *args,
            ],
            input=input_text,
            capture_output=True,
            encoding="utf-8",
            timeout=150,
            env={
                **os.environ,
                "COMPOSE_DISABLE_ENV_FILE": "1",
                "ONTOCORE_PG_TEST_PASSWORD_FILE": str(self.password_file),
            },
            check=False,
        )
        if result.returncode and check:
            output = (result.stdout + result.stderr).replace(self.password, "[redacted]")
            raise RuntimeError(f"Test Docker Compose failed ({result.returncode}):\n{output}")
        return result

    def start(self) -> None:
        self.compose("up", "-d", "--wait", "--wait-timeout", "90", "--pull", "never")

    def connect(self, name: str, *, autocommit: bool = False) -> psycopg.Connection[TupleRow]:
        endpoint = self.compose("port", "postgres", "5432").stdout.strip()
        host, delimiter, port = endpoint.rpartition(":")
        if not delimiter or host != "127.0.0.1" or not port.isdecimal():
            raise RuntimeError("The test database is not mapped to a loopback port")
        with pytest.MonkeyPatch.context() as env:
            for key in tuple(os.environ):
                if key.startswith("PG"):
                    env.delenv(key)
            return psycopg.connect(
                host=host, hostaddr=host, port=int(port), dbname=name, user=TEST_USER,
                password=self.password, connect_timeout=5, autocommit=autocommit,
                sslmode="disable", gssencmode="disable",
            )


@dataclass(frozen=True, slots=True)
class Database:
    cluster: DockerPostgres
    name: str

    def connect(self) -> psycopg.Connection[TupleRow]:
        return self.cluster.connect(self.name)

    def psql(self, script: str, *, check: bool = True) -> subprocess.CompletedProcess[str]:
        return self.cluster.compose(
            "exec", "-T", "postgres", "psql", "-X", "--set", "ON_ERROR_STOP=1",
            "--set", "VERBOSITY=verbose", "--username", TEST_USER, "--dbname", self.name, "--file", "-",
            input_text=script, check=check,
        )
