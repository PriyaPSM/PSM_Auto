#!/usr/bin/env python3
import argparse
import os
import sys
from pathlib import Path
import pandas as pd
import numpy as np
import seaborn as sns
import matplotlib.pyplot as plt

plt.switch_backend('Agg')

EXPECTED_SHEET_NAMES = None  # autodetect


def read_input_excel(path: Path) -> pd.DataFrame:
	if not path.exists():
		raise FileNotFoundError(f"Input file not found: {path}")
	# Try to read all sheets and concatenate
	xl = pd.ExcelFile(path)
	sheets = EXPECTED_SHEET_NAMES or xl.sheet_names
	frames = []
	for name in sheets:
		try:
			df = xl.parse(name)
			df["__sheet__"] = name
			frames.append(df)
		except Exception as e:
			print(f"Warning: failed to parse sheet {name}: {e}", file=sys.stderr)
	if not frames:
		raise RuntimeError("No readable sheets found in the Excel file")
	combined = pd.concat(frames, ignore_index=True)
	return combined


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
	# Normalize column names for common RCA fields
	colmap_candidates = {
		"project": ["project", "application", "service", "app", "system"],
		"incident_id": ["incident id", "id", "ticket", "ticket id"],
		"rca_category": ["rca category", "root cause", "cause", "category"],
		"mttr_hours": ["mttr", "mttr (hrs)", "mttr hours", "resolution time (hrs)", "time to resolve (hrs)"],
		"occurred_on": ["date", "occurred on", "incident date", "created at", "opened at"],
		"severity": ["severity", "sev", "priority", "impact"],
	}
	norm = {c: c for c in df.columns}
	lower = {str(c).strip().lower(): c for c in df.columns}
	for target, alts in colmap_candidates.items():
		for alt in alts:
			if alt in lower:
				norm[lower[alt]] = target
				break
	return df.rename(columns=norm)


def coerce_types(df: pd.DataFrame) -> pd.DataFrame:
	if "mttr_hours" in df.columns:
		df["mttr_hours"] = pd.to_numeric(df["mttr_hours"], errors="coerce")
	if "occurred_on" in df.columns:
		df["occurred_on"] = pd.to_datetime(df["occurred_on"], errors="coerce")
	return df


def compute_metrics(df: pd.DataFrame) -> dict:
	metrics = {}
	if "rca_category" in df.columns:
		metrics["by_category_counts"] = (
			df.groupby("rca_category").size().sort_values(ascending=False)
		)
		if "mttr_hours" in df.columns:
			metrics["by_category_mttr_mean"] = (
				df.groupby("rca_category")["mttr_hours"].mean().sort_values(ascending=False)
			)
	if "project" in df.columns:
		metrics["by_project_counts"] = df.groupby("project").size().sort_values(ascending=False)
		if "mttr_hours" in df.columns:
			metrics["by_project_mttr_mean"] = (
				df.groupby("project")["mttr_hours"].mean().sort_values(ascending=False)
			)
	if "severity" in df.columns:
		metrics["by_severity_counts"] = df.groupby("severity").size().sort_values(ascending=False)
	return metrics


def save_outputs(df: pd.DataFrame, metrics: dict, outdir: Path) -> None:
	outdir.mkdir(parents=True, exist_ok=True)
	# Save normalized data
	csv_path = outdir / "normalized_incidents.csv"
	df.to_csv(csv_path, index=False)
	# Save metrics tables
	for key, series in metrics.items():
		(series.reset_index(name="value")).to_csv(outdir / f"{key}.csv", index=False)
	# Charts
	sns.set_theme(style="whitegrid")
	if "by_category_counts" in metrics:
		plt.figure(figsize=(10,6))
		sns.barplot(x=metrics["by_category_counts"].values, y=metrics["by_category_counts"].index, orient="h")
		plt.title("Incidents by RCA Category")
		plt.xlabel("Count")
		plt.ylabel("RCA Category")
		plt.tight_layout()
		plt.savefig(outdir / "incidents_by_rca_category.png")
		plt.close()
	if "by_category_mttr_mean" in metrics:
		plt.figure(figsize=(10,6))
		sns.barplot(x=metrics["by_category_mttr_mean"].values, y=metrics["by_category_mttr_mean"].index, orient="h")
		plt.title("Average MTTR by RCA Category (hrs)")
		plt.xlabel("Avg MTTR (hrs)")
		plt.ylabel("RCA Category")
		plt.tight_layout()
		plt.savefig(outdir / "avg_mttr_by_rca_category.png")
		plt.close()
	# Markdown summary
	summary = ["# RCA Summary\n\n"]
	if "by_category_counts" in metrics:
		summary.append("## Incidents by RCA Category\n\n")
		summary.append(metrics["by_category_counts"].to_string())
		summary.append("\n\n")
	if "by_category_mttr_mean" in metrics:
		summary.append("## Avg MTTR by RCA Category (hrs)\n\n")
		summary.append(metrics["by_category_mttr_mean"].round(2).to_string())
		summary.append("\n\n")
	if "by_project_counts" in metrics:
		summary.append("## Incidents by Project\n\n")
		summary.append(metrics["by_project_counts"].to_string())
		summary.append("\n\n")
	(Path(outdir / "SUMMARY.md")).write_text(''.join(summary))


def main():
	parser = argparse.ArgumentParser(description="Analyze RCA data and produce outputs")
	parser.add_argument("--input", default=str(Path.cwd() / "Production Support_Soluitons (1).xlsx"))
	parser.add_argument("--outdir", default=str(Path.cwd() / "rca" / "outputs"))
	args = parser.parse_args()

	in_path = Path(args.input)
	outdir = Path(args.outdir)

	df = read_input_excel(in_path)
	df = normalize_columns(df)
	df = coerce_types(df)
	metrics = compute_metrics(df)
	save_outputs(df, metrics, outdir)
	print(f"Wrote outputs to {outdir}")

if __name__ == "__main__":
	main()
