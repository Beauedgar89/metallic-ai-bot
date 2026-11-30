"""
CQ Report Library
=================
Shared code for the MCal CQ Series Report and AI Bot apps.

Both webapps import from this module so analysis logic and chart styling
stay consistent. Anything that builds a chart, computes a metric, or
renders a UI element belongs here.

CREW MODEL (updated):
- Series dataset has Crew1_Pct … Crew4_Pct (no single Crew column).
- Roll dataset has Crew_Corrected (the accurate per-roll crew).
- Crew filtering on series uses the pct columns (show series where CrewX_Pct > 0).
- All crew-specific CQ calculations aggregate from the roll dataset.
"""

from dash import dcc, html
import pandas as pd
import plotly.graph_objects as go
try:
    import dataiku
except Exception:
    dataiku = None

# ===========================
# COLORS / CONSTANTS
# ===========================
MICHELIN_NAVY   = '#00205B'
MICHELIN_YELLOW = '#FFCC00'
MICHELIN_GRAY   = '#6B7280'
MICHELIN_WHITE  = '#FFFFFF'
COLOR_GOOD      = '#1A7F4B'
COLOR_BAD       = '#C0392B'

OVERALL_CQ20_TARGET = 1.53
CQ20_FAMILY_CODES   = {'Total_CQ20', 'CQ20', 'CQ120', 'CQ220'}
ALL_CREWS           = [1, 2, 3, 4]

MONTH_NAMES = {
    1: 'January',   2: 'February', 3: 'March',    4: 'April',
    5: 'May',       6: 'June',     7: 'July',      8: 'August',
    9: 'September', 10: 'October', 11: 'November', 12: 'December'
}

CREW_COLORS = ['#00205B', '#C0392B', '#1A7F4B', '#E67E22', '#8E44AD', '#2980B9']


# ===========================
# DATA LOADING
# ===========================
def load_data():
    """Load and prep both datasets. Returns (df_series, df_roll, column_maps)."""
    if dataiku is not None:
        series_dataset = dataiku.Dataset("MCal_Series_CQs_APL")
        df_series = series_dataset.get_dataframe()
        roll_dataset = dataiku.Dataset("MCal_Series_Roll_CQ_data_APL")
        df_roll = roll_dataset.get_dataframe()
    else:
        from dataiku_remote import get_dataset_dataframe
        df_series = get_dataset_dataframe("MCal_Series_CQs_APL")
        df_roll = get_dataset_dataframe("MCal_Series_Roll_CQ_data_APL")

    # ── Series prep ───────────────────────────────────────────────
    df_series['DateMfg']  = pd.to_datetime(df_series['DateMfg'])
    df_series['_Year']    = df_series['DateMfg'].dt.year
    df_series['_Month']   = df_series['DateMfg'].dt.month
    df_series['_Family']  = df_series['Family'].astype(str).str.strip()

    # Fill NaN CQ / Theo columns
    cq_fill_cols = [c for c in df_series.columns if c.startswith('CQ') and
                    (c.endswith('_count') or c.endswith('_Length'))]
    theo_fill_cols = [c for c in df_series.columns if c.startswith('Theo_') and c.endswith('_KGs')]
    df_series[cq_fill_cols + theo_fill_cols] = df_series[cq_fill_cols + theo_fill_cols].fillna(0)

    # Ensure Total_CQ20 aggregates exist
    if 'Total_CQ20_Length' not in df_series.columns:
        df_series['Total_CQ20_Length'] = df_series[['CQ20_Length', 'CQ120_Length', 'CQ220_Length']].fillna(0).sum(axis=1)
    if 'Total_CQ20_count' not in df_series.columns:
        df_series['Total_CQ20_count']  = df_series[['CQ20_count',  'CQ120_count',  'CQ220_count']].fillna(0).sum(axis=1)

    # Crew pct columns — fill NaN with 0
    for c in ALL_CREWS:
        col = f'Crew{c}_Pct'
        if col in df_series.columns:
            df_series[col] = df_series[col].fillna(0)

    # ── Roll prep ─────────────────────────────────────────────────
    df_roll['DateMfg']  = pd.to_datetime(df_roll['DateMfg'])
    df_roll['_Year']    = df_roll['DateMfg'].dt.year
    df_roll['_Month']   = df_roll['DateMfg'].dt.month
    df_roll['_Crew']    = df_roll['Crew_Corrected'].fillna(-1).astype(int)
    df_roll['_Family']  = df_roll['Family'].astype(str).str.strip()
    df_roll['Roll Num'] = df_roll['Roll Num'].astype(int)

    column_maps = build_column_maps(df_series, df_roll)
    return df_series, df_roll, column_maps


def build_column_maps(df_series, df_roll):
    """Build the CQ column lookup dictionaries."""
    cq_codes = sorted(
        set(c.replace('_count', '') for c in df_series.columns
            if c.endswith('_count') and c.startswith('CQ')),
        key=lambda x: (int(''.join(filter(str.isdigit, x)) or 0))
    )
    all_cq_codes = cq_codes + ['Total_CQ20']

    # Series-level maps
    cq_to_ser_count  = {code: f'{code}_count'  for code in cq_codes}
    cq_to_ser_count['Total_CQ20']  = 'Total_CQ20_count'
    cq_to_ser_length = {code: f'{code}_Length' for code in cq_codes}
    cq_to_ser_length['Total_CQ20'] = 'Total_CQ20_Length'

    cq_to_ser_kgs = {code: f'Theo_{code}_KGs' for code in cq_codes
                     if f'Theo_{code}_KGs' in df_series.columns}
    cq_to_ser_kgs['Total_CQ20'] = 'Theo_Total_CQ20_KGs'

    # Roll-level maps
    cq_to_roll_count  = {code: f'{code}_Roll_count'      for code in cq_codes if f'{code}_Roll_count'      in df_roll.columns}
    cq_to_roll_count['Total_CQ20'] = 'Total_CQ20_count'

    cq_to_roll_length = {code: f'{code}_Roll_Length'     for code in cq_codes if f'{code}_Roll_Length'     in df_roll.columns}
    cq_to_roll_length['Total_CQ20'] = 'Total_CQ20_Length'

    cq_to_roll_pct    = {code: f'{code}_Roll_meter_perc' for code in cq_codes if f'{code}_Roll_meter_perc' in df_roll.columns}
    cq_to_roll_pct['Total_CQ20'] = 'Total_CQ20_Roll_meter_perc'

    cq_to_roll_kgs = {code: f'Theo_{code}_KGs' for code in cq_codes
                      if f'Theo_{code}_KGs' in df_roll.columns}
    cq_to_roll_kgs['Total_CQ20'] = 'Theo_Total_CQ20_KGs'

    return {
        'cq_codes': cq_codes,
        'all_cq_codes': all_cq_codes,
        'cq_to_ser_count': cq_to_ser_count,
        'cq_to_ser_length': cq_to_ser_length,
        'cq_to_ser_kgs': cq_to_ser_kgs,
        'cq_to_roll_count': cq_to_roll_count,
        'cq_to_roll_length': cq_to_roll_length,
        'cq_to_roll_pct': cq_to_roll_pct,
        'cq_to_roll_kgs': cq_to_roll_kgs,
    }


# ===========================
# UTILITY HELPERS
# ===========================
def _ser_sort_key(sid):
    try:
        parts = str(sid).split('-')
        ser_num     = int(parts[0])
        year_suffix = int(parts[1]) if len(parts) > 1 else 0
        return (year_suffix, ser_num)
    except Exception:
        return (9999, 9999)


def _cq20_target_color(actual_pct, target_pct):
    try:
        return COLOR_GOOD if float(actual_pct) <= float(target_pct) else COLOR_BAD
    except (TypeError, ValueError):
        return MICHELIN_GRAY


def _active(val):
    if not val:
        return None
    return val if isinstance(val, list) else [val]


def _dominant_crew(row):
    """Return the crew number with the highest participation pct for a series row."""
    best_crew, best_pct = 'N/A', 0
    for c in ALL_CREWS:
        pct = float(row.get(f'Crew{c}_Pct', 0) or 0)
        if pct > best_pct:
            best_crew, best_pct = str(c), pct
    return best_crew


def _crew_summary_str(row):
    """Return a short string like 'Crew 4 (75%), Crew 2 (23%), Crew 1 (2%)'."""
    parts = []
    for c in ALL_CREWS:
        pct = float(row.get(f'Crew{c}_Pct', 0) or 0)
        if pct > 0:
            parts.append((pct, c))
    parts.sort(reverse=True)
    return ', '.join(f'Crew {c} ({p:.0f}%)' for p, c in parts) if parts else 'N/A'


def _apply_filters(df, years, months, crews, families):
    """Filter the SERIES dataset.  Crew filter uses pct columns."""
    f = df.copy()
    if years:    f = f[f['_Year'].isin(years)]
    if months:   f = f[f['_Month'].isin(months)]
    if crews:
        crew_mask = pd.Series(False, index=f.index)
        for c in crews:
            col = f'Crew{int(c)}_Pct'
            if col in f.columns:
                crew_mask |= (f[col] > 0)
        f = f[crew_mask]
    if families: f = f[f['_Family'].isin([str(fa) for fa in families])]
    return f


