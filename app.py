"""
app.py
=======
Entry point for the MCal AI Assistant local instance.
Wires all modules together into a running Dash app.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import traceback
from datetime import datetime
from threading import Event, Thread

from dash import Dash, html, dcc, Input, Output, State, no_update, ctx
import dash_bootstrap_components as dbc
import plotly.express as px

from core.llm_client import test_connection, llm_complete
from core.memory_store import (
    invalidate_cache as invalidate_memory,
    load_chat_history,
    save_chat_history,
)
from core.doc_store import (
    invalidate_index_cache, load_doc_index, save_doc_index,
    extract_text, save_doc_file, save_doc_text,
    MAX_TABULAR_ROWS,
)
from core.export_utils import detect_format

from mcal.config import (
    BOT_NAME, FOLDER_STRUCTURE,
    DARK_BG, PANEL_BG, INPUT_BG, BORDER_COL,
    NAVY, YELLOW, GRAY, WHITE,
    CQ_REPORT_URL,
)
from mcal.bot_context import build_prompt
from mcal.router import route_question, extract_params, extract_pg_params
from mcal.data_loader import get_data, invalidate_cache as invalidate_data_cache

from mcal.dispatchers.standard_report import dispatch_standard
from mcal.dispatchers.shift_lookup    import dispatch_shift_lookup
from mcal.dispatchers.shift_summary   import dispatch_shift_summary
from mcal.dispatchers.maintenance     import dispatch_maintenance_lookup
from mcal.dispatchers.downtime_lookup import dispatch_downtime_lookup
from mcal.dispatchers.scrap_lookup    import dispatch_scrap_lookup
from mcal.dispatchers.fault_lookup    import dispatch_fault_lookup
from mcal.dispatchers.cq20_detail     import dispatch_cq20_detail
from mcal.dispatchers.rubber_lookup   import dispatch_rubber_lookup
from mcal.dispatchers.memory_dispatch import dispatch_memory_write
from mcal.dispatchers.doc_dispatch    import dispatch_doc_lookup, dispatch_doc_download
from mcal.dispatchers.add_record      import dispatch_add_record, handle_add_record_response
from mcal.dispatchers.export_dispatch import (
    dispatch_export_request, resolve_export, find_export_candidates,
)
from mcal.dispatchers.data_lookup   import dispatch_data_lookup
from mcal.dispatchers.custom_chart  import dispatch_custom_chart

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
# logging.basicConfig(
#     level=logging.INFO,
#     format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
#     datefmt="%Y-%m-%d %H:%M:%S",
# )

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

formatter = logging.Formatter(
    "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)    

logger = logging.getLogger("app")
logger.setLevel(logging.INFO)
logger.propagate = False

file_handler = RotatingFileHandler(
    LOG_DIR / "app.log", 
    maxBytes=10*1024*1024,
    backupCount=5,
    encoding = "utf-8",
)

file_handler.setFormatter(formatter)
logger.addHandler(file_handler)

_DATA_REFRESH_MINUTES = 15
_refresh_stop_event = Event()
_refresh_thread = None


def _build_chat_history_bubbles(memory: list) -> list:
    bubbles = []
    for msg in memory or []:
        role = msg.get("role")
        content = msg.get("content", "")
        if role == "user":
            bubbles.append(_user_bubble(content))
        elif role == "assistant":
            bubbles.append(_ai_bubble(content))
    return bubbles


def _run_data_refresh_loop() -> None:
    """Refresh cached Dataiku datasets on an interval without restarting the app."""
    while not _refresh_stop_event.is_set():
        try:
            invalidate_data_cache()
            df_series, df_roll, _ = get_data()
            logger.info(
                "Background data refresh complete: %d series, %d rolls",
                len(df_series),
                len(df_roll),
            )
        except Exception as e:
            logger.error("Background data refresh failed: %s", e)

        if _refresh_stop_event.wait(_DATA_REFRESH_MINUTES * 60):
            break


def _start_background_refresh() -> None:
    global _refresh_thread
    if _refresh_thread is not None and _refresh_thread.is_alive():
        return
    _refresh_stop_event.clear()
    _refresh_thread = Thread(target=_run_data_refresh_loop, daemon=True)
    _refresh_thread.start()
    logger.info("Background refresh thread started (%d min interval)", _DATA_REFRESH_MINUTES)

# ---------------------------------------------------------------------------
# Startup checks
# ---------------------------------------------------------------------------
logger.info("Starting MCal AI Assistant...")
if not test_connection():
    logger.error("Dataiku connection failed — check .env settings")

invalidate_memory()
invalidate_index_cache()
logger.info("Memory and doc index reloaded")

_INITIAL_CHAT_MEMORY = []
_INITIAL_CHAT_HISTORY = []

# ---------------------------------------------------------------------------
# App init
# ---------------------------------------------------------------------------
app = Dash(
    __name__,
    external_stylesheets=[dbc.themes.BOOTSTRAP],
    suppress_callback_exceptions=True,
)
app.title = BOT_NAME

app.index_string = '''
<!DOCTYPE html>
<html>
    <head>
        {%metas%}
        <title>{%title%}</title>
        {%favicon%}
        {%css%}
        <style>
            .dash-markdown * { color: #FFFFFF !important; }
        </style>
    </head>
    <body>
        {%app_entry%}
        <footer>
            {%config%}
            {%scripts%}
            {%renderer%}
        </footer>
    </body>
</html>
'''

# ---------------------------------------------------------------------------
# Reusable UI helpers
# ---------------------------------------------------------------------------
def _user_bubble(text: str):
    return html.Div(
        style={"textAlign": "right", "marginBottom": "12px"},
        children=html.Div(
            text,
            style={
                "backgroundColor": NAVY,
                "color": WHITE,
                "padding": "10px 16px",
                "borderRadius": "18px 18px 4px 18px",
                "display": "inline-block",
                "maxWidth": "70%",
                "fontSize": "14px",
                "lineHeight": "1.5",
                "border": f"1px solid {BORDER_COL}",
                "textAlign": "left",
            },
        ),
    )


def _ai_bubble(text: str, figure=None):
    return html.Div(
        style={"marginBottom": "12px"},
        children=[
            html.Div(
                style={"display": "flex", "alignItems": "flex-start", "gap": "10px"},
                children=[
                    html.Div(
                        "AI",
                        style={
                            "width": "32px", "height": "32px",
                            "backgroundColor": YELLOW, "borderRadius": "50%",
                            "display": "flex", "alignItems": "center",
                            "justifyContent": "center", "fontSize": "12px",
                            "flexShrink": "0", "marginTop": "2px",
                        },
                    ),
                    html.Div(
                        style={
                            "backgroundColor": INPUT_BG, "color": WHITE,
                            "padding": "10px 16px",
                            "borderRadius": "4px 18px 18px 18px",
                            "fontSize": "14px", "lineHeight": "1.6",
                            "border": f"1px solid {BORDER_COL}",
                            "maxWidth": "75%",
                        },
                        children=dcc.Markdown(
                            text,
                            style={
                                "color": WHITE, "margin": "0",
                                "fontSize": "14px", "lineHeight": "1.6",
                            },
                        ),
                    ),
                ],
            ),
            dcc.Graph(
                figure=figure,
                config={
                    "displayModeBar": True,
                    "toImageButtonOptions": {
                        "format": "png",
                        "filename": "mcal_chart",
                    },
                },
                style={
                    "width": "100%", "marginTop": "10px",
                    "borderRadius": "12px", "overflow": "hidden",
                },
            ) if figure is not None else None,
        ],
    )


_thinking_bubble = html.Div(
    html.P(
        "Thinking...",
        style={
            "backgroundColor": INPUT_BG,
            "color": GRAY,
            "padding": "10px 16px",
            "borderRadius": "18px 18px 18px 4px",
            "display": "inline-block",
            "marginBottom": "8px",
            "fontStyle": "italic",
            "fontSize": "14px",
            "border": f"1px solid {BORDER_COL}",
        },
    ),
    id="thinking-bubble",
)


_INITIAL_CHAT_MEMORY  = []
_INITIAL_CHAT_HISTORY = []

# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
app.layout = html.Div(
    style={
        "backgroundColor": DARK_BG,
        "height": "100vh",
        "overflow": "hidden",
        "display": "flex",
        "flexDirection": "column",
        "fontFamily": "'Segoe UI', Arial, sans-serif",
    },
    children=[

        # ── Header ────────────────────────────────────────────────────────
        html.Div(
            style={
                "backgroundColor": NAVY,
                "borderBottom": f"3px solid {YELLOW}",
                "boxShadow": "0 2px 20px rgba(0,0,0,0.5)",
            },
            children=html.Div(
                style={
                    "maxWidth": "900px", "margin": "0 auto",
                    "padding": "16px 24px",
                    "display": "flex", "alignItems": "center",
                    "justifyContent": "space-between",
                },
                children=[
                    html.Div(
                        style={"display": "flex", "alignItems": "center"},
                        children=[
                            html.Div(
                                "AI",
                                style={
                                    "width": "42px", "height": "42px",
                                    "backgroundColor": YELLOW,
                                    "borderRadius": "50%",
                                    "display": "flex", "alignItems": "center",
                                    "justifyContent": "center",
                                    "marginRight": "14px", "fontSize": "20px",
                                    "flexShrink": "0",
                                },
                            ),
                            html.Div([
                                html.H1(
                                    BOT_NAME,
                                    style={
                                        "color": WHITE, "margin": "0",
                                        "fontSize": "20px", "fontWeight": "700",
                                    },
                                ),
                                html.P(
                                    "Powered by GPT | Metallic Calender US2",
                                    style={
                                        "color": YELLOW, "margin": "2px 0 0 0",
                                        "fontSize": "12px", "fontWeight": "500",
                                    },
                                ),
                            ]),
                        ],
                    ),
                    html.A(
                        "Go to CQ Report",
                        href=CQ_REPORT_URL,
                        target="_blank",
                        style={
                            "color": YELLOW, "textDecoration": "none",
                            "fontSize": "13px", "fontWeight": "600",
                            "border": f"1px solid {YELLOW}",
                            "padding": "6px 14px", "borderRadius": "20px",
                        },
                    ),
                ],
            ),
        ),

        # ── Main body ─────────────────────────────────────────────────────
        html.Div(
            style={
                "maxWidth": "900px", "margin": "0 auto",
                "padding": "24px 16px",
                "display": "flex", "flexDirection": "column",
                "flex": "1", "overflow": "hidden", "width": "100%",
            },
            children=[
                html.P(
                    "Ask me about CQ production, shift schedules, maintenance, "
                    "fault messages, CQ20 detail, or rubber pallets.",
                    style={
                        "color": GRAY, "fontSize": "14px",
                        "textAlign": "center", "margin": "0 0 16px 0",
                    },
                ),

                # Chat history
                html.Div(
                    id="chat-history",
                    children=_INITIAL_CHAT_HISTORY,
                    style={
                        "flex": "1", "overflowY": "auto",
                        "padding": "16px",
                        "backgroundColor": PANEL_BG,
                        "borderRadius": "16px",
                        "border": f"1px solid {BORDER_COL}",
                        "marginBottom": "16px",
                        "boxShadow": "0 4px 24px rgba(0,0,0,0.3)",
                    },
                ),

                # Input bar
                html.Div(
                    style={
                        "display": "flex", "gap": "10px",
                        "alignItems": "center",
                        "backgroundColor": PANEL_BG,
                        "borderRadius": "16px",
                        "border": f"1px solid {BORDER_COL}",
                        "padding": "8px 8px 8px 16px",
                        "boxShadow": "0 4px 24px rgba(0,0,0,0.3)",
                    },
                    children=[
                        dcc.Input(
                            id="user-input",
                            placeholder="Ask something about your CQ data, schedules, or maintenance...",
                            type="text",
                            n_submit=0,
                            debounce=False,
                            style={
                                "flex": "1",
                                "backgroundColor": "transparent",
                                "border": "none", "outline": "none",
                                "color": WHITE, "fontSize": "15px",
                                "padding": "8px 0",
                                "fontFamily": "'Segoe UI', Arial, sans-serif",
                            },
                        ),
                        dcc.Upload(
                            id="doc-upload",
                            children=html.Div(
                                "📎",
                                style={
                                    "fontSize": "20px", "cursor": "pointer",
                                    "padding": "6px 10px", "borderRadius": "8px",
                                    "color": GRAY,
                                },
                            ),
                            accept=".pdf,.doc,.docx,.xlsx,.xls,.csv,.txt,.md",
                            multiple=False,
                            style={"flexShrink": "0"},
                        ),
                        html.Button(
                            "Send",
                            id="send-button",
                            style={
                                "backgroundColor": YELLOW, "color": NAVY,
                                "border": "none", "borderRadius": "12px",
                                "padding": "10px 20px", "fontWeight": "700",
                                "fontSize": "14px", "cursor": "pointer",
                                "flexShrink": "0",
                                "fontFamily": "'Segoe UI', Arial, sans-serif",
                            },
                        ),
                    ],
                ),

                # Stores
                dcc.Store(id="pending-question",   data=None),
                dcc.Store(id="chat-memory",        data=_INITIAL_CHAT_MEMORY),
                dcc.Store(id="chart-code-memory",  data=None),
                dcc.Store(id="pending-upload",     data=None),
                dcc.Store(id="pending-export",     data=None),
                dcc.Store(id="pending-doc-index",  data=None),
                dcc.Download(id="chat-export-download"),

                # Upload description modal
                html.Div(
                    id="upload-modal",
                    style={"display": "none"},
                    children=[
                        html.Div(
                            style={
                                "backgroundColor": PANEL_BG,
                                "border": f"1px solid {BORDER_COL}",
                                "borderRadius": "16px", "padding": "28px",
                                "width": "440px",
                                "boxShadow": "0 8px 32px rgba(0,0,0,0.5)",
                            },
                            children=[
                                html.H3(
                                    "Save Document",
                                    style={
                                        "color": WHITE, "margin": "0 0 6px 0",
                                        "fontSize": "17px", "fontWeight": "700",
                                    },
                                ),
                                html.P(
                                    id="upload-filename-label",
                                    style={
                                        "color": YELLOW, "fontSize": "13px",
                                        "margin": "0 0 16px 0",
                                    },
                                ),
                                html.P(
                                    "Your name:",
                                    style={
                                        "color": GRAY, "fontSize": "13px",
                                        "margin": "0 0 6px 0",
                                    },
                                ),
                                dcc.Input(
                                    id="doc-uploader-name",
                                    placeholder="e.g. John Smith",
                                    type="text",
                                    style={
                                        "width": "100%",
                                        "backgroundColor": INPUT_BG,
                                        "border": f"1px solid {BORDER_COL}",
                                        "borderRadius": "8px", "color": WHITE,
                                        "fontSize": "14px",
                                        "padding": "10px 12px", "outline": "none",
                                        "boxSizing": "border-box",
                                        "fontFamily": "'Segoe UI', Arial, sans-serif",
                                        "marginBottom": "12px",
                                    },
                                ),
                                html.P(
                                    "Group folder:",
                                    style={
                                        "color": GRAY, "fontSize": "13px",
                                        "margin": "0 0 6px 0",
                                    },
                                ),
                                dcc.Dropdown(
                                    id="folder-select",
                                    options=[
                                        {"label": f, "value": f}
                                        for f in FOLDER_STRUCTURE
                                    ],
                                    placeholder="Select a folder...",
                                    style={
                                        "backgroundColor": INPUT_BG,
                                        "color": NAVY,
                                        "border": f"1px solid {BORDER_COL}",
                                        "borderRadius": "8px",
                                        "marginBottom": "12px",
                                        "fontSize": "14px",
                                    },
                                ),
                                html.Div(
                                    id="subfolder-row",
                                    style={"display": "none", "marginBottom": "12px"},
                                    children=[
                                        html.P(
                                            "Subfolder:",
                                            style={
                                                "color": GRAY, "fontSize": "13px",
                                                "margin": "0 0 6px 0",
                                            },
                                        ),
                                        dcc.Dropdown(
                                            id="subfolder-select",
                                            options=[],
                                            placeholder="Select a subfolder...",
                                            style={
                                                "backgroundColor": INPUT_BG,
                                                "color": NAVY,
                                                "border": f"1px solid {BORDER_COL}",
                                                "borderRadius": "8px",
                                                "fontSize": "14px",
                                            },
                                        ),
                                    ],
                                ),
                                html.P(
                                    "Document description:",
                                    style={
                                        "color": GRAY, "fontSize": "13px",
                                        "margin": "0 0 6px 0",
                                    },
                                ),
                                dcc.Input(
                                    id="doc-description-input",
                                    placeholder="e.g. Winch maintenance manual for ZPMC13",
                                    type="text",
                                    style={
                                        "width": "100%",
                                        "backgroundColor": INPUT_BG,
                                        "border": f"1px solid {BORDER_COL}",
                                        "borderRadius": "8px", "color": WHITE,
                                        "fontSize": "14px",
                                        "padding": "10px 12px", "outline": "none",
                                        "boxSizing": "border-box",
                                        "fontFamily": "'Segoe UI', Arial, sans-serif",
                                    },
                                ),
                                html.Div(
                                    style={
                                        "display": "flex", "gap": "10px",
                                        "marginTop": "18px",
                                        "justifyContent": "flex-end",
                                    },
                                    children=[
                                        html.Button(
                                            "Cancel",
                                            id="upload-cancel-btn",
                                            style={
                                                "backgroundColor": "transparent",
                                                "color": GRAY,
                                                "border": f"1px solid {BORDER_COL}",
                                                "borderRadius": "10px",
                                                "padding": "8px 18px",
                                                "cursor": "pointer",
                                                "fontSize": "13px",
                                            },
                                        ),
                                        html.Button(
                                            "Save Document",
                                            id="upload-confirm-btn",
                                            style={
                                                "backgroundColor": YELLOW,
                                                "color": NAVY, "border": "none",
                                                "borderRadius": "10px",
                                                "padding": "8px 18px",
                                                "cursor": "pointer",
                                                "fontWeight": "700",
                                                "fontSize": "13px",
                                            },
                                        ),
                                    ],
                                ),
                            ],
                        )
                    ],
                ),
            ],
        ),
    ],
)


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------

@app.callback(
    Output("subfolder-select", "options"),
    Output("subfolder-select", "value"),
    Output("subfolder-row",    "style"),
    Input("folder-select",     "value"),
    prevent_initial_call=True,
)
def update_subfolder(folder):
    if not folder:
        return [], None, {"display": "none"}
    subs = FOLDER_STRUCTURE.get(folder, [])
    if subs:
        return (
            [{"label": s, "value": s} for s in subs],
            None,
            {"display": "block", "marginBottom": "12px"},
        )
    return [], None, {"display": "none"}


@app.callback(
    Output("upload-modal",          "style"),
    Output("upload-filename-label", "children"),
    Output("pending-upload",        "data"),
    Input("doc-upload",             "contents"),
    State("doc-upload",             "filename"),
    prevent_initial_call=True,
)
def show_upload_modal(contents, filename):
    if not contents or not filename:
        return {"display": "none"}, "", None
    return (
        {
            "display": "flex", "position": "fixed",
            "top": "0", "left": "0",
            "width": "100%", "height": "100%",
            "backgroundColor": "rgba(0,0,0,0.6)",
            "zIndex": "1000",
            "justifyContent": "center", "alignItems": "center",
        },
        f"📄 {filename}",
        {"contents": contents, "filename": filename},
    )


@app.callback(
    Output("upload-modal",          "style",    allow_duplicate=True),
    Output("chat-history",          "children", allow_duplicate=True),
    Output("chat-memory",           "data",     allow_duplicate=True),
    Output("pending-upload",        "data",     allow_duplicate=True),
    Output("doc-description-input", "value"),
    Output("doc-uploader-name",     "value"),
    Output("folder-select",         "value"),
    Output("subfolder-select",      "value",    allow_duplicate=True),
    Output("pending-doc-index",     "data"),
    Input("upload-confirm-btn",     "n_clicks"),
    Input("upload-cancel-btn",      "n_clicks"),
    State("pending-upload",         "data"),
    State("doc-description-input",  "value"),
    State("doc-uploader-name",      "value"),
    State("folder-select",          "value"),
    State("subfolder-select",       "value"),
    State("chat-history",           "children"),
    State("chat-memory",            "data"),
    prevent_initial_call=True,
)
def handle_upload_confirm(confirm_clicks, cancel_clicks, pending, description,
                          uploader_name, folder, subfolder,
                          chat_history, memory):
    hidden  = {"display": "none"}
    history = chat_history or []
    memory  = memory or []
    reset   = (hidden, history, memory, None, "", "", None, None, None)

    if ctx.triggered_id == "upload-cancel-btn":
        return reset

    missing = []
    if not (uploader_name or "").strip():
        missing.append("your name")
    if not folder:
        missing.append("a group folder")
    if FOLDER_STRUCTURE.get(folder) and not subfolder:
        missing.append(f"a subfolder (required for {folder})")
    if not (description or "").strip():
        missing.append("a description")

    modal_visible = {
        "display": "flex", "position": "fixed",
        "top": "0", "left": "0", "width": "100%", "height": "100%",
        "backgroundColor": "rgba(0,0,0,0.6)", "zIndex": "1000",
        "justifyContent": "center", "alignItems": "center",
    }

    if missing or not pending:
        msg = f"⚠️ Please fill in: {', '.join(missing)}." if missing else "⚠️ No file pending."
        return (
            modal_visible, history, memory, pending,
            description, uploader_name, folder, subfolder, None,
        )

    try:
        import base64
        _, content_string = pending["contents"].split(",", 1)
        file_bytes    = base64.b64decode(content_string)
        filename      = pending["filename"]
        uploader_name = uploader_name.strip()
        description   = description.strip()
        subfolder     = (subfolder or "").strip()

        extracted_text = extract_text(filename, file_bytes)

        if not extracted_text:
            err = _ai_bubble(f"⚠️ Could not extract text from **{filename}**.")
            return hidden, history + [err], memory, None, "", "", None, None, None

        base_name     = filename.rsplit(".", 1)[0]
        text_filename = base_name + "_extracted.txt"
        file_path     = f"{folder}/{subfolder}/{filename}" if subfolder else f"{folder}/{filename}"
        text_path     = f"{folder}/{subfolder}/{text_filename}" if subfolder else f"{folder}/{text_filename}"

        save_doc_file(file_path, file_bytes)
        save_doc_text(text_path, extracted_text)

        # ── Tabular file detection ────────────────────────────────────────
        from core.doc_store import (
            _load_tabular_sheets, _normalize_sheets, save_doc_dataframe,
            _strip_copy_suffix,
        )
        from core.vector_store import ingest_uploaded_document
        is_tabular = False
        data_path  = None
        sheet_meta = []
        was_truncated   = False
        original_rows   = 0
        was_merged      = False
        merge_info      = ""

        ext = filename.rsplit(".", 1)[-1].lower()
        if ext in ("xlsx", "xls", "csv"):
            sheets, was_truncated, original_rows = _load_tabular_sheets(
                file_bytes, filename
            )
            if sheets:
                sheets, was_merged, merge_info = _normalize_sheets(sheets)
                is_tabular = True
                base        = filename.rsplit(".", 1)[0]
                data_path   = (
                    f"{folder}/{subfolder}/{base}_data.json"
                    if subfolder else
                    f"{folder}/{base}_data.json"
                )
                save_doc_dataframe(data_path, sheets)
                for sheet_name, df in sheets.items():
                    sheet_meta.append({
                        "name":    sheet_name,
                        "rows":    len(df),
                        "cols":    len(df.columns),
                        "columns": [str(c) for c in df.columns],
                        "merged":  was_merged,
                    })

        # ── Deduplication using strip_copy_suffix ─────────────────────────
        entries  = load_doc_index()
        base_fn  = _strip_copy_suffix(filename).lower()
        entries  = [
            e for e in entries
            if _strip_copy_suffix(e.get("filename", "")).lower() != base_fn
        ]
        entries.append({
            "filename":      filename,
            "text_filename": text_filename,
            "file_path":     file_path,
            "text_path":     text_path,
            "data_path":     data_path,
            "is_tabular":    is_tabular,
            "sheet_meta":    sheet_meta,
            "folder":        folder,
            "subfolder":     subfolder,
            "uploaded_by":   uploader_name,
            "description":   description,
            "uploaded":      datetime.now().strftime("%Y-%m-%d %H:%M"),
            "char_count":    len(extracted_text),
            "sections":      [],
            "keywords":      [],
            "doc_overview":  "",
        })
        save_doc_index(entries)

        ingest_uploaded_document(
            {
                "doc_id": file_path,
                "filename": filename,
                "file_path": file_path,
                "text_path": text_path,
                "folder": folder,
                "subfolder": subfolder,
                "uploaded_by": uploader_name,
                "description": description,
            },
            extracted_text,
        )

        from core.notifications import send_notification_email
        send_notification_email(
            subject=f"[MCal Bot] New Document Uploaded: {filename}",
            body=(
                f"File       : {filename}\n"
                f"Uploaded by: {uploader_name}\n"
                f"Location   : {folder}{'/' + subfolder if subfolder else ''}\n"
                f"Description: {description}\n"
                f"Size       : {len(extracted_text):,} characters extracted\n"
                f"Timestamp  : {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
            ),
            to_address="Wyatt.Edgar@michelin.com",
        )

        truncation_note = ""
        if is_tabular and sheet_meta:
            if was_merged:
                sheet_summary = (
                    f"Merged into 1 table: {sheet_meta[0]['rows']:,} rows × "
                    f"{sheet_meta[0]['cols']} cols"
                )
            else:
                sheet_summary = " | ".join(
                    f"{s['name']}: {s['rows']:,} rows × {s['cols']} cols"
                    for s in sheet_meta
                )
            truncation_note = f"\n\n📊 **Tabular file detected** — {sheet_summary}"
            if was_truncated:
                truncation_note += (
                    f"\n\n⚠️ File had {original_rows:,} rows — "
                    f"truncated to {MAX_TABULAR_ROWS:,} rows."
                )

        progress = _ai_bubble(
            f"📄 **{filename}** received — indexing in progress...\n\n"
            f"{len(extracted_text):,} characters extracted. "
            "Breaking into sections and generating keywords. "
            f"This may take a moment for large files."
            f"{truncation_note}"
        )

        memory = memory + [{"role": "assistant", "content": f"Indexing {filename}..."}]
        save_chat_history(memory)

        index_payload = {
            "filename":      filename,
            "description":   description,
            "folder":        folder,
            "subfolder":     subfolder,
            "uploader_name": uploader_name,
            "file_path":     file_path,
            "text_path":     text_path,
        }

        return (
            hidden, history + [progress], memory,
            None, "", "", None, None, index_payload,
        )

    except Exception as e:
        logger.error("Upload processing failed: %s", e)
        return hidden, history, memory, None, "", "", None, None, None


@app.callback(
    Output("chat-history",     "children", allow_duplicate=True),
    Output("chat-memory",      "data",     allow_duplicate=True),
    Output("pending-doc-index","data",     allow_duplicate=True),
    Input("pending-doc-index", "data"),
    State("chat-history",      "children"),
    State("chat-memory",       "data"),
    prevent_initial_call=True,
)
def run_doc_indexing(payload, chat_history, memory):
    if not payload:
        return no_update, no_update, no_update

    history = chat_history or []
    memory  = memory or []

    from core.doc_store import (
        chunk_text, index_sections,
        generate_doc_overview, load_doc_text,
    )
    from core.memory_store import load_memory, save_memory

    filename      = payload["filename"]
    description   = payload["description"]
    folder        = payload["folder"]
    subfolder     = payload.get("subfolder", "")
    uploader_name = payload["uploader_name"]
    text_path     = payload["text_path"]

    extracted_text = load_doc_text({"text_path": text_path})

    doc_overview = ""
    all_keywords = []
    sec_count    = 0

    if extracted_text:
        try:
            def _llm(prompt, purpose):
                return llm_complete(prompt, purpose=purpose)

            raw_sections     = chunk_text(extracted_text, max_sections=15)
            indexed_sections = index_sections(filename, description, raw_sections, _llm)
            doc_overview     = generate_doc_overview(filename, description, indexed_sections, _llm)
            all_keywords     = list({
                kw for sec in indexed_sections for kw in sec.get("keywords", [])
            })
            sec_count = len(indexed_sections)

            entries = load_doc_index()
            for e in entries:
                if e.get("text_path") == text_path:
                    e["sections"]     = indexed_sections
                    e["doc_overview"] = doc_overview
                    e["keywords"]     = all_keywords
                    break
            save_doc_index(entries)

            loc = f"{folder}/{subfolder}" if subfolder else folder
            mem_entries = load_memory()
            mem_entries.append({
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "type":      "doc",
                "content": (
                    f"Document '{filename}' saved to {loc}. "
                    f"{doc_overview} "
                    f"Keywords: {', '.join(all_keywords[:20])}"
                ),
            })
            save_memory(mem_entries)

        except Exception as e:
            logger.error("Indexing failed for %s: %s", filename, e)

    kw_preview = (
        f"\n\n📚 **{sec_count} sections indexed** | "
        f"**{len(all_keywords)} keywords**\n\n"
        f"**Overview:** {doc_overview}"
    ) if doc_overview else ""

    location  = f"{folder}/{subfolder}" if subfolder else folder
    final_msg = (
        f"✅ **{filename}** indexed and ready.\n\n"
        f"📁 Saved to **{location}** by {uploader_name}\n\n"
        f"**Description:** {description}"
        f"{kw_preview}\n\n"
        "You can now ask questions about this document."
    )

    final_bubble = _ai_bubble(final_msg)
    updated = [
        b for b in history
        if not (
            isinstance(b, dict)
            and b.get("props", {}).get("id") == "thinking-bubble"
        )
    ]
    updated.append(final_bubble)

    memory = memory + [{"role": "assistant", "content": final_msg}]
    save_chat_history(memory)
    return updated, memory, None


@app.callback(
    Output("chat-history",     "children",  allow_duplicate=True),
    Output("user-input",       "value"),
    Output("pending-question", "data"),
    Output("chat-memory",      "data",      allow_duplicate=True),
    Output("chart-code-memory","data",      allow_duplicate=True),
    Input("send-button",       "n_clicks"),
    Input("user-input",        "n_submit"),
    State("user-input",        "value"),
    State("chat-history",      "children"),
    State("chat-memory",       "data"),
    State("chart-code-memory", "data"),
    prevent_initial_call=True,
)
def show_thinking(n_clicks, n_submit, user_input, chat_history, memory, chart_code):
    if not (user_input or "").strip():
        return chat_history or [], "", None, memory or [], chart_code

    history = chat_history or []
    memory  = memory or []

    reset_keywords = ["reset", "start over", "new question", "clear", "fresh start"]
    if any(kw in user_input.lower() for kw in reset_keywords):
        reset_msg = _ai_bubble("Chart memory cleared. What would you like to look at next?")
        save_chat_history([])
        return (
            history + [_user_bubble(user_input), reset_msg],
            "", None, [], None,
        )

    memory = memory + [{"role": "user", "content": user_input}]
    save_chat_history(memory)

    return (
        history + [_user_bubble(user_input), _thinking_bubble],
        "", user_input, memory, chart_code,
    )


@app.callback(
    Output("chat-history",          "children", allow_duplicate=True),
    Output("chat-memory",           "data",     allow_duplicate=True),
    Output("chart-code-memory",     "data",     allow_duplicate=True),
    Output("chat-export-download",  "data"),
    Output("pending-export",        "data"),
    Input("pending-question",       "data"),
    State("chat-history",           "children"),
    State("chat-memory",            "data"),
    State("chart-code-memory",      "data"),
    State("pending-export",         "data"),
    prevent_initial_call=True,
)
def get_llm_response(user_input, chat_history, memory, chart_code, pending_export):
    if not user_input:
        return chat_history or [], memory or [], chart_code, no_update, no_update

    history = [b for b in (chat_history or []) if not (
        isinstance(b, dict) and b.get("props", {}).get("id") == "thinking-bubble"
    )]
    memory  = memory or []

    ai_response        = None
    figure             = None
    download_data      = no_update
    new_pending_export = no_update
    handled            = False

    # ── Pending export / doc download intercept ───────────────────────────
    if pending_export and user_input:
        awaiting = pending_export.get("awaiting")

        if pending_export.get("type") == "add_record":
            ai_response, updated_pending = handle_add_record_response(
                user_input, pending_export
            )
            new_pending_export = updated_pending
            handled = True

        elif pending_export.get("type") == "doc_download" and awaiting == "doc_selection":
            num_match = __import__("re").match(r'^\s*(\d+)\b', user_input.strip())
            if num_match:
                idx     = int(num_match.group(1)) - 1
                entries = pending_export.get("entries", [])
                if 0 <= idx < len(entries):
                    from core.doc_store import load_doc_file
                    entry      = entries[idx]
                    file_bytes = load_doc_file(entry)
                    if file_bytes:
                        download_data      = dcc.send_bytes(file_bytes, entry["filename"])
                        ai_response        = f"⬇️ Downloading **{entry['filename']}** now."
                        new_pending_export = None
                    else:
                        ai_response        = f"Found **{entry['filename']}** but could not read the file."
                        new_pending_export = None
                else:
                    ai_response        = f"Please reply with a number between 1 and {len(entries)}."
                    new_pending_export  = pending_export
            else:
                ai_response        = "Please reply with the number of the document you want."
                new_pending_export  = pending_export
            handled = True

        elif awaiting == "format":
            detected = detect_format(user_input)
            if detected:
                pending_export["format"]   = detected
                pending_export["awaiting"] = None
                file_bytes, filename, msg  = resolve_export(pending_export)
                if file_bytes:
                    download_data = dcc.send_bytes(file_bytes, filename)
                ai_response        = msg
                new_pending_export = None
            else:
                ai_response        = "Please say **PDF**, **Word**, or **Text**."
                new_pending_export  = pending_export
            handled = True

    # ── Main dispatch ─────────────────────────────────────────────────────
    if not handled:
        try:
            bucket = route_question(user_input, memory)
            logger.info("ROUTER → %s | %s", bucket, user_input[:80])

            if bucket == "STANDARD_REPORT":
                params = extract_params(user_input, memory)
                if params is None:
                    ai_response = (
                        "I understood you want a report but couldn't parse the details. "
                        "Please include a CQ code, crew, family, or time period."
                    )
                else:
                    figure, ai_response = dispatch_standard(params)

            elif bucket == "SHIFT_SUMMARY":
                params = extract_pg_params(user_input, memory)
                if params is None:
                    ai_response = "Couldn't parse the shift reference. Try: \"summary of last night's E shift\"."
                else:
                    figure, ai_response = dispatch_shift_summary(params, user_input, memory)

            elif bucket == "SHIFT_LOOKUP":
                params = extract_pg_params(user_input, memory)
                if params is None:
                    ai_response = "Couldn't parse the scheduling question. Please specify a date or crew."
                else:
                    figure, ai_response = dispatch_shift_lookup(params, user_input, memory)

            elif bucket == "MAINTENANCE_LOOKUP":
                params = extract_pg_params(user_input, memory)
                if params is None:
                    ai_response = "Couldn't parse the maintenance question. Please specify a date, series, or location."
                else:
                    figure, ai_response = dispatch_maintenance_lookup(params, user_input, memory)

            elif bucket == "DOWNTIME_LOOKUP":
                params = extract_pg_params(user_input, memory)
                if params is None:
                    ai_response = "Couldn't parse the downtime question. Please specify a series, date, or DT code."
                else:
                    figure, ai_response = dispatch_downtime_lookup(params, user_input, memory)

            elif bucket == "SCRAP_LOOKUP":
                params = extract_pg_params(user_input, memory)
                if params is None:
                    ai_response = "Couldn't parse the scrap question. Please specify a series, date, or quality code."
                else:
                    figure, ai_response = dispatch_scrap_lookup(params, user_input, memory)

            elif bucket == "FAULT_LOOKUP":
                params = extract_pg_params(user_input, memory)
                if params is None:
                    ai_response = "Couldn't parse the fault message question. Please specify a series, roll, or date."
                else:
                    figure, ai_response = dispatch_fault_lookup(params, user_input, memory)

            elif bucket == "CQ20_DETAIL":
                params = extract_pg_params(user_input, memory)
                if params is None:
                    ai_response = "Couldn't parse the CQ20 detail question. Please specify a series or roll."
                else:
                    figure, ai_response = dispatch_cq20_detail(params, user_input, memory)

            elif bucket == "RUBBER_LOOKUP":
                params = extract_pg_params(user_input, memory)
                if params is None:
                    ai_response = "Couldn't parse the rubber question. Please specify a series, quality, or date."
                else:
                    figure, ai_response = dispatch_rubber_lookup(params, user_input, memory)

            elif bucket == "DOC_LOOKUP":
                figure, ai_response = dispatch_doc_lookup(user_input, memory)

            elif bucket == "DOC_DOWNLOAD":
                file_bytes, filename, pending_data, ai_response = dispatch_doc_download(user_input, memory)
                if file_bytes:
                    download_data = dcc.send_bytes(file_bytes, filename)
                if pending_data:
                    new_pending_export = pending_data

            elif bucket == "ADD_RECORD":
                ai_response, pending_data = dispatch_add_record(memory)
                if pending_data:
                    new_pending_export = pending_data        

            elif bucket == "MEMORY_WRITE":
                figure, ai_response = dispatch_memory_write(user_input, memory)

            elif bucket == "EXPORT_REQUEST":
                ai_response, pending_data = dispatch_export_request(
                    user_input, memory, chart_code
                )
                if pending_data and not pending_data.get("awaiting"):
                    file_bytes, filename, msg = resolve_export(pending_data)
                    if file_bytes:
                        download_data = dcc.send_bytes(file_bytes, filename)
                    ai_response        = msg
                    new_pending_export = None
                elif pending_data:
                    new_pending_export = pending_data

            elif bucket == "DATA_LOOKUP":
                figure, ai_response = dispatch_data_lookup(user_input, memory)

            elif bucket == "CUSTOM_CHART":
                figure, ai_response, chart_code = dispatch_custom_chart(
                    user_input, memory, chart_code
                )

            elif bucket == "CLARIFY":
                clarify_prompt = build_prompt(
                    f"The user asked: {user_input}\n\n"
                    "Check your persistent memory notes first. "
                    "If the answer is there, answer directly and concisely. "
                    "If not, let the user know you can help with CQ reports, "
                    "shift schedules, maintenance, fault messages, CQ20 detail, "
                    "and rubber pallets, and ask them to include a scope like "
                    "series ID, crew, date range, or CQ code."
                )
                ai_response = llm_complete(clarify_prompt, purpose="general")

            else:
                ai_response = "I was not sure how to handle that. Please rephrase."

        except Exception as e:
            logger.error("Dispatch error: %s\n%s", e, traceback.format_exc())
            ai_response = "Something went wrong processing your question. Please try again."

    if ai_response is None:
        ai_response = "I was not sure how to handle that. Please rephrase."

    memory = memory + [{"role": "assistant", "content": ai_response}]
    save_chat_history(memory)
    bubble = _ai_bubble(ai_response, figure)

    return (
        history + [bubble],
        memory,
        chart_code,
        download_data,
        new_pending_export,
    )


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    _start_background_refresh()
    app.run(debug=True, port=8050, use_reloader=False)