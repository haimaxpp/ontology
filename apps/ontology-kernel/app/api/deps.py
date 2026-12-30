"""Fail-closed connection providers for identity and draft governance."""

import os

import psycopg
from psycopg.rows import tuple_row

from app.governance import ConnectionFactory
from app.model.draft_changes import GovernanceProblem
from app.projections.embedder import Embedder, embedder_from_env
from app.release.store import ArtifactStore, store_from_env


def _missing_governance_connection():
    raise GovernanceProblem("dependency_unavailable", "尚未配置治理草稿存储")


def _missing_identity_connection():
    raise GovernanceProblem("dependency_unavailable", "尚未配置本地身份存储")


def _database_url() -> str | None:
    # Tests stay fail-closed unless an explicit local URL is provided.
    # Do not read project .env from this module.
    return os.environ.get("ONTOCORE_DATABASE_URL") or None


def _connect():
    url = _database_url()
    if not url:
        raise GovernanceProblem("dependency_unavailable", "尚未配置治理草稿存储")
    return psycopg.connect(url, row_factory=tuple_row)


def get_governance_connection() -> ConnectionFactory:
    """The provider must return a factory for fresh, idle, request-owned connections."""
    return _connect if _database_url() else _missing_governance_connection


def get_identity_connection() -> ConnectionFactory:
    return _connect if _database_url() else _missing_identity_connection


def get_artifact_store() -> ArtifactStore:
    return store_from_env()


def get_embedder() -> Embedder:
    return embedder_from_env()