def _filter_rolls(df_roll, ser_ids=None, years=None, months=None,
                  crews=None, families=None, start_date=None, end_date=None):
    """Filter the ROLL dataset.  Crew filter uses _Crew (Crew_Corrected)."""
    f = df_roll.copy()
    if start_date: f = f[f['DateMfg'] >= pd.to_datetime(start_date)]
    if end_date:   f = f[f['DateMfg'] <= pd.to_datetime(end_date)]
    if years:      f = f[f['_Year'].isin(years)]
    if months:     f = f[f['_Month'].isin(months)]
    if crews:      f = f[f['_Crew'].isin([int(c) for c in crews])]
    if families:   f = f[f['_Family'].isin([str(fa) for fa in families])]
    if ser_ids is not None:
        f = f[f['Ser_ID'].isin(ser_ids)]
    return f


def _apply_date_filter(df, start_date, end_date):
    if not start_date and not end_date:
        return df
    f = df.copy()
    if start_date:
        f = f[f['DateMfg'] >= pd.to_datetime(start_date)]
    if end_date:
        f = f[f['DateMfg'] <= pd.to_datetime(end_date)]
    return f


def _period_label(years, months):
    y_str = ', '.join(str(y) for y in sorted(years)) if years else 'All Years'
    m_str = ', '.join(MONTH_NAMES[m] for m in sorted(months)) if months else 'All Months'
    return f"{m_str}  ·  {y_str}"


# ===========================
# UI HELPERS
# ===========================
def _section_header(title, subtitle):
    return html.Div([
        html.Div([
            html.Div(style={'width': '5px', 'backgroundColor': MICHELIN_YELLOW,
                            'borderRadius': '3px', 'marginRight': '14px',
                            'flexShrink': '0', 'alignSelf': 'stretch'}),
            html.Div([
                html.H2(title, style={'color': MICHELIN_NAVY, 'margin': '0',
                                      'fontSize': '20px', 'fontWeight': '700'}),
                html.P(subtitle, style={'color': MICHELIN_GRAY, 'margin': '2px 0 0 0',
                                        'fontSize': '13px'})
            ])
        ], style={'display': 'flex', 'alignItems': 'center'})
    ], style={'backgroundColor': MICHELIN_WHITE, 'borderRadius': '10px',
              'padding': '16px 20px', 'marginBottom': '16px',
              'boxShadow': '0 2px 6px rgba(0,0,0,0.06)',
              'borderLeft': f'4px solid {MICHELIN_NAVY}'})


def _subsection_label(text):
    return html.P(text, style={
        'color': MICHELIN_NAVY, 'fontWeight': '700', 'fontSize': '13px',
        'textTransform': 'uppercase', 'letterSpacing': '0.6px',
        'marginBottom': '10px', 'borderBottom': f'2px solid {MICHELIN_YELLOW}',
        'paddingBottom': '4px', 'display': 'inline-block'
    })


def _stat_card(label, value, subtitle=None, color=MICHELIN_NAVY):
    return html.Div([
        html.P(label, style={'color': MICHELIN_GRAY, 'fontSize': '11px',
                             'fontWeight': '600', 'textTransform': 'uppercase',
                             'letterSpacing': '0.5px', 'margin': '0 0 4px 0'}),
        html.H3(value, style={'color': color, 'fontSize': '26px',
                              'fontWeight': '700', 'margin': '0'}),
        html.P(subtitle or '', style={'color': MICHELIN_GRAY, 'fontSize': '11px',
                                      'margin': '2px 0 0 0'})
    ], style={'textAlign': 'center', 'padding': '14px 20px',
              'backgroundColor': MICHELIN_WHITE, 'borderRadius': '10px',
              'boxShadow': '0 2px 6px rgba(0,0,0,0.07)',
              'borderTop': f'3px solid {MICHELIN_NAVY}',
              'minWidth': '110px', 'flex': '1'})


def _cards_row():
    return {'display': 'flex', 'gap': '12px', 'flexWrap': 'wrap', 'marginBottom': '24px'}


def _panel_style():
    return {'backgroundColor': MICHELIN_WHITE, 'borderRadius': '10px',
            'boxShadow': '0 2px 6px rgba(0,0,0,0.07)',
            'padding': '10px', 'marginBottom': '20px'}


def _landing_prompt():
    return html.Div([
        html.Div([
            html.Div("📊", style={'fontSize': '48px', 'marginBottom': '12px'}),
            html.H3("Select filters to load the report",
                    style={'color': MICHELIN_NAVY, 'margin': '0', 'fontWeight': '600'}),
            html.P("Pick one or more Crews or Families for aggregate totals.  "
                   "Select a single CQ Code for a defect focus breakdown.  "
                   "Choose a Series for detailed series or roll analysis.  "
                   "Use Year, Month, Crew, and Family filters to narrow any view.",
                   style={'color': MICHELIN_GRAY, 'maxWidth': '560px',
                          'margin': '8px auto 0 auto'})
        ], style={'textAlign': 'center', 'padding': '80px 20px',
                  'backgroundColor': MICHELIN_WHITE, 'borderRadius': '12px',
                  'boxShadow': '0 2px 8px rgba(0,0,0,0.06)'})
    ])


def _empty_msg(msg):
    return html.Div(msg, style={'textAlign': 'center', 'color': COLOR_BAD,
                                'fontSize': '18px', 'marginTop': '40px'})


# ===========================
# CREW PARTICIPATION CARDS
# ===========================
def _crew_participation_cards(row):
    """Build stat cards showing each crew's % of a series. Only shows crews with pct > 0."""
    cards = []
    for c in ALL_CREWS:
        pct = float(row.get(f'Crew{c}_Pct', 0) or 0)
        if pct > 0:
            cards.append(_stat_card(
                f"Crew {c}", f"{pct:.1f}%",
                subtitle='of series rolls', color=MICHELIN_NAVY
            ))
    return cards


# ===========================
# CHART BUILDERS
# ===========================
def _build_bar_chart(chart_df, title, subtitle, y_label):
    fig = go.Figure()
    if not chart_df.empty:
        fig.add_trace(go.Bar(
            x=chart_df['CQ'], y=chart_df['Pct_Length'],
            marker=dict(
                color=[COLOR_BAD if p > 5 else MICHELIN_NAVY for p in chart_df['Pct_Length']],
                line=dict(width=0)),
            text=[f"<b>{p:.2f}%</b>" for p in chart_df['Pct_Length']],
            textposition='outside', textfont=dict(size=15, color=MICHELIN_NAVY),
            customdata=chart_df['Raw_Length'],
            hovertemplate=(f'<b>%{{x}}</b><br>{y_label}: %{{y:.2f}}%<br>'
                           'CQ Length: %{customdata:,.0f} m<extra></extra>')
        ))
    else:
        fig.add_annotation(text="No CQ defects recorded for this selection",
                           xref="paper", yref="paper", x=0.5, y=0.5,
                           showarrow=False, font=dict(size=14, color=MICHELIN_GRAY))
    fig.add_annotation(text="■ Navy = ≤5%", xref="paper", yref="paper",
                       x=0.80, y=1.09, showarrow=False,
                       font=dict(size=11, color=MICHELIN_NAVY))
    fig.add_annotation(text="■ Red = >5%", xref="paper", yref="paper",
                       x=0.92, y=1.09, showarrow=False,
                       font=dict(size=11, color=COLOR_BAD))
    fig.update_layout(
        title=dict(text=f"<b>{title}</b><br><sub>{subtitle}</sub>",
                   x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)),
        xaxis=dict(title='CQ Code', tickangle=-30, gridcolor='#E5E7EB'),
        yaxis=dict(title=y_label, gridcolor='#E5E7EB', zeroline=True,
                   zerolinecolor='#CBD5E1', zerolinewidth=1),
        yaxis_range=[0, chart_df['Pct_Length'].max() * 1.30 if not chart_df.empty else 10],
        height=430, showlegend=False,
        plot_bgcolor=MICHELIN_WHITE, paper_bgcolor=MICHELIN_WHITE,
        margin=dict(t=90, b=60, l=60, r=30), bargap=0.35
    )
    return fig


def _build_kg_bar_chart(chart_df, title, subtitle):
    fig = go.Figure()
    if not chart_df.empty:
        max_kg = chart_df['KGs'].max()
        fig.add_trace(go.Bar(
            x=chart_df['CQ'], y=chart_df['KGs'],
            marker=dict(
                color=[COLOR_BAD if k == max_kg else MICHELIN_NAVY for k in chart_df['KGs']],
                line=dict(width=0)
            ),
            text=[f"<b>{k:,.0f} kg</b>" for k in chart_df['KGs']],
            textposition='outside', textfont=dict(size=13, color=MICHELIN_NAVY),
            customdata=chart_df['Raw_Length'],
            hovertemplate=(
                '<b>%{x}</b><br>'
                'Theo Weight: %{y:,.1f} kg<br>'
                'CQ Length: %{customdata:,.0f} m<extra></extra>'
            )
        ))
    else:
        fig.add_annotation(text="No CQ defect weight data for this selection",
                           xref="paper", yref="paper", x=0.5, y=0.5,
                           showarrow=False, font=dict(size=14, color=MICHELIN_GRAY))

    fig.add_annotation(text="■ Red = highest KGs", xref="paper", yref="paper",
                       x=0.88, y=1.09, showarrow=False,
                       font=dict(size=11, color=COLOR_BAD))
    fig.update_layout(
        title=dict(text=f"<b>{title}</b><br><sub>{subtitle}</sub>",
                   x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)),
        xaxis=dict(title='CQ Code', tickangle=-30, gridcolor='#E5E7EB'),
        yaxis=dict(title='Theoretical Weight (kg)', gridcolor='#E5E7EB',
                   zeroline=True, zerolinecolor='#CBD5E1', zerolinewidth=1),
        yaxis_range=[0, chart_df['KGs'].max() * 1.30 if not chart_df.empty else 10],
        height=430, showlegend=False,
        plot_bgcolor=MICHELIN_WHITE, paper_bgcolor=MICHELIN_WHITE,
        margin=dict(t=90, b=60, l=70, r=30), bargap=0.35
    )
    return fig


