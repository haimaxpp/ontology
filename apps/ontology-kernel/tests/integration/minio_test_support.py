"""Isolated Chainguard MinIO for P1-07 artifact tests."""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from .pg_test_support import KERNEL_ROOT


@dataclass(frozen=True, slots=True)
class DockerMinio:
    context: str
    project: str
    env_file: Path
    password_file: Path
    user: str
    password: str = field(repr=False)

    def compose(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [
                "docker", "--context", self.context, "compose",
                "--project-name", self.project,
                "--env-file", str(self.env_file),
                "--file", str(KERNEL_ROOT / "compose.minio-test.yml"),
                *args,
            ],
            capture_output=True,
            encoding="utf-8",
            timeout=150,
            env={
                **os.environ,
                "COMPOSE_DISABLE_ENV_FILE": "1",
                "ONTOCORE_MINIO_TEST_USER": self.user,
                "ONTOCORE_MINIO_TEST_PASSWORD_FILE": str(self.password_file),
            },
            check=False,
        )
        if result.returncode and check:
            output = (result.stdout + result.stderr).replace(self.password, "[redacted]")
            raise RuntimeError(f"Test MinIO Compose failed ({result.returncode}):\n{output}")
        return result

    def start(self) -> None:
        self.compose("up", "-d", "--pull", "never")
        endpoint = self.endpoint()
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                with urlopen(f"{endpoint}/minio/health/live", timeout=2) as response:
                    if response.status == 200:
                        return
            except (URLError, TimeoutError, OSError):
                time.sleep(1)
        raise RuntimeError("Isolated MinIO did not become ready")

    def endpoint(self) -> str:
        mapped = self.compose("port", "minio", "9000").stdout.strip()
        host, delimiter, port = mapped.rpartition(":")
        if not delimiter or host != "127.0.0.1" or not port.isdecimal():
            raise RuntimeError("The test MinIO is not mapped to a loopback port")
        return f"http://{host}:{port}"
