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
                                                "MCal CQ AI Bot",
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