def _build_cq20_target_chart(data, title, subtitle, overall_target=None):
    if 'TotCQ20SerLenPerc' not in data.columns:
        return None

    cols = ['Ser_ID', 'TotCQ20SerLenPerc', 'NumberofRolls']
    if overall_target is None and 'CQ20_Target_%' in data.columns:
        cols.append('CQ20_Target_%')
    elif overall_target is None:
        return None

    cols = [c for c in cols if c in data.columns]

    plot_df = (data[cols]
               .dropna(subset=['TotCQ20SerLenPerc'])
               .sort_values('Ser_ID', key=lambda s: s.map(_ser_sort_key)))

    if plot_df.empty or plot_df['TotCQ20SerLenPerc'].sum() == 0:
        return None

    rolls = (plot_df['NumberofRolls'].fillna(0).astype(int).tolist()
             if 'NumberofRolls' in plot_df.columns else [0] * len(plot_df))

    # Dominant crew per series for hover
    crew_labels = [_dominant_crew(data[data['Ser_ID'] == sid].iloc[0])
                   if sid in data['Ser_ID'].values else 'N/A'
                   for sid in plot_df['Ser_ID']]

    if overall_target is not None:
        marker_colors = [
            COLOR_GOOD if a <= overall_target else COLOR_BAD
            for a in plot_df['TotCQ20SerLenPerc']
        ]
        target_col   = [overall_target] * len(plot_df)
        target_label = f"Overall Target {overall_target:.2f}%"
    else:
        marker_colors = [
            COLOR_GOOD if a <= t else COLOR_BAD
            for a, t in zip(plot_df['TotCQ20SerLenPerc'], plot_df['CQ20_Target_%'])
        ]
        target_col   = plot_df['CQ20_Target_%'].tolist()
        target_label = "Family Target"

    customdata = list(zip(target_col, rolls, crew_labels))

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=plot_df['Ser_ID'], y=plot_df['TotCQ20SerLenPerc'],
        mode='lines+markers', name='CQ20 % (actual)',
        line=dict(color=MICHELIN_NAVY, width=2),
        marker=dict(color=marker_colors, size=9,
                    line=dict(width=1.5, color=MICHELIN_WHITE)),
        customdata=customdata,
        hovertemplate=(
            '<b>Series %{x}</b><br>'
            'CQ20 Actual: %{y:.3f}%<br>'
            'Target: %{customdata[0]:.3f}%<br>'
            'Rolls: %{customdata[1]}<br>'
            'Primary Crew: %{customdata[2]}<extra></extra>'
        )
    ))

    if overall_target is not None:
        fig.add_hline(
            y=overall_target, line_dash='dash', line_color=MICHELIN_YELLOW, line_width=2,
            annotation_text=target_label, annotation_position='top right',
            annotation_font=dict(color=MICHELIN_YELLOW, size=11)
        )
    else:
        fig.add_trace(go.Scatter(
            x=plot_df['Ser_ID'], y=plot_df['CQ20_Target_%'],
            mode='lines+markers', name='Family Target',
            line=dict(color=MICHELIN_YELLOW, width=2, dash='dash'),
            marker=dict(color=MICHELIN_YELLOW, size=6,
                        line=dict(width=1, color=MICHELIN_NAVY)),
            hovertemplate='<b>Series %{x}</b><br>Target: %{y:.3f}%<extra></extra>'
        ))

    fig.update_layout(
        title=dict(
            text=f"<b>{title}</b><br>"
                 f"<sub>{subtitle}  ·  🟢 = at/under target  ·  🔴 = over target</sub>",
            x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)
        ),
        xaxis=dict(title='Series', tickangle=-45, gridcolor='#E5E7EB'),
        yaxis=dict(title='CQ20 % of Total Length', gridcolor='#E5E7EB',
                   zeroline=True, zerolinecolor='#CBD5E1'),
        height=400, plot_bgcolor=MICHELIN_WHITE, paper_bgcolor=MICHELIN_WHITE,
        margin=dict(t=80, b=80, l=60, r=30),
        legend=dict(orientation='h', yanchor='bottom', y=1.02,
                    xanchor='right', x=1, font=dict(size=12))
    )
    return fig


def _build_crew_trend_chart(df_roll_filtered, cq_codes_to_plot, period, title_suffix,
                             column_maps, effective_target=None):
    """Build crew trend chart from ROLL data (accurate per-roll crew assignment)."""
    cq_to_roll_length = column_maps['cq_to_roll_length']
    len_cols = [cq_to_roll_length[c] for c in cq_codes_to_plot
                if c in cq_to_roll_length and cq_to_roll_length[c] in df_roll_filtered.columns]
    if not len_cols or 'Roll Length' not in df_roll_filtered.columns:
        return None

    plot_df = df_roll_filtered.copy()
    plot_df['_CQ_len_sum']  = plot_df[len_cols].fillna(0).sum(axis=1)
    plot_df['_RollLength']  = plot_df['Roll Length'].fillna(0)
    plot_df['_PeriodKey']   = plot_df['_Year'] * 100 + plot_df['_Month']
    plot_df['_PeriodLabel'] = (plot_df['_Year'].astype(str) + '-' +
                               plot_df['_Month'].astype(str).str.zfill(2))

    grp = (plot_df.groupby(['_PeriodKey', '_PeriodLabel', '_Crew'])
           [['_CQ_len_sum', '_RollLength']].sum().reset_index()
           .sort_values('_PeriodKey'))
    grp['_CQ_pct'] = grp.apply(
        lambda r: (r['_CQ_len_sum'] / r['_RollLength'] * 100)
                  if r['_RollLength'] > 0 else 0.0, axis=1)

    crews_in_data = sorted(grp['_Crew'].unique())
    if not crews_in_data:
        return None

    all_periods   = (grp[['_PeriodKey', '_PeriodLabel']]
                     .drop_duplicates().sort_values('_PeriodKey'))
    period_labels = all_periods['_PeriodLabel'].tolist()

    fig = go.Figure()
    for i, crew in enumerate(crews_in_data):
        crew_lookup = (grp[grp['_Crew'] == crew]
                       .set_index('_PeriodLabel')['_CQ_pct'])
        y_vals = [float(crew_lookup.get(p, 0)) for p in period_labels]
        color  = CREW_COLORS[i % len(CREW_COLORS)]
        fig.add_trace(go.Scatter(
            x=period_labels, y=y_vals, mode='lines+markers',
            name=f'Crew {crew}',
            line=dict(color=color, width=2),
            marker=dict(color=color, size=7, line=dict(width=1, color=MICHELIN_WHITE)),
            hovertemplate=(f'<b>Crew {crew}</b><br>'
                           'Month: %{x}<br>'
                           'CQ % of Length: %{y:.3f}%<extra></extra>')
        ))

    avg_by_period = (grp.groupby('_PeriodLabel')['_CQ_pct'].mean()
                     .reindex(period_labels).fillna(0))
    fig.add_trace(go.Scatter(
        x=period_labels, y=avg_by_period.values, mode='lines',
        name='Crew Average',
        line=dict(color=MICHELIN_YELLOW, width=3, dash='dash'),
        hovertemplate=('<b>Crew Average</b><br>'
                       'Month: %{x}<br>'
                       'Avg CQ % of Length: %{y:.3f}%<extra></extra>')
    ))

    if effective_target is not None:
        fig.add_hline(
            y=effective_target, line_dash='dash', line_color=MICHELIN_YELLOW, line_width=2,
            annotation_text=f"Target {effective_target:.3f}%",
            annotation_position="top right",
            annotation_font=dict(color=MICHELIN_YELLOW, size=11)
        )

    fig.update_layout(
        title=dict(
            text=(f"<b>{title_suffix} % of Roll Length by Crew — Monthly Trend</b>"
                  f"<br><sub>{period}  ·  One line per crew  ·  From roll-level data</sub>"),
            x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)
        ),
        xaxis=dict(title='Year – Month', tickangle=-45, gridcolor='#E5E7EB', type='category'),
        yaxis=dict(title='CQ % of Roll Length', ticksuffix='%', gridcolor='#E5E7EB',
                   zeroline=True, zerolinecolor='#CBD5E1'),
        height=440, plot_bgcolor=MICHELIN_WHITE, paper_bgcolor=MICHELIN_WHITE,
        margin=dict(t=80, b=110, l=60, r=30),
        legend=dict(orientation='h', yanchor='bottom', y=1.02,
                    xanchor='right', x=1, font=dict(size=12))
    )
    return fig


# ===========================
# REPORT BUILDERS
# ===========================

