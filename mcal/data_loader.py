"""
mcal/data_loader.py
====================
Loads the MCal series and roll datasets from Dataiku.

Handles both in-DSS (import dataiku) and remote (dataikuapi) execution.
Data is cached in memory after first load — call invalidate_cache() to
force a fresh load (e.g. after a Dataiku recipe run updates the data).
"""

import logging
import traceback
import importlib

import pandas as pd

from mcal.config import DATASET_SERIES, DATASET_ROLLS, ALL_CREWS

logger = logging.getLogger("app.mcal.data_loader")

# ── In-process cache ──────────────────────────────────────────────────────
_cache: dict = {}


def invalidate_cache() -> None:
	"""Force the next _get_data() call to reload from Dataiku."""
	global _cache
	_cache = {}
	logger.info("Data cache invalidated")


def get_data() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
	"""
	Load and return (df_series, df_roll, column_maps).
	Uses cached data after first successful load.
	Returns empty DataFrames with empty column_maps on failure.
	"""
	if _cache:
		return _cache["df_series"], _cache["df_roll"], _cache["column_maps"]

	try:
		df_series = _load_dataset(DATASET_SERIES)
		df_roll   = _load_dataset(DATASET_ROLLS)

		df_series = _prep_series(df_series)
		df_roll   = _prep_rolls(df_roll)

		column_maps = _build_column_maps(df_series, df_roll)

		_cache["df_series"]    = df_series
		_cache["df_roll"]      = df_roll
		_cache["column_maps"]  = column_maps

		logger.info(
			"Data loaded: %d series, %d rolls",
			len(df_series), len(df_roll)
		)
		return df_series, df_roll, column_maps

	except Exception as e:
		logger.error("Data load failed: %s\n%s", e, traceback.format_exc())
		empty_maps = {
			"cq_to_ser_count":  {},
			"cq_to_ser_length": {},
			"cq_to_ser_kgs":    {},
			"all_cq_codes":     [],
			"cq_codes":         [],
			"cq_to_roll_count":  {},
			"cq_to_roll_length": {},
			"cq_to_roll_kgs":    {},
			"cq_to_roll_pct":    {},
		}
		return pd.DataFrame(), pd.DataFrame(), empty_maps


def _load_dataset(dataset_name: str) -> pd.DataFrame:
	"""
	Load a Dataiku dataset as a DataFrame.
	Tries in-DSS import first, falls back to remote iter_rows.
	"""
	try:
		dataiku = importlib.import_module("dataiku")
		logger.info("Loading dataset (in-DSS): %s", dataset_name)
		return dataiku.Dataset(dataset_name).get_dataframe()
	except ImportError:
		pass

	# Remote path via iter_rows
	logger.info("Loading dataset (remote): %s", dataset_name)
	from core.llm_client import _get_project
	project = _get_project()
	dataset = project.get_dataset(dataset_name)

	# Get column names from schema
	schema  = dataset.get_schema()
	columns = [col["name"] for col in schema["columns"]]

	# Stream rows into a DataFrame
	rows = list(dataset.iter_rows())
	df   = pd.DataFrame(rows, columns=columns)
	logger.info("Dataset loaded (remote): %s — %d rows", dataset_name, len(df))
	return df


# ── Prep functions ────────────────────────────────────────────────────────

def _prep_series(df: pd.DataFrame) -> pd.DataFrame:
	"""Clean and enrich the series dataset."""
	df = df.copy()
	df["DateMfg"] = pd.to_datetime(df["DateMfg"])
	df["_Year"]   = df["DateMfg"].dt.year
	df["_Month"]  = df["DateMfg"].dt.month
	df["_Family"] = df["Family"].astype(str).str.strip()

	# Fill NaN CQ and theoretical weight columns
	cq_fill = [
		c for c in df.columns
		if c.startswith("CQ") and (c.endswith("_count") or c.endswith("_Length"))
	]
	theo_fill = [
		c for c in df.columns
		if c.startswith("Theo_") and c.endswith("_KGs")
	]
	df[cq_fill + theo_fill] = df[cq_fill + theo_fill].fillna(0)

	# Ensure Total_CQ20 aggregates exist
	if "Total_CQ20_Length" not in df.columns:
		df["Total_CQ20_Length"] = (
			df[["CQ20_Length", "CQ120_Length", "CQ220_Length"]]
			.fillna(0).sum(axis=1)
		)
	if "Total_CQ20_count" not in df.columns:
		df["Total_CQ20_count"] = (
			df[["CQ20_count", "CQ120_count", "CQ220_count"]]
			.fillna(0).sum(axis=1)
		)

	# Crew pct columns
	for c in ALL_CREWS:
		col = f"Crew{c}_Pct"
		if col in df.columns:
			df[col] = df[col].fillna(0)

	return df


