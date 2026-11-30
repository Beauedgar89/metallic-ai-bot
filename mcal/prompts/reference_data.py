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
DT CODE REFERENCE — Code | Full Description | Category | Practical Notes:

SCHEDULED / TECHNO (A codes):
A11 | CREW MEETINGS / RPP | Techno | Used for crew meetings and target discussions
A12 | BREAK OR LUNCH | Lack of Operators | Not enough crew members present for break relief
A13 | TRAINING OF PERSONNEL | Training | Training new people
A21 | START UP PREPARATION | Start Up Prep | Getting the line prepared for start up
A41 | SCHEDULED P.M.'S | PM | Scheduled preventive maintenance downtime
A42 | CLEANING | Cleaning | Cleaning of the line
A43 | E-STOP OR SECURITY CHECKS | Safety | Safety and security checks
A50 | INVENTORY CONTROL | Planned | Planned inventory control
A51 | LEGAL HOLIDAYS | Planned | Holiday
A53 | INVENTORY CONTROL | Planned | Same as A50

QUALITY CHANGE (B / F codes):
B13 | RUBBER ON MEASUREX | Production | Rubber stopped the MeasureX; had to remove rubber
B16 | QUALITY CHANGE | Quality Change | Quality or recipe change
B17 | QUALITY CHANGE - BLEEDER CORD | Quality Change | Had to add bleeder cord for the quality
B20 | RAMP UP/RAMP DOWN FROM QUALITY CHANGE | Quality Change | Speed ramp associated with a quality change
B21 | QUALITY CHANGE - MICHELIN/BFG | Quality Change | Quality change between Michelin and BFG specs
B31 | QC - RUBBER CHANGE | Quality Change | Rubber type/recipe change
B32 | QC - SKIM CHANGE | Quality Change | Skim thickness setpoint change
B33 | QC - PACE CHANGE | Quality Change | Pace setpoint change
B41 | CHANGE POSE FIL ROLL | Quality Change | Had to change out the Pos fil roll to another size
B51 | HEAT UP SHRINK OVEN | Production | Heat up time for shrink oven
B71 | WAITING DUE TO TEST | Miscellaneous | Wait for a test on the line
B72 | TEST | Miscellaneous | Test recipe run
F81 | WAITING ON CREEL | Quality Change | Next creel was not ready when line finished with current creel
F82 | PLANNED SHORT CREEL CHANGEOVER | Quality Change | Planned downtime: quality runtime shorter than next quality prep time

LACK OF MATERIAL (C codes):
C12 | LACK OF FABRIC | Lack of Fabric | No fabric material available
C31 | LACK OF RUBBER | Lack of Rubber | No rubber available to run
C41 | LACK OF SEPARATORS | Lack of Separators | Lack of or low on separators
C51 | LACK OF OPERATORS | Lack of Operators | Not enough crew members present for the shift
C52 | LACK OF CONTRACTORS | Miscellaneous | Not enough contractors present
C61 | NO CONSIGNE OR TECHNICAL SUPPORT | Lack of Quality Support | No support from quality team
C71 | NO UTILITIES | No Utilities | Loss of utilities such as heat or power (e.g. steam, compressed air)

MAINTENANCE (D / Y codes):
D11 | MECHANICAL BREAKDOWN | Maintenance | Mechanical machine breakdown
D21 | ELECTRICAL BREAKDOWN | Maintenance | Electrical machine breakdown
D22 | AUTOMATION / PLC BREAKDOWN | Maintenance | PLC or automation related breakdown
D61 | NEW MODIFICATIONS OR EQUIPMENT | Project | New modification or upgrade to machine
Y10 | PARTS NOT AVAILABLE | Maintenance | Parts not available in J-Store (storeroom)

