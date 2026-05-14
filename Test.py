# test_connection.py
import logging
logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

from core.llm_client import test_connection, llm_complete

# Step 1 — Can we connect at all?
print("\n--- Testing Dataiku connection ---")
ok = test_connection()
print(f"Connection: {'OK' if ok else 'FAILED'}")

if not ok:
    print("Fix the connection before continuing.")
    exit(1)

# Step 2 — Can we actually call an LLM?
print("\n--- Testing LLM call ---")
response = llm_complete(
    prompt="Reply with exactly three words: connection is working",
    purpose="general"
)
print(f"LLM response: {response.strip()}")
print("\nAll good — ready to build.")

# Step 3 — Test memory store
print("\n--- Testing memory store ---")
from core.memory_store import add_note, get_user_notes, delete_notes_matching, invalidate_cache

invalidate_cache()
add_note("Test note from connection test")
notes = get_user_notes()
print(f"Notes after add: {len(notes)}")

removed = delete_notes_matching("Test note from connection test")
print(f"Notes removed: {removed}")
notes = get_user_notes()
print(f"Notes after delete: {len(notes)}")
print("Memory store: OK")

# Step 4 — Test doc store
print("\n--- Testing doc store ---")
from core.doc_store import (
    save_doc_text, load_doc_text, save_doc_index,
    load_doc_index, invalidate_index_cache
)

invalidate_index_cache()

# Write and read back a text file
save_doc_text("test/sample.txt", "This is a test document.")
dummy_entry = {"text_path": "test/sample.txt", "filename": "sample.txt"}
content = load_doc_text(dummy_entry)
print(f"Doc text round-trip: {'OK' if content == 'This is a test document.' else 'FAILED'}")

# Write and read back the index
save_doc_index([{"filename": "test.pdf", "description": "a test"}])
index = load_doc_index()
print(f"Doc index round-trip: {'OK' if len(index) == 1 else 'FAILED'}")

# Clean up test entries
save_doc_index([])
print("Doc store: OK")

# Step 5 — Test export utils
print("\n--- Testing export utils ---")
from core.export_utils import generate_export

test_content = "## Test Report\n\nThis is a **test** export.\n\n- Item one\n- Item two"
test_title   = "Test Export"

for fmt in ("txt", "pdf", "docx"):
    file_bytes, filename = generate_export(test_content, test_title, fmt)
    print(f"{fmt.upper()}: {filename} ({len(file_bytes):,} bytes) — {'OK' if len(file_bytes) > 0 else 'FAILED'}")

print("Export utils: OK")

# Step 6 — Test data loader
print("\n--- Testing data loader ---")
from mcal.data_loader import get_data

df_series, df_roll, column_maps = get_data()

print(f"Series rows:    {len(df_series):,}")
print(f"Roll rows:      {len(df_roll):,}")
print(f"CQ codes found: {len(column_maps['all_cq_codes'])}")
print(f"Sample CQ codes: {column_maps['all_cq_codes'][:5]}")
print(f"_Family column present: {'_Family' in df_series.columns}")
print(f"_Crew column present:   {'_Crew' in df_roll.columns}")
print("Data loader: OK" if len(df_series) > 0 else "Data loader: EMPTY — check dataset names")

# Debug — inspect DSSDataset methods
print("\n--- Inspecting DSSDataset ---")
from core.llm_client import _get_project
project = _get_project()
dataset = project.get_dataset("MCal_Series_CQs_APL")
methods = [m for m in dir(dataset) if not m.startswith('_')]
print("Available methods:")
for m in methods:
    print(f"  {m}")