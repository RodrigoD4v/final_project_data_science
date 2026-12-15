"""Shared feature code for training and scoring (final plan A: no offer terms, no employment fields filled during onboarding).
Input frames come from the read-only Dev extracts in sql/*.sql. All inputs are known at the checkpoint day d."""
import sys, os, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); from role_features import role_family, seniority    # role_features.py is a copy of the helper used in the first project
CHECKPOINTS = [0, 3, 7, 14]
DAY0 = ["country", "solution_type", "currency", "created_month", "created_weekday", "planned_start_lead_days", "role_family", "seniority", "has_offer_day1",
        "client_prior_n", "client_prior_resolved", "client_prior_lost", "client_prior_first_days", "client_prior_90d", "client_prior_lost_rate",
        "employee_prior_n", "employee_prior_resolved", "employee_prior_lost", "employee_prior_lost_rate"]
TYPES = ["employee_data_completion", "employee_document_completion", "employee_contract_sign", "deposit_invoice", "payment_verification", "form", "worker_management_team", "associate_employee_documents", "email_template", "instructions"]
def event_cols(d): return ([f"login_d{d}", f"info_started_d{d}", f"info_done_d{d}", f"tasks_n_d{d}", f"tasks_done_d{d}", f"tasks_failed_d{d}", f"tasks_done_share_d{d}"] +
    [f"done_{t}_d{d}" for t in TYPES] + [f"has_{t}_d{d}" for t in TYPES] + [f"last_done_day_d{d}", f"first_done_day_d{d}", f"done_last3_d{d}", f"days_since_last_done_d{d}"])
def feature_list(d): return DAY0 + (event_cols(d) if d else [])

def _history(A, key, prefix, with_extra):
    a = A[["onboarding_id", key, "created_day", "resolved_date", "status"]].sort_values("created_day"); res = {}
    for k, g in a.groupby(key, sort=False):
        cd = g.created_day.values; rd = g.resolved_date.values; st = g.status.values; ids = g.onboarding_id.values
        for i in range(len(g)):
            prior = cd < cd[i]; known = prior & ~pd.isnull(rd) & (rd <= cd[i]); n_known = int(known.sum())
            r = {f"{prefix}_prior_n": int(prior.sum()), f"{prefix}_prior_resolved": n_known, f"{prefix}_prior_lost": int((known & (st == "lost")).sum())}
            if with_extra:
                r[f"{prefix}_prior_first_days"] = (cd[i] - cd[prior].min()) / np.timedelta64(1, "D") if prior.any() else np.nan
                r[f"{prefix}_prior_90d"] = int((prior & (cd > cd[i] - np.timedelta64(90, "D"))).sum())
            res[ids[i]] = r
    return pd.DataFrame.from_dict(res, orient="index")

def build(base, events, events_v2, day0, prior_lost_rate):
    """base/events/events_v2/day0: DataFrames as written by the extracts. prior_lost_rate: overall lost rate used to smooth the client history (a training constant)."""
    A = base.copy()
    for c in ["created_at", "ee_first_logged_in_at", "ee_info_started_at", "ee_info_completed_at"]: A[c] = pd.to_datetime(A[c], utc=True, errors="coerce").dt.tz_localize(None)
    for c in ["lost_date", "finalized_date", "anticipated_start_date"]: A[c] = pd.to_datetime(A[c], errors="coerce")
    for c in ["ee_first_logged_in_at", "ee_info_started_at", "ee_info_completed_at"]: A.loc[A[c] < A.created_at, c] = pd.NaT      # events dated before creation are unknown
    A["created_day"] = A.created_at.dt.normalize(); outcome = A.lost_date.where(A.status == "lost").fillna(A.finalized_date); A["resolved_date"] = outcome.where(A.status.isin(["completed", "lost"]))
    H = _history(A, "client_uid", "client", True).join(_history(A, "employee_id", "employee", False), how="outer"); H.index.name = "onboarding_id"
    D = A.merge(H.reset_index(), on="onboarding_id", how="left").merge(events, on="onboarding_id", how="left").merge(events_v2, on="onboarding_id", how="left").merge(day0[["onboarding_id", "job_title", "payroll_currency", "offer_created_at"]], on="onboarding_id", how="left")
    D["offer_created_at"] = pd.to_datetime(D.offer_created_at, utc=True, errors="coerce").dt.tz_localize(None)
    F = pd.DataFrame({"onboarding_id": D.onboarding_id}); F["country"] = D.country_code; F["solution_type"] = D.solution_type; F["currency"] = D.payroll_currency
    F["created_month"] = D.created_at.dt.month; F["created_weekday"] = D.created_at.dt.weekday
    lead = (D.anticipated_start_date - D.created_day).dt.days; F["planned_start_lead_days"] = lead.where(lead.between(-30, 365))
    F["role_family"] = D.job_title.map(lambda t: role_family(t) if isinstance(t, str) else np.nan).replace({"missing": np.nan}); F["seniority"] = D.job_title.map(lambda t: seniority(t) if isinstance(t, str) else np.nan).replace({"missing": np.nan})
    F["has_offer_day1"] = (D.offer_created_at.notna() & (D.offer_created_at <= D.created_at + pd.Timedelta(days=1))).astype(int)
    for c in [c for c in D.columns if c.startswith(("client_prior", "employee_prior"))]: F[c] = D[c]
    F["client_prior_lost_rate"] = (F.client_prior_lost + 10 * prior_lost_rate) / (F.client_prior_resolved + 10); F["employee_prior_lost_rate"] = np.where(F.employee_prior_resolved > 0, F.employee_prior_lost / F.employee_prior_resolved.replace(0, np.nan), np.nan)
    for d in [3, 7, 14]:
        cut = D.created_at + pd.Timedelta(days=d)
        F[f"login_d{d}"] = (D.ee_first_logged_in_at <= cut).astype(int); F[f"info_started_d{d}"] = (D.ee_info_started_at <= cut).astype(int); F[f"info_done_d{d}"] = (D.ee_info_completed_at <= cut).astype(int)
        nt = D[f"n_tasks_d{d}"]; F[f"tasks_n_d{d}"] = nt; F[f"tasks_done_d{d}"] = D[f"done_d{d}"]; F[f"tasks_failed_d{d}"] = D[f"failed_d{d}"]; F[f"tasks_done_share_d{d}"] = D[f"done_d{d}"] / nt.replace(0, np.nan)
        for t in TYPES: F[f"done_{t}_d{d}"] = D[f"done_{t}_d{d}"]; F[f"has_{t}_d{d}"] = D[f"has_{t}_d{d}"]
        F[f"last_done_day_d{d}"] = D[f"last_done_day_d{d}"]; F[f"first_done_day_d{d}"] = D[f"first_done_day_d{d}"]; F[f"done_last3_d{d}"] = D[f"done_last3_d{d}"]; F[f"days_since_last_done_d{d}"] = d - D[f"last_done_day_d{d}"]
    M = D[["onboarding_id", "employment_uid", "client_uid", "employee_id", "created_at", "status", "lost_reason", "is_dedup"]].copy()
    M["outcome_date"] = outcome.values
    return M.merge(F, on="onboarding_id")
