from dash import Dash, Input, Output, State, dcc, html, no_update
import dash_bootstrap_components as dbc
import os
import sys
from datetime import datetime

try:
    import dataiku
except Exception:
    dataiku = None

LIB_DIR = os.path.join(os.path.dirname(__file__), "Libraries")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from bot_shared_documents import extract_text as shared_extract_text
from bot_shared_exports import (
    build_export_file,
    build_export_request,
    detect_export_format,
)
from bot_shared_logging import setup_logger
from bot_shared_storage import DocumentStore, JsonStore, build_memory_context, build_system_context


BOT_NAME = "New Bot Template"
APP_TITLE = "Reusable AI Bot Template"
APP_SUBTITLE = "Shared bot shell for future Michelin assistants"
DOWNLOAD_PREFIX = "bot_export"
MEMORY_FOLDER = "BOT_TEMPLATE_MEMORY"
DOCS_FOLDER = "BOT_TEMPLATE_DOCS"
MEMORY_FILE = "bot_memory.json"
DOC_INDEX_FILE = "doc_index.json"
MEMORY_FALLBACK = "/tmp/bot_template_memory.json"
DOC_INDEX_FALLBACK = "/tmp/bot_template_doc_index.json"
DOC_LOCAL_DIR = "/tmp/bot_template_docs"

NAVY = "#003A70"
YELLOW = "#FFCC00"
GRAY = "#9EA3B0"
WHITE = "#FFFFFF"
DARK_BG = "#0F1117"
PANEL_BG = "#1A1D27"
INPUT_BG = "#22263A"
BORDER_COL = "#2E3354"

logger = setup_logger("bot_template", "bot_template.log", os.path.dirname(__file__))

memory_store = JsonStore(dataiku, MEMORY_FOLDER, MEMORY_FILE, MEMORY_FALLBACK, logger)
doc_store = DocumentStore(
    dataiku,
    DOCS_FOLDER,
    DOC_INDEX_FILE,
    DOC_INDEX_FALLBACK,
    DOC_LOCAL_DIR,
    logger,
)

app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP])
server = app.server


def load_bot_memory() -> list:
    return memory_store.load()


def save_bot_memory(entries: list) -> bool:
    return memory_store.save(entries)


def build_context() -> str:
    return build_system_context(BOT_NAME, load_bot_memory())


def extract_text(filename: str, file_bytes: bytes) -> str:
    import pandas as pd

    return shared_extract_text(filename, file_bytes, logger, pd)


def route_question(user_input: str, memory: list) -> str:
    text = user_input.lower().strip()
    if any(token in text for token in ["export", "download", "save as", "pdf", "docx", "txt"]):
        return "EXPORT_REQUEST"
    if any(token in text for token in ["remember", "save this", "what do you remember", "forget"]):
        return "MEMORY_WRITE"
    if any(token in text for token in ["document", "procedure", "file", "upload"]):
        return "DOC_LOOKUP"
    return "GENERAL"


def build_bot_response(user_input: str, memory: list):
    return (
        "This is the reusable bot template. Replace `route_question` and `build_bot_response` "
        "with your bot-specific routing, LLM prompts, and data handlers."
    )


def handle_memory_write(user_input: str):
    text = user_input.strip()
    lowered = text.lower()
    entries = load_bot_memory()

    if "what do you remember" in lowered or "what do you have in memory" in lowered:
        memory_context = build_memory_context(entries)
        return memory_context if memory_context else "I do not have anything saved in memory yet."

    if lowered.startswith("forget") or "clear all memory" in lowered:
        save_bot_memory([])
        return "Memory cleared."

    if any(token in lowered for token in ["remember", "save this", "add a note"]):
        payload = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "content": text,
        }
        entries.append(payload)
        save_bot_memory(entries)
        return "Saved to memory."

    return "I could not tell what memory action you wanted."


def handle_doc_lookup(user_input: str):
    entries = doc_store.load_index()
    if not entries:
        return "No documents are loaded yet. Upload one with the uploader in the template."
    if "list" in user_input.lower() or "what documents" in user_input.lower():
        names = "\n".join(f"- {entry['filename']}" for entry in entries)
        return f"Loaded documents:\n{names}"
    top_entry = entries[-1]
    text = doc_store.load_text(top_entry["text_filename"])
    excerpt = text[:1200].strip() if text else "No extracted text available."
    return f"Latest document: {top_entry['filename']}\n\n{excerpt}"


thinking_bubble = html.Div(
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
    )
)

