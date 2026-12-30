"""Immutable artifact store. Production uses explicit MinIO settings; tests inject a store."""

from __future__ import annotations

import io
import os
from typing import Protocol

from app.model.draft_changes import GovernanceProblem
from app.release.compiler import sha256_bytes


class ArtifactStore(Protocol):
    def put_if_absent(self, key: str, payload: bytes) -> str: ...
    def get(self, key: str) -> bytes: ...


class MemoryStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.fail_prefixes: tuple[str, ...] = ()

    def put_if_absent(self, key: str, payload: bytes) -> str:
        if any(key.startswith(prefix) for prefix in self.fail_prefixes):
            raise GovernanceProblem("publish_blocked", "制品写入失败")
        existing = self.objects.get(key)
        if existing is not None and existing != payload:
            raise GovernanceProblem("publish_blocked", "不可覆盖已写入的制品")
        self.objects[key] = payload
        return sha256_bytes(payload)

    def get(self, key: str) -> bytes:
        payload = self.objects.get(key)
        if payload is None:
            raise GovernanceProblem("publish_blocked", "制品缺失，拒绝加载")
        return payload


class MinioStore:
    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str) -> None:
        from minio import Minio

        host = endpoint.replace("http://", "").replace("https://", "")
        self.bucket = bucket
        self.client = Minio(host, access_key=access_key, secret_key=secret_key, secure=endpoint.startswith("https://"))
        if not self.client.bucket_exists(bucket):
            self.client.make_bucket(bucket)

    def put_if_absent(self, key: str, payload: bytes) -> str:
        digest = sha256_bytes(payload)
        try:
            current = self.get(key)
        except GovernanceProblem:
            current = None
        if current is not None:
            if current != payload:
                raise GovernanceProblem("publish_blocked", "不可覆盖已写入的制品")
            return digest
        self.client.put_object(self.bucket, key, io.BytesIO(payload), length=len(payload))
        stored = self.get(key)
        if stored != payload:
            raise GovernanceProblem("publish_blocked", "制品回读与上传字节不一致")
        return digest

    def get(self, key: str) -> bytes:
        try:
            response = self.client.get_object(self.bucket, key)
        except Exception as exc:
            raise GovernanceProblem("publish_blocked", "制品缺失，拒绝加载") from exc
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()


def store_from_env() -> ArtifactStore:
    endpoint = os.environ.get("ONTOCORE_MINIO_ENDPOINT")
    access = os.environ.get("ONTOCORE_MINIO_ACCESS_KEY")
    secret = os.environ.get("ONTOCORE_MINIO_SECRET_KEY")
    bucket = os.environ.get("ONTOCORE_MINIO_BUCKET") or "ontocore-releases"
    if not endpoint or not access or not secret:
        raise GovernanceProblem("dependency_unavailable", "尚未配置制品存储")
    return MinioStore(endpoint, access, secret, bucket)
