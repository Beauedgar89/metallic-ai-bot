"""
mcal/config.py
==============
All MCal-specific configuration — model routing, constants,
table names, and app-level settings.

This is the single place to update when models change or
new Postgres tables are added.
"""

# ── LLM Model Tiers ───────────────────────────────────────────────────────
MODELS = {
    "fast":     "azureopenai:CDL-OPENAI-D2-GBL:gpt-4.1-mini-dzs",
    "standard": "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
    "advanced": "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs",
}

# ── Purpose → Model mapping ───────────────────────────────────────────────
# Change a tier in MODELS above and every purpose using it updates
# automatically.
PURPOSE_TO_MODEL = {
    # Fast — structured extraction and simple classification
    "router":                 MODELS["fast"],
    "doc_selection":          MODELS["fast"],
    "doc_download_selection": MODELS["fast"],
    "memory_action_parse":    MODELS["fast"],

    # Standard — narrative summaries and moderate reasoning
    "extract_params":         MODELS["standard"],
    "extract_pg_params":      MODELS["standard"],
    "doc_keyword_gen":        MODELS["standard"],
    "maintenance_summary":    MODELS["standard"],
    "fault_summary":          MODELS["standard"],
    "cq20_summary":           MODELS["standard"],
    "rubber_summary":         MODELS["standard"],
    "downtime_shift_summary": MODELS["standard"],
    "downtime_event_summary": MODELS["standard"],
    "scrap_summary":          MODELS["standard"],
    "shift_summary":          MODELS["standard"],
    "doc_answer":             MODELS["standard"],

    # Advanced — code generation and complex multi-source reasoning
    "shift_summary_report":   MODELS["standard"],  # heavy but not codegen
    "data_lookup_codegen":    MODELS["advanced"],
    "custom_chart_codegen":   MODELS["advanced"],
    "general":                MODELS["advanced"],
}

DEFAULT_MODEL = MODELS["advanced"]


# ── Dataiku connection names ──────────────────────────────────────────────
PG_CONNECTION = "PGSQL"

# Dataiku dataset names
DATASET_SERIES = "MCal_Series_CQs_APL"
DATASET_ROLLS  = "MCal_Series_Roll_CQ_data_APL"


# ── Postgres table names ──────────────────────────────────────────────────
TBL_SHIFT_CALENDAR  = 'iku_sch."PK_CQ_SERIES_REPORT_pk_creel_change_shift_calender_12hr_postgre"'
TBL_BMA_WORKORDERS  = 'iku_sch."PK_CQ_SERIES_REPORT_pk_bma_final_postgres"'
TBL_LEVEL2_MESSAGES = 'iku_sch."PK_FAULT_PRINTER_VIEWER_pk_fault_messages_prepared"'
TBL_CQ20_DETAIL     = 'iku_sch."PK_CQ20_ANALYSIS_fault_printer_cq20_cleaned"'
TBL_RUBBER_PALLETS  = 'iku_sch."PK_CQ20_ANALYSIS_series_rub_pal_info_prepared"'
TBL_DOWNTIME_EVENTS = 'iku_sch."PK_CQ_SERIES_REPORT_mcal_downtime_prepared"'
TBL_DT_SHIFT        = 'iku_sch."PK_CQ_SERIES_REPORT_mcal_dt_shift_prepared"'
TBL_WGD_SCRAP       = 'iku_sch."PK_CQ_SERIES_REPORT_mcal_wgd_scrap"'


# ── App settings ──────────────────────────────────────────────────────────
BOT_NAME        = "MCal AI Assistant"
CQ_REPORT_URL   = "https://andsidiiikuap02.and.michelin.com/webapps/PK_CQ_SERIES_REPORT/3VVQD2R/"
FAULT_VIEWER_URL = "https://andsidiiikuap02.and.michelin.com/webapps/PK_FAULT_PRINTER_VIEWER/EWis0nL/"

OVERALL_CQ20_TARGET = 1.53
ALL_CREWS           = [1, 2, 3, 4]

# Notification settings
NOTIFICATION_EMAIL   = "Wyatt.Edgar@michelin.com"
SMTP_HOST            = "notesgweur.michelin.com"
SMTP_PORT            = 465

# Document folder structure
FOLDER_STRUCTURE = {
    "Maintenance": ["Manuals", "Notes", "Work Methods"],
    "Personnel":   [],
    "Production":  [],
    "Quality":     [],
}

# UI Colors
DARK_BG    = "#0F1117"
PANEL_BG   = "#1A1D27"
INPUT_BG   = "#22263A"
BORDER_COL = "#2E3354"
NAVY       = "#00205B"
YELLOW     = "#FFCC00"
GRAY       = "#9EA3B0"
WHITE      = "#FFFFFF"
COLOR_GOOD = "#1A7F4B"
COLOR_BAD  = "#C0392B"

# ── Parts inventory ───────────────────────────────────────────────────────
PARTS_INVENTORY_COLUMNS = [
    "Machine",
    "Machine Part",
    "Part",
    "PDR Number",
    "Part Number",
    "Manufacturer",
    "Model",
    "Name / Description",
    "J-Store Location",
    "General Location",
]

PARTS_FIELD_PROMPTS = {
    "Machine":            ("What machine or system is this part for?\n*(e.g. CQ Camera System, Creel 1, Wind-Up)*", True),
    "Machine Part":       ("What specific component within that machine?\n*(e.g. Camera 1, Test Board Assembly — or say **skip**)*", False),
    "Part":               ("What is the part name?\n*(e.g. Lens Assembly, Drive Belt — or **skip**)*", False),
    "PDR Number":         ("PDR number? *(or **skip**)*", False),
    "Part Number":        ("Manufacturer / internal part number? *(or **skip**)*", False),
    "Manufacturer":       ("Manufacturer name? *(e.g. Cognex, SEW, SKF — or **skip**)*", False),
    "Model":              ("Manufacturer model or series? *(or **skip**)*", False),
    "Name / Description": ("Description of what this part is and what it does? *(or **skip**)*", False),
    "J-Store Location":   ("J-Store storeroom location code? *(e.g. A3-12 — or **skip**)*", False),
    "General Location":   ("General physical location? *(e.g. Cabinet B, Electrical Room 101 — or **skip**)*", False),
}