app.layout = html.Div(
    style={
        "backgroundColor": DARK_BG,
        "minHeight": "100vh",
        "display": "flex",
        "flexDirection": "column",
        "fontFamily": "'Segoe UI', Arial, sans-serif",
    },
    children=[
        html.Div(
            style={
                "backgroundColor": NAVY,
                "borderBottom": f"3px solid {YELLOW}",
                "boxShadow": "0 2px 20px rgba(0,0,0,0.5)",
            },
            children=[
                html.Div(
                    style={
                        "maxWidth": "960px",
                        "margin": "0 auto",
                        "padding": "16px 24px",
                        "display": "flex",
                        "alignItems": "center",
                        "justifyContent": "space-between",
                    },
                    children=[
                        html.Div(
                            [
                                html.H1(APP_TITLE, style={"color": WHITE, "margin": "0", "fontSize": "22px"}),
                                html.P(APP_SUBTITLE, style={"color": YELLOW, "margin": "4px 0 0 0", "fontSize": "12px"}),
                            ]
                        ),
                        html.Div(BOT_NAME, style={"color": WHITE, "fontWeight": "700"}),
                    ],
                )
            ],
        ),
        html.Div(
            style={
                "maxWidth": "960px",
                "width": "100%",
                "margin": "0 auto",
                "padding": "20px 16px 28px 16px",
                "display": "flex",
                "flexDirection": "column",
                "gap": "16px",
                "flex": "1",
            },
            children=[
                html.Div(
                    id="chat-history",
                    style={
                        "flex": "1",
                        "minHeight": "420px",
                        "overflowY": "auto",
                        "padding": "16px",
                        "backgroundColor": PANEL_BG,
                        "borderRadius": "16px",
                        "border": f"1px solid {BORDER_COL}",
                    },
                ),
                html.Div(
                    style={
                        "display": "flex",
                        "gap": "10px",
                        "alignItems": "center",
                        "backgroundColor": PANEL_BG,
                        "borderRadius": "16px",
                        "border": f"1px solid {BORDER_COL}",
                        "padding": "8px 8px 8px 16px",
                    },
                    children=[
                        dcc.Input(
                            id="user-input",
                            placeholder="Ask something...",
                            type="text",
                            n_submit=0,
                            debounce=False,
                            style={
                                "flex": "1",
                                "backgroundColor": "transparent",
                                "border": "none",
                                "outline": "none",
                                "color": WHITE,
                                "fontSize": "15px",
                                "padding": "8px 0",
                            },
                        ),
                        html.Button(
                            "Send",
                            id="send-button",
                            style={
                                "backgroundColor": YELLOW,
                                "color": NAVY,
                                "border": "none",
                                "borderRadius": "12px",
                                "padding": "10px 20px",
                                "fontWeight": "700",
                            },
                        ),
                    ],
                ),
                html.Div(
                    style={
                        "display": "flex",
                        "gap": "12px",
                        "alignItems": "center",
                        "backgroundColor": PANEL_BG,
                        "borderRadius": "16px",
                        "border": f"1px solid {BORDER_COL}",
                        "padding": "12px 16px",
                    },
                    children=[
                        dcc.Upload(
                            id="doc-upload",
                            children=html.Div(["Drop a reference document here or click to upload"]),
                            multiple=False,
                            style={
                                "flex": "1",
                                "color": WHITE,
                                "border": f"1px dashed {BORDER_COL}",
                                "borderRadius": "10px",
                                "padding": "12px",
                                "textAlign": "center",
                            },
                        ),
                        html.Div(id="upload-status", style={"color": GRAY, "fontSize": "13px"}),
                    ],
                ),
                dcc.Download(id="chat-export-download"),
                dcc.Store(id="pending-question", data=None),
                dcc.Store(id="chat-memory", data=[]),
                dcc.Store(id="chart-code-memory", data=None),
                dcc.Store(id="pending-export", data=None),
            ],
        ),
    ],
)


@app.callback(
    Output("chat-history", "children"),
    Output("user-input", "value"),
    Output("pending-question", "data"),
    Output("chat-memory", "data"),
    Input("send-button", "n_clicks"),
    Input("user-input", "n_submit"),
    State("user-input", "value"),
    State("chat-history", "children"),
    State("chat-memory", "data"),
    prevent_initial_call=True,
)
def queue_question(_n_clicks, _n_submit, user_input, chat_history, memory):
    if not user_input or not user_input.strip():
        return chat_history or [], "", None, memory or []

    chat_history = chat_history or []
    memory = (memory or []) + [{"role": "user", "content": user_input}]

    user_bubble = html.Div(
        style={"textAlign": "right", "marginBottom": "12px"},
        children=html.Div(
            user_input,
            style={
                "backgroundColor": NAVY,
                "color": WHITE,
                "padding": "10px 16px",
                "borderRadius": "18px 18px 4px 18px",
                "display": "inline-block",
                "maxWidth": "70%",
                "border": f"1px solid {BORDER_COL}",
            },
        ),
    )
    return chat_history + [user_bubble, thinking_bubble], "", user_input, memory[-10:]


