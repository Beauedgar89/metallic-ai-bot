# Metallic AI Assistant - Runtime Flow

This document explains how the app works end-to-end, starting when a user opens the UI and submits a prompt, then tracing routing, parameter extraction, dispatcher execution, and response rendering.

## 0. Quick Flow Map

1. User submits a prompt in Dash chat UI (`show_thinking`).
2. User turn is saved to `data/chat_history.json`; temporary "Thinking..." bubble appears.
3. `get_llm_response` starts and first checks pending interactive flows:
    - add-record continuation
    - doc-download selection
    - export format selection
4. If no pending flow handles the message, router classifies the request bucket.
5. Bucket-specific extractor runs (`extract_params` or `extract_pg_params`) when needed.
6. Dispatcher executes one of these paths:
    - DataFrame path (`STANDARD_REPORT`, `DATA_LOOKUP`, `CUSTOM_CHART`)
    - SQL path (`SHIFT_*`, maintenance, downtime, scrap, fault, CQ20, rubber)
    - Document path (`DOC_LOOKUP`, `DOC_DOWNLOAD`)
    - Memory path (`MEMORY_WRITE`)
    - Export path (`EXPORT_REQUEST`)
    - Guided parts entry (`ADD_RECORD`)
7. Dispatcher returns text and optional figure or file bytes.
8. Assistant response is saved to chat history and rendered in the UI.
9. If file bytes are present, Dash triggers immediate download.
10. In parallel with chat usage, a background thread refreshes cached datasets every 15 minutes.

## 1. Startup Flow

When you run `python app.py`, this sequence runs:

1. `app.py` configures logging.
2. Dataiku connection smoke test runs via `core.llm_client.test_connection()`.
3. Memory and document index caches are invalidated.
4. A background thread starts and refreshes cached datasets every 15 minutes.
5. Dash UI is built and served.

Note: chat history is persisted during runtime, but this version initializes
the in-memory chat UI state empty on startup (no automatic replay from disk).

Key modules involved:

- `app.py`
- `core/llm_client.py`
- `core/memory_store.py`
- `core/doc_store.py`
- `mcal/data_loader.py`

## 2. Data Refresh (No App Restart)

A daemon thread in `app.py` runs `_run_data_refresh_loop()`:

1. Calls `mcal.data_loader.invalidate_cache()`.
2. Calls `mcal.data_loader.get_data()` to reload `df_series` and `df_roll`.
3. Waits 15 minutes and repeats.

This keeps data current while preserving active chat sessions and UI state.

## 3. Chat Persistence and Coherence

Conversation persistence is split into two layers:

1. Full chat transcript persistence:

- Saved to `data/chat_history.json`.
- Uses `core.memory_store.save_chat_history()` after user and assistant turns.
- Not currently auto-hydrated into the UI at startup.

1. Structured long-term notes (memory actions):

- Stored in `data/bot_memory.json`.
- Managed by `mcal/dispatchers/memory_dispatch.py`.
- Used in prompt context through `mcal/bot_context.build_system_context()`.

Prompt coherence is built from:

- Current full conversation (`format_memory(memory)`).
- Persistent user notes (`build_memory_context_str()`).
- Document index context (`build_doc_keyword_context(...)`).

## 4. Main User Prompt Pipeline

When user clicks **Send** (or presses Enter), `app.py` runs two callbacks in sequence.

### Stage A: `show_thinking(...)`

1. Validates non-empty user input.
2. Handles reset keywords (`reset`, `clear`, etc.) by clearing chart/chat working memory.
3. Appends user message to in-memory chat list.
4. Persists chat to disk.
5. Adds a temporary "Thinking..." bubble.
6. Stores the text in `pending-question`.

### Stage B: `get_llm_response(...)`

1. Reads `pending-question`.
2. Removes "Thinking..." bubble.
3. Handles pending export/doc-download confirmations first (if any).
4. Routes question to a bucket using `mcal.router.route_question(...)`.
5. Extracts parameters using:

- `extract_params(...)` for `STANDARD_REPORT`
- `extract_pg_params(...)` for SQL-based buckets

1. Calls the selected dispatcher.
2. Gets `(figure, ai_response)` (or related variant).
3. Appends assistant response to chat memory.
4. Persists full chat history.
5. Returns updated chat bubble and optional chart/download.

## 5. Routing Layer

Routing is LLM-based classification in `mcal/router.py` using prompt rules from `mcal/prompts/router_prompt.py`.

`route_question(...)` returns one bucket from:

- `STANDARD_REPORT`
- `CUSTOM_CHART`
- `DATA_LOOKUP`
- `SHIFT_LOOKUP`
- `SHIFT_SUMMARY`
- `MAINTENANCE_LOOKUP`
- `DOWNTIME_LOOKUP`
- `SCRAP_LOOKUP`
- `FAULT_LOOKUP`
- `CQ20_DETAIL`
- `RUBBER_LOOKUP`
- `DOC_LOOKUP`
- `DOC_DOWNLOAD`
- `ADD_RECORD`
- `MEMORY_WRITE`
- `EXPORT_REQUEST`
- `CLARIFY`

