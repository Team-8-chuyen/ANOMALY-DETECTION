"""SPEC-004 column patch: retain unaffected processed_v2 values exactly."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import polars as pl

from itd.features.count_features_v2 import FEATURE_NAMES_V2, encode_behaviour_v2
from itd.features.tier_baselines import add_tier_deviations

# Session deviations depend on fixing missing-session baseline observations.
PATCH_VALUE_COLUMNS={"f011","f012","f013","f014","f015","f016","f038","f076","f080","f090","f091"}
TIME_COLUMNS={"LOGON":"first_logon_time_deviation_30d",
              "LOGOFF":"last_logoff_time_deviation_30d","FILE":"file_time_deviation_30d"}


def time_patch(events: pd.DataFrame, keys: pd.DataFrame, history_days: int=30) -> pd.DataFrame:
    """Only logon/file time statistics; no HTTP or run compression."""
    result=keys[["user","day"]].copy()
    for name in TIME_COLUMNS.values(): result[name]=np.nan
    lookup={(str(r.user),pd.Timestamp(r.day)):i for i,r in enumerate(result.itertuples(index=False))}
    for (user,token),part in events.groupby(["user","event_token"],sort=False):
        if token not in TIME_COLUMNS: continue
        part=part.sort_values("timestamp")
        dates=pd.to_datetime(part.day).to_numpy(dtype="datetime64[ns]")
        minute=(part.timestamp.dt.hour*60+part.timestamp.dt.minute).to_numpy(dtype=float)
        for day in np.unique(dates):
            start=int(np.searchsorted(dates,day-np.timedelta64(history_days,"D"),side="left"))
            end=int(np.searchsorted(dates,day,side="left"))
            stop=int(np.searchsorted(dates,day,side="right"))
            index=lookup.get((str(user),pd.Timestamp(day)))
            if index is None:
                raise ValueError("Canonical time event has a key absent from source Behaviour")
            if start==end: continue
            now=minute[end:stop]
            if token=="LOGON": now=np.asarray([now.min()])
            elif token=="LOGOFF": now=np.asarray([now.max()])
            distance=np.abs(now-np.median(minute[start:end]))
            result.iloc[index,result.columns.get_loc(TIME_COLUMNS[token])]=float(np.minimum(distance,1440-distance).mean())
    return result


def load_time_events(interim: Path,bucket: int) -> pd.DataFrame:
    scans=[]
    for source in ("logon","file"):
        files=sorted((interim/"canonical_events").glob(f"source={source}/year_month=*/user_bucket={bucket:03d}/*.parquet"))
        if files:
            scans.append(pl.scan_parquet(files).select("user","day","timestamp","event_token"))
    if not scans: return pd.DataFrame(columns=["user","day","timestamp","event_token"])
    return pl.concat(scans).collect(engine="streaming").to_pandas()


def seven_day_motif(base: pd.DataFrame) -> pd.Series:
    """Sum daily pairs over (D-7,D], i.e. D-6 through D at day resolution."""
    result=pd.Series(0.,index=base.index)
    for _,part in base.groupby("user",sort=False):
        part=part.sort_values("day")
        sums=part.set_index("day")[["device_then_file_count_30m","file_then_http_count_30m"]].rolling("7D",closed="right").sum()
        result.loc[part.index]=sums.min(axis=1).to_numpy()
    return result


def pool_support(frame: pd.DataFrame, metric: str, levels: pd.Series, history_days: int) -> np.ndarray:
    """Past-only tier support without recomputing medians or mass-email quantiles."""
    def history_sum(groups):
        sums=pd.Series(0.,index=frame.index)
        iterator=frame.groupby(groups,sort=False,dropna=False) if groups else [(None,frame)]
        for _,part in iterator:
            # Aggregate each calendar day before rolling: peers today are excluded.
            daily=part.groupby("day")[metric].sum().sort_index()
            values=daily.rolling(f"{history_days}D",closed="left").sum().fillna(0)
            sums.loc[part.index]=part.day.map(values).to_numpy()
        return sums.to_numpy()
    personal=history_sum(["user"])
    role=history_sum(["role"])-history_sum(["role","user"])
    global_pool=history_sum([])-personal
    return np.where(levels.eq("PERSONAL"),personal,np.where(levels.eq("ROLE"),role,global_pool))


def patch_behaviour(values: pd.DataFrame, base: pd.DataFrame, time_values: pd.DataFrame,
                    attachment_values: pd.DataFrame, audit: pd.DataFrame, config) -> pd.DataFrame:
    """All inputs use the exact same unique keys. Return original row/column order."""
    keys=["user","day"]
    def align(frame):
        if frame.duplicated(keys).any(): raise ValueError("Duplicate patch keys")
        index=pd.MultiIndex.from_frame(values[keys])
        indexed=frame.set_index(keys)
        if set(index)!=set(indexed.index): raise ValueError("Patch key coverage mismatch")
        return indexed.reindex(index).reset_index()
    if values.duplicated(keys).any(): raise ValueError("Duplicate source Behaviour keys")
    base=align(base); time_values=align(time_values); attachment_values=align(attachment_values); audit=align(audit)
    columns={name:values[name].to_numpy() for name in keys}
    columns.update({name:values[f"f{i:03d}"].to_numpy() for i,name in enumerate(FEATURE_NAMES_V2,1)})
    columns.update({name:base[name].to_numpy() for name in ("matched_session_count","device_session_count")})
    frame=pd.DataFrame(columns)
    for name in TIME_COLUMNS.values(): frame[name]=time_values[name].to_numpy()
    frame["attachment_email_count"]=attachment_values.attachment_email_count.to_numpy()
    frame["device_file_http_motif_count_7d"]=seven_day_motif(base).to_numpy()
    frame["role"]=base.role.to_numpy()
    # Recompute only the two deviations whose inputs have changed missingness.
    sessions=base[[*keys,"role","work_span_minutes","total_session_minutes"]].copy()
    sessions.loc[base.matched_session_count.le(0),["work_span_minutes","total_session_minutes"]]=np.nan
    for name in ("work_span_minutes","total_session_minutes"):
        frame[name]=sessions[name].to_numpy()
    frame["_missing_session"]=base.matched_session_count.le(0).astype(float)
    affected=pool_support(frame,"_missing_session",audit.baseline_level,config.history_days)>0
    affected &= base.matched_session_count.gt(0).to_numpy()
    if affected.any():
        session_values,_=add_tier_deviations(sessions,{
            "work_span_minutes":"work_span_deviation_30d",
            "total_session_minutes":"session_minutes_deviation_30d"},
            config.history_days,config.personal_min_days,config.role_min_users,config.role_min_user_days,
            target_indices=set(np.flatnonzero(affected)))
        session_values=align(session_values)
        for name in ("work_span_deviation_30d","session_minutes_deviation_30d"):
            frame.loc[affected,name]=session_values.loc[affected,name].to_numpy()
    frame.loc[base.matched_session_count.le(0),["work_span_deviation_30d","session_minutes_deviation_30d"]]=np.nan
    # Old global cold-start baselines were zeros; they were actually unavailable.
    support=pool_support(frame,"total_event_count",audit.baseline_level,config.history_days)
    from itd.features.count_features_v2 import DEVIATION_METRICS
    for name in DEVIATION_METRICS.values():
        frame.loc[support<=0,name]=np.nan
    recipient_support=pool_support(frame,"recipient_total_count",audit.baseline_level,config.history_days)
    frame.loc[recipient_support<=0,["mass_email_count","foreign_pc_mass_email_motif_count"]]=np.nan
    result=encode_behaviour_v2(frame)
    # Finite, unpatched measurements are copied, even where a new mask is false.
    # Model must honor mask. This preserves unrelated feature values bit-for-bit.
    for col in values.columns:
        if col.startswith("f") and col not in PATCH_VALUE_COLUMNS:
            result[col]=values[col].to_numpy()
    # SPEC-008: invalid measurements must not retain stale numeric payloads.
    for i in range(1, len(FEATURE_NAMES_V2) + 1):
        value_col=f"f{i:03d}"; mask_col=f"m{i:03d}"
        result.loc[~result[mask_col].astype(bool), value_col]=0.0
    return result[values.columns]


def patch_sequence(sequence: pd.DataFrame) -> pd.DataFrame:
    """Only clear revisit mask when previous representation encoded unseen as 0."""
    out=sequence.copy()
    select=out.event_token.eq("HTTP") & out.hostname_revisit_gap_log1p.le(0)
    replacements={}
    for raw in out.loc[select,"attribute_mask"].unique():
        mask=json.loads(raw)
        if len(mask)!=24: raise ValueError("Expected 24 sequence mask entries")
        mask[17]=False
        replacements[raw]=json.dumps(mask,separators=(",",":"))
    out.loc[select,"attribute_mask"]=out.loc[select,"attribute_mask"].map(replacements)
    return out
