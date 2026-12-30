"""Read the current LinkType revision from a caller-selected PostgreSQL draft."""

from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.model.link_changes import Cardinality, DraftLinkHead


SELECT_LINK_HEAD = """
SELECT d.id, p.package_key, d.etag, d.status, e.id, r.id, l.cardinality
FROM draft AS d
JOIN package AS p ON p.id = d.package_id
JOIN draft_element AS h ON h.draft_id = d.id
JOIN element AS e ON e.id = h.element_id AND e.package_id = d.package_id
JOIN element_revision AS r ON (r.draft_id, r.element_id, r.id) = (h.draft_id, h.element_id, h.revision_id)
JOIN link_type AS l ON l.revision_id = r.id
WHERE d.id = %s AND h.element_id = %s AND e.kind = 'link_type'
  AND r.deleted_at IS NULL AND p.deleted_at IS NULL
"""


def load_draft_link_head(
    connection: Connection[TupleRow], draft_id: UUID, element_id: UUID
) -> DraftLinkHead | None:
    """Read one owned, live head; the caller authorizes the draft and controls the transaction."""
    row = connection.execute(SELECT_LINK_HEAD, (draft_id, element_id)).fetchone()
    if row is None:
        return None

    selected_draft, package_key, etag, status, link_id, revision_id, cardinality = row
    return DraftLinkHead(
        draft_id=selected_draft,
        draft_package_key=package_key,
        draft_etag=etag,
        draft_status=status,
        owner_package_key=package_key,
        element_id=link_id,
        revision_id=revision_id,
        cardinality=Cardinality(cardinality),
    )