If routing fails or returns invalid output, it falls back to `CLARIFY`.

## 6. Parameter Extraction and Validation

### `extract_params(...)`

Used for `STANDARD_REPORT` and validates report filters like:

- years, months, crews, families
- CQ codes
- series ID

### `extract_pg_params(...)`

Used for SQL-style buckets and validates:

- series and series list
- date range
- roll, crew, group
- location, wo type, dtcode, shift type
- broad/ambiguous flags

Validation utilities come from `core/sql_utils.py`:

- regex checks (`validate`)
- numeric range checks (`validate_int`)
- SQL quoting helper (`safe_quote`)

## 7. Dispatcher Map (Routes -> Execution)

### Dataframe-driven dispatchers

1. `STANDARD_REPORT` -> `mcal/dispatchers/standard_report.py`

- Uses cached `df_series`, `df_roll` via `get_data()`.
- Produces predefined CQ report visuals and summary text.

1. `DATA_LOOKUP` -> `mcal/dispatchers/data_lookup.py`

- LLM generates pandas code.
- Code is executed in `mcal/sandbox.py`.
- Returns factual answer text.

1. `CUSTOM_CHART` -> `mcal/dispatchers/custom_chart.py`

- LLM generates pandas/plotly code.
- Sandbox execution returns `FIGURE`.
- Supports chart refinement using previous `chart_code` context.

### SQL-backed dispatchers

SQL calls use `core.sql_utils.pg_query(...)`.

- In DSS: `dataiku.SQLExecutor2(...).query_to_df(...)`
- Remote: `project.client.sql_query(...)` streamed to DataFrame

Buckets:

1. `SHIFT_LOOKUP` -> `shift_lookup.py`

1. `SHIFT_SUMMARY` -> `shift_summary.py`

- Runs multiple queries in parallel and combines with cached dataset context.

1. `MAINTENANCE_LOOKUP` -> `maintenance.py`
2. `DOWNTIME_LOOKUP` -> `downtime_lookup.py`
3. `SCRAP_LOOKUP` -> `scrap_lookup.py`
4. `FAULT_LOOKUP` -> `fault_lookup.py`
5. `CQ20_DETAIL` -> `cq20_detail.py`
6. `RUBBER_LOOKUP` -> `rubber_lookup.py`

### Memory and document dispatchers

1. `MEMORY_WRITE` -> `memory_dispatch.py`

- Parses memory intent (`ADD`, `LIST`, `DELETE`, `CLEAR`).
- Reads/writes persistent notes in `bot_memory.json`.

1. `DOC_LOOKUP` -> `doc_dispatch.py`

- Selects relevant documents from index.
- Retrieves sections/text.
- Uses LLM to answer from document context.
- For tabular uploads (`xlsx`/`xls`/`csv`), can route to DataFrame lookup codegen.

1. `DOC_DOWNLOAD` -> `doc_dispatch.py`

- Resolves best-matching document.
- Returns bytes for download or asks user to choose.

1. `EXPORT_REQUEST` -> `export_dispatch.py`

- Selects recent assistant content.
- Detects output format or asks user.
- Generates file via `core/export_utils.py` (`pdf`, `docx`, `txt`).

1. `ADD_RECORD` -> `add_record.py`

- Starts a guided, field-by-field flow for parts inventory entries.
- Reuses pending state until user confirms or cancels.
- On confirm, appends to the parts inventory workbook and refreshes tabular cache.

### Clarify fallback

`CLARIFY` in `app.py`:

- Uses `build_prompt(...)` + general LLM call.
- Asks user for missing scope when question is too vague.

## 8. Document Upload and Indexing Flow

Document upload is callback-driven in `app.py`:

1. User uploads file (`dcc.Upload`).
2. App opens metadata modal (uploader, folder, subfolder, description).
3. `handle_upload_confirm(...)`:

- Extracts text via `core/doc_store.extract_text(...)`.
- Saves raw file and extracted text.
- For tabular files, loads sheets, optionally merges same-schema sheets,
  enforces row limits, and stores JSON data snapshots for lookup.
- Deduplicates prior versions with copy-suffix normalization (e.g., `file (1).xlsx`).
- Adds initial document index entry.
- Sends upload notification email.
- Pushes indexing payload to `pending-doc-index`.

1. `run_doc_indexing(...)`:

- Chunks document.
- Generates section keywords/summaries and document overview.
- Updates index.
- Writes a `doc` memory entry.
- Adds final "indexed and ready" chat response.

## 9. Export and Download Side Flow

