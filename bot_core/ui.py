def build_thinking_bubble(html, input_bg, gray, border_col):
    return html.Div(
        html.P(
            "Thinking...",
            style={
                "backgroundColor": input_bg,
                "color": gray,
                "padding": "10px 16px",
                "borderRadius": "18px 18px 18px 4px",
                "display": "inline-block",
                "marginBottom": "8px",
                "fontStyle": "italic",
                "fontSize": "14px",
                "border": f"1px solid {border_col}",
            },
        ),
        id="thinking-bubble",
    )


def build_layout(
    html,
    dcc,
    dark_bg,
    navy,
    yellow,
    white,
    gray,
    panel_bg,
    border_col,
    local_mode,
    cq_report_url,
    bot_name,
):
    return html.Div(
        style={
            "backgroundColor": dark_bg,
            "height": "100vh",
            "overflow": "hidden",
            "display": "flex",
            "flexDirection": "column",
            "fontFamily": "'Segoe UI', Arial, sans-serif",
        },
        children=[
            html.Div(
                style={
                    "backgroundColor": navy,
                    "borderBottom": f"3px solid {yellow}",
                    "padding": "0",
                    "boxShadow": "0 2px 20px rgba(0,0,0,0.5)",
                },
                children=[
                    html.Div(
                        style={
                            "maxWidth": "900px",
                            "margin": "0 auto",
                            "padding": "16px 24px",
                            "display": "flex",
                            "alignItems": "center",
                            "justifyContent": "space-between",
                        },
                        children=[
                            html.Div(
                                style={"display": "flex", "alignItems": "center"},
                                children=[
                                    html.Div(
                                        style={
                                            "width": "42px",
                                            "height": "42px",
                                            "backgroundColor": yellow,
                                            "borderRadius": "50%",
                                            "display": "flex",
                                            "alignItems": "center",
                                            "justifyContent": "center",
                                            "marginRight": "14px",
                                            "fontSize": "20px",
                                            "flexShrink": "0",
                                        },
                                        children="AI",
                                    ),
                                    html.Div(
                                        [
                                            html.H1(
                                                bot_name,
                                                style={
                                                    "color": white,
                                                    "margin": "0",
                                                    "fontSize": "20px",
                                                    "fontWeight": "700",
                                                    "letterSpacing": "0.3px",
                                                },
                                            ),
                                            html.P(
                                                (
                                                    "LOCAL TEST MODE | Dataiku disabled"
                                                    if local_mode
                                                    else "Powered by GPT-5.1 | Metallic Calender US2"
                                                ),
                                                style={
                                                    "color": yellow,
                                                    "margin": "2px 0 0 0",
                                                    "fontSize": "12px",
                                                    "fontWeight": "500",
                                                },
                                            ),
                                        ]
                                    ),
                                ],
                            ),
                            html.A(
                                "Go to CQ Report",
                                href=cq_report_url,
                                target="_blank",
                                style={
                                    "color": yellow,
                                    "textDecoration": "none",
                                    "fontSize": "13px",
                                    "fontWeight": "600",
                                    "border": f"1px solid {yellow}",
                                    "padding": "6px 14px",
                                    "borderRadius": "20px",
                                },
                            ),
                        ],
                    )
                ],
            ),
            html.Div(
                style={
                    "maxWidth": "900px",
                    "margin": "0 auto",
                    "padding": "24px 16px",
                    "display": "flex",
                    "flexDirection": "column",
                    "flex": "1",
                    "overflow": "hidden",
                    "width": "100%",
                },
                children=[
                    html.Div(
                        style={"textAlign": "center", "padding": "20px", "marginBottom": "16px"},
                        children=[
                            html.P(
                                (
                                    "Local test mode loaded. UI is available; Dataiku SQL and LLM actions are disabled."
                                    if local_mode
                                    else "Ask me about CQ production, shift schedules, maintenance, fault messages, CQ20 detail, or rubber pallets."
                                ),
                                style={"color": gray, "fontSize": "14px", "margin": "0"},
                            )
                        ],
                    ),
                    html.Div(
                        id="chat-history",
                        style={
                            "flex": "1",
                            "overflowY": "auto",
                            "padding": "16px",
                            "backgroundColor": panel_bg,
                            "borderRadius": "16px",
                            "border": f"1px solid {border_col}",
                            "marginBottom": "16px",
                            "boxShadow": "0 4px 24px rgba(0,0,0,0.3)",
                        },
                    ),
                    html.Div(
                        style={
                            "display": "flex",
                            "gap": "10px",
                            "alignItems": "center",
                            "backgroundColor": panel_bg,
                            "borderRadius": "16px",
                            "border": f"1px solid {border_col}",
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
                                    "border": "none",
                                    "outline": "none",
                                    "color": white,
                                    "fontSize": "15px",
                                    "padding": "8px 0",
                                    "fontFamily": "'Segoe UI', Arial, sans-serif",
                                },
                            ),
                            dcc.Upload(
                                id="doc-upload",
                                children=html.Button(
                                    "Upload Doc",
                                    style={
                                        "backgroundColor": "transparent",
                                        "color": yellow,
                                        "border": f"1px solid {yellow}",
                                        "borderRadius": "12px",
                                        "padding": "10px 14px",
                                        "fontWeight": "700",
                                        "fontSize": "13px",
                                        "cursor": "pointer",
                                        "flexShrink": "0",
                                        "fontFamily": "'Segoe UI', Arial, sans-serif",
                                    },
                                ),
                                accept=".pdf,.docx,.xlsx,.xls,.csv,.txt,.md",
                                multiple=False,
                                style={"flexShrink": "0"},
                            ),
                            html.Button(
                                "Send",
                                id="send-button",
                                style={
                                    "backgroundColor": yellow,
                                    "color": navy,
                                    "border": "none",
                                    "borderRadius": "12px",
                                    "padding": "10px 20px",
                                    "fontWeight": "700",
                                    "fontSize": "14px",
                                    "cursor": "pointer",
                                    "flexShrink": "0",
                                    "fontFamily": "'Segoe UI', Arial, sans-serif",
                                },
                            ),
                        ],
                    ),
                    dcc.Store(id="pending-question", data=None),
                    dcc.Store(id="chat-memory", data=[]),
                    dcc.Store(id="chart-code-memory", data=None),
                    dcc.Store(id="pending-upload", data=None),
                    dcc.Store(id="pending-export", data=None),
                    dcc.Download(id="chat-export-download"),
                    html.Div(
                        id="upload-modal",
                        style={"display": "none"},
                        children=[
                            dcc.Input(id="doc-description-input", type="text", value=""),
                            html.Button("Save", id="upload-confirm-btn"),
                            html.Button("Cancel", id="upload-cancel-btn"),
                            html.Div(id="upload-filename-label"),
                        ],
                    ),
                ],
            ),
        ],
    )


