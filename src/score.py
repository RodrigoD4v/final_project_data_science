"""Weekly early-warning list for open onboardings (plan A: no offer terms, no employment fields filled during onboarding).
Reads Dev read-only through dbv, scores each open onboarding at the checkpoint it has reached (day 3, 7 or 14), writes the list.
Usage: python score.py [--window 7] [--threshold 0.35] [--all-open] [--out reports]"""
import sys, os, argparse, subprocess, warnings, joblib, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.dirname(HERE); sys.path.insert(0, HERE); import features as FE, model_utils as MU
DBV = "/Users/filipesilva/dev/dbeaver-cli/dbv"
ap = argparse.ArgumentParser(); ap.add_argument("--window", type=int, default=7, help="days after a checkpoint during which the onboarding stays on the list"); ap.add_argument("--threshold", type=float, default=0.35)
ap.add_argument("--all-open", action="store_true", help="score every open onboarding at its latest checkpoint, not only those that reached it recently"); ap.add_argument("--include-pending-deposit", action="store_true", help="also score pending_deposit onboardings (a 2026 stage the models were not trained on)"); ap.add_argument("--out", default=os.path.join(BASE, "reports")); ap.add_argument("--top", type=int, default=10)
a = ap.parse_args(); live = os.path.join(BASE, "data", "live"); os.makedirs(live, exist_ok=True); os.makedirs(a.out, exist_ok=True)
for name, sql in [("base", "extract_onboardings.sql"), ("events", "extract_events.sql"), ("events_v2", "extract_events_v2.sql"), ("day0", "extract_day0.sql")]:
    r = subprocess.run([DBV, "query", "velocity", "-f", os.path.join(BASE, "sql", sql), "--db", "velocity", "--format", "csv", "--limit", "0", "-o", os.path.join(live, f"{name}.csv")], capture_output=True, text=True)
    if r.returncode: sys.exit(f"query {name} failed: {r.stderr[-300:]}")
base, ev, ev2, d0 = [pd.read_csv(os.path.join(live, f"{n}.csv"), low_memory=False) for n in ["base", "events", "events_v2", "day0"]]
bundles = {d: joblib.load(os.path.join(BASE, f"models/checkpoint_d{d}.joblib")) for d in [3, 7, 14]}
M = FE.build(base, ev, ev2, d0, prior_lost_rate=bundles[3]["prior_lost_rate"]); now = pd.Timestamp.utcnow().tz_localize(None)       # Dev is live; data_date (max updated_at) can hold future dates
M["age_days"] = (now - M.created_at).dt.total_seconds() / 86400
OPEN = ["in_progress"] + (["pending_deposit"] if a.include_pending_deposit else []); O = M[M.status.isin(OPEN) & ~M.is_dedup & (M.age_days >= 3)].copy(); O["checkpoint"] = np.select([O.age_days >= 14, O.age_days >= 7, O.age_days >= 3], [14, 7, 3])
if not a.all_open: O = O[(O.age_days - O.checkpoint) < a.window]
print(f"as of {now.date()} | open ({'+'.join(OPEN)}) onboardings with at least 3 days of age: {int((M.status.isin(OPEN) & ~M.is_dedup & (M.age_days >= 3)).sum())} | on the list window: {len(O)} | pending_deposit not scored: {int(((M.status == 'pending_deposit') & ~M.is_dedup).sum()) if not a.include_pending_deposit else 0}")
if len(O) == 0: sys.exit("nothing to score in this window (try --window 30 or --all-open)")
NAMES = {"login": "employee has not logged in", "info_done": "personal info not completed", "done_employee_contract_sign": "contract not signed", "done_employee_data_completion": "employee data task not done",
         "done_employee_document_completion": "employee documents not completed", "done_deposit_invoice": "deposit invoice task not done", "done_payment_verification": "payment verification not done", "done_form": "forms not completed"}
