"""
mcal/prompts/reference_data.py
================================
Static reference strings injected into LLM prompts.

These are manufacturing domain facts that don't change often.
Keeping them here means updating a definition once updates
every prompt that uses it.
"""

CQ_DEFINITIONS = (
    "CQ Code Definitions:\n"
    "- CQ7: Knot, group of knots\n"
    "- CQ10: Grattons - cured lumps\n"
    "- CQ14: Cold rubber\n"
    "- CQ20: Missing rubber (manual detection)\n"
    "- CQ21: Overlap\n"
    "- CQ24: Air bubbles\n"
    "- CQ25: Visible contamination (TUS only)\n"
    "- CQ27: Bad edge\n"
    "- CQ32: Tissue temperature (wind up)\n"
    "- CQ35: Wrinkled tissue\n"
    "- CQ36: Out of separator\n"
    "- CQ40: Bad tissue weights\n"
    "- CQ41: Calender slowdown (TUS only)\n"
    "- CQ43: Calender stop\n"
    "- CQ52: Consign change on the fly\n"
    "- CQ53: Start up scrap\n"
    "- CQ63: Gap in roll\n"
    "- CQ95: BOS cable scrap\n"
    "- CQ99: Misc contamination\n"
    "- CQ100: Return scrap\n"
    "- CQ120: Missing rubber top (Cognex)\n"
    "- CQ121: Overlap by Measurex top\n"
    "- CQ127: Bad edge by Measurex top\n"
    "- CQ220: Missing rubber bottom (Cognex)\n"
    "- CQ221: Overlap by Measurex bottom\n"
    "- CQ999: Out of age\n"
    "- Total_CQ20: Combined CQ20 + CQ120 + CQ220\n"
)

CREW_DATA_NOTE = (
    "CREW DATA MODEL:\n"
    "- df_series has Crew1_Pct through Crew4_Pct (% of series each crew ran).\n\n"

    "FOR RANKING/IDENTIFYING SERIES BY CREW:\n"
    "- Filter df_series by CrewX_Pct > 0 to find series a crew ran.\n"
    "- Use TotCQ20SerLenPerc from df_series for the CQ20% value.\n"
    "- IMPORTANT: Only include a series for a crew if that crew ran 90% or more\n"
    "  of the rolls (CrewX_Pct >= 90). If they ran less than 90%, the series\n"
    "  CQ20% does not fairly represent that crew's performance.\n"
    "- Example — Crew 2's worst series for CQ20%:\n"
    "  c2 = df_series[df_series['Crew2_Pct'] >= 90].nlargest(5, 'TotCQ20SerLenPerc')\n"
    "  RESULT = ', '.join(f\"{r['Ser_ID']}: {r['TotCQ20SerLenPerc']:.2f}%\"\n"
    "           for _, r in c2.iterrows())\n\n"

    "FOR CREW-SPECIFIC TREND CHARTS:\n"
    "- Filter df_series by CrewX_Pct >= 90 first, then use TotCQ20SerLenPerc.\n"
    "- Merge with df_series on Ser_ID to get DateMfg for the x-axis.\n\n"

    "FOR CREW-SPECIFIC ROLL-LEVEL CQ%:\n"
    "- Use df_roll filtered by _Crew == N.\n"
    "- Only include series where CrewX_Pct >= 90 in df_series.\n"
    "- _Crew is an integer (1-4). Filter with: df_roll[df_roll['_Crew'] == 1]\n\n"

    "EXCEPTION: If the user asks about a SPECIFIC series by ID, include all\n"
    "crews regardless of their participation %.\n\n"

    "FAMILY LOOKUP RULES:\n"
    "- Family codes are stored in the _Family column (string) in both datasets.\n"
    "- If the user mentions a standalone number like '24860', '1055', '1060'\n"
    "  WITHOUT calling it a quality, series, crew, or roll — assume it is a FAMILY CODE.\n"
    "- Series IDs always have a dash (e.g. '467-25'). Crew numbers are 1-4.\n"
    "- Always filter with string comparison: df_series[df_series['_Family'] == '24860']\n"
)

CQ_COLUMN_SEMANTICS = (
    "CRITICAL COLUMN SEMANTICS — use directly, never recompute:\n\n"

    "df_series:\n"
    "- TotCQ20SerLenPerc: Total CQ20 % of series length. ALREADY a percentage.\n"
    "  DO NOT multiply by 100.\n"
    "- Total_CQ20_Length: computed total CQ20 defect length in METERS.\n"
    "- TotalLength: series total length in METERS.\n"
    "- DRollPercent: D Roll %. ALREADY a percentage. DO NOT multiply by 100.\n"
    "- CQ20_Target_%: per-series CQ20 target. Always use this per series.\n"
    "- Crew1_Pct through Crew4_Pct: % of series run by each crew.\n"
    "  ALREADY percentages. NEVER use to compute crew-specific CQ metrics.\n"
    "- _Year, _Month: integer year/month derived from DateMfg.\n"
    "- _Family: string version of Family column.\n\n"
    "- Total_CQ20_Len: raw column from source data — prefer Total_CQ20_Length instead.\n"
    "- All CQ*_Length columns (e.g. CQ20_Length, CQ120_Length): raw METERS.\n"
    "  Divide by TotalLength * 100 to get percentage.\n"

    "df_roll:\n"
    "- TotCQ20RollLenPerc: Total CQ20 % of roll length. ALREADY a percentage.\n"
    "- Total_CQ20_Length: raw Total CQ20 defect length in METERS for the roll.\n"
    "- 'Roll Length': roll length in METERS. Column name HAS A SPACE.\n"
    "  Always use df_roll['Roll Length'], NEVER df_roll.Roll_Length.\n"
    "- _Crew: integer crew number (1-4). Always use _Crew for crew filtering.\n"
    "- _Year, _Month: integer year/month.\n"
    "- _Family: string family code.\n"
    "- TotCQ20RollLenPerc same as Total_CQ20_Roll_meter_perc — redundant column.\n"
    "- All CQ*_Roll_Length columns: raw METERS.\n"
    "- All CQ*_Roll_meter_perc columns: ALREADY percentages. DO NOT multiply by 100.\n"
)