def register_callbacks(
    app,
    html,
    dcc,
    Input,
    Output,
    State,
    date,
    pd,
    px,
    route_question,
    extract_params,
    extract_pg_params,
    dispatch_standard,
    dispatch_shift_lookup,
    dispatch_maintenance_lookup,
    dispatch_fault_lookup,
    dispatch_cq20_detail,
    dispatch_rubber_lookup,
    dispatch_shift_summary,
    dispatch_downtime_lookup,
    dispatch_scrap_lookup,
    dispatch_doc_lookup,
    dispatch_doc_download,
    dispatch_memory_write,
    dispatch_export_request,
    generate_export_download,
    resolve_pending_doc_download,
    process_uploaded_document,
    get_llm,
    df_series,
    df_roll,
    column_maps,
    ser_schema,
    cq_definitions,
    crew_data_note,
    thinking_bubble,
    navy,
    yellow,
    white,
    gray,
    input_bg,
    border_col,
):
    @app.callback(
        Output("upload-modal", "style"),
        Output("upload-filename-label", "children"),
        Output("pending-upload", "data"),
        Input("doc-upload", "contents"),
        State("doc-upload", "filename"),
        prevent_initial_call=True,
    )
    def show_upload_modal(contents, filename):
        if not contents or not filename:
            return {"display": "none"}, "", None
        return {"display": "block"}, f"File: {filename}", {"contents": contents, "filename": filename}

    @app.callback(
        Output("upload-modal", "style", allow_duplicate=True),
        Output("chat-history", "children", allow_duplicate=True),
        Output("chat-memory", "data", allow_duplicate=True),
        Output("pending-upload", "data", allow_duplicate=True),
        Output("doc-description-input", "value"),
        Input("upload-confirm-btn", "n_clicks"),
        Input("upload-cancel-btn", "n_clicks"),
        State("pending-upload", "data"),
        State("doc-description-input", "value"),
        State("chat-history", "children"),
        State("chat-memory", "data"),
        prevent_initial_call=True,
    )
    def handle_upload(confirm_clicks, cancel_clicks, pending, description, chat_history, memory):
        from dash import ctx

        _ = (confirm_clicks, cancel_clicks)
        hidden = {"display": "none"}
        chat_history = chat_history or []
        memory = memory or []

        if ctx.triggered_id == "upload-cancel-btn":
            return hidden, chat_history, memory, None, ""

        if not pending or not description or not description.strip():
            return hidden, chat_history, memory, None, ""

        ok, msg = process_uploaded_document(
            pending.get("filename"),
            pending.get("contents"),
            description.strip(),
        )

        bubble = html.Div(
            style={"display": "flex", "alignItems": "flex-start", "marginBottom": "12px", "gap": "10px"},
            children=[
                html.Div("AI", style={"width": "32px", "height": "32px", "backgroundColor": yellow, "borderRadius": "50%", "display": "flex", "alignItems": "center", "justifyContent": "center", "fontSize": "12px", "flexShrink": "0", "marginTop": "2px"}),
                html.Div(
                    style={"backgroundColor": input_bg, "color": white, "padding": "10px 16px", "borderRadius": "4px 18px 18px 18px", "fontSize": "14px", "lineHeight": "1.6", "border": f"1px solid {border_col}"},
                    children=dcc.Markdown(msg if ok else f"Upload failed: {msg}", style={"color": white, "margin": "0", "fontSize": "14px"}),
                ),
            ],
        )

        memory = memory + [{"role": "assistant", "content": msg if ok else f"Upload failed: {msg}"}]
        if len(memory) > 10:
            memory = memory[-10:]

        return hidden, chat_history + [bubble], memory, None, ""

    @app.callback(
        Output("chat-history", "children"),
        Output("user-input", "value"),
        Output("pending-question", "data"),
        Output("chat-memory", "data"),
        Output("chart-code-memory", "data"),
        Input("send-button", "n_clicks"),
        Input("user-input", "n_submit"),
        State("user-input", "value"),
        State("chat-history", "children"),
        State("chat-memory", "data"),
        State("chart-code-memory", "data"),
        prevent_initial_call=True,
    )
    def show_thinking(n_clicks, n_submit, user_input, chat_history, memory, chart_code):
        _ = (n_clicks, n_submit)
        if not user_input or not user_input.strip():
            return chat_history or [], "", None, memory or [], chart_code

        chat_history = chat_history or []
        memory = memory or []

        reset_keywords = ["reset", "start over", "new question", "clear", "fresh start"]
        if any(kw in user_input.lower() for kw in reset_keywords):
            reset_bubble = html.Div(
                style={"textAlign": "right", "marginBottom": "12px"},
                children=html.Div(
                    user_input,
                    style={
                        "backgroundColor": navy,
                        "color": white,
                        "padding": "10px 16px",
                        "borderRadius": "18px 18px 4px 18px",
                        "display": "inline-block",
                        "maxWidth": "70%",
                        "fontSize": "14px",
                        "lineHeight": "1.5",
                        "border": f"1px solid {border_col}",
                        "textAlign": "left",
                    },
                ),
            )
            confirm_bubble = html.Div(
                style={"display": "flex", "alignItems": "flex-start", "marginBottom": "12px", "gap": "10px"},
                children=[
                    html.Div(
                        "AI",
                        style={
                            "width": "32px",
                            "height": "32px",
                            "backgroundColor": yellow,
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
                        style={
                            "backgroundColor": input_bg,
                            "color": white,
                            "padding": "10px 16px",
                            "borderRadius": "4px 18px 18px 18px",
                            "fontSize": "14px",
                            "lineHeight": "1.6",
                            "border": f"1px solid {border_col}",
                        },
                        children="Chart memory cleared. What would you like to look at next?",
                    ),
                ],
            )
            return chat_history + [reset_bubble, confirm_bubble], "", None, [], None

        memory = memory + [{"role": "user", "content": user_input}]
        if len(memory) > 10:
            memory = memory[-10:]

        user_bubble = html.Div(
            style={"textAlign": "right", "marginBottom": "12px"},
            children=html.Div(
                user_input,
                style={
                    "backgroundColor": navy,
                    "color": white,
                    "padding": "10px 16px",
                    "borderRadius": "18px 18px 4px 18px",
                    "display": "inline-block",
                    "maxWidth": "70%",
                    "fontSize": "14px",
                    "lineHeight": "1.5",
                    "border": f"1px solid {border_col}",
                    "textAlign": "left",
                },
            ),
        )

        return chat_history + [user_bubble, thinking_bubble], "", user_input, memory, chart_code

    @app.callback(
        Output("chat-history", "children", allow_duplicate=True),
        Output("chat-memory", "data", allow_duplicate=True),
        Output("chart-code-memory", "data", allow_duplicate=True),
        Output("chat-export-download", "data"),
        Output("pending-export", "data"),
        Input("pending-question", "data"),
        State("chat-history", "children"),
        State("chat-memory", "data"),
        State("chart-code-memory", "data"),
        State("pending-export", "data"),
        prevent_initial_call=True,
    )
    def get_llm_response(user_input, chat_history, memory, chart_code, pending_export):
        from dash import no_update

        if not user_input:
            return chat_history or [], memory or [], chart_code, no_update, no_update

        chat_history = chat_history or []
        memory = memory or []

        if chat_history and isinstance(chat_history[-1], dict):
            chat_history = chat_history[:-1]

        ai_response = None
        figure = None
        download_data = no_update
        new_pending_export = no_update

        if pending_export and (user_input or "").strip():
            awaiting = pending_export.get("awaiting")

            if pending_export.get("type") == "doc_download" and awaiting == "doc_selection":
                download_data, pending_after, ai_response = resolve_pending_doc_download(user_input, pending_export)
                new_pending_export = pending_after
            elif awaiting == "format":
                fmt = (user_input or "").strip().lower()
                if fmt in ("pdf", "docx", "word", "txt", "text", "doc"):
                    if fmt in ("word", "doc"):
                        fmt = "docx"
                    if fmt == "text":
                        fmt = "txt"
                    pending_export["format"] = fmt
                    pending_export["awaiting"] = None
                    download_data, ai_response = generate_export_download(pending_export)
                    new_pending_export = None
                else:
                    ai_response = "I did not catch the format. Please say PDF, Word, or Text."
                    new_pending_export = pending_export

        bucket = None
        if ai_response is None:
            bucket = route_question(user_input, memory)
            print(f"ROUTER -> {bucket} for: {user_input}")

        if bucket == "STANDARD_REPORT":
            params = extract_params(user_input, memory)
            if params is None:
                ai_response = (
                    "I understood you want a report, but I could not parse details. "
                    "Please include CQ code, crew, family, or time period."
                )
            else:
                figure, ai_response = dispatch_standard(params, df_series, df_roll, column_maps)
                if figure is None and not ai_response:
                    ai_response = "I could not generate a chart for that request. Please be more specific."

        elif bucket == "SHIFT_LOOKUP":
            params = extract_pg_params(user_input, memory)
            if params is None:
                ai_response = "I could not parse the scheduling question. Please specify date/range or crew."
            else:
                figure, ai_response = dispatch_shift_lookup(params, user_input, memory)

        elif bucket == "MAINTENANCE_LOOKUP":
            params = extract_pg_params(user_input, memory)
            if params is None:
                ai_response = "I could not parse the maintenance question. Please specify date, series, or location."
            else:
                figure, ai_response = dispatch_maintenance_lookup(params, user_input, memory)

        elif bucket == "FAULT_LOOKUP":
            params = extract_pg_params(user_input, memory)
            if params is None:
                ai_response = "I could not parse the fault message question. Please specify series, roll, or date."
            else:
                figure, ai_response = dispatch_fault_lookup(params, user_input, memory)

        elif bucket == "CQ20_DETAIL":
            params = extract_pg_params(user_input, memory)
            if params is None:
                ai_response = "I could not parse the CQ20 detail question. Please specify series or roll."
            else:
                figure, ai_response = dispatch_cq20_detail(params, user_input, memory)

        elif bucket == "RUBBER_LOOKUP":
            params = extract_pg_params(user_input, memory)
            if params is None:
                ai_response = "I could not parse the rubber question. Please specify series, quality code, or date range."
            else:
                figure, ai_response = dispatch_rubber_lookup(params, user_input, memory)

        elif bucket == "SHIFT_SUMMARY":
            params = extract_pg_params(user_input, memory)
            if params is None:
                ai_response = "I could not parse the shift summary request. Please include date and shift context."
            else:
                figure, ai_response = dispatch_shift_summary(params, user_input, memory)

        elif bucket == "DOWNTIME_LOOKUP":
            params = extract_pg_params(user_input, memory)
            if params is None:
                ai_response = "I could not parse the downtime question. Please include date, series, crew, machine, or DT code."
            else:
                figure, ai_response = dispatch_downtime_lookup(params, user_input, memory)

        elif bucket == "SCRAP_LOOKUP":
            params = extract_pg_params(user_input, memory)
            if params is None:
                ai_response = "I could not parse the scrap question. Please include series, date range, crew, or quality."
            else:
                figure, ai_response = dispatch_scrap_lookup(params, user_input, memory)

        elif bucket == "DOC_LOOKUP":
            figure, ai_response = dispatch_doc_lookup(user_input, memory)

        elif bucket == "DOC_DOWNLOAD":
            download_data, pending_data, ai_response = dispatch_doc_download(user_input, memory)
            new_pending_export = pending_data

        elif bucket == "MEMORY_WRITE":
            figure, ai_response = dispatch_memory_write(user_input, memory)

        elif bucket == "EXPORT_REQUEST":
            ai_response, pending_data = dispatch_export_request(user_input, memory, chart_code)
            if pending_data and pending_data.get("format"):
                download_data, msg = generate_export_download(pending_data)
                ai_response = msg
                new_pending_export = None
            elif pending_data:
                new_pending_export = pending_data

        elif bucket == "CLARIFY":
            ai_response = (
                "I can help with CQ reports, shift schedules, shift summaries, downtime, scrap, maintenance, Level 2 messages, CQ20 detail, rubber pallets, document lookup, memory notes, and exports. "
                "Please include a scope like series ID, crew, date range, or CQ code."
            )

        elif bucket == "DATA_LOOKUP":
            try:
                llm = get_llm()
                ser_schema.columns = ["Column", "Type"]
                ser_schema_str = ser_schema.to_string(index=False)

                roll_schema = df_roll.dtypes.reset_index()
                roll_schema.columns = ["Column", "Type"]
                roll_schema_str = roll_schema.to_string(index=False)

                lookup_prompt = (
                    "You are a Python/pandas expert. Answer using df_series and/or df_roll.\n\n"
                    f"df_series schema:\n{ser_schema_str}\n\n"
                    f"df_roll schema:\n{roll_schema_str}\n\n"
                    f"{cq_definitions}\n"
                    f"{crew_data_note}\n"
                    "Key rules:\n"
                    "- DateMfg is datetime, use _Year and _Month for filtering\n"
                    "- CQ % = sum(CQ_Length) / sum(TotalLength) * 100\n"
                    "- Family is categorical; use _Family\n"
                    "- For crew-specific questions, use df_roll grouped by _Crew\n"
                    f"- Today is {date.today().strftime('%B %d, %Y')}\n\n"
                    f"User question: {user_input}\n\n"
                    "Write short Python. Store answer in RESULT string. No imports, no print. Return code only."
                )

                completion = llm.new_completion()
                completion.with_message(lookup_prompt)
                code_response = completion.execute()
                generated_code = code_response.text.strip().replace("```python", "").replace("```", "").strip()

                local_vars = {"df_series": df_series, "df_roll": df_roll, "pd": pd}
                exec(generated_code, local_vars)
                result = local_vars.get("RESULT", "No result returned.")

                ai_response = str(result)
            except Exception as e:
                ai_response = f"Error looking up data: {str(e)}"

        elif bucket == "CUSTOM_CHART":
            try:
                llm = get_llm()
                ser_schema.columns = ["Column", "Type"]
                ser_schema_str = ser_schema.to_string(index=False)

                roll_schema = df_roll.dtypes.reset_index()
                roll_schema.columns = ["Column", "Type"]
                roll_schema_str = roll_schema.to_string(index=False)

                chart_context = ""
                if chart_code:
                    chart_context = (
                        "The user previously generated this chart code:\n"
                        f"{chart_code}\n\n"
                        "If user asks to modify this chart, update that code.\n\n"
                    )

                chart_prompt = (
                    "You are a Python/pandas expert. Create a chart using df_series and/or df_roll.\n\n"
                    f"df_series schema:\n{ser_schema_str}\n\n"
                    f"df_roll schema:\n{roll_schema_str}\n\n"
                    f"{cq_definitions}\n"
                    f"{crew_data_note}\n"
                    "Use _Year/_Month for time filtering. Use df_roll for crew charts.\n\n"
                    f"{chart_context}"
                    f"User request: {user_input}\n\n"
                    "Write Python with pandas and plotly.express (px). Store figure in FIGURE. No imports, no print."
                )

                completion = llm.new_completion()
                completion.with_message(chart_prompt)
                code_response = completion.execute()
                generated_code = code_response.text.strip().replace("```python", "").replace("```", "").strip()

                local_vars = {"df_series": df_series, "df_roll": df_roll, "pd": pd, "px": px}
                exec(generated_code, local_vars)
                figure = local_vars.get("FIGURE", None)
                chart_code = generated_code
                ai_response = "Chart generated based on your request."
            except Exception as e:
                ai_response = f"Error generating chart: {str(e)}"
                figure = None

        if ai_response is None:
            ai_response = "I was not sure how to handle that. Please rephrase."

        memory = memory + [{"role": "assistant", "content": ai_response}]
        if len(memory) > 10:
            memory = memory[-10:]

        ai_bubble = html.Div(
            style={"display": "flex", "alignItems": "flex-start", "marginBottom": "12px", "gap": "10px"},
            children=[
                html.Div(
                    "AI",
                    style={
                        "width": "32px",
                        "height": "32px",
                        "backgroundColor": yellow,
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
                    style={"maxWidth": "75%", "display": "flex", "flexDirection": "column", "gap": "10px"},
                    children=[
                        html.Div(
                            style={
                                "backgroundColor": input_bg,
                                "color": white,
                                "padding": "10px 16px",
                                "borderRadius": "4px 18px 18px 18px",
                                "fontSize": "14px",
                                "lineHeight": "1.6",
                                "border": f"1px solid {border_col}",
                            },
                            children=dcc.Markdown(
                                ai_response,
                                style={"color": white, "margin": "0", "fontSize": "14px", "lineHeight": "1.6"},
                            ),
                        ),
                        dcc.Graph(
                            figure=figure,
                            config={"displayModeBar": True, "toImageButtonOptions": {"format": "png", "filename": "mcal_cq_chart"}},
                            style={"borderRadius": "12px", "overflow": "hidden"},
                        )
                        if figure is not None
                        else None,
                    ],
                ),
            ],
        )

        return chat_history + [ai_bubble], memory, chart_code, download_data, new_pending_export

def build_mcal_layout(
    html,
    dcc,
    dark_bg,
    navy,
    yellow,
    gray,
    white,
    input_bg,
    panel_bg,
    border_col,
    local_mode,
    cq_report_url,
    folder_structure,
):
    return html.Div(
        style={
            "backgroundColor": dark_bg,
            "height": "100vh",
            "overflow": "hidden",
            "display": "flex",
            "flexDirection": "column",
            "fontFamily": "'Segoe UI', Arial, sans-serif",
        },
        children=[
            
            # Header
            html.Div(
                style={
                    "backgroundColor": navy,
                    "borderBottom": f"3px solid {yellow}",
                    "padding": "0",
                    "boxShadow": "0 2px 20px rgba(0,0,0,0.5)",
                },
                children=[
                    html.Div(
                        style={
                            "maxWidth": "900px",
                            "margin": "0 auto",
                            "padding": "16px 24px",
                            "display": "flex",
                            "alignItems": "center",
                            "justifyContent": "space-between",
                        },
                        children=[
                            html.Div(
                                style={"display": "flex", "alignItems": "center"},
                                children=[
                                    html.Div(
                                        style={
                                            "width": "42px",
                                            "height": "42px",
                                            "backgroundColor": yellow,
                                            "borderRadius": "50%",
                                            "display": "flex",
                                            "alignItems": "center",
                                            "justifyContent": "center",
                                            "marginRight": "14px",
                                            "fontSize": "20px",
                                            "flexShrink": "0",
                                        },
                                        children="AI",
                                    ),
                                    html.Div([
                                        html.H1(
                                            "MCal AI Assistant",
                                            style={
                                                "color": white,
                                                "margin": "0",
                                                "fontSize": "20px",
                                                "fontWeight": "700",
                                                "letterSpacing": "0.3px",
                                            },
                                        ),
                                        html.P(
                                            (
                                                "LOCAL TEST MODE | Dataiku disabled"
                                                if local_mode
                                                else "Powered by GPT-5.1 | Metallic Calender US2"
                                            ),
                                            style={
                                                "color": yellow,
                                                "margin": "2px 0 0 0",
                                                "fontSize": "12px",
                                                "fontWeight": "500",
                                            },
                                        ),
                                    ]),
                                ],
                            ),
                            html.A(
                                "Go to CQ Report",
                                href=cq_report_url,
                                target="_blank",
                                style={
                                    "color": yellow,
                                    "textDecoration": "none",
                                    "fontSize": "13px",
                                    "fontWeight": "600",
                                    "border": f"1px solid {yellow}",
                                    "padding": "6px 14px",
                                    "borderRadius": "20px",
                                },
                            ),
                        ],
                    )
                ],
            ),
            # Main body
            html.Div(
                style={
                    "maxWidth": "900px",
                    "margin": "0 auto",
                    "padding": "24px 16px",
                    "display": "flex",
                    "flexDirection": "column",
                    "flex": "1",
                    "overflow": "hidden",
                    "width": "100%",
                },
                children=[
                    html.Div(
                        style={"textAlign": "center", "padding": "20px", "marginBottom": "16px"},
                        children=[
                            html.P(
                                (
                                    "Local test mode loaded. UI is available; Dataiku SQL and LLM actions are disabled."
                                    if local_mode
                                    else "Ask me about CQ production, shift schedules, maintenance, fault messages, CQ20 detail, or rubber pallets."
                                ),
                                style={"color": gray, "fontSize": "14px", "margin": "0"},
                            )
                        ],
                    ),
                    html.Div(
                        id="chat-history",
                        style={
                            "flex": "1",
                            "overflowY": "auto",
                            "padding": "16px",
                            "backgroundColor": panel_bg,
                            "borderRadius": "16px",
                            "border": f"1px solid {border_col}",
                            "marginBottom": "16px",
                            "boxShadow": "0 4px 24px rgba(0,0,0,0.3)",
                        },
                    ),
                    html.Div(
                        style={
                            "display": "flex",
                            "gap": "10px",
                            "alignItems": "center",
                            "backgroundColor": panel_bg,
                            "borderRadius": "16px",
                            "border": f"1px solid {border_col}",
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
                                    "border": "none",
                                    "outline": "none",
                                    "color": white,
                                    "fontSize": "15px",
                                    "padding": "8px 0",
                                    "fontFamily": "'Segoe UI', Arial, sans-serif",
                                },
                            ),
                            dcc.Upload(
                                id="doc-upload",
                                children=html.Div(
                                    "📎",
                                    style={
                                        "fontSize": "20px",
                                        "cursor": "pointer",
                                        "padding": "6px 10px",
                                        "borderRadius": "8px",
                                        "color": gray,
                                    },
                                ),
                                accept=".pdf,.docx,.xlsx,.xls,.csv,.txt,.md",
                                multiple=False,
                                style={"flexShrink": "0"},
                            ),
                            html.Button(
                                "Send",
                                id="send-button",
                                style={
                                    "backgroundColor": yellow,
                                    "color": navy,
                                    "border": "none",
                                    "borderRadius": "12px",
                                    "padding": "10px 20px",
                                    "fontWeight": "700",
                                    "fontSize": "14px",
                                    "cursor": "pointer",
                                    "flexShrink": "0",
                                    "fontFamily": "'Segoe UI', Arial, sans-serif",
                                },
                            ),
                        ],
                    ),
                    dcc.Store(id="pending-question", data=None),
                    dcc.Store(id="chat-memory", data=[]),
                    dcc.Store(id="chart-code-memory", data=None),
                    dcc.Store(id="pending-upload", data=None),
                    dcc.Store(id="pending-export", data=None),
                    dcc.Download(id="chat-export-download"),
                    # Description modal — appears after file drop
                    html.Div(
                        id="upload-modal",
                        style={
                            "display": "none",
                            "position": "fixed",
                            "top": "0",
                            "left": "0",
                            "width": "100%",
                            "height": "100%",
                            "backgroundColor": "rgba(0,0,0,0.6)",
                            "zIndex": "1000",
                            "justifyContent": "center",
                            "alignItems": "center",
                        },
                        children=[
                            html.Div(
                                style={
                                    "backgroundColor": panel_bg,
                                    "border": f"1px solid {border_col}",
                                    "borderRadius": "16px",
                                    "padding": "28px",
                                    "width": "440px",
                                    "boxShadow": "0 8px 32px rgba(0,0,0,0.5)",
                                },
                                children=[
                                    html.H3(
                                        "Save Document",
                                        style={"color": white, "margin": "0 0 6px 0",
                                               "fontSize": "17px", "fontWeight": "700"},
                                    ),
                                    html.P(
                                        id="upload-filename-label",
                                        style={"color": yellow, "fontSize": "13px", "margin": "0 0 16px 0"},
                                    ),
                                    html.P("Your name:", style={"color": gray, "fontSize": "13px", "margin": "0 0 6px 0"}),
                                    dcc.Input(
                                        id="doc-uploader-name",
                                        placeholder="e.g. John Smith",
                                        type="text",
                                        style={
                                            "width": "100%", "backgroundColor": input_bg,
                                            "border": f"1px solid {border_col}", "borderRadius": "8px",
                                            "color": white, "fontSize": "14px", "padding": "10px 12px",
                                            "outline": "none", "boxSizing": "border-box",
                                            "fontFamily": "'Segoe UI', Arial, sans-serif",
                                            "marginBottom": "12px",
                                        },
                                    ),
                                    html.P("Group folder:", style={"color": gray, "fontSize": "13px", "margin": "0 0 6px 0"}),
                                    dcc.Dropdown(
                                        id="folder-select",
                                        options=[{"label": f, "value": f} for f in folder_structure],
                                        placeholder="Select a folder...",
                                        style={
                                            "backgroundColor": input_bg, "color": navy,
                                            "border": f"1px solid {border_col}", "borderRadius": "8px",
                                            "marginBottom": "12px", "fontSize": "14px",
                                        },
                                    ),
                                    html.Div(
                                        id="subfolder-row",
                                        style={"display": "none", "marginBottom": "12px"},
                                        children=[
                                            html.P("Subfolder:", style={"color": gray, "fontSize": "13px", "margin": "0 0 6px 0"}),
                                            dcc.Dropdown(
                                                id="subfolder-select",
                                                options=[],
                                                placeholder="Select a subfolder...",
                                                style={
                                                    "backgroundColor": input_bg, "color": navy,
                                                    "border": f"1px solid {border_col}", "borderRadius": "8px",
                                                    "fontSize": "14px",
                                                },
                                            ),
                                        ],
                                    ),
                                    html.P(
                                        "Document description (help the bot know when to use this):",
                                        style={"color": gray, "fontSize": "13px", "margin": "0 0 6px 0"},
                                    ),
                                    dcc.Input(
                                        id="doc-description-input",
                                        placeholder="e.g. Winch maintenance manual for ZPMC13",
                                        type="text",
                                        style={
                                            "width": "100%", "backgroundColor": input_bg,
                                            "border": f"1px solid {border_col}", "borderRadius": "8px",
                                            "color": white, "fontSize": "14px", "padding": "10px 12px",
                                            "outline": "none", "boxSizing": "border-box",
                                            "fontFamily": "'Segoe UI', Arial, sans-serif",
                                        },
                                    ),
                                    html.Div(
                                        style={"display": "flex", "gap": "10px",
                                               "marginTop": "18px", "justifyContent": "flex-end"},
                                        children=[
                                            html.Button("Cancel", id="upload-cancel-btn", style={
                                                "backgroundColor": "transparent", "color": gray,
                                                "border": f"1px solid {border_col}", "borderRadius": "10px",
                                                "padding": "8px 18px", "cursor": "pointer", "fontSize": "13px",
                                                "fontFamily": "'Segoe UI', Arial, sans-serif",
                                            }),
                                            html.Button("Save Document", id="upload-confirm-btn", style={
                                                "backgroundColor": yellow, "color": navy, "border": "none",
                                                "borderRadius": "10px", "padding": "8px 18px", "cursor": "pointer",
                                                "fontWeight": "700", "fontSize": "13px",
                                                "fontFamily": "'Segoe UI', Arial, sans-serif",
                                            }),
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

def register_mcal_callbacks(
    app,
    *,
    BORDER_COL,
    CQ_COLUMN_SEMANTICS,
    CQ_DEFINITIONS,
    CREW_DATA_NOTE,
    FOLDER_STRUCTURE,
    INPUT_BG,
    Input,
    MAX_TABULAR_ROWS,
    NAVY,
    Output,
    State,
    WHITE,
    YELLOW,
    _BOT_DOCS_FOLDER,
    _build_prompt,
    _build_system_context,
    _chunk_text_into_sections,
    _detect_export_format,
    _extract_text,
    _format_memory,
    _generate_doc_overview,
    _generate_export_file,
    _get_data,
    _index_document_sections,
    _llm_complete,
    _load_bot_memory,
    _load_doc_file,
    _load_doc_index,
    _load_tabular_sheets,
    _normalize_sheets,
    _sandbox_exec,
    _save_bot_memory,
    _save_doc_dataframe,
    _save_doc_file,
    _save_doc_index,
    _save_doc_text,
    _send_notification_email,
    dataiku,
    date,
    datetime,
    dcc,
    dispatch_cq20_detail,
    dispatch_doc_download,
    dispatch_doc_lookup,
    dispatch_downtime_lookup,
    dispatch_export_request,
    dispatch_fault_lookup,
    dispatch_maintenance_lookup,
    dispatch_memory_write,
    dispatch_rubber_lookup,
    dispatch_scrap_lookup,
    dispatch_shift_lookup,
    dispatch_shift_summary,
    dispatch_standard,
    extract_params,
    extract_pg_params,
    html,
    logger,
    no_update,
    pd,
    px,
    re,
    route_question,
    thinking_bubble,
    traceback,
):
    def _strip_copy_suffix(filename: str) -> str:
        """Strip browser copy suffixes like ' (1)', ' (2)' before the extension."""
        return re.sub(r'\s*\(\d+\)(?=\.[^.]+$)', '', filename)
    
    # ---------------------------------------------------------------------------
    # Callbacks
    # ---------------------------------------------------------------------------
    
    # ---------------------------------------------------------------------------
    # Session init — force fresh memory read on every page load
    # ---------------------------------------------------------------------------
    @app.callback(
        Output("session-init", "data"),
        Input("session-init", "data"),
        prevent_initial_call=False,   # ← this is what makes it fire on page load
    )
    def init_session(already_init):
        global _bot_memory_cache, _doc_index_cache
        _bot_memory_cache = None   # clear the cache
        _doc_index_cache = None    # clear the doc cache too
        _load_bot_memory()         # read fresh from disk
        _load_doc_index()          # read fresh from disk
        logger.info("Session initialized — memory and doc index reloaded from disk")
        return True
    
    
    # ---------------------------------------------------------------------------
    # Upload callbacks
    # ---------------------------------------------------------------------------
    @app.callback(
        Output("upload-modal", "style"),
        Output("upload-filename-label", "children"),
        Output("pending-upload", "data"),
        Input("doc-upload", "contents"),
        State("doc-upload", "filename"),
        prevent_initial_call=True,
    )
    def show_upload_modal(contents, filename):
        """When a file is dropped, show the description modal."""
        if not contents or not filename:
            return {"display": "none"}, "", None
    
        return (
            {
                "display": "flex",
                "position": "fixed",
                "top": "0",
                "left": "0",
                "width": "100%",
                "height": "100%",
                "backgroundColor": "rgba(0,0,0,0.6)",
                "zIndex": "1000",
                "justifyContent": "center",
                "alignItems": "center",
            },
            f"📄 {filename}",
            {"contents": contents, "filename": filename},
        )
    
    @app.callback(
        Output("subfolder-select", "options"),
        Output("subfolder-select", "value"),
        Output("subfolder-row", "style"),
        Input("folder-select", "value"),
        prevent_initial_call=True,
    )
    def update_subfolder_options(folder):
        if not folder:
            return [], None, {"display": "none"}
        subfolders = FOLDER_STRUCTURE.get(folder, [])
        if subfolders:
            options = [{"label": s, "value": s} for s in subfolders]
            return options, None, {"display": "block", "marginBottom": "12px"}
        return [], None, {"display": "none"}
    
    @app.callback(
        Output("upload-modal", "style", allow_duplicate=True),
        Output("chat-history", "children", allow_duplicate=True),
        Output("chat-memory", "data", allow_duplicate=True),
        Output("pending-upload", "data", allow_duplicate=True),
        Output("doc-description-input", "value"),
        Output("doc-uploader-name", "value"),
        Output("folder-select", "value"),
        Output("subfolder-select", "value", allow_duplicate=True),
        Output("pending-doc-index", "data"),              # ← NEW output
        Input("upload-confirm-btn", "n_clicks"),
        Input("upload-cancel-btn", "n_clicks"),
        State("pending-upload", "data"),
        State("doc-description-input", "value"),
        State("doc-uploader-name", "value"),
        State("folder-select", "value"),
        State("subfolder-select", "value"),
        State("chat-history", "children"),
        State("chat-memory", "data"),
        prevent_initial_call=True,
    )
    def handle_upload_confirm(confirm_clicks, cancel_clicks, pending, description,
                              uploader_name, folder, subfolder,
                              chat_history, memory):
        from dash import ctx
        hidden_style = {"display": "none"}
        chat_history = chat_history or []
        memory       = memory or []
        reset = (hidden_style, chat_history, memory, None, "", "", None, None, None)
    
        if ctx.triggered_id == "upload-cancel-btn":
            return reset
    
        # Validate required fields
        missing = []
        if not uploader_name or not uploader_name.strip():
            missing.append("your name")
        if not folder:
            missing.append("a group folder")
        if FOLDER_STRUCTURE.get(folder) and not subfolder:
            missing.append(f"a subfolder (required for {folder})")
        if not description or not description.strip():
            missing.append("a description")
    
        if missing or not pending:
            msg = f"⚠️ Please fill in: {', '.join(missing)}." if missing else "⚠️ No file pending."
            return (
                {"display": "flex", "position": "fixed", "top": "0", "left": "0",
                 "width": "100%", "height": "100%", "backgroundColor": "rgba(0,0,0,0.6)",
                 "zIndex": "1000", "justifyContent": "center", "alignItems": "center"},
                chat_history, memory, pending,
                description, uploader_name, folder, subfolder, None,
            )
    
        try:
            import base64
            content_type, content_string = pending["contents"].split(",", 1)
            file_bytes    = base64.b64decode(content_string)
            filename      = pending["filename"]
            uploader_name = uploader_name.strip()
            description   = description.strip()
            folder        = folder.strip()
            subfolder     = (subfolder or "").strip()
    
            extracted_text = _extract_text(filename, file_bytes)
    
            base_name     = filename.rsplit(".", 1)[0]
            text_filename = base_name + "_extracted.txt"
            if subfolder:
                file_path = f"{folder}/{subfolder}/{filename}"
                text_path = f"{folder}/{subfolder}/{text_filename}"
            else:
                file_path = f"{folder}/{filename}"
                text_path = f"{folder}/{text_filename}"
    
            if not extracted_text:
                # Can't index — show error immediately, no background work needed
                err_bubble = html.Div(
                    style={"display": "flex", "alignItems": "flex-start",
                           "marginBottom": "12px", "gap": "10px"},
                    children=[
                        html.Div("AI", style={
                            "width": "32px", "height": "32px", "backgroundColor": YELLOW,
                            "borderRadius": "50%", "display": "flex", "alignItems": "center",
                            "justifyContent": "center", "fontSize": "12px",
                            "flexShrink": "0", "marginTop": "2px",
                        }),
                        html.Div(
                            style={"backgroundColor": INPUT_BG, "color": WHITE,
                                   "padding": "10px 16px", "borderRadius": "4px 18px 18px 18px",
                                   "fontSize": "14px", "lineHeight": "1.6",
                                   "border": f"1px solid {BORDER_COL}"},
                            children=f"⚠️ Could not extract text from **{filename}**. The file may be empty or unsupported.",
                        ),
                    ],
                )
                return hidden_style, chat_history + [err_bubble], memory, None, "", "", None, None, None
    
            # Save the raw file and extracted text to the managed folder now
            # so the indexing callback can read them without re-decoding
            _save_doc_file(file_path, file_bytes)
            _save_doc_text(text_path, extracted_text)
    
            # ── Tabular file detection ────────────────────────────────────────────────
            is_tabular    = False
            data_path     = None
            sheet_meta    = []
            ext = filename.rsplit(".", 1)[-1].lower()
    
            if ext in ("xlsx", "xls", "csv"):
                sheets, was_truncated, original_rows = _load_tabular_sheets(file_bytes, filename)
                if sheets:
                    # ── Normalize: merge sheets with matching schemas ──────────
                    sheets, was_merged, merge_info = _normalize_sheets(sheets)
                    # ──────────────────────────────────────────────────────────
    
                    is_tabular = True
                    base_name  = filename.rsplit(".", 1)[0]
                    data_path  = (
                        f"{folder}/{subfolder}/{base_name}_data.json"
                        if subfolder else
                        f"{folder}/{base_name}_data.json"
                    )
                    _save_doc_dataframe(data_path, sheets)
                    for sheet_name, df in sheets.items():
                        sheet_meta.append({
                            "name":    sheet_name,
                            "rows":    len(df),
                            "cols":    len(df.columns),
                            "columns": [str(c) for c in df.columns],
                            "merged":  was_merged,
                        })
                    if was_truncated:
                        logger.warning(
                            "File %s was truncated from %d to %d rows",
                            filename, original_rows,
                            sum(s["rows"] for s in sheet_meta),
                        )
                    
    
            # Save a placeholder entry to the index so it exists before indexing starts
            entries = _load_doc_index()
            base_fn = _strip_copy_suffix(filename).lower()
            entries = [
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
            _save_doc_index(entries)
    
            _send_notification_email(
                subject=f"[MCal Bot] New Document Uploaded: {filename}",
                body=(
                    f"File       : {filename}\n"
                    f"Uploaded by: {uploader_name}\n"
                    f"Location   : {folder}{'/' + subfolder if subfolder else ''}\n"
                    f"Description: {description}\n"
                    f"Size       : {len(extracted_text):,} characters extracted\n"
                    f"Timestamp  : {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
                ),
            )
    
            # Build truncation warning if needed
            truncation_note = ""
            if is_tabular and sheet_meta:
                if was_merged:
                    sheet_summary = (
                        f"Merged into 1 table: {sheet_meta[0]['rows']:,} rows × "
                        f"{sheet_meta[0]['cols']} cols | {merge_info}"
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
                        f"truncated to {MAX_TABULAR_ROWS:,} rows to stay within the query limit."
                    )
    
            # Show the "in progress" bubble immediately
            progress_bubble = html.Div(
                id="doc-index-progress-bubble",
                style={"display": "flex", "alignItems": "flex-start",
                       "marginBottom": "12px", "gap": "10px"},
                children=[
                    html.Div("AI", style={
                        "width": "32px", "height": "32px", "backgroundColor": YELLOW,
                        "borderRadius": "50%", "display": "flex", "alignItems": "center",
                        "justifyContent": "center", "fontSize": "12px",
                        "flexShrink": "0", "marginTop": "2px",
                    }),
                    html.Div(
                        style={"backgroundColor": INPUT_BG, "color": WHITE,
                               "padding": "10px 16px", "borderRadius": "4px 18px 18px 18px",
                               "fontSize": "14px", "lineHeight": "1.6",
                               "border": f"1px solid {BORDER_COL}"},
                        children=dcc.Markdown(
                            f"📄 **{filename}** received — indexing in progress...\n\n"
                            f"Breaking the document into sections and generating keywords. "
                            f"This may take a minute for large files ({len(extracted_text):,} chars extracted)."
                            f"{truncation_note}",
                            style={"color": WHITE, "margin": "0", "fontSize": "14px"},
                        ),
                    ),
                ],
            )
    
            memory = memory + [{"role": "assistant", "content": f"Indexing {filename}..."}]
            if len(memory) > 10:
                memory = memory[-10:]
    
            # Pass everything the indexing callback needs via the store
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
                hidden_style,
                chat_history + [progress_bubble],
                memory,
                None, "", "", None, None,
                index_payload,    # ← triggers the indexing callback
            )
    
        except Exception as e:
            logger.error("Upload processing failed: %s", e)
            return hidden_style, chat_history, memory, None, "", "", None, None, None
    
    
    # ---------------------------------------------------------------------------
    # Doc indexing — fires after handle_upload_confirm stores the payload
    # ---------------------------------------------------------------------------
    @app.callback(
        Output("chat-history", "children", allow_duplicate=True),
        Output("chat-memory", "data", allow_duplicate=True),
        Output("pending-doc-index", "data", allow_duplicate=True),
        Input("pending-doc-index", "data"),
        State("chat-history", "children"),
        State("chat-memory", "data"),
        prevent_initial_call=True,
    )
    def run_doc_indexing(payload, chat_history, memory):
        """Runs LLM section indexing in the background after upload confirmation."""
        if not payload:
            return no_update, no_update, no_update
    
        chat_history = chat_history or []
        memory       = memory or []
    
        filename      = payload["filename"]
        description   = payload["description"]
        folder        = payload["folder"]
        subfolder     = payload["subfolder"]
        uploader_name = payload["uploader_name"]
        text_path     = payload["text_path"]
    
        # Load the extracted text that was already saved
        extracted_text = ""
        try:
            if dataiku is not None:
                docs_folder = dataiku.Folder(_BOT_DOCS_FOLDER)
                with docs_folder.get_download_stream(text_path) as f:
                    extracted_text = f.read().decode("utf-8")
            else:
                with open(f"/tmp/{text_path}", "r", encoding="utf-8") as f:
                    extracted_text = f.read()
        except Exception as e:
            logger.error("Indexing callback could not read extracted text: %s", e)
    
        doc_overview = ""
        all_keywords = []
        sec_count    = 0
    
        if extracted_text:
            try:
                raw_sections     = _chunk_text_into_sections(extracted_text, max_sections=15)
                indexed_sections = _index_document_sections(filename, description, raw_sections)
                doc_overview     = _generate_doc_overview(filename, description, indexed_sections)
                all_keywords     = list({
                    kw for sec in indexed_sections for kw in sec.get("keywords", [])
                })
                sec_count = len(indexed_sections)
    
                # Update the index entry with the new section data
                entries = _load_doc_index()
                for e in entries:
                    if e.get("text_path") == text_path:
                        e["sections"]     = indexed_sections
                        e["doc_overview"] = doc_overview
                        e["keywords"]     = all_keywords
                        break
                _save_doc_index(entries)
    
                # Write to bot memory so the router knows this doc exists
                loc = f"{folder}/{subfolder}" if subfolder else folder
                mem_entries = _load_bot_memory()
                mem_entries.append({
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "type":      "doc",
                    "content": (
                        f"Document '{filename}' saved to {loc}. "
                        f"{doc_overview} "
                        f"Keywords: {', '.join(all_keywords[:20])}"
                    ),
                })
                _save_bot_memory(mem_entries)
    
                logger.info("Indexing complete: %s — %d sections, %d keywords",
                            filename, sec_count, len(all_keywords))
    
            except Exception as e:
                logger.error("Indexing failed for %s: %s", filename, e)
    
        # Replace the "in progress" bubble with the final confirmation
        kw_preview = (
            f"\n\n📚 **{sec_count} sections indexed** | **{len(all_keywords)} keywords**\n\n"
            f"**Document overview:** {doc_overview}"
        ) if doc_overview else ""
    
        location = f"{folder}/{subfolder}" if subfolder else folder
        final_msg = (
            f"✅ **{filename}** indexed and ready.\n\n"
            f"📁 Saved to **{location}** by {uploader_name}\n\n"
            f"**Description:** {description}"
            f"{kw_preview}\n\n"
            "You can now ask questions about this document."
        )
    
        final_bubble = html.Div(
            style={"display": "flex", "alignItems": "flex-start",
                   "marginBottom": "12px", "gap": "10px"},
            children=[
                html.Div("AI", style={
                    "width": "32px", "height": "32px", "backgroundColor": YELLOW,
                    "borderRadius": "50%", "display": "flex", "alignItems": "center",
                    "justifyContent": "center", "fontSize": "12px",
                    "flexShrink": "0", "marginTop": "2px",
                }),
                html.Div(
                    style={"backgroundColor": INPUT_BG, "color": WHITE,
                           "padding": "10px 16px", "borderRadius": "4px 18px 18px 18px",
                           "fontSize": "14px", "lineHeight": "1.6",
                           "border": f"1px solid {BORDER_COL}"},
                    children=dcc.Markdown(final_msg, style={"color": WHITE, "margin": "0",
                                                             "fontSize": "14px"}),
                ),
            ],
        )
    
        # Remove the "indexing in progress" bubble and add the final one
        updated_history = [
            b for b in chat_history
            if not (isinstance(b, dict) and b.get("props", {}).get("id") == "doc-index-progress-bubble")
        ]
        updated_history.append(final_bubble)
    
        memory = memory + [{"role": "assistant", "content": final_msg}]
        if len(memory) > 10:
            memory = memory[-10:]
    
        return updated_history, memory, None   # None clears the store
    
    
    @app.callback(
        Output("chat-history", "children"),
        Output("user-input", "value"),
        Output("pending-question", "data"),
        Output("chat-memory", "data"),
        Output("chart-code-memory", "data"),
        Input("send-button", "n_clicks"),
        Input("user-input", "n_submit"),
        State("user-input", "value"),
        State("chat-history", "children"),
        State("chat-memory", "data"),
        State("chart-code-memory", "data"),
        prevent_initial_call=True,
    )
    def show_thinking(n_clicks, n_submit, user_input, chat_history, memory, chart_code):
        if not user_input or not user_input.strip():
            return chat_history or [], "", None, memory or [], chart_code
    
        chat_history = chat_history or []
        memory = memory or []
    
        # Reset keywords
        reset_keywords = ["reset", "start over", "new question", "clear", "fresh start"]
        if any(kw in user_input.lower() for kw in reset_keywords):
            logger.info("Chat reset requested")
            reset_bubble = html.Div(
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
                        "fontSize": "14px",
                        "lineHeight": "1.5",
                        "border": f"1px solid {BORDER_COL}",
                        "textAlign": "left",
                    },
                ),
            )
            confirm_bubble = html.Div(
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
                        style={
                            "backgroundColor": INPUT_BG,
                            "color": WHITE,
                            "padding": "10px 16px",
                            "borderRadius": "4px 18px 18px 18px",
                            "fontSize": "14px",
                            "lineHeight": "1.6",
                            "border": f"1px solid {BORDER_COL}",
                        },
                        children="Chart memory cleared. What would you like to look at next?",
                    ),
                ],
            )
            return chat_history + [reset_bubble, confirm_bubble], "", None, [], None
    
        # Append to memory (increased window from 6 to 10 for better multi-turn)
        memory = memory + [{"role": "user", "content": user_input}]
        if len(memory) > 10:
            memory = memory[-10:]
    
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
                    "fontSize": "14px",
                    "lineHeight": "1.5",
                    "border": f"1px solid {BORDER_COL}",
                    "textAlign": "left",
                },
            ),
        )
    
        return chat_history + [user_bubble, thinking_bubble], "", user_input, memory, chart_code
    
    
    @app.callback(
        Output("chat-history", "children", allow_duplicate=True),
        Output("chat-memory", "data", allow_duplicate=True),
        Output("chart-code-memory", "data", allow_duplicate=True),
        Output("chat-export-download", "data"),
        Output("pending-export", "data"),
        Input("pending-question", "data"),
        State("chat-history", "children"),
        State("chat-memory", "data"),
        State("chart-code-memory", "data"),
        State("pending-export", "data"),
        prevent_initial_call=True,
    )
    def get_llm_response(user_input, chat_history, memory, chart_code, pending_export):
        if not user_input:
            return chat_history or [], memory or [], chart_code, no_update, no_update
    
        chat_history = chat_history or []
        memory = memory or []
    
        # Remove thinking bubble
        if chat_history and isinstance(chat_history[-1], dict):
            chat_history = chat_history[:-1]
    
        ai_response = None
        figure      = None
        download_data      = no_update
        new_pending_export = no_update
        handled = False
    
    
        # ── Intercept: pending export / doc download selection ───────────────────
        if pending_export and user_input:
            awaiting = pending_export.get("awaiting")
    
            # Doc download — user is picking which file to download
            if pending_export.get("type") == "doc_download" and awaiting == "doc_selection":
                num_match = re.match(r'^\s*(\d+)\b', user_input.strip())
                if num_match:
                    idx = int(num_match.group(1)) - 1
                    entries = pending_export.get("entries", [])
                    if 0 <= idx < len(entries):
                        entry      = entries[idx]
                        file_bytes = _load_doc_file(entry)
                        if file_bytes:
                            download_data      = dcc.send_bytes(file_bytes, entry["filename"])
                            ai_response        = f"⬇️ Downloading **{entry['filename']}** now."
                            new_pending_export = None
                        else:
                            ai_response        = f"Found **{entry['filename']}** but could not read the file."
                            new_pending_export = None
                    else:
                        ai_response       = f"Please reply with a number between 1 and {len(entries)}."
                        new_pending_export = pending_export
                else:
                    ai_response        = "Please reply with the number of the document you want."
                    new_pending_export  = pending_export
                handled = True
    
            # Export — user is picking which response to export
            elif awaiting == "selection":
                num_match = re.match(r'^\s*([123])\b', user_input.strip())
                detected_fmt = _detect_export_format(user_input)
                if num_match:
                    idx = int(num_match.group(1)) - 1
                    candidates = pending_export.get("candidates", [])
                    if 0 <= idx < len(candidates):
                        selected = candidates[idx]
                        pending_export["content"] = selected["content"]
                        pending_export["title"] = (
                            re.sub(r'[*#]', '', selected["label"]).strip()[:80]
                        )
                        pending_export.pop("candidates", None)
                        if detected_fmt:
                            pending_export["format"]   = detected_fmt
                            pending_export["awaiting"] = None
                            df_series, df_roll, _col_maps = _get_data()
                            download_data, ai_response = _generate_export_file(
                                pending_export, df_series, df_roll
                            )
                            new_pending_export = None
                        else:
                            pending_export["awaiting"] = "format"
                            ai_response = (
                                f"Got it — exporting **{selected['label']}**. "
                                "What format would you like?\n\n"
                                "- **PDF** — formatted document with Michelin styling\n"
                                "- **Word** — editable .docx file\n"
                                "- **Text** — plain .txt file"
                            )
                            new_pending_export = pending_export
                    else:
                        ai_response        = "Please reply with 1, 2, or 3 to select a response."
                        new_pending_export  = pending_export
                else:
                    ai_response        = "Please reply with 1, 2, or 3 to select which response to export."
                    new_pending_export  = pending_export
                handled = True
    
            # Export — user is picking the file format
            elif awaiting == "format":
                detected = _detect_export_format(user_input)
                if detected:
                    pending_export["format"]   = detected
                    pending_export["awaiting"] = None
                    df_series, df_roll, _col_maps = _get_data()
                    download_data, ai_response = _generate_export_file(
                        pending_export, df_series, df_roll
                    )
                    new_pending_export = None
                else:
                    ai_response = (
                        "I didn't catch the format. Please say **PDF**, **Word**, or **Text**."
                    )
                    new_pending_export = pending_export
                handled = True
    
        
    
        if not handled:
            try:
                bucket = route_question(user_input, memory)
                logger.info("ROUTER -> %s for: %s", bucket, user_input[:100])
    
                if bucket == "STANDARD_REPORT":
                    params = extract_params(user_input, memory)
                    if params is None:
                        ai_response = (
                            "I understood you want a report, but I could not parse details. "
                            "Please include CQ code, crew, family, or time period."
                        )
                    else:
                        df_series, df_roll, column_maps = _get_data()
                        figure, ai_response = dispatch_standard(params, df_series, df_roll, column_maps)
                        if figure is None and not ai_response:
                            ai_response = "I could not generate a chart for that request. Please be more specific."
    
                elif bucket == "SHIFT_SUMMARY":
                    params = extract_pg_params(user_input, memory)
                    if params is None:
                        ai_response = (
                            "I couldn't parse the shift reference. "
                            "Try: \"summary of last night's E shift\" or "
                            "\"morning shift report for yesterday\"."
                        )
                    else:
                        figure, ai_response = dispatch_shift_summary(params, user_input, memory)
    
                elif bucket == "EXPORT_REQUEST":
                    ai_response, pending_data = dispatch_export_request(user_input, memory, chart_code)
                    if pending_data and pending_data.get("format") and not pending_data.get("awaiting"):
                        df_series, df_roll, _col_maps = _get_data()
                        download_data, gen_msg = _generate_export_file(pending_data, df_series, df_roll)
                        ai_response = gen_msg
                        new_pending_export = None
                    elif pending_data:
                        new_pending_export = pending_data
    
                elif bucket == "SHIFT_LOOKUP":
                    params = extract_pg_params(user_input, memory)
                    if params is None:
                        ai_response = "I could not parse the scheduling question. Please specify date/range or crew."
                    else:
                        figure, ai_response = dispatch_shift_lookup(params, user_input, memory)
    
                elif bucket == "MAINTENANCE_LOOKUP":
                    params = extract_pg_params(user_input, memory)
                    if params is None:
                        ai_response = "I could not parse the maintenance question. Please specify date, series, or location."
                    else:
                        figure, ai_response = dispatch_maintenance_lookup(params, user_input, memory)
    
                elif bucket == "DOWNTIME_LOOKUP":
                    params = extract_pg_params(user_input, memory)
                    if params is None:
                        ai_response = (
                            "I could not parse the downtime question. "
                            "Please specify a series ID, date range, crew, DT code, or machine."
                        )
                    else:
                        figure, ai_response = dispatch_downtime_lookup(params, user_input, memory)
    
                elif bucket == "SCRAP_LOOKUP":
                    params = extract_pg_params(user_input, memory)
                    if params is None:
                        ai_response = (
                            "I could not parse the scrap question. "
                            "Please specify a series ID, date range, crew, or quality code."
                        )
                    else:
                        figure, ai_response = dispatch_scrap_lookup(params, user_input, memory)
    
                elif bucket == "FAULT_LOOKUP":
                    params = extract_pg_params(user_input, memory)
                    if params is None:
                        ai_response = "I could not parse the fault message question. Please specify series, roll, or date."
                    else:
                        figure, ai_response = dispatch_fault_lookup(params, user_input, memory)
    
                elif bucket == "CQ20_DETAIL":
                    params = extract_pg_params(user_input, memory)
                    if params is None:
                        ai_response = "I could not parse the CQ20 detail question. Please specify series or roll."
                    else:
                        figure, ai_response = dispatch_cq20_detail(params, user_input, memory)
    
                elif bucket == "RUBBER_LOOKUP":
                    params = extract_pg_params(user_input, memory)
                    if params is None:
                        ai_response = "I could not parse the rubber question. Please specify series, quality code, or date range."
                    else:
                        figure, ai_response = dispatch_rubber_lookup(params, user_input, memory)
    
                elif bucket == "DOC_LOOKUP":
                    figure, ai_response = dispatch_doc_lookup(user_input, memory)
    
                elif bucket == "DOC_DOWNLOAD":
                    download_data, pending_data, ai_response = dispatch_doc_download(user_input, memory)
                    if pending_data:
                        new_pending_export = pending_data
    
                elif bucket == "MEMORY_WRITE":
                    figure, ai_response = dispatch_memory_write(user_input, memory)
    
                elif bucket == "CLARIFY":
                    clarify_prompt = _build_prompt(
                        f"The user asked: {user_input}\n\n"
                        "Check your persistent memory notes first. "
                        "If the answer is there, answer directly and concisely. "
                        "If not, let the user know you can help with CQ reports, shift schedules, "
                        "maintenance, fault messages, CQ20 detail, and rubber pallets, and ask them "
                        "to include a scope like series ID, crew, date range, or CQ code."
                    )
                    try:
                        ai_response = _llm_complete(clarify_prompt, purpose="general")
                    except Exception as e:
                        logger.error("CLARIFY LLM failed: %s", e)
                        ai_response = (
                            "I'm the Metallic AI Assistant. I can help with CQ reports, shift schedules, "
                            "maintenance, Level 2 messages, CQ20 detail, and rubber pallets. "
                            "Please include a scope like series ID, crew, date range, or CQ code."
                        )
    
                elif bucket == "DATA_LOOKUP":
                    try:
                        df_series, df_roll, _column_maps = _get_data()
                        ser_schema = df_series.dtypes.reset_index()
                        ser_schema.columns = ["Column", "Type"]
                        ser_schema_str = ser_schema.to_string(index=False)
    
                        roll_schema = df_roll.dtypes.reset_index()
                        roll_schema.columns = ["Column", "Type"]
                        roll_schema_str = roll_schema.to_string(index=False)
    
                        lookup_prompt = (
                            _build_system_context() +"You are a Python/pandas expert. Answer using df_series and/or df_roll.\n\n"
                            f"CONVERSATION HISTORY (for resolving references like 'those series'):\n"
                            f"{_format_memory(memory)}\n\n"
                            f"df_series schema:\n{ser_schema_str}\n\n"
                            f"df_roll schema:\n{roll_schema_str}\n\n"
                            f"{CQ_DEFINITIONS}\n"
                            f"{CREW_DATA_NOTE}\n"
                            f"{CQ_COLUMN_SEMANTICS}\n"
                            "Key rules:\n"
                            "SANDBOX RULES — critical, violations cause NameError crashes:\n"
                            "- Every code block runs in a completely fresh Python environment.\n"
                            "- There are NO variables from previous turns. SERIES_IDS, RESULT, df_filtered, "
                            "or any other name from a prior response does not exist.\n"
                            "- If the user references 'those series', 'those IDs', 'for each of those', etc., "
                            "look at the conversation history below and hardcode the IDs explicitly:\n"
                            "  ser_ids = ['459-26', '460-26', '476-26']  # extracted from prior response\n"
                            "  result_df = df_series[df_series['Ser_ID'].isin(ser_ids)]\n"
                            "- Never reference any variable you did not define in THIS code block.\n"
                            "- Common crash examples — these variables DO NOT EXIST unless you define them here:\n"
                            "  SERIES_IDS, subset, filtered, result_df, df_filtered, crew_df, c1, c2, c3, c4\n"
                            "- Correct pattern for cross-turn references:\n"
                            "  ser_ids = ['455-26', '460-26', '461-26']  # hardcoded from conversation history\n"
                            "  subset = df_series[df_series['Ser_ID'].isin(ser_ids)]  # defined HERE\n"
                            "  RESULT = ', '.join(f\"{r['Ser_ID']}: {r['TotCQ20SerLenPerc']:.2f}%\"\n"
                            "           for _, r in subset.iterrows())\n"
                            "- DateMfg is datetime64 — always wrap comparison values with pd.Timestamp(), e.g. df[df['DateMfg'] >= pd.Timestamp('2026-05-06')]\n"
                            "- Never compare DateMfg directly to a string — always use pd.Timestamp()\n"
                            "- For 'last night' use a window: pd.Timestamp('yesterday 19:30') to pd.Timestamp('today 07:30')\n"
                            "- Use _Year and _Month integer columns for year/month filtering instead of DateMfg where possible\n"
                            "- CQ % = sum(CQ_Length) / sum(TotalLength) * 100\n"
                            "- Family is categorical; use _Family\n"
                            "- For crew-specific questions, use df_roll grouped by _Crew\n"
                            f"- Today is {date.today().strftime('%B %d, %Y')}\n"
                            "- SERIES TIMEFRAME: A series START time is its own DateMfg. A series END time\n"
                            "  is the DateMfg of the NEXT series in chronological order (the calender runs\n"
                            "  continuously). To find a series end time: sort df_series by DateMfg, find the\n"
                            "  row for the target series, then take DateMfg from the next row. If it is the\n"
                            "  last series in the data, note that the end time is not yet available.\n\n"
                            "IMPORTANT: Do NOT use import statements. Do NOT use open(), os, sys, or subprocess.\n"
                            "Available variables: df_series, df_roll, pd, datetime, timedelta — do NOT import anything.\n"
                            "To build time windows use datetime.now(), timedelta(hours=12), or pd.Timestamp().\n\n"
                            f"User question: {user_input}\n\n"
                            "Write short Python. Store answer in RESULT string. No imports, no print. Return code only.\n"
                            "FORMATTING RULES for RESULT:\n"
                            "- For plain series lists (no ranking metric): return IDs only as comma-separated, "
                            "e.g. '510-26, 509-26, 508-26'\n"
                            "- For RANKED lists where a metric was asked for (highest, worst, most, lowest): "
                            "always include the metric value alongside the ID, "
                            "e.g. '459-26: 8.21%, 460-26: 7.14%, 476-26: 6.83%'\n"
                            "- For a single fact or number: return just the value as a plain string, "
                            "e.g. '1,247 series' or '3.2%'\n"
                            "- No timestamps, no column names, no brackets, no index numbers\n"
                            "- Keep it as short and clean as possible — the user reads this directly\n"
                        )
    
                        code_response = _llm_complete(lookup_prompt, purpose="data_lookup_codegen")
                        generated_code = code_response.strip().replace("```python", "").replace("```", "").strip()
    
                        from datetime import datetime, timedelta
                        local_ns = _sandbox_exec(
                            generated_code,
                            extra_vars={
                                "df_series": df_series,
                                "df_roll": df_roll,
                                "pd": pd,
                                "datetime": datetime,
                                "timedelta": timedelta,
                            },
                        )
                        result = local_ns.get("RESULT", "No result returned.")
                        ai_response = str(result)
                    except RuntimeError as e:
                        ai_response = str(e)
                        figure = None
                    except Exception as e:
                        logger.error("DATA_LOOKUP exec error: %s\n%s", e, traceback.format_exc())
                        ai_response = f"Error looking up data: {str(e)}"
                        figure = None
    
                elif bucket == "CUSTOM_CHART":
                    try:
                        df_series, df_roll, _column_maps = _get_data()
                        ser_schema = df_series.dtypes.reset_index()
                        ser_schema.columns = ["Column", "Type"]
                        ser_schema_str = ser_schema.to_string(index=False)
    
                        roll_schema = df_roll.dtypes.reset_index()
                        roll_schema.columns = ["Column", "Type"]
                        roll_schema_str = roll_schema.to_string(index=False)
    
                        chart_context = ""
                        if chart_code:
                            chart_context = (
                                "The user previously generated this chart code:\n"
                                f"{chart_code}\n\n"
                                "If user asks to modify this chart, update that code.\n\n"
                            )
    
                        chart_prompt = (
                            _build_system_context() +"You are a Python/pandas expert. Create a chart using df_series and/or df_roll.\n\n"
                            f"CONVERSATION HISTORY (for resolving references like 'those series'):\n"
                            f"{_format_memory(memory)}\n\n"
                            f"df_series schema:\n{ser_schema_str}\n\n"
                            f"df_roll schema:\n{roll_schema_str}\n\n"
                            f"{CQ_DEFINITIONS}\n"
                            f"{CREW_DATA_NOTE}\n"
                            f"{CQ_COLUMN_SEMANTICS}\n"
                            "Use _Year/_Month for time filtering. Use df_roll for crew charts.\n"
                            "SERIES TIMEFRAME: A series START time is its own DateMfg. A series END time\n"
                            "is the DateMfg of the NEXT series in chronological order.\n\n"
                            "SANDBOX RULES — critical, violations cause NameError crashes:\n"
                            "- Every code block runs in a completely fresh Python environment.\n"
                            "- There are NO variables from previous turns.\n"
                            "- If the user says 'modify that chart', 'add a line', 'change the color', etc.,\n"
                            "  rewrite the COMPLETE chart code from scratch — do not reference prior variables.\n"
                            "- If the user references 'those series' or 'those IDs', extract them from the\n"
                            "  conversation history above and hardcode them explicitly:\n"
                            "  ser_ids = ['459-26', '460-26', '476-26']\n"
                            "- Never reference any variable you did not define in THIS code block.\n\n"
                            "IMPORTANT: Do NOT use import statements. Do NOT use open(), os, sys, or subprocess.\n"
                            "Only use pandas (pd) and plotly.express (px) operations.\n\n"
                            f"{chart_context}"
                            f"User request: {user_input}\n\n"
                            "Write Python with pandas and plotly.express (px). Store figure in FIGURE. No imports, no print."
                        )
    
                        code_response = _llm_complete(chart_prompt, purpose="custom_chart_codegen")
                        generated_code = code_response.strip().replace("```python", "").replace("```", "").strip()
    
                        from datetime import datetime, timedelta
                        local_ns = _sandbox_exec(
                            generated_code,
                            extra_vars={
                                "df_series": df_series,
                                "df_roll": df_roll,
                                "pd": pd,
                                "px": px,
                                "datetime": datetime,
                                "timedelta": timedelta,
                            },
                        )
                        figure = local_ns.get("FIGURE", None)
                        chart_code = generated_code
                        ai_response = "Chart generated based on your request."
                    except RuntimeError as e:
                        ai_response = str(e)
                        figure = None
                    except Exception as e:
                        logger.error("CUSTOM_CHART exec error: %s\n%s", e, traceback.format_exc())
                        ai_response = f"Error generating chart: {str(e)}"
                        figure = None
    
                else:
                    ai_response = "I was not sure how to handle that. Please rephrase."
    
            except Exception as e:
                logger.error("Top-level dispatch error: %s\n%s", e, traceback.format_exc())
                ai_response = f"Error: `{str(e)}`"
    
        if ai_response is None:
            ai_response = "I was not sure how to handle that. Please rephrase."
    
        memory = memory + [{"role": "assistant", "content": ai_response}]
        if len(memory) > 10:
            memory = memory[-10:]
    
        ai_bubble = html.Div(
        style={"marginBottom": "12px"},
        children=[
            # Text row — avatar + message bubble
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
                            "padding": "10px 16px", "borderRadius": "4px 18px 18px 18px",
                            "fontSize": "14px", "lineHeight": "1.6",
                            "border": f"1px solid {BORDER_COL}", "maxWidth": "75%",
                        },
                        children=dcc.Markdown(
                            ai_response,
                            style={"color": WHITE, "margin": "0", "fontSize": "14px", "lineHeight": "1.6"},
                        ),
                    ),
                ],
            ),
            # Chart row — full width, no avatar, no bubble constraint
            dcc.Graph(
                figure=figure,
                config={"displayModeBar": True, "toImageButtonOptions": {"format": "png", "filename": "mcal_cq_chart"}},
                style={"width": "100%", "marginTop": "10px", "borderRadius": "12px", "overflow": "hidden"},
            ) if figure is not None else None,
        ],
    )
    
        return chat_history + [ai_bubble], memory, chart_code, download_data, new_pending_export
