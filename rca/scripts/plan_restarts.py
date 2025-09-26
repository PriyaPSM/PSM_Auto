#!/usr/bin/env python3
import argparse
from pathlib import Path
import pandas as pd
import yaml
from datetime import datetime, timedelta


def load_metrics(outdir: Path):
	data = {}
	p = outdir
	if (p / 'normalized_incidents.csv').exists():
		data['incidents'] = pd.read_csv(p / 'normalized_incidents.csv')
	else:
		raise FileNotFoundError('normalized_incidents.csv not found, run analyze_rca.py first')
	return data


def filter_window(df: pd.DataFrame, days: int) -> pd.DataFrame:
	if 'occurred_on' in df.columns:
		try:
			df['occurred_on'] = pd.to_datetime(df['occurred_on'], errors='coerce')
		except Exception:
			pass
	cutoff = datetime.utcnow() - timedelta(days=days)
	return df[df['occurred_on'] >= cutoff] if 'occurred_on' in df.columns else df


def eligible_groups(df: pd.DataFrame, policy: dict) -> pd.DataFrame:
	cats = set(policy.get('eligibility', {}).get('rca_categories', []))
	sevs = set(policy.get('eligibility', {}).get('severities', []))
	df2 = df.copy()
	if 'rca_category' in df2.columns and cats:
		df2 = df2[df2['rca_category'].isin(cats)]
	if 'severity' in df2.columns and sevs:
		df2 = df2[df2['severity'].isin(sevs)]
	return df2


def aggregate(df: pd.DataFrame) -> pd.DataFrame:
	group_cols = []
	for c in ['project','rca_category']:
		if c in df.columns:
			group_cols.append(c)
	if not group_cols:
		raise RuntimeError('No grouping columns (project/rca_category) found')
	agg = df.groupby(group_cols).agg(
		incidents=('incident_id','count') if 'incident_id' in df.columns else ('__sheet__','count'),
		avg_mttr_hours=('mttr_hours','mean') if 'mttr_hours' in df.columns else ('__sheet__','count')
	).reset_index()
	return agg


def plan(df_agg: pd.DataFrame, policy: dict) -> pd.DataFrame:
	min_inc = int(policy.get('thresholds', {}).get('min_incidents', 2))
	max_avg = float(policy.get('thresholds', {}).get('max_avg_mttr_hours', 8))
	restart_cmds = policy.get('restart_commands', {})
	candidates = df_agg[(df_agg['incidents'] >= min_inc) & (df_agg['avg_mttr_hours'] <= max_avg)]
	candidates = candidates.copy()
	cmds = []
	for _, row in candidates.iterrows():
		project = row.get('project', None)
		cmd = restart_cmds.get(project)
		if not cmd:
			# heuristic: propose systemd or docker restart placeholder
			cmd = f"echo 'No explicit command for {project}; please define in policy.yaml'"
		cmds.append(cmd)
	candidates['restart_command'] = cmds
	return candidates


def write_plan(df_plan: pd.DataFrame, outdir: Path):
	outdir.mkdir(parents=True, exist_ok=True)
	(df_plan).to_csv(outdir / 'planned_restarts.csv', index=False)
	# Generate a shell script (dry-run executable)
	script = [
		"#!/usr/bin/env bash\n",
		"set -euo pipefail\n",
		"echo 'Planned restarts - dry run'\n",
	]
	for _, r in df_plan.iterrows():
		project = r.get('project','unknown')
		cmd = r.get('restart_command','')
		script.append(f"echo '-> {project} : {cmd}'\n")
		script.append(f"# {project}\n{cmd}\n\n")
	(Path(outdir / 'planned_restarts.sh')).write_text(''.join(script))


def main():
	ap = argparse.ArgumentParser(description='Plan auto-restarts based on policy and RCA outputs')
	ap.add_argument('--outputs', default=str(Path.cwd() / 'rca' / 'outputs'))
	ap.add_argument('--policy', default=str(Path.cwd() / 'rca' / 'restarts' / 'policy.yaml'))
	ap.add_argument('--outdir', default=str(Path.cwd() / 'rca' / 'restarts'))
	args = ap.parse_args()

	data = load_metrics(Path(args.outputs))
	inc = data['incidents']
	with open(args.policy, 'r') as f:
		policy = yaml.safe_load(f) or {}
	inc = filter_window(inc, int(policy.get('thresholds',{}).get('window_days',90)))
	inc_elig = eligible_groups(inc, policy)
	agg = aggregate(inc_elig)
	plan_df = plan(agg, policy)
	write_plan(plan_df, Path(args.outdir))
	print(f"Wrote restart plan with {len(plan_df)} entries to {args.outdir}")

if __name__ == '__main__':
	main()