def build_totalized_report(data, title, subtitle, years, months, column_maps,
                           cq_list=None, series_selected=False):
    if data.empty:
        return _empty_msg("No data found for the selected filters.")

    cq_to_ser_count  = column_maps['cq_to_ser_count']
    cq_to_ser_length = column_maps['cq_to_ser_length']
    cq_to_ser_kgs    = column_maps['cq_to_ser_kgs']
    all_cq_codes     = column_maps['all_cq_codes']

    period       = _period_label(years, months)
    total_series = data['Ser_ID'].nunique()
    last_ser_num = max(data['Ser_ID'].dropna().unique(), key=_ser_sort_key)
    total_length = data['TotalLength'].sum()
    total_rolls  = int(data['NumberofRolls'].sum())
    total_d      = int(data['DRolls'].sum())
    avg_pct_d    = float(data['DRollPercent'].mean())

    avg_cq20_actual = float(data['TotCQ20SerLenPerc'].mean()) if 'TotCQ20SerLenPerc' in data.columns else None
    if series_selected and 'CQ20_Target_%' in data.columns:
        effective_target = float(data['CQ20_Target_%'].mean())
        target_subtitle  = f"avg of {len(data)} selected series"
    else:
        effective_target = OVERALL_CQ20_TARGET
        target_subtitle  = 'overall (no series filter)'
    cq20_color = _cq20_target_color(avg_cq20_actual, effective_target) if avg_cq20_actual is not None else MICHELIN_GRAY

    summary_cards = [
        _stat_card("Latest Series", str(last_ser_num), subtitle=f"{total_series} series in period"),
        _stat_card("Total Rolls",   f"{total_rolls:,}"),
        _stat_card("Total Length",  f"{int(total_length):,} m"),
        _stat_card("D Rolls",       f"{total_d:,}"),
        _stat_card("Avg % D Rolls", f"{avg_pct_d:.1f}%",
                   color=COLOR_GOOD if avg_pct_d > 95 else COLOR_BAD),
    ]
    if avg_cq20_actual is not None:
        summary_cards += [
            _stat_card("Avg CQ20 %",  f"{avg_cq20_actual:.3f}%",
                       subtitle='vs target', color=cq20_color),
            _stat_card("CQ20 Target", f"{effective_target:.3f}%",
                       subtitle=target_subtitle, color=MICHELIN_NAVY),
        ]

    candidate_codes = all_cq_codes if not cq_list else cq_list
    count_cards, kg_cards = [], []
    length_rows, kg_rows  = [], []

    for code in candidate_codes:
        count_col = cq_to_ser_count.get(code)
        len_col   = cq_to_ser_length.get(code)
        kgs_col   = cq_to_ser_kgs.get(code)
        if not count_col or count_col not in data.columns:
            continue
        total_count = int(data[count_col].sum())
        raw_len     = float(data[len_col].sum()) if len_col and len_col in data.columns else 0
        total_kgs   = float(data[kgs_col].sum()) if kgs_col and kgs_col in data.columns else 0
        pct         = (raw_len / total_length * 100) if total_length > 0 else 0

        if total_count > 0:
            count_cards.append(_stat_card(code, f"{total_count:,}",
                                          subtitle='defects', color=MICHELIN_NAVY))
        if total_kgs > 0:
            kg_cards.append(_stat_card(code, f"{total_kgs:,.0f} kg",
                                       subtitle='theo weight', color=COLOR_BAD))
        if pct > 0:
            length_rows.append({'CQ': code, 'Pct_Length': round(pct, 2), 'Raw_Length': raw_len})
        if total_kgs > 0:
            kg_rows.append({'CQ': code, 'KGs': round(total_kgs, 1), 'Raw_Length': raw_len})

    chart_title = ("Total CQ20 % of Series Length vs Avg Series Target — By Series"
                   if series_selected else
                   "Total CQ20 % of Series Length vs Overall Target — By Series")
    cq20_chart = _build_cq20_target_chart(
        data, title=chart_title,
        subtitle=f"{title}  ·  {period}",
        overall_target=effective_target
    )
    show_cq20 = cq_list and bool(CQ20_FAMILY_CODES & set(cq_list))
    cq20_trend_section = html.Div([
        _subsection_label("CQ20 % vs Target — Per Series"),
        html.Div(dcc.Graph(figure=cq20_chart), style=_panel_style()),
    ]) if (cq20_chart and show_cq20) else html.Div()

    return html.Div([
        _section_header(title, f"{period}  ·  {subtitle}"),
        html.Div(summary_cards, style=_cards_row()),

        html.Div([
            _subsection_label("CQ Defect Counts — Totalized"),
            html.Div(count_cards, style=_cards_row())
        ], style={'marginBottom': '24px'}) if count_cards else html.Div(),

        html.Div([
            _subsection_label("CQ Theoretical Weight (KGs) — Totalized"),
            html.Div(kg_cards, style=_cards_row())
        ], style={'marginBottom': '24px'}) if kg_cards else html.Div(),

        cq20_trend_section,

        _subsection_label("CQ Length as % of Total Production Length"),
        html.Div(dcc.Graph(figure=_build_bar_chart(
            pd.DataFrame(length_rows),
            title="CQ Defect Length as % of Total Production Length",
            subtitle=f"{title}  ·  {period}  ·  Total Length: {int(total_length):,} m",
            y_label="% of Total Length"
        )), style=_panel_style()),

        _subsection_label("CQ Theoretical Weight by Code"),
        html.Div(dcc.Graph(figure=_build_kg_bar_chart(
            pd.DataFrame(kg_rows),
            title="CQ Theoretical Weight (KGs) by Code",
            subtitle=f"{title}  ·  {period}"
        )), style=_panel_style()),
    ])