rows = []
for d, G in O.groupby("checkpoint"):
    d = int(d); B = bundles[d]; G = G.reset_index(drop=True); raw = MU.predict_raw(B["bundle"], G); risk = B["iso"].predict(raw)
    cand = []
    for k, lab in NAMES.items():
        c = f"{k}_d{d}"
        if c in G: cand.append((c, lab, max(1.0, B["ref"].get(c, 1.0)) if k != "login" and k != "info_done" else 1.0, lambda x: x < 1))
    cand += [(f"tasks_done_share_d{d}", "few tasks done so far", B["ref"][f"tasks_done_share_d{d}"], lambda x: x < B["ref"][f"tasks_done_share_d{d}"]),
             (f"days_since_last_done_d{d}", "no task completed recently", B["ref_low"][f"days_since_last_done_d{d}"], lambda x: x > B["ref_low"][f"days_since_last_done_d{d}"]),
             ("client_prior_lost_rate", "client has a high earlier loss rate", B["ref_low"]["client_prior_lost_rate"], lambda x: x > B["ref_low"]["client_prior_lost_rate"])]
    drops = np.zeros((len(G), len(cand)))
    for j, (c, lab, ref, bad) in enumerate(cand):
        H = G.copy(); applies = G[c].map(lambda x: (pd.isna(x) and c.startswith("days_since")) or (not pd.isna(x) and bad(x))).values; H[c] = ref
        drops[:, j] = np.where(applies, risk - B["iso"].predict(MU.predict_raw(B["bundle"], H)), 0.0)
    for i in range(len(G)):
        top = [(cand[j][1], drops[i, j]) for j in np.argsort(-drops[i])[:3] if drops[i, j] >= 0.01]; r = G.loc[i]
        rows.append(dict(onboarding_id=int(r.onboarding_id), employment_uid=r.employment_uid, client_uid=r.client_uid, country=r.country, solution_type=r.solution_type, created=str(r.created_at.date()), age_days=int(r.age_days), checkpoint_day=d,
                         risk_pct=round(100 * float(risk[i])), success_pct=100 - round(100 * float(risk[i])), flag=bool(risk[i] >= a.threshold),
                         reasons="; ".join(f"{lab} (-{round(100 * dr)} pts if fixed)" for lab, dr in top) or "no single fixable signal"))
R = pd.DataFrame(rows).sort_values(["risk_pct", "age_days"], ascending=[False, True]).reset_index(drop=True)
stamp = str(now.date()); R.to_csv(os.path.join(a.out, f"weekly_list_{stamp}.csv"), index=False)
F = R[R.flag]; top = R.head(a.top)
md = [f"# Onboarding early warning, {stamp}", "", f"Scored {len(R)} open onboardings that reached day 3, 7 or 14 in the last {a.window} days. **{len(F)} at risk of {int(a.threshold*100)}% or more** (flag). Risk is the calibrated chance the onboarding ends lost; success is 100 minus risk. Reasons are model associations: what lowers the score if fixed, not proof of cause.", ""]
md += ["| Risk | Success | Onboarding | Client | Country | Day | Age | Main reasons |", "|---:|---:|---|---|---|---:|---:|---|"] + [f"| **{r.risk_pct}%** | {r.success_pct}% | {r.employment_uid} | {r.client_uid} | {r.country} | {r.checkpoint_day} | {r.age_days} | {r.reasons} |" for r in R[R.flag].itertuples()]
open(os.path.join(a.out, f"weekly_list_{stamp}.md"), "w").write("\n".join(md) + "\n")
print(f"flagged {len(F)} at >= {a.threshold:.0%}; risk distribution of scored: median {R.risk_pct.median():.0f}%, p90 {R.risk_pct.quantile(.9):.0f}%, max {R.risk_pct.max()}%")
for r in top.itertuples(): print(f"Risk: {r.risk_pct}%  Success: {r.success_pct}%  | {r.employment_uid} | client {r.client_uid} | {r.country} | day {r.checkpoint_day} (age {r.age_days}) | {r.reasons}")
