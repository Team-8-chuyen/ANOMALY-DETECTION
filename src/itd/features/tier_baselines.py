"""Past-only Personal → Role → Global baselines (SPEC-003 §4–5)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def attach_roles_asof(keys: pd.DataFrame, ldap: pd.DataFrame) -> pd.Series:
    if ldap.empty:
        return pd.Series("UNKNOWN", index=keys.index, dtype="string")
    histories = {str(user): group.sort_values("snapshot_month")
                 for user, group in ldap.groupby("user_id")}
    values: list[str] = []
    for row in keys.itertuples():
        history = histories.get(str(row.user))
        if history is None:
            values.append("UNKNOWN"); continue
        eligible = history.loc[history["snapshot_month"] <= pd.Timestamp(row.day)]
        values.append(str(eligible.iloc[-1].get("role", "UNKNOWN")) if len(eligible) else "UNKNOWN")
    return pd.Series(values, index=keys.index, dtype="string")


def _stats(frame: pd.DataFrame, group: str, metrics: list[str]) -> dict[str, pd.DataFrame]:
    if frame.empty:
        return {}
    grouped = frame.groupby(group, dropna=False)[metrics]
    return {
        "median": grouped.median(),
        "q25": grouped.quantile(.25),
        "q75": grouped.quantile(.75),
        "days": frame.groupby(group, dropna=False).size().rename("days"),
        "users": frame.groupby(group, dropna=False)["user"].nunique().rename("users"),
    }


def add_tier_deviations(
    frame: pd.DataFrame,
    metric_to_output: dict[str, str],
    history_days: int = 30,
    personal_min_days: int = 20,
    role_min_users: int = 5,
    role_min_user_days: int = 100,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute positive robust deviations using day-exclusive fallback."""
    out = frame.sort_values(["day", "user"], kind="stable").copy()
    metrics = list(metric_to_output)
    for output in metric_to_output.values():
        out[output] = 0.0
    audit_rows: list[dict] = []
    days = sorted(pd.to_datetime(out["day"]).dt.normalize().unique())
    out["day"] = pd.to_datetime(out["day"]).dt.normalize()
    for day_number, day in enumerate(days, 1):
        current_idx = out.index[out["day"].eq(day)]
        history = out.loc[(out["day"] >= day - pd.Timedelta(days=history_days)) & (out["day"] < day)]
        personal = _stats(history, "user", metrics)
        role = _stats(history, "role", metrics)
        for idx in current_idx:
            row = out.loc[idx]
            user, user_role = str(row["user"]), str(row.get("role", "UNKNOWN"))
            if personal and user in personal["median"].index and int(personal["days"].loc[user]) >= personal_min_days:
                level = "PERSONAL"; median = personal["median"].loc[user]; q25 = personal["q25"].loc[user]; q75 = personal["q75"].loc[user]
            elif role and user_role in role["median"].index and int(role["users"].loc[user_role]) >= role_min_users and int(role["days"].loc[user_role]) >= role_min_user_days:
                # Excluding the target user's history is material when the role is small.
                pool = history.loc[(history["role"].astype(str) == user_role) & (history["user"].astype(str) != user)]
                if pool["user"].nunique() >= role_min_users and len(pool) >= role_min_user_days:
                    level = "ROLE"; median = pool[metrics].median(); q25 = pool[metrics].quantile(.25); q75 = pool[metrics].quantile(.75)
                else:
                    level = "GLOBAL"; median, q25, q75 = _global_stats_excluding(history, user, metrics)
            else:
                level = "GLOBAL"; median, q25, q75 = _global_stats_excluding(history, user, metrics)
            for metric, output in metric_to_output.items():
                z = max(0.0, (float(row.get(metric, 0)) - float(median.get(metric, 0))) /
                        (float(q75.get(metric, 0)) - float(q25.get(metric, 0)) + 1.0))
                out.at[idx, output] = float(np.log1p(z))
            audit_rows.append({"user": user, "day": day, "baseline_level": level})
        if day_number == 1 or day_number % 30 == 0 or day_number == len(days):
            print(f"[finalize-behaviour] tier deviations {day_number}/{len(days)} days", flush=True)
    return out, pd.DataFrame(audit_rows)


def _global_stats_excluding(history: pd.DataFrame, user: str, metrics: list[str]):
    pool=history.loc[history["user"].astype(str)!=user,metrics]
    if pool.empty:
        zero=pd.Series(0.0,index=metrics); return zero,zero.copy(),zero.copy()
    return pool.median(),pool.quantile(.25),pool.quantile(.75)

