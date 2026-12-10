# SPDX-License-Identifier: Apache-2.0
"""The README says a scanned PDF is flagged and left unread. This pins that.

Runs the upload pipeline itself (``_process_document_pipeline``) on a PDF with
no text layer and checks what it stores: a plain reason, a review flag, the
lowest score, no model call and no invented vendor. The reason must reach the
document list and the document agent's status answer too. Then the synthetic
sample invoice, which has a text layer, with an LLM call that fails: the
raw-text preview is not a found field, so it is flagged too.
No key or network needed.
"""

import asyncio
from pathlib import Path

import pdfplumber

from src.api.routers import document

NO_TEXT_REASON = (
    "No text layer: this looks like a scanned or image-only PDF. "
    "This app reads text-based PDFs only; it has no OCR."
)
SAMPLE = (
    Path(__file__).resolve().parent.parent
    / "data/sample/test_documents/SYNTHETIC_invoice_text_layer.pdf"
)


def one_page_pdf(text: bytes = b"") -> bytes:
    """One page. With no text it is a valid PDF with nothing for a text extractor to find."""
    stream = b"BT /F1 12 Tf 72 720 Td (%s) Tj ET" % text if text else b""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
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


def test_pdf_with_no_text_or_no_fields_is_flagged(tmp_path, monkeypatch):
    path = tmp_path / "no_text_layer.pdf"  # one blank page
    path.write_bytes(one_page_pdf())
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
    assert results["validation"] == {"decision": "REVIEW_REQUIRED", "overall_score": 1.0}
    assert results["routing"]["routing_action"] == "flag_review"
    assert results["routing"]["human_review_required"] is True
    # A bare REVIEW 1.0 does not say why. The reason is stored, listed and told.
    assert results["routing"]["routing_reason"] == NO_TEXT_REASON
    assert fields["note"] == NO_TEXT_REASON
    listed = asyncio.run(document.list_documents(status=None, limit=100, tools=tools))
    assert listed["documents"][0]["routing_reason"] == NO_TEXT_REASON
    from src.api.agents.document.mcp_document_agent import MCPDocumentExtractionAgent

    doc_id = "0b6f3c2e-1d4a-4c8e-9f00-5a7d2e1b9c41"
    tools.document_statuses[doc_id] = doc
    agent = MCPDocumentExtractionAgent()
    # A question that names the document reaches its stored record, not a canned answer.
    asked = f"Why was document {doc_id} flagged for review?"
    assert asyncio.run(agent._classify_document_intent(asked)) == "document_status"
    told = asyncio.run(agent._handle_document_status(asked, None))
    assert told.data["reason"] == NO_TEXT_REASON
    assert told.natural_language.endswith(NO_TEXT_REASON)
    del tools.document_statuses[doc_id]

    # The synthetic sample has a text layer. With the LLM call failing, the pipeline
    # keeps a raw-text preview as "summary". That preview is not a found field, so
    # the document is flagged, not approved.
    with pdfplumber.open(SAMPLE) as pdf:
        assert pdf.pages[0].extract_text().startswith("SYNTHETIC SAMPLE - NOT A REAL INVOICE")
    tools.document_statuses["doc-1"] = {"stages": []}
    asyncio.run(document._process_document_pipeline("doc-1", str(SAMPLE), "invoice", "tester", {}))

    assert model_calls == [1]
    results = tools.document_statuses["doc-1"]["processing_results"]
    fields = results["llm_processing"]["structured_data"]
    assert set(fields) == {"document_type", "summary", "note"}
    assert fields["summary"].startswith("SYNTHETIC SAMPLE")
    assert results["validation"] == {"decision": "REVIEW_REQUIRED", "overall_score": 2.5}
    assert results["routing"]["human_review_required"] is True
    assert results["routing"]["routing_reason"] == "Text read, but no fields could be identified"

    # Placeholder results must say so, or the page shows their made-up reason as real.
    from src.api.agents.document.action_tools import DocumentActionTools

    real_tools = DocumentActionTools()
    real_tools.use_database = False
    real_tools.document_statuses = {"doc-1": {"stages": []}}

    async def placeholder(document_id):
        return real_tools._create_mock_data_response("document_not_found")

    monkeypatch.setattr(real_tools, "_get_extraction_data", placeholder)
    assert asyncio.run(real_tools.extract_document_data("doc-1"))["is_mock"] is True