`get_llm_response(...)` always checks pending actions first.
The `pending-export` store is currently used as a shared pending-state channel
for three interactive flows:

1. Add-record continuation (`type = add_record`)

- Captures field answers one step at a time.
- Supports revise/confirm/cancel semantics.

1. Pending doc download selection (`type = doc_download`)

- Parses user number selection.
- Reads file bytes and triggers download.

1. Pending export format selection

- Parses PDF/Word/Text.
- Generates file with `resolve_export(...)`.
- Triggers download.

Only after pending actions are resolved does normal bucket routing proceed.

## 10. End-to-End Example

User asks: "Give me a summary of last night's E shift"

1. `show_thinking(...)` stores user turn, persists chat, shows thinking bubble.
2. `get_llm_response(...)` routes to `SHIFT_SUMMARY`.
3. `extract_pg_params(...)` resolves date/shift fields and validates them.
4. `dispatch_shift_summary(...)`:

- Computes shift window.
- Runs parallel SQL queries (crew, downtime, work orders, scrap).
- Pulls `df_series/df_roll` from cache.
- Builds consolidated context.
- Calls LLM for structured summary.

1. Callback returns assistant message bubble.
2. Assistant message is persisted to chat history.

## 10A. Sequence Diagram (Mermaid)

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant UI as Dash UI (app.py)
    participant R as Router (mcal/router.py)
    participant E as Extractors (extract_params / extract_pg_params)
    participant D as Dispatcher (bucket-specific)
    participant DS as Data Sources (Dataiku datasets / SQL / docs)
    participant L as LLM Client (core/llm_client.py)
    participant M as Memory Store (core/memory_store.py)
    participant X as Export/Download
    participant AR as Add-Record Flow

    U->>UI: Open app and send prompt
    UI->>UI: show_thinking() adds user bubble + Thinking...
    UI->>M: save_chat_history(user turn)

    UI->>R: route_question(user_input, memory)
    R->>L: llm_complete(... purpose=router)
    L-->>R: bucket name
    R-->>UI: selected bucket

    alt Pending interactive flow exists
        opt Add record in progress
            UI->>AR: handle_add_record_response(user reply)
            AR-->>UI: next field or confirm/cancel result
        end
        UI->>X: resolve pending format/doc number
        X-->>UI: file bytes + message
        UI->>M: save_chat_history(assistant turn)
        UI-->>U: download + response
    else Normal routed request
        UI->>E: extract_params or extract_pg_params
        E->>L: llm_complete(... purpose=extract_*)
        L-->>E: JSON params
        E-->>UI: validated params

        UI->>D: call bucket dispatcher

        alt Dataframe path (STANDARD_REPORT / DATA_LOOKUP / CUSTOM_CHART)
            D->>DS: get_data() from data_loader cache
            DS-->>D: df_series / df_roll / maps
            opt codegen buckets
                D->>L: llm_complete(... purpose=*codegen)
                L-->>D: pandas/plotly code
            end
        else SQL path (SHIFT, MAINTENANCE, DOWNTIME, SCRAP, FAULT, CQ20, RUBBER)
            D->>DS: pg_query(sql, PG_CONNECTION)
            DS-->>D: DataFrame results
            D->>L: llm_complete(... purpose=*summary)
            L-->>D: summarized response
        else Document path (DOC_LOOKUP / DOC_DOWNLOAD)
            D->>DS: load_doc_index / load_doc_text / load_doc_file
            DS-->>D: indexed docs or file bytes
            opt DOC_LOOKUP answer synthesis
                D->>L: llm_complete(... purpose=doc_*)
                L-->>D: grounded document answer
            end
        else Memory path (MEMORY_WRITE)
            D->>L: llm_complete(... purpose=memory_action_parse)
            L-->>D: ADD/LIST/DELETE/CLEAR action
            D->>M: load/save note memory
            M-->>D: updated notes
        end

        D-->>UI: figure and/or response text
        UI->>M: save_chat_history(assistant turn)
        UI-->>U: assistant bubble (+ optional chart/download)
    end
```

## 11. Failure and Fallback Behavior

1. Router failure -> `CLARIFY` bucket.
2. Parameter parse failure -> route-specific clarification message.
3. SQL/data/LLM failure in dispatcher -> user-friendly fallback text.
4. File export/download errors -> clear message with no crash.
5. Data refresh thread errors are logged but do not stop the app.

## 12. High-Level Architecture Summary

- UI orchestration: `app.py`
- LLM gateway and model routing: `core/llm_client.py`
- Routing + parameter extraction: `mcal/router.py`
- Dataset cache and prep: `mcal/data_loader.py`
- SQL execution + validation: `core/sql_utils.py`
- Dispatcher business logic: `mcal/dispatchers/*.py`
- Document storage/indexing: `core/doc_store.py`
- Persistent memory/chat: `core/memory_store.py`
- Export generation: `core/export_utils.py`
