"""Retraining/eval dataset builder.

Assembles labeled examples from reviewed documents: the raw bytes plus the *verified*
field values (the extraction record after any reviewer corrections). Corrected fields
are ground truth by definition; approved-as-is fields are ground truth because a human
signed off on them. These examples are what a real retraining step would learn from and
what the shadow evaluation scores against.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.feedback.evaluation import LabeledExample
from app.models import Correction, Document, DocumentStatus, ExtractionRecord
from app.storage.blob import BlobStore


class DatasetBuilder:
    def __init__(self, session: Session, blob_store: BlobStore) -> None:
        self._session = session
        self._blobs = blob_store

    def correction_count(self, doc_type: str) -> int:
        stmt = (
            select(Correction)
            .join(Document, Document.document_id == Correction.document_id)
            .where(Document.doc_type == doc_type)
        )
        return len(list(self._session.scalars(stmt)))

    def build(self, doc_type: str) -> list[LabeledExample]:
        """Labeled examples from accepted documents of this doc type.

        ``approved`` (just reviewed) and ``integrated`` (reviewed then written downstream)
        are both accepted terminal states holding verified field values. Excluding
        un-reviewed straight-through documents from the training signal is a refinement
        tied to blind-audit sampling (deferred)."""
        stmt = select(Document).where(
            Document.doc_type == doc_type,
            Document.status.in_([DocumentStatus.APPROVED, DocumentStatus.INTEGRATED]),
        )
        examples: list[LabeledExample] = []
        for document in self._session.scalars(stmt):
            extraction = self._session.scalars(
                select(ExtractionRecord)
                .where(ExtractionRecord.document_id == document.document_id)
                .order_by(ExtractionRecord.revision.desc())
            ).first()
            if extraction is None or not extraction.fields:
                continue
            ground_truth = {
                name: f["value"]
                for name, f in extraction.fields.items()
                if isinstance(f, dict) and f.get("value") is not None
            }
            if not ground_truth:
                continue
            try:
                content = self._blobs.get(f"{document.tenant_id}/{document.document_id}/raw")
            except FileNotFoundError:
                continue
            examples.append(
                LabeledExample(
                    doc_type=doc_type,
                    content=content,
                    ground_truth=ground_truth,
                    filename=document.filename,
                    content_type=document.content_type,
                )
            )
        return examples