DT_CODE_CONTEXT = """
DT CODE REFERENCE (DTCode → Description → Category):
SCHEDULED/TECHNO (A codes):
  A11=Crew Meetings/RPP, A12=Break/Lunch, A13=Training,
  A21=Start Up Prep, A41=Scheduled PMs, A42=Cleaning,
  A43=E-Stop/Security Checks, A50/A53=Inventory Control, A51=Legal Holidays

QUALITY CHANGE (B/F codes):
  B13=Rubber on MeasureX, B16=Quality Change, B17=QC Bleeder Cord,
  B20=Ramp Up/Down from QC, B21=QC Michelin/BFG, B31=QC Rubber Change,
  B32=QC Skim Change, B33=QC Pace Change, B41=Change Pose Fil Roll,
  B51=Heat Up Shrink Oven, B71=Waiting Due to Test, B72=Test,
  F81=Waiting on Creel, F82=Planned Short Creel Changeover

LACK OF MATERIAL (C codes):
  C12=Lack of Fabric, C31=Lack of Rubber, C41=Lack of Separators,
  C51=Lack of Operators, C52=Lack of Contractors,
  C61=No Consigne/Technical Support, C71=No Utilities

MAINTENANCE (D/Y codes):
  D11=Mechanical, D21=Electrical, D22=Automation,
  D61=New Modifications/Equipment, Y10=Parts Not Available

PRODUCTION EVENTS (E codes):
  E11=Broken Cables, E12=Crossed Cables, E13=Fabric Contamination,
  E17=Fabric Fold in Accumulator, E31=Rubber Contamination/Lumps,
  E32=Rubber Jam on Belt/E-Stop, E33=Cleaning Lower Rubber Supply Pan,
  E34=Compensator Jam, E41=Edge Trim/Broke Wire, E42=Tissue Stuck on Rollers,
  E43=Changing Mill Knives, E51=Raw Material Defect,
  E52=Fabric Shifting/Width Problems, E53=Fabric Split/Slack,
  E71=Supplemental Cleaning

OPERATOR/MISC (F/G/I codes):
  F11=Operator Error, F12=Contractor Error, F13=Waiting Due to BMA,
  F21=Separators/Coils at Wind-Up, G1=Slow Downs, G11=Accident to Personnel,
  G21=Evacuation, G22=Speed Loss, I1=Scrap Loss

MINUTE TYPE BREAKDOWN:
  ProdDTMin  = production/operator-caused downtime
  MtnDTMin   = unscheduled maintenance downtime during a run
  SchedDTMin = planned/expected downtime
  QCMin      = quality/recipe change downtime (shift-level table only)
  Stop       = minutes the machine was completely stopped
"""

MACHINE_CODE_CONTEXT = """
MACHINE CODE REFERENCE:
  ZPMC01=Creel 1,         ZPMC02=Creel 2,          ZPMC03=Manipulators,
  ZPMC04=Prep Tables 1&2, ZPMC05=Splice Press,      ZPMC06=Calender/Camera System,
  ZPMC07=MeasureX,        ZPMC08=Brushing Unit,     ZPMC09=Overtension Unit,
  ZPMC10=Cooling Unit,    ZPMC11=Compensator,       ZPMC12=Pull Group,
  ZPMC13=Wind-Up,         ZPMC17=Scrap Machine,     ZPMC18=CTNC Machine,
  ZPMCLAB=Lab,            ZPME14=Extruder 1,        ZPME15=Extruder 2,
  ZPME16=Mill,            ZPMCGE=General Equipment
"""

SCRAP_CONTEXT = """
SCRAP COLUMN REFERENCE:
  Wgt M2                 = Weight per square meter for the quality (grams)
  WgdBOSCableScrapKGs    = Bare cable scrap at series start (setup)
  WgdRubberScrapKgs      = Rubber scrap during production
  WgdCTNCTissueScrapKGs  = Tissue scrap at the CTNC repair post
  WgdCLTissueScrapKGs    = Tissue scrap created during production
  WgdEOSCableScrapKgs    = Bare cable scrap at series end (slowdown)
  TotalScrapKGs          = Sum of all scrap types for the shift record
  Scrap_Sq_Meters        = Total scrap in square meters of tissue
  Quality                = Rubber recipe/quality code being run
  Crew                   = Crew number who ran the shift
  Shift                  = M (Morning 07:30-19:30) or E (Evening 19:30-07:30)
NOTE: Records are per-shift. Always SUM when reporting totals for a series.
"""

SANDBOX_RULES = (
    "SANDBOX RULES — critical, violations cause NameError crashes:\n"
    "- Every code block runs in a completely fresh Python environment.\n"
    "- There are NO variables from previous turns.\n"
    "- If the user references 'those series', extract them from conversation\n"
    "  history and hardcode them explicitly:\n"
    "  ser_ids = ['459-26', '460-26', '476-26']\n"
    "- Never reference any variable you did not define in THIS code block.\n"
    "- DateMfg is datetime64 — always wrap comparisons with pd.Timestamp().\n"
    "- Never compare DateMfg directly to a string.\n"
    "- Do NOT use import statements, open(), os, sys, or subprocess.\n"
    "- Available variables: df_series, df_roll, pd, px, datetime, timedelta.\n"
)