@app.callback(
    Output("chat-history", "children", allow_duplicate=True),
    Output("chat-memory", "data", allow_duplicate=True),
    Output("chat-export-download", "data"),
    Output("pending-export", "data"),
    Input("pending-question", "data"),
    State("chat-history", "children"),
    State("chat-memory", "data"),
    State("chart-code-memory", "data"),
    State("pending-export", "data"),
    prevent_initial_call=True,
)
def answer_question(user_input, chat_history, memory, chart_code, pending_export):
    if not user_input:
        return chat_history or [], memory or [], no_update, no_update

    chat_history = chat_history[:-1] if chat_history else []
    memory = memory or []
    download_data = no_update
    new_pending_export = no_update

    if pending_export and user_input:
        detected = detect_export_format(user_input)
        if detected:
            pending_export["format"] = detected
            try:
                file_bytes, filename, response_text = build_export_file(
                    pending_export,
                    None,
                    None,
                    None,
                    None,
                    lambda code, extra_vars=None: {},
                    logger,
                    BOT_NAME,
                )
                download_data = dcc.send_bytes(file_bytes, filename)
                ai_response = response_text
                new_pending_export = None
            except Exception as exc:
                ai_response = f"Export failed: {exc}"
        else:
            ai_response = "Please choose PDF, Word, or Text."
    else:
        bucket = route_question(user_input, memory)
        if bucket == "EXPORT_REQUEST":
            ai_response, new_pending_export = build_export_request(user_input, memory, chart_code, BOT_NAME)
        elif bucket == "MEMORY_WRITE":
            ai_response = handle_memory_write(user_input)
        elif bucket == "DOC_LOOKUP":
            ai_response = handle_doc_lookup(user_input)
        else:
            ai_response = build_bot_response(user_input, memory)

    memory = memory + [{"role": "assistant", "content": ai_response}]
    ai_bubble = html.Div(
        style={"display": "flex", "alignItems": "flex-start", "marginBottom": "12px", "gap": "10px"},
        children=[
            html.Div(
                "AI",
                style={
                    "width": "32px",
                    "height": "32px",
                    "backgroundColor": YELLOW,
                    "borderRadius": "50%",
                    "display": "flex",
                    "alignItems": "center",
                    "justifyContent": "center",
                    "fontSize": "12px",
                    "flexShrink": "0",
                    "marginTop": "2px",
                },
            ),
            html.Div(
                dcc.Markdown(ai_response, style={"color": WHITE, "margin": "0", "fontSize": "14px", "lineHeight": "1.6"}),
                style={
                    "backgroundColor": INPUT_BG,
                    "color": WHITE,
                    "padding": "10px 16px",
                    "borderRadius": "4px 18px 18px 18px",
                    "fontSize": "14px",
                    "lineHeight": "1.6",
                    "border": f"1px solid {BORDER_COL}",
                    "maxWidth": "75%",
                },
            ),
        ],
    )
    return chat_history + [ai_bubble], memory[-10:], download_data, new_pending_export


@app.callback(
    Output("upload-status", "children"),
    Input("doc-upload", "contents"),
    State("doc-upload", "filename"),
    prevent_initial_call=True,
)
def upload_document(contents, filename):
    if not contents or not filename:
        return no_update

    try:
        _, encoded = contents.split(",", 1)
        import base64

        file_bytes = base64.b64decode(encoded)
        extracted_text = extract_text(filename, file_bytes)
        if not extracted_text.strip():
            return f"Upload received, but no text could be extracted from {filename}."

        doc_store.save_file(filename, file_bytes)
        text_filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{filename}.txt"
        doc_store.save_text(text_filename, extracted_text)

        entries = doc_store.load_index()
        entries.append(
            {
                "filename": filename,
                "text_filename": text_filename,
                "uploaded_at": datetime.now().isoformat(timespec="seconds"),
            }
        )
        doc_store.save_index(entries)
        return f"Loaded {filename} into document memory."
    except Exception as exc:
        logger.error("Document upload failed: %s", exc)
        return f"Upload failed: {exc}"


if __name__ == "__main__":
    app.run(debug=True, port=8050)