def build_aggregate_report(data, title, subtitle_val, years, months, column_maps,
                           selected_crews=None, base_df=None, families_selected=False,
                           cq_list=None, df_roll=None):
    if data.empty:
        return _empty_msg("No data found for the selected filters.")

    cq_to_ser_count  = column_maps['cq_to_ser_count']
    cq_to_ser_length = column_maps['cq_to_ser_length']
    cq_to_ser_kgs    = column_maps['cq_to_ser_kgs']
    all_cq_codes     = column_maps['all_cq_codes']

    period       = _period_label(years, months)
    extra        = f"  ·  {subtitle_val}" if subtitle_val else ""
    total_series = len(data['Ser_ID'].unique())
    total_length = data['TotalLength'].sum()
    total_rolls  = data['NumberofRolls'].sum()
    total_d      = data['DRolls'].sum()
    avg_pct_d    = float(data['DRollPercent'].mean())

    avg_cq20_actual = float(data['TotCQ20SerLenPerc'].mean()) if 'TotCQ20SerLenPerc' in data.columns else None
    if families_selected and 'CQ20_Target_%' in data.columns:
        effective_target = float(data['CQ20_Target_%'].mean())
        target_subtitle  = f"avg for selected families"
    else:
        effective_target = OVERALL_CQ20_TARGET
        target_subtitle  = 'overall (no family filter)'
    cq20_color = _cq20_target_color(avg_cq20_actual, effective_target) if avg_cq20_actual is not None else MICHELIN_GRAY

    pct_meters_card = None
    if selected_crews and len(selected_crews) == 1 and base_df is not None:
        y = _active(years)
        m = _active(months)
        base_filtered = _apply_filters(base_df, y, m, None, None)
        plant_total   = base_filtered['TotalLength'].sum()
        pct_meters    = (total_length / plant_total * 100) if plant_total > 0 else 0
        pct_meters_card = _stat_card(
            "% of Total Linear Meters",
            f"{pct_meters:.1f}%",
            subtitle=f"{int(total_length):,} m of {int(plant_total):,} m total",
            color=MICHELIN_NAVY
        )

    base_cards = [
        _stat_card("Series Run",   str(total_series)),
        _stat_card("Total Rolls",  f"{int(total_rolls):,}"),
        _stat_card("D Rolls",      f"{int(total_d):,}"),
        _stat_card("% D Rolls",    f"{avg_pct_d:.1f}%",
                   color=COLOR_GOOD if avg_pct_d > 95 else COLOR_BAD),
        _stat_card("Total Length", f"{int(total_length):,} m"),
    ]
    if avg_cq20_actual is not None and (cq_list and bool(CQ20_FAMILY_CODES & set(cq_list))):
        base_cards += [
            _stat_card("Avg CQ20 %",  f"{avg_cq20_actual:.3f}%",
                       subtitle='vs target', color=cq20_color),
            _stat_card("CQ20 Target", f"{effective_target:.3f}%",
                       subtitle=target_subtitle, color=MICHELIN_NAVY),
        ]
    if pct_meters_card:
        base_cards.append(pct_meters_card)

    cq_count_cards, kg_cards = [], []
    length_rows, kg_rows     = [], []
    for code in all_cq_codes:
        count_col = cq_to_ser_count.get(code)
        len_col   = cq_to_ser_length.get(code)
        kgs_col   = cq_to_ser_kgs.get(code)
        if not count_col or count_col not in data.columns:
            continue
        total_count = int(data[count_col].sum())
        raw_len     = float(data[len_col].sum()) if len_col and len_col in data.columns else 0
        total_kgs   = float(data[kgs_col].sum()) if kgs_col and kgs_col in data.columns else 0
        pct         = (raw_len / total_length * 100) if total_length > 0 else 0
        if total_count > 0:
            cq_count_cards.append(_stat_card(code, str(total_count),
                                             subtitle='defects', color=MICHELIN_NAVY))
        if total_kgs > 0:
            kg_cards.append(_stat_card(code, f"{total_kgs:,.0f} kg",
                                       subtitle='theo weight', color=COLOR_BAD))
        if pct > 0:
            length_rows.append({'CQ': code, 'Pct_Length': round(pct, 2), 'Raw_Length': raw_len})
        if total_kgs > 0:
            kg_rows.append({'CQ': code, 'KGs': round(total_kgs, 1), 'Raw_Length': raw_len})

    cq_counts_section = html.Div([
        _subsection_label("Total CQ Defect Counts Across All Series"),
        html.Div(cq_count_cards, style=_cards_row())
    ], style={'marginBottom': '24px'}) if cq_count_cards else html.Div()

    kg_section = html.Div([
        _subsection_label("Total CQ Theoretical Weight Across All Series"),
        html.Div(kg_cards, style=_cards_row())
    ], style={'marginBottom': '24px'}) if kg_cards else html.Div()

    fig_cq = _build_bar_chart(
        pd.DataFrame(length_rows),
        title="CQ Defect Length as % of Total Production Length",
        subtitle=f"{title}  ·  {period}  ·  Total Length: {int(total_length):,} m",
        y_label="% of Total Length"
    )
    fig_kg = _build_kg_bar_chart(
        pd.DataFrame(kg_rows),
        title="CQ Theoretical Weight (KGs) by Code",
        subtitle=f"{title}  ·  {period}"
    )

    series_sorted = sorted(data['Ser_ID'].unique(), key=_ser_sort_key)
    pct_d_vals    = [float(data[data['Ser_ID'] == sid]['DRollPercent'].iloc[0]) for sid in series_sorted]
    fam_vals      = [str(data[data['Ser_ID'] == sid]['_Family'].iloc[0])        for sid in series_sorted]

    fig_trend = go.Figure()
    fig_trend.add_hline(y=95, line_dash='dash', line_color=COLOR_GOOD,
                        annotation_text='95% target', annotation_position='top right')
    fig_trend.add_trace(go.Scatter(
        x=series_sorted, y=pct_d_vals, mode='lines+markers',
        line=dict(color=MICHELIN_NAVY, width=2),
        marker=dict(color=[COLOR_GOOD if v > 95 else COLOR_BAD for v in pct_d_vals],
                    size=8, line=dict(width=1, color=MICHELIN_WHITE)),
        customdata=fam_vals,
        hovertemplate='<b>Series %{x}</b><br>% D Rolls: %{y:.1f}%<br>Family: %{customdata}<extra></extra>'
    ))
    fig_trend.update_layout(
        title=dict(text=f"<b>% D Rolls by Series — {title}</b>",
                   x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)),
        xaxis=dict(title='Series', tickangle=-45, gridcolor='#E5E7EB'),
        yaxis=dict(title='% D Rolls', gridcolor='#E5E7EB', range=[0, 105]),
        height=380, plot_bgcolor=MICHELIN_WHITE, paper_bgcolor=MICHELIN_WHITE,
        margin=dict(t=60, b=80, l=60, r=30), showlegend=False
    )

    chart_title = ("Total CQ20 % of Series Length vs Family Target — By Series"
                   if families_selected else
                   "Total CQ20 % of Series Length vs Overall Target — By Series")
    cq20_chart = _build_cq20_target_chart(
        data, title=chart_title,
        subtitle=f"{title}  ·  {period}",
        overall_target=effective_target
    )
    show_cq20 = cq_list and bool(CQ20_FAMILY_CODES & set(cq_list))
    cq20_trend_section = html.Div([
        _subsection_label("CQ20 % vs Target — Per Series"),
        html.Div(dcc.Graph(figure=cq20_chart), style=_panel_style()),
    ]) if (cq20_chart and show_cq20) else html.Div()

    # Crew trend from roll data
    crew_trend_section = html.Div()
    if df_roll is not None:
        filtered_rolls = _filter_rolls(df_roll, ser_ids=data['Ser_ID'].unique())
        if not filtered_rolls.empty:
            all_codes = column_maps['all_cq_codes']
            crew_trend_fig = _build_crew_trend_chart(
                filtered_rolls, all_codes, period, 'All CQ',
                column_maps=column_maps, effective_target=None
            )
            if crew_trend_fig:
                crew_trend_section = html.Div([
                    _subsection_label("CQ % of Roll Length by Crew — Monthly Trend"),
                    html.Div(dcc.Graph(figure=crew_trend_fig), style=_panel_style()),
                ])

    return html.Div([
        _section_header(title, f"{period}{extra}  ·  {total_series} Series"),
        html.Div(base_cards, style=_cards_row()),
        cq_counts_section,
        kg_section,
        _subsection_label("% D Rolls by Series"),
        html.Div(dcc.Graph(figure=fig_trend), style=_panel_style()),
        cq20_trend_section,
        _subsection_label("CQ Length Distribution — All Series Combined"),
        html.Div(dcc.Graph(figure=fig_cq), style=_panel_style()),
        _subsection_label("CQ Theoretical Weight by Code — All Series Combined"),
        html.Div(dcc.Graph(figure=fig_kg), style=_panel_style()),
        crew_trend_section,
    ])


def build_multi_cq_report(data, cq_list, years, months, column_maps, crews=None,
                          df_roll=None):
    if data.empty:
        return _empty_msg("No data found for the selected filters.")

    cq_to_ser_count  = column_maps['cq_to_ser_count']
    cq_to_ser_length = column_maps['cq_to_ser_length']
    cq_to_ser_kgs    = column_maps['cq_to_ser_kgs']

    period       = _period_label(years, months)
    total_length = data['TotalLength'].sum()

    count_cards, kg_cards = [], []
    length_rows, kg_rows  = [], []
    for code in cq_list:
        count_col = cq_to_ser_count.get(code)
        len_col   = cq_to_ser_length.get(code)
        kgs_col   = cq_to_ser_kgs.get(code)
        if not count_col or count_col not in data.columns:
            continue
        total_count = int(data[count_col].sum())
        raw_len     = float(data[len_col].sum()) if len_col and len_col in data.columns else 0
        total_kgs   = float(data[kgs_col].sum()) if kgs_col and kgs_col in data.columns else 0
        pct         = (raw_len / total_length * 100) if total_length > 0 else 0
        if total_count > 0:
            count_cards.append(_stat_card(code, str(total_count),
                                          subtitle='defects', color=MICHELIN_NAVY))
        if total_kgs > 0:
            kg_cards.append(_stat_card(code, f"{total_kgs:,.0f} kg",
                                       subtitle='theo weight', color=COLOR_BAD))
        if pct > 0:
            length_rows.append({'CQ': code, 'Pct_Length': round(pct, 2), 'Raw_Length': raw_len})
        if total_kgs > 0:
            kg_rows.append({'CQ': code, 'KGs': round(total_kgs, 1), 'Raw_Length': raw_len})

    cq_label = ' + '.join(cq_list)

    # Crew trend from roll data
    crew_trend_section = html.Div()
    if df_roll is not None:
        filtered_rolls = _filter_rolls(df_roll, ser_ids=data['Ser_ID'].unique())
        if not filtered_rolls.empty:
            crew_trend_fig = _build_crew_trend_chart(
                filtered_rolls, cq_list, period, cq_label,
                column_maps=column_maps,
                effective_target=OVERALL_CQ20_TARGET
            )
            if crew_trend_fig:
                crew_trend_section = html.Div([
                    _subsection_label(f"{cq_label} % of Roll Length by Crew — Monthly Trend"),
                    html.Div(dcc.Graph(figure=crew_trend_fig), style=_panel_style()),
                ])

    cq20_chart = None
    if 'Total_CQ20' in cq_list:
        cq20_chart = _build_cq20_target_chart(
            data,
            title="Total CQ20 % of Series Length vs Overall Target — By Series",
            subtitle=period,
            overall_target=OVERALL_CQ20_TARGET
        )
    cq20_section = html.Div([
        _subsection_label("CQ20 % vs Target — Per Series"),
        html.Div(dcc.Graph(figure=cq20_chart), style=_panel_style()),
    ]) if cq20_chart else html.Div()

    return html.Div([
        _section_header(
            f"CQ Comparison: {', '.join(cq_list)}",
            f"{period}  ·  Combined defect totals across all series"
        ),
        html.Div([
            _subsection_label("CQ Defect Counts"),
            html.Div(count_cards, style=_cards_row())
        ], style={'marginBottom': '24px'}) if count_cards else html.Div(),
        html.Div([
            _subsection_label("CQ Theoretical Weight (KGs)"),
            html.Div(kg_cards, style=_cards_row())
        ], style={'marginBottom': '24px'}) if kg_cards else html.Div(),
        cq20_section,
        _subsection_label("CQ Length as % of Total Production Length"),
        html.Div(dcc.Graph(figure=_build_bar_chart(
            pd.DataFrame(length_rows),
            title="CQ Defect Length Comparison",
            subtitle=f"{period}  ·  Total Length: {int(total_length):,} m",
            y_label="% of Total Length"
        )), style=_panel_style()),
        _subsection_label("CQ Theoretical Weight by Code"),
        html.Div(dcc.Graph(figure=_build_kg_bar_chart(
            pd.DataFrame(kg_rows),
            title="CQ Theoretical Weight (KGs) Comparison",
            subtitle=f"{period}"
        )), style=_panel_style()),
        crew_trend_section,
    ])


