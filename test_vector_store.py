import os
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from core.vector_store import DocumentRAGAdapter
from mcal.dispatchers.doc_dispatch import dispatch_table_lookup
from mcal.dispatchers.memory_dispatch import _resolve_document_delete_target


def main() -> None:
    adapter = DocumentRAGAdapter(collection_name="smoke_test_docs")
    sample_text = (
        "This is a sample maintenance document about scrap handling, downtime events, "
        "and preventive maintenance. The process uses a parts inventory and requires "
        "inspection before reporting an issue."
    )
    meta = {
        "doc_id": "smoke-test-doc",
        "filename": "smoke_test.txt",
        "file_path": "Maintenance/Notes/smoke_test.txt",
        "text_path": "Maintenance/Notes/smoke_test_extracted.txt",
        "folder": "Maintenance",
        "subfolder": "Notes",
        "uploaded_by": "tester",
        "description": "smoke test document",
    }

    ok = adapter.ingest_document(meta, sample_text)
    print(f"ingest_ok={ok}")
    hits = adapter.search("what are the maintenance steps for downtime reporting", k=3)
    print(f"hits={len(hits)}")
    for hit in hits[:2]:
        print(hit.get("metadata", {}).get("filename"), "->", hit.get("text", "")[:150])


def test_dispatch_table_lookup_handles_parts_inventory_column_names() -> None:
    entry = {
        "filename": "parts_inventory_template.xlsx",
        "folder": "Maintenance",
        "subfolder": "Notes",
        "description": "Parts description with location",
        "sheet_meta": [{
            "name": "Parts Inventory",
            "rows": 1,
            "cols": 10,
            "columns": [
                "Machine *",
                "Machine Part",
                "Part",
                "PDR Number",
                "Part Number",
                "Manufacturer",
                "Model",
                "Name / Description",
                "J-Store Location",
                "General Location",
            ],
            "merged": False,
        }],
    }
    sheets = {
        "Parts Inventory": pd.DataFrame([
            {
                "Machine *": "Creel 1",
                "Machine Part": "Drive Motor - Position 3",
                "Part": "Drive Belt",
                "PDR Number": "PDR-00187",
                "Part Number": "BLT-VX55-200",
                "Manufacturer": "SEW Eurodrive",
                "Model": "CFM71",
                "Name / Description": "V-belt for creel position 3 drive motor, 200mm circumference",
                "J-Store Location": "C1-07",
                "General Location": "Maintenance Parts Cabinet, Building 20",
            }
        ])
    }

    with patch("mcal.dispatchers.doc_dispatch.load_doc_dataframe", return_value=sheets):
        _, response = dispatch_table_lookup("Where is the drive belt in Creel 1?", entry)

    assert "C1-07" in response
    assert "Maintenance Parts Cabinet" in response


def test_delete_document_chunks_removes_matching_vector_entries() -> None:
    adapter = DocumentRAGAdapter(collection_name="delete_doc_test")
    filename = "delete_me_test.txt"
    meta = {
        "doc_id": "delete-me-test",
        "filename": filename,
        "file_path": f"Maintenance/Notes/{filename}",
        "text_path": f"Maintenance/Notes/{filename}.txt",
        "folder": "Maintenance",
        "subfolder": "Notes",
        "uploaded_by": "tester",
        "description": "temporary delete test",
    }
    text = (
        "This document is a maintenance checklist for shutdown and inspection. "
        "It covers cleaning, oil checks, and reporting defects in the machine line."
    )

    assert adapter.ingest_document(meta, text)
    assert adapter.delete_document_chunks(filename) >= 1

    hits = adapter.search("shutdown and inspection checklist", k=5)
    assert all(hit.get("metadata", {}).get("filename") != filename for hit in hits)


def test_resolve_document_delete_target_handles_recent_upload_variants() -> None:
    entries = [
        {"filename": "older_manual.pdf"},
        {"filename": "new_upload_rev2.docx"},
    ]

    assert _resolve_document_delete_target("delete this file", entries) == "new_upload_rev2.docx"
    assert _resolve_document_delete_target("delete file I just uploaded", entries) == "new_upload_rev2.docx"
    assert _resolve_document_delete_target("delete the file I just uploaded", entries) == "new_upload_rev2.docx"
    assert _resolve_document_delete_target("delete file weekly_report.pdf", entries) == "weekly_report.pdf"
    assert _resolve_document_delete_target("Delete MCAL Driver Post WM_2 (2).docx", []) == "MCAL Driver Post WM_2 (2).docx"


if __name__ == "__main__":
    main()