def _prep_rolls(df: pd.DataFrame) -> pd.DataFrame:
	"""Clean and enrich the roll dataset."""
	df = df.copy()
	df["DateMfg"] = pd.to_datetime(df["DateMfg"])
	df["_Year"]   = df["DateMfg"].dt.year
	df["_Month"]  = df["DateMfg"].dt.month
	df["_Crew"]   = df["Crew_Corrected"].fillna(-1).astype(int)
	df["_Family"] = df["Family"].astype(str).str.strip()
	df["Roll Num"] = df["Roll Num"].astype(int)
	return df


def _build_column_maps(df_series: pd.DataFrame,
					   df_roll: pd.DataFrame) -> dict:
	"""Build the CQ column lookup dictionaries."""
	cq_codes = sorted(
		set(
			c.replace("_count", "")
			for c in df_series.columns
			if c.endswith("_count") and c.startswith("CQ")
		),
		key=lambda x: int("".join(filter(str.isdigit, x)) or 0)
	)
	all_cq_codes = cq_codes + ["Total_CQ20"]

	# Series-level maps
	cq_to_ser_count  = {code: f"{code}_count"  for code in cq_codes}
	cq_to_ser_count["Total_CQ20"]  = "Total_CQ20_count"

	cq_to_ser_length = {code: f"{code}_Length" for code in cq_codes}
	cq_to_ser_length["Total_CQ20"] = "Total_CQ20_Length"

	cq_to_ser_kgs = {
		code: f"Theo_{code}_KGs"
		for code in cq_codes
		if f"Theo_{code}_KGs" in df_series.columns
	}
	cq_to_ser_kgs["Total_CQ20"] = "Theo_Total_CQ20_KGs"

	# Roll-level maps
	cq_to_roll_count = {
		code: f"{code}_Roll_count"
		for code in cq_codes
		if f"{code}_Roll_count" in df_roll.columns
	}
	cq_to_roll_count["Total_CQ20"] = "Total_CQ20_count"

	cq_to_roll_length = {
		code: f"{code}_Roll_Length"
		for code in cq_codes
		if f"{code}_Roll_Length" in df_roll.columns
	}
	cq_to_roll_length["Total_CQ20"] = "Total_CQ20_Length"

	cq_to_roll_pct = {
		code: f"{code}_Roll_meter_perc"
		for code in cq_codes
		if f"{code}_Roll_meter_perc" in df_roll.columns
	}
	cq_to_roll_pct["Total_CQ20"] = "Total_CQ20_Roll_meter_perc"

	cq_to_roll_kgs = {
		code: f"Theo_{code}_KGs"
		for code in cq_codes
		if f"Theo_{code}_KGs" in df_roll.columns
	}
	cq_to_roll_kgs["Total_CQ20"] = "Theo_Total_CQ20_KGs"

	return {
		"cq_codes":          cq_codes,
		"all_cq_codes":      all_cq_codes,
		"cq_to_ser_count":   cq_to_ser_count,
		"cq_to_ser_length":  cq_to_ser_length,
		"cq_to_ser_kgs":     cq_to_ser_kgs,
		"cq_to_roll_count":  cq_to_roll_count,
		"cq_to_roll_length": cq_to_roll_length,
		"cq_to_roll_pct":    cq_to_roll_pct,
		"cq_to_roll_kgs":    cq_to_roll_kgs,
	}