def build_cq_focus_report(data, cq_code, years, months, column_maps,
                          crews=None, families=None, df_roll=None):
    if data.empty:
        return _empty_msg("No data found for the selected filters.")

    cq_to_ser_count  = column_maps['cq_to_ser_count']
    cq_to_ser_length = column_maps['cq_to_ser_length']
    cq_to_ser_kgs    = column_maps['cq_to_ser_kgs']

    count_col  = cq_to_ser_count.get(cq_code)
    length_col = cq_to_ser_length.get(cq_code)

    if not count_col or count_col not in data.columns:
        return _empty_msg(f"No data columns found for {cq_code}.")

    period      = _period_label(years, months)
    total_count = int(data[count_col].fillna(0).sum())
    total_len   = float(data[length_col].fillna(0).sum()) \
                  if length_col and length_col in data.columns else 0
    kgs_col     = cq_to_ser_kgs.get(cq_code)
    total_kgs   = float(data[kgs_col].fillna(0).sum()) if kgs_col and kgs_col in data.columns else 0

    # ── Family breakdown (from series data — unchanged) ───────────
    fam_grp = (data.groupby('_Family')
               .agg(Count=(count_col, 'sum'), Length=(length_col, 'sum'),
                    TotalLen=('TotalLength', 'sum'))
               .reset_index())
    fam_grp['Pct'] = fam_grp.apply(
        lambda r: (r['Length'] / r['TotalLen'] * 100) if r['TotalLen'] > 0 else 0, axis=1)
    fam_grp = fam_grp[fam_grp['Count'] > 0].sort_values('Pct', ascending=False)

    if kgs_col and kgs_col in data.columns:
        fam_kgs = data.groupby('_Family')[kgs_col].sum().reset_index()
        fam_kgs.columns = ['_Family', 'KGs']
        fam_grp = fam_grp.merge(fam_kgs, on='_Family', how='left').fillna(0)
    else:
        fam_grp['KGs'] = 0

    top_family       = str(fam_grp.iloc[0]['_Family']) if not fam_grp.empty else 'N/A'
    top_family_count = int(fam_grp.iloc[0]['Count'])   if not fam_grp.empty else 0

    # ── Crew breakdown (from ROLL data — accurate per-roll crew) ──
    roll_count_col  = column_maps['cq_to_roll_count'].get(cq_code)
    roll_length_col = column_maps['cq_to_roll_length'].get(cq_code)
    roll_kgs_col    = column_maps['cq_to_roll_kgs'].get(cq_code)

    if df_roll is not None and roll_count_col and roll_count_col in df_roll.columns:
        filtered_rolls = _filter_rolls(df_roll, ser_ids=data['Ser_ID'].unique())

        crew_grp = (filtered_rolls.groupby('_Crew')
                    .agg(Count=(roll_count_col, 'sum'),
                         Length=(roll_length_col, 'sum') if roll_length_col and roll_length_col in filtered_rolls.columns else (roll_count_col, 'sum'),
                         TotalLen=('Roll Length', 'sum'))
                    .reset_index())
        crew_grp['Pct'] = crew_grp.apply(
            lambda r: (r['Length'] / r['TotalLen'] * 100) if r['TotalLen'] > 0 else 0, axis=1)
        crew_grp = crew_grp[crew_grp['Count'] > 0].sort_values('Pct', ascending=False)

        if roll_kgs_col and roll_kgs_col in filtered_rolls.columns:
            crew_kgs = filtered_rolls.groupby('_Crew')[roll_kgs_col].sum().reset_index()
            crew_kgs.columns = ['_Crew', 'KGs']
            crew_grp = crew_grp.merge(crew_kgs, on='_Crew', how='left').fillna(0)
        else:
            crew_grp['KGs'] = 0
    else:
        crew_grp = pd.DataFrame(columns=['_Crew', 'Count', 'Length', 'TotalLen', 'Pct', 'KGs'])

    top_crew       = str(crew_grp.iloc[0]['_Crew']) if not crew_grp.empty else 'N/A'
    top_crew_count = int(crew_grp.iloc[0]['Count']) if not crew_grp.empty else 0

    # ── CQ20 target logic ─────────────────────────────────────────
    if families and 'CQ20_Target_%' in data.columns:
        effective_target = float(data['CQ20_Target_%'].mean())
        target_label     = f"avg for selected {'family' if len(families) == 1 else 'families'}"
        section_label    = "CQ20 % vs Family Target Summary"
        chart_title      = "Total CQ20 % of Series Length vs Family Target — By Series"
    else:
        effective_target = OVERALL_CQ20_TARGET
        target_label     = 'overall target'
        section_label    = "CQ20 % vs Overall Target Summary"
        chart_title      = "Total CQ20 % of Series Length vs Overall Target — By Series"

    cq20_summary_cards = html.Div()
    cq20_target_section = html.Div()
    if cq_code == 'Total_CQ20' and 'TotCQ20SerLenPerc' in data.columns:
        avg_actual = float(data['TotCQ20SerLenPerc'].mean())
        pct_over   = int((data['TotCQ20SerLenPerc'] > effective_target).sum())
        pct_under  = int((data['TotCQ20SerLenPerc'] <= effective_target).sum())
        cq20_color = _cq20_target_color(avg_actual, effective_target)
        cq20_summary_cards = html.Div([
            _subsection_label(section_label),
            html.Div([
                _stat_card("Avg CQ20 %",             f"{avg_actual:.3f}%",
                           subtitle=f'vs {target_label}', color=cq20_color),
                _stat_card("CQ20 Target",            f"{effective_target:.3f}%",
                           subtitle=target_label, color=MICHELIN_NAVY),
                _stat_card("Series Over Target",     str(pct_over),
                           subtitle='series', color=COLOR_BAD if pct_over > 0 else COLOR_GOOD),
                _stat_card("Series Under/At Target", str(pct_under),
                           subtitle='series', color=COLOR_GOOD),
            ], style=_cards_row())
        ], style={'marginBottom': '24px'})

        cq20_chart = _build_cq20_target_chart(
            data, title=chart_title, subtitle=period,
            overall_target=effective_target
        )
        if cq20_chart:
            cq20_target_section = html.Div([
                _subsection_label("CQ20 % vs Target — Per Series"),
                html.Div(dcc.Graph(figure=cq20_chart), style=_panel_style()),
            ])

    # ── Summary cards ─────────────────────────────────────────────
    summary_cards = html.Div([
        _stat_card("Total Defects",   f"{total_count:,}"),
        _stat_card("Total CQ Length", f"{int(total_len):,} m"),
        _stat_card("Top Family",      f"Family {top_family}",
                   subtitle=f"{top_family_count:,} defects", color=COLOR_BAD),
        _stat_card("Top Crew",        f"Crew {top_crew}",
                   subtitle=f"{top_crew_count:,} defects",   color=COLOR_BAD),
        _stat_card("Series Affected",
                   str(data[data[count_col] > 0]['Ser_ID'].nunique())),
    ], style=_cards_row())

    kg_summary_cards = html.Div([
        _stat_card("Total Theo Weight", f"{int(total_kgs):,} kg",
                   subtitle='theoretical KGs', color=COLOR_BAD),
        _stat_card("Heaviest Family",
                   f"Family {str(fam_grp.iloc[0]['_Family']) if not fam_grp.empty else 'N/A'}",
                   subtitle=f"{int(fam_grp.iloc[0]['KGs']) if not fam_grp.empty else 0:,} kg",
                   color=COLOR_BAD),
        _stat_card("Heaviest Crew",
                   f"Crew {str(crew_grp.iloc[0]['_Crew']) if not crew_grp.empty else 'N/A'}",
                   subtitle=f"{int(crew_grp.iloc[0]['KGs']) if not crew_grp.empty else 0:,} kg",
                   color=COLOR_BAD),
    ], style=_cards_row())

    # ── Family charts ─────────────────────────────────────────────
    fig_fam = go.Figure()
    if not fam_grp.empty:
        colors = [COLOR_BAD if i == 0 else MICHELIN_NAVY for i in range(len(fam_grp))]
        fig_fam.add_trace(go.Bar(
            x=[f"Family {f}" for f in fam_grp['_Family']], y=fam_grp['Pct'],
            marker=dict(color=colors, line=dict(width=0)),
            text=[f"<b>{v:.3f}%</b>" for v in fam_grp['Pct']],
            textposition='outside', textfont=dict(size=13, color=MICHELIN_NAVY),
            customdata=list(zip(fam_grp['Count'], fam_grp['Length'])),
            hovertemplate='<b>%{x}</b><br>CQ % of Length: %{y:.3f}%<br>Count: %{customdata[0]:,}<br>Length: %{customdata[1]:,.0f} m<extra></extra>'
        ))
    fig_fam.update_layout(
        title=dict(text=f"<b>{cq_code} % of Series Length by Family</b>"
                        f"<br><sub>{period}  ·  Highest in red</sub>",
                   x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)),
        xaxis=dict(title='Family', tickangle=-30, gridcolor='#E5E7EB'),
        yaxis=dict(title='CQ % of Series Length', ticksuffix='%', gridcolor='#E5E7EB',
                   zeroline=True, zerolinecolor='#CBD5E1',
                   range=[0, fam_grp['Pct'].max() * 1.30] if not fam_grp.empty else [0, 10]),
        height=380, showlegend=False, plot_bgcolor=MICHELIN_WHITE,
        paper_bgcolor=MICHELIN_WHITE, margin=dict(t=80, b=80, l=60, r=30), bargap=0.35
    )

    # ── Crew charts (from roll data) ──────────────────────────────
    fig_crew = go.Figure()
    if not crew_grp.empty:
        colors = [COLOR_BAD if i == 0 else MICHELIN_NAVY for i in range(len(crew_grp))]
        fig_crew.add_trace(go.Bar(
            x=[f"Crew {c}" for c in crew_grp['_Crew']], y=crew_grp['Pct'],
            marker=dict(color=colors, line=dict(width=0)),
            text=[f"<b>{v:.3f}%</b>" for v in crew_grp['Pct']],
            textposition='outside', textfont=dict(size=13, color=MICHELIN_NAVY),
            customdata=list(zip(crew_grp['Count'], crew_grp['Length'])),
            hovertemplate='<b>%{x}</b><br>CQ % of Roll Length: %{y:.3f}%<br>Count: %{customdata[0]:,}<br>Length: %{customdata[1]:,.0f} m<extra></extra>'
        ))
    fig_crew.update_layout(
        title=dict(text=f"<b>{cq_code} % of Roll Length by Crew</b>"
                        f"<br><sub>{period}  ·  Highest in red  ·  From roll-level data</sub>",
                   x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)),
        xaxis=dict(title='Crew', tickangle=0, gridcolor='#E5E7EB'),
        yaxis=dict(title='CQ % of Roll Length', ticksuffix='%', gridcolor='#E5E7EB',
                   zeroline=True, zerolinecolor='#CBD5E1',
                   range=[0, crew_grp['Pct'].max() * 1.30] if not crew_grp.empty else [0, 10]),
        height=380, showlegend=False, plot_bgcolor=MICHELIN_WHITE,
        paper_bgcolor=MICHELIN_WHITE, margin=dict(t=80, b=60, l=60, r=30), bargap=0.5
    )

    fig_fam_kg = go.Figure()
    if not fam_grp.empty and fam_grp['KGs'].sum() > 0:
        fam_kg_sorted = fam_grp.sort_values('KGs', ascending=False)
        max_kg = fam_kg_sorted['KGs'].max()
        fig_fam_kg.add_trace(go.Bar(
            x=[f"Family {f}" for f in fam_kg_sorted['_Family']],
            y=fam_kg_sorted['KGs'],
            marker=dict(color=[COLOR_BAD if k == max_kg else MICHELIN_NAVY
                               for k in fam_kg_sorted['KGs']], line=dict(width=0)),
            text=[f"<b>{int(k):,} kg</b>" for k in fam_kg_sorted['KGs']],
            textposition='outside', textfont=dict(size=13, color=MICHELIN_NAVY),
            hovertemplate='<b>%{x}</b><br>Theo Weight: %{y:,.0f} kg<extra></extra>'
        ))
    fig_fam_kg.update_layout(
        title=dict(text=f"<b>{cq_code} Theo Weight by Family</b>"
                        f"<br><sub>{period}  ·  Highest in red</sub>",
                   x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)),
        xaxis=dict(title='Family', tickangle=-30, gridcolor='#E5E7EB'),
        yaxis=dict(title='Theoretical Weight (kg)', gridcolor='#E5E7EB', zeroline=True,
                   zerolinecolor='#CBD5E1',
                   range=[0, fam_grp['KGs'].max() * 1.30] if not fam_grp.empty else [0, 10]),
        height=380, showlegend=False, plot_bgcolor=MICHELIN_WHITE,
        paper_bgcolor=MICHELIN_WHITE, margin=dict(t=80, b=80, l=60, r=30), bargap=0.35
    )

    fig_crew_kg = go.Figure()
    if not crew_grp.empty and crew_grp['KGs'].sum() > 0:
        crew_kg_sorted = crew_grp.sort_values('KGs', ascending=False)
        max_kg = crew_kg_sorted['KGs'].max()
        fig_crew_kg.add_trace(go.Bar(
            x=[f"Crew {c}" for c in crew_kg_sorted['_Crew']],
            y=crew_kg_sorted['KGs'],
            marker=dict(color=[COLOR_BAD if k == max_kg else MICHELIN_NAVY
                               for k in crew_kg_sorted['KGs']], line=dict(width=0)),
            text=[f"<b>{int(k):,} kg</b>" for k in crew_kg_sorted['KGs']],
            textposition='outside', textfont=dict(size=13, color=MICHELIN_NAVY),
            hovertemplate='<b>%{x}</b><br>Theo Weight: %{y:,.0f} kg<extra></extra>'
        ))
    fig_crew_kg.update_layout(
        title=dict(text=f"<b>{cq_code} Theo Weight by Crew</b>"
                        f"<br><sub>{period}  ·  Highest in red  ·  From roll-level data</sub>",
                   x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)),
        xaxis=dict(title='Crew', tickangle=0, gridcolor='#E5E7EB'),
        yaxis=dict(title='Theoretical Weight (kg)', gridcolor='#E5E7EB', zeroline=True,
                   zerolinecolor='#CBD5E1',
                   range=[0, crew_grp['KGs'].max() * 1.30] if not crew_grp.empty else [0, 10]),
        height=380, showlegend=False, plot_bgcolor=MICHELIN_WHITE,
        paper_bgcolor=MICHELIN_WHITE, margin=dict(t=80, b=60, l=60, r=30), bargap=0.5
    )

    # ── Series trend (CQ pct by series) ───────────────────────────
    if length_col and length_col in data.columns and 'TotalLength' in data.columns:
        pct_df = data.copy()
        pct_df['_CQ_pct'] = pct_df.apply(
            lambda r: (r[length_col] / r['TotalLength'] * 100)
                      if r['TotalLength'] > 0 else 0.0, axis=1)
    else:
        pct_df = data.copy()
        pct_df['_CQ_pct'] = pct_df[count_col].fillna(0)

    pct_df['_DominantCrew'] = pct_df.apply(_dominant_crew, axis=1)

    series_trend = (
        pct_df[pct_df['_CQ_pct'] > 0][['Ser_ID', '_CQ_pct', '_Family', '_DominantCrew']]
        .copy()
        .sort_values('Ser_ID', key=lambda s: s.map(_ser_sort_key))
    )

    if kgs_col and kgs_col in data.columns:
        kgs_df = data.copy()
        kgs_df['_DominantCrew'] = kgs_df.apply(_dominant_crew, axis=1)
        series_kgs = (kgs_df[kgs_df[kgs_col] > 0][['Ser_ID', kgs_col, '_Family', '_DominantCrew']]
                      .copy()
                      .sort_values('Ser_ID', key=lambda s: s.map(_ser_sort_key)))
    else:
        series_kgs = pd.DataFrame()

    use_pct  = length_col and length_col in data.columns and 'TotalLength' in data.columns
    y_label  = f'{cq_code} % of Series Length' if use_pct else 'Defect Count'
    hover_fmt = '%{y:.3f}%' if use_pct else '%{y:,}'

    fig_trend = go.Figure()
    if not series_trend.empty:
        fig_trend.add_trace(go.Scatter(
            x=series_trend['Ser_ID'], y=series_trend['_CQ_pct'],
            mode='lines+markers',
            line=dict(color=MICHELIN_NAVY, width=2),
            marker=dict(
                color=[COLOR_BAD if v == series_trend['_CQ_pct'].max()
                       else MICHELIN_NAVY for v in series_trend['_CQ_pct']],
                size=8, line=dict(width=1, color=MICHELIN_WHITE)
            ),
            customdata=list(zip(series_trend['_Family'], series_trend['_DominantCrew'])),
            hovertemplate=(f'<b>Series %{{x}}</b><br>{y_label}: {hover_fmt}<br>'
                           'Family: %{customdata[0]}<br>Primary Crew: %{customdata[1]}<extra></extra>')
        ))
        mean_val = series_trend['_CQ_pct'].mean()
        mean_fmt = f'{mean_val:.3f}%' if use_pct else f'{mean_val:.1f}'
        fig_trend.add_hline(y=mean_val, line_dash='dash', line_color=MICHELIN_GRAY,
                            annotation_text=f'Avg: {mean_fmt}',
                            annotation_position='top right',
                            annotation_font=dict(color=MICHELIN_GRAY, size=11))
    else:
        fig_trend.add_annotation(text=f"No {cq_code} defects for this selection",
                                 xref="paper", yref="paper", x=0.5, y=0.5,
                                 showarrow=False, font=dict(size=14, color=MICHELIN_GRAY))
    fig_trend.update_layout(
        title=dict(text=f"<b>{cq_code} % of Series Length by Series</b><br>"
                        f"<sub>{period}  ·  Dashed = average  ·  Red = highest</sub>",
                   x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)),
        xaxis=dict(title='Series', tickangle=-45, gridcolor='#E5E7EB'),
        yaxis=dict(title=y_label,
                   ticksuffix='%' if use_pct else '',
                   gridcolor='#E5E7EB', zeroline=True, zerolinecolor='#CBD5E1',
                   range=[0, series_trend['_CQ_pct'].max() * 1.30]
                   if not series_trend.empty else [0, 10]),
        height=400, plot_bgcolor=MICHELIN_WHITE, paper_bgcolor=MICHELIN_WHITE,
        margin=dict(t=80, b=80, l=60, r=30), showlegend=False
    )

    fig_trend_kg = go.Figure()
    if not series_kgs.empty:
        fig_trend_kg.add_trace(go.Scatter(
            x=series_kgs['Ser_ID'], y=series_kgs[kgs_col],
            mode='lines+markers',
            line=dict(color=COLOR_BAD, width=2),
            marker=dict(
                color=[COLOR_BAD if v == series_kgs[kgs_col].max()
                       else MICHELIN_NAVY for v in series_kgs[kgs_col]],
                size=8, line=dict(width=1, color=MICHELIN_WHITE)
            ),
            customdata=list(zip(series_kgs['_Family'], series_kgs['_DominantCrew'])),
            hovertemplate=(f'<b>Series %{{x}}</b><br>{cq_code} Theo Weight: %{{y:,.1f}} kg<br>'
                           'Family: %{customdata[0]}<br>Primary Crew: %{customdata[1]}<extra></extra>')
        ))
        kg_mean = series_kgs[kgs_col].mean()
        fig_trend_kg.add_hline(y=kg_mean, line_dash='dash', line_color=MICHELIN_GRAY,
                               annotation_text=f'Avg: {kg_mean:,.0f} kg',
                               annotation_position='top right',
                               annotation_font=dict(color=MICHELIN_GRAY, size=11))
    else:
        fig_trend_kg.add_annotation(text=f"No {cq_code} weight data for this selection",
                                    xref="paper", yref="paper", x=0.5, y=0.5,
                                    showarrow=False, font=dict(size=14, color=MICHELIN_GRAY))
    fig_trend_kg.update_layout(
        title=dict(text=f"<b>{cq_code} Theoretical Weight by Series</b><br>"
                        f"<sub>{period}  ·  Dashed = average  ·  Red = highest</sub>",
                   x=0.02, xanchor='left', font=dict(size=14, color=MICHELIN_NAVY)),
        xaxis=dict(title='Series', tickangle=-45, gridcolor='#E5E7EB'),
        yaxis=dict(title='Theoretical Weight (kg)', gridcolor='#E5E7EB', zeroline=True,
                   zerolinecolor='#CBD5E1',
                   range=[0, series_kgs[kgs_col].max() * 1.30]
                   if not series_kgs.empty else [0, 10]),
        height=400, plot_bgcolor=MICHELIN_WHITE, paper_bgcolor=MICHELIN_WHITE,
        margin=dict(t=80, b=80, l=60, r=30), showlegend=False
    )

    # ── Crew trend from roll data ─────────────────────────────────
    crew_trend_section = html.Div()
    if df_roll is not None:
        filtered_rolls = _filter_rolls(df_roll, ser_ids=data['Ser_ID'].unique())
        if not filtered_rolls.empty:
            crew_trend_fig = _build_crew_trend_chart(
                filtered_rolls, [cq_code], period, cq_code,
                column_maps=column_maps,
                effective_target=effective_target
            )
            if crew_trend_fig:
                crew_trend_section = html.Div([
                    _subsection_label(f"{cq_code} % of Roll Length by Crew — Monthly Trend"),
                    html.Div(dcc.Graph(figure=crew_trend_fig), style=_panel_style()),
                ])

    return html.Div([
        _section_header(f"CQ Focus: {cq_code}",
                        f"{period}  ·  Defect breakdown by Family and Crew"),
        _subsection_label("Defect Count Summary"),
        summary_cards,
        _subsection_label("Theoretical Weight Summary"),
        kg_summary_cards,
        cq20_summary_cards,
        cq20_target_section,
        crew_trend_section,
        _subsection_label(f"{cq_code} % of Length — by Family & Crew"),
        html.Div([
            html.Div(dcc.Graph(figure=fig_fam),
                     style={**_panel_style(), 'display': 'inline-block',
                            'width': '60%', 'verticalAlign': 'top'}),
            html.Div(dcc.Graph(figure=fig_crew),
                     style={**_panel_style(), 'display': 'inline-block',
                            'width': '38%', 'verticalAlign': 'top', 'marginLeft': '2%'}),
        ]),
        _subsection_label(f"{cq_code} Theoretical Weight — by Family & Crew"),
        html.Div([
            html.Div(dcc.Graph(figure=fig_fam_kg),
                     style={**_panel_style(), 'display': 'inline-block',
                            'width': '60%', 'verticalAlign': 'top'}),
            html.Div(dcc.Graph(figure=fig_crew_kg),
                     style={**_panel_style(), 'display': 'inline-block',
                            'width': '38%', 'verticalAlign': 'top', 'marginLeft': '2%'}),
        ]),
        _subsection_label(f"{cq_code} % of Series Length Trend — Across Series"),
        html.Div(dcc.Graph(figure=fig_trend), style=_panel_style()),
        _subsection_label(f"{cq_code} Theoretical Weight Trend — Across Series"),
        html.Div(dcc.Graph(figure=fig_trend_kg), style=_panel_style()),
    ])


