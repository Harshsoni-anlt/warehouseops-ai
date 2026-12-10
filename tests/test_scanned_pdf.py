# SPDX-License-Identifier: Apache-2.0
"""The README says a scanned PDF is flagged and left unread. This pins that.

Runs the upload pipeline itself (``_process_document_pipeline``) on a PDF with
no text layer and checks what it stores: a note, a review flag, the lowest
score, no model call and no invented vendor. No key or network needed.
"""

import asyncio

from src.api.routers import document


def blank_pdf() -> bytes:
    """One empty page: a valid PDF with nothing for a text extractor to find."""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref = len(out)
    out += b"xref\n0 4\n0000000000 65535 f \n"
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref
    return out


class StubTools:
    """Just what the pipeline touches, so no database or status file is used."""

    use_database = False

    def __init__(self):
        self.document_statuses = {"doc-1": {"stages": []}}

    def _save_status_data(self):
        pass

    def _check_document_exists(self, document_id):
        return document_id in self.document_statuses, self.document_statuses.get(document_id)


def test_pdf_with_no_text_is_flagged_and_left_unread(tmp_path, monkeypatch):
    path = tmp_path / "scanned_invoice.pdf"
    path.write_bytes(blank_pdf())
    tools = StubTools()

    async def get_tools():
        return tools

    model_calls = []

    async def get_model():  # the pipeline swallows errors here, so count instead of raising
        model_calls.append(1)
        raise RuntimeError("no model in this test")

    monkeypatch.setattr(document, "get_document_tools", get_tools)
    monkeypatch.setattr("src.api.services.llm.nim_client.get_nim_client", get_model)

    asyncio.run(document._process_document_pipeline("doc-1", str(path), "invoice", "tester", {}))

    assert not model_calls, "a PDF with no text must not reach the model"
    doc = tools.document_statuses["doc-1"]
    assert doc["status"] == document.ProcessingStage.COMPLETED
    results = doc["processing_results"]
    assert results["preprocessing"] == {"pages": 1, "pages_read": 1, "chars": 0}
    assert results["ocr"]["text"] == ""
    fields = results["llm_processing"]["structured_data"]
    assert set(fields) == {"document_type", "note"}, "nothing but the type and the note, so no vendor"
    assert fields["note"].startswith("No selectable text found")
    assert results["validation"] == {"decision": "REVIEW_REQUIRED", "overall_score": 1.0}
    assert results["routing"]["routing_action"] == "flag_review"
    assert results["routing"]["human_review_required"] is True
    assert results["routing"]["routing_reason"] == "No text could be read from the file"