PRODUCTION EVENTS (E codes):
E11 | BROKEN CABLES | Production | Cable broken while running
E12 | CROSSED CABLES | Production | Crossed cables while running
E13 | CONTAMINATION OF FABRIC | Production | Fabric contamination issue
E17 | FABRIC FOLD IN ACCUMULATOR | Production | Fabric folded in the accumulator
E31 | RUBBER CONTAMINATION / LUMPS | Production | Rubber contamination or cured lumps on the belt
E32 | RUBBER JAM ON BELT OR E-STOP | Production | Rubber jammed a conveyor belt or an e-stop was triggered
E33 | CLEANING LOWER RUBBER SUPPLY PAN | Production | Cleaning of the lower rubber supply pan
E34 | COMPENSATOR JAM | Production | Compensator jammed
E41 | EDGE TRIM PROBLEMS / BROKE WIRE | Production | Edge trim issues; possibly a broken edge trim wire
E42 | TISSUE STUCK ON ROLLERS | Production | Tissue became stuck on one of the rollers
E43 | CHANGING MILL KNIVES | Techno | Changing a dull mill knife
E51 | RAW MATERIAL DEFECT | Production | Issues with incoming raw material quality
E52 | FABRIC SHIFTING OR WIDTH PROBLEMS | Production | Fabric shifting or width out of spec
E53 | FABRIC SPLIT OR SLACK | Production | Fabric split or slack condition
E54 | INCORRECTLY LABELED FABRIC ROLL | Production | Incorrectly labeled fabric roll scanned in
E61 | PROBLEMS WITH TEST MATERIALS | Miscellaneous | Problems with test materials or products
E71 | SUPPLEMENTAL CLEANING | Production | Cleaning because of quality issues

OPERATOR / MISC (F, G, I codes):
F11 | OPERATOR ERROR | Operator Error | Operator caused an error
F12 | CONTRACTOR ERROR | Production | Contractor caused an error
F13 | WAITING DUE TO BMA | Miscellaneous | BMA work order system was down or faulted
F21 | SEPARATORS / COILS AT WIND-UP | Packaging Issues | Issues with bad separators or coils at end of production line
G1  | SLOW DOWN | Slow Downs | Line had to slow down (reason may be in Reason field)
G11 | ACCIDENT TO PERSONNEL | Miscellaneous | Someone was injured
G21 | EVACUATION | Planned | Planned evacuation drill
G22 | SPEED LOSS - REASON NOT ENTERED | Slow Downs | Line slowed down but reason not yet entered
I1  | SCRAP LOSS | Scrap Loss | Scrap loss event logged
"""

MACHINE_CODE_CONTEXT = """
MACHINE CODE REFERENCE:
  ZPMC01=Creel 1,        ZPMC02=Creel 2,         ZPMC03=Manipulators,
  ZPMC04=Prep Tables 1&2, ZPMC05=Splice Press,   ZPMC06=Calender/Camera System,
  ZPMC07=MeasureX,       ZPMC08=Brushing Unit,   ZPMC09=Overtension Unit,
  ZPMC10=Cooling Unit,   ZPMC11=Compensator,     ZPMC12=Pull Group,
  ZPMC13=Wind-Up,        ZPMC17=Scrap Machine,   ZPMC18=CTNC Machine,
  ZPMCLAB=Lab,           ZPME14=Extruder 1,      ZPME15=Extruder 2,
  ZPME16=Mill,           ZPMCGE=General Equipment
  Assembly codes add a suffix (e.g. ZPMC13-02 = Wind-Up sub-assembly 2).
"""

SCRAP_CONTEXT = """
SCRAP COLUMN REFERENCE:
  WgdBOSCableScrapKGs    = Bare cable scrap at series start (setup)
  WgdRubberScrapKgs      = Rubber scrap during production
  WgdCTNCTissueScrapKGs  = Tissue scrap removed at the CTNC repair post
  WgdCLTissueScrapKGs    = Tissue scrap created during production
  WgdEOSCableScrapKgs    = Bare cable scrap at series end (slowdown)
  TotalScrapKGs          = Sum of all scrap types for the shift record
  Scrap_Sq_Meters        = Total scrap in square meters of tissue
  Wgt M2                 = Weight per square meter for the quality (grams)
  Quality                = Rubber recipe/quality code being run
  Crew                   = Crew number who ran the shift
  Shift                  = M (Morning 07:30-19:30) or E (Evening 19:30-07:30)
NOTE: Records are per-shift, so a series spanning multiple shifts has multiple rows.
Always aggregate (SUM) when reporting totals for a series.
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