def build_series_report(data, series_id, cq_list, column_maps):
    if data.empty:
        return _empty_msg(f"No data found for Series {series_id}.")

    cq_to_ser_count  = column_maps['cq_to_ser_count']
    cq_to_ser_length = column_maps['cq_to_ser_length']
    cq_to_ser_kgs    = column_maps['cq_to_ser_kgs']
    all_cq_codes     = column_maps['all_cq_codes']

    row          = data.iloc[0]
    total_length = float(row.get('TotalLength', 1) or 1)
    total_rolls  = float(row.get('NumberofRolls', 0) or 0)
    d_rolls      = int(row.get('DRolls', 0) or 0)
    pct_d        = float(row.get('DRollPercent', 0) or 0)
    family_val   = str(row.get('Family', 'N/A')).strip()
    date_str     = str(row.get('DateMfg', ''))[:10]
    crew_str     = _crew_summary_str(row)

    cq20_ser_perc = float(row.get('TotCQ20SerLenPerc', 0) or 0)
    cq20_target   = float(row.get('CQ20_Target_%', 0) or 0)
    cq20_color    = _cq20_target_color(cq20_ser_perc, cq20_target)

    candidate_codes = all_cq_codes if not cq_list else cq_list
    active_codes = [c for c in candidate_codes
                    if int(row.get(cq_to_ser_count.get(c, ''), 0) or 0) > 0]

    cq_count_cards = [
        _stat_card(code, str(int(row.get(cq_to_ser_count[code], 0) or 0)),
                   subtitle='defects', color=MICHELIN_NAVY)
        for code in active_codes if code in cq_to_ser_count
    ]

    cq_kg_cards = [
        _stat_card(code, f"{int(row.get(cq_to_ser_kgs.get(code, ''), 0) or 0):,} kg",
                   subtitle='theo weight', color=COLOR_BAD)
        for code in active_codes
        if code in cq_to_ser_kgs
        and float(row.get(cq_to_ser_kgs[code], 0) or 0) > 0
    ]

    length_rows, kg_rows = [], []
    for code in active_codes:
        len_col = cq_to_ser_length.get(code)
        kgs_col = cq_to_ser_kgs.get(code)
        if len_col and len_col in row.index:
            raw = float(row.get(len_col, 0) or 0)
            kgs = float(row.get(kgs_col, 0) or 0) if kgs_col and kgs_col in row.index else 0
            if raw > 0:
                length_rows.append({
                    'CQ': code,
                    'Pct_Length': round(raw / total_length * 100, 2),
                    'Raw_Length': raw
                })
            if kgs > 0:
                kg_rows.append({'CQ': code, 'KGs': round(kgs, 1), 'Raw_Length': raw})

    # ── Crew participation cards ──────────────────────────────────
    crew_cards = _crew_participation_cards(row)
    crew_section = html.Div([
        _subsection_label("Crew Participation"),
        html.Div(crew_cards, style=_cards_row())
    ], style={'marginBottom': '24px'}) if crew_cards else html.Div()

    return html.Div([
        _section_header(f"Series {series_id}",
                        f"Family: {family_val}  ·  Date: {date_str}  ·  {crew_str}  ·  "
                        f"Total Rolls: {int(total_rolls)}  ·  Total Length: {int(total_length):,} m"),
        html.Div([
            _stat_card("Family",       family_val,  color=MICHELIN_NAVY),
            _stat_card("D Rolls",      str(d_rolls)),
            _stat_card("% D Rolls",    f"{pct_d:.1f}%",
                       color=COLOR_GOOD if pct_d > 95 else COLOR_BAD),
            _stat_card("Total Length", f"{int(total_length):,} m"),
            _stat_card("Total Rolls",  str(int(total_rolls))),
            _stat_card("CQ20 % Length", f"{cq20_ser_perc:.3f}%",
                       subtitle=f"Target: {cq20_target:.3f}%", color=cq20_color),
        ], style=_cards_row()),

        crew_section,

        html.Div([
            _subsection_label("CQ Defect Counts"),
            html.Div(cq_count_cards, style=_cards_row())
        ], style={'marginBottom': '24px'}) if cq_count_cards else html.Div(),

        html.Div([
            _subsection_label("CQ Theoretical Weight (KGs)"),
            html.Div(cq_kg_cards, style=_cards_row())
        ], style={'marginBottom': '24px'}) if cq_kg_cards else html.Div(),

        _subsection_label("CQ Length as % of Total Series Length"),
        html.Div(dcc.Graph(figure=_build_bar_chart(
            pd.DataFrame(length_rows),
            title="CQ Defect Length as % of Total Series Length",
            subtitle=(f"Series {series_id}  ·  Family {family_val}  ·  "
                      f"Total Length: {int(total_length):,} m"),
            y_label="% of Total Length"
        )), style=_panel_style()),

        _subsection_label("CQ Theoretical Weight by Code"),
        html.Div(dcc.Graph(figure=_build_kg_bar_chart(
            pd.DataFrame(kg_rows),
            title="CQ Theoretical Weight (KGs)",
            subtitle=f"Series {series_id}  ·  Family {family_val}"
        )), style=_panel_style()),
    ])