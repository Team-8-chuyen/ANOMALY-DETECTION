"""Sequence24 v2 entity-aware event representation (SPEC-003 §7)."""
from __future__ import annotations

import json
from collections import Counter, defaultdict, deque
import numpy as np
import pandas as pd

try:
    import polars as pl
except ImportError:  # pragma: no cover
    pl = None

from itd.features.entity_history import add_past_entity_stats, stable_bucket


SEQUENCE_FIELDS_V2 = [
    "event_token","time_sin","time_cos","gap_log1p","gap_bucket","calendar_context","pc_context",
    "pc_bucket_id","pc_novelty_30d","pc_role_rarity_30d","run_count_log1p","run_span_log1p",
    "file_extension_bucket_id","file_extension_novelty_30d","hostname_bucket_id","hostname_novelty_30d",
    "hostname_frequency_log1p_30d","hostname_revisit_gap_log1p","recipient_set_bucket_id",
    "recipient_count_log1p","external_recipient_ratio","recipient_novelty_ratio_30d",
    "recipient_rarity_mean_30d","sender_context",
]
assert len(SEQUENCE_FIELDS_V2) == len(set(SEQUENCE_FIELDS_V2)) == 24


def _safe_series(frame: pd.DataFrame, column: str, default=0):
    return frame[column] if column in frame else pd.Series(default,index=frame.index)


def compress_runs_v2(events: pd.DataFrame, gap_minutes: float=5.0) -> pd.DataFrame:
    g=events.sort_values(["user","day","timestamp","event_id"],kind="stable").copy()
    gap=g.groupby(["user","day"])["timestamp"].diff().dt.total_seconds().div(60)
    same=g.event_token.eq(g.groupby(["user","day"]).event_token.shift()) & g.pc.fillna("").eq(g.groupby(["user","day"]).pc.shift().fillna(""))
    g["_run"]=(~(same & gap.le(gap_minutes))).groupby([g.user,g.day]).cumsum()
    if pl is not None:
        return _compress_runs_polars(g)
    rows=[]
    for _,part in g.groupby(["user","day","_run"],sort=True):
        row=part.iloc[0].copy(); row["run_count"]=len(part); row["run_span_minutes"]=(part.timestamp.iloc[-1]-part.timestamp.iloc[0]).total_seconds()/60
        for column in ("email_size","recipient_count","attachment_count","external_count"):
            if column in part: row[column]=pd.to_numeric(part[column],errors="coerce").fillna(0).sum()
        for column in ("url_hostname","file_extension","recipient_hashes"):
            if column in part:
                values={str(value) for value in part[column].fillna("") if str(value)}
                row[column]=next(iter(values)) if len(values)==1 else "MIXED" if values else ""
        for column in [name for name in part.columns if name.endswith("_novelty_30d")]: row[column]=pd.to_numeric(part[column],errors="coerce").fillna(0).max()
        for column in [name for name in part.columns if name.endswith("_rarity_30d") or name.endswith("_frequency_30d")]: row[column]=pd.to_numeric(part[column],errors="coerce").fillna(0).mean()
        rows.append(row)
    return pd.DataFrame(rows).drop(columns="_run",errors="ignore")


def _compress_runs_polars(g: pd.DataFrame) -> pd.DataFrame:
    """Native aggregation for SPEC-003 v1.1; semantics match pandas fallback."""
    keys=["user","day","_run"]
    sums={"email_size","recipient_count","attachment_count","external_count"}
    entities={"url_hostname","file_extension","recipient_hashes"}
    novelty={name for name in g.columns if name.endswith("_novelty_30d")}
    means={name for name in g.columns if name.endswith("_rarity_30d") or name.endswith("_frequency_30d")}
    expressions=[]
    for column in g.columns:
        if column in keys: continue
        if column in sums:
            expr=pl.col(column).cast(pl.Float64,strict=False).fill_null(0).sum()
        elif column in novelty:
            expr=pl.col(column).cast(pl.Float64,strict=False).fill_null(0).max()
        elif column in means:
            expr=pl.col(column).cast(pl.Float64,strict=False).fill_null(0).mean()
        elif column in entities:
            expr=pl.col(column).fill_null("").cast(pl.String).filter(pl.col(column).fill_null("").cast(pl.String)!="").unique()
        else:
            expr=pl.col(column).first()
        expressions.append(expr.alias(column))
    result=pl.from_pandas(g).group_by(keys,maintain_order=True).agg(expressions)
    for column in entities.intersection(g.columns):
        result=result.with_columns(pl.col(column).map_elements(
            lambda values: "" if len(values)==0 else (str(values[0]) if len(values)==1 else "MIXED"),
            return_dtype=pl.String).alias(column))
    stats=(pl.from_pandas(g[[*keys,"timestamp"]]).group_by(keys,maintain_order=True)
           .agg(pl.len().alias("run_count"),
                ((pl.col("timestamp").max()-pl.col("timestamp").min()).dt.total_seconds()/60).alias("run_span_minutes")))
    return result.join(stats,on=keys,how="left").drop("_run").to_pandas()


def build_sequence_fields_v2(events: pd.DataFrame, gap_buckets=(0,1,5,15,60,240),
                             run_gap_minutes: float=5.0, entity_buckets: int=2048) -> pd.DataFrame:
    augmented=events.copy()
    augmented=add_past_entity_stats(augmented,"pc","pc",30)
    augmented=add_past_entity_stats(augmented,"url_hostname","hostname",30)
    augmented=add_past_entity_stats(augmented,"file_extension","extension",30)
    augmented=add_past_entity_stats(augmented,"recipient_hashes","recipient",30,multi=True)
    g=compress_runs_v2(augmented,run_gap_minutes).sort_values(["user","day","timestamp","event_id"],kind="stable").reset_index(drop=True)
    minute=g.timestamp.dt.hour*60+g.timestamp.dt.minute; gap=g.groupby(["user","day"]).timestamp.diff().dt.total_seconds().div(60)
    out=g[["user","day"]].copy(); out["event_index"]=out.groupby(["user","day"]).cumcount()
    out["event_token"]=g.event_token.astype(str); out["time_sin"]=np.sin(2*np.pi*minute/1440); out["time_cos"]=np.cos(2*np.pi*minute/1440)
    out["gap_log1p"]=np.log1p(gap.fillna(0).clip(lower=0)); out["gap_bucket"]=np.digitize(gap.fillna(0),gap_buckets,right=True)
    out["calendar_context"]=g.calendar_context.astype(str); out["pc_context"]=g.pc_context.astype(str)
    out["pc_bucket_id"]=[stable_bucket(value,"pc",entity_buckets)/entity_buckets for value in g.pc]
    out["pc_novelty_30d"]=_safe_series(g,"pc_novelty_30d",0).fillna(0).astype(float)
    out["pc_role_rarity_30d"]=0.0
    out["run_count_log1p"]=np.log1p(g.run_count); out["run_span_log1p"]=np.log1p(g.run_span_minutes.clip(lower=0))
    is_file=g.source.astype(str).eq("file"); is_http=g.source.astype(str).eq("http"); is_email=g.source.astype(str).eq("email")
    out["file_extension_bucket_id"]=[stable_bucket(value,"extension",entity_buckets)/entity_buckets if active else 0 for value,active in zip(_safe_series(g,"file_extension","").fillna(""),is_file)]
    out["file_extension_novelty_30d"]=np.where(is_file,_safe_series(g,"extension_novelty_30d",0).fillna(0),0)
    out["hostname_bucket_id"]=[stable_bucket(value,"host",entity_buckets)/entity_buckets if active else 0 for value,active in zip(_safe_series(g,"url_hostname","").fillna(""),is_http)]
    out["hostname_novelty_30d"]=np.where(is_http,_safe_series(g,"hostname_novelty_30d",0).fillna(0),0)
    out["hostname_frequency_log1p_30d"]=np.where(is_http,np.log1p(_safe_series(g,"hostname_frequency_30d",0).fillna(0)),0)
    out["hostname_revisit_gap_log1p"]=np.where(is_http,_safe_series(g,"hostname_revisit_gap_log1p",0).fillna(0),0)
    recipient_sets=_safe_series(g,"recipient_hashes","").fillna("").map(lambda value:";".join(sorted(x for x in str(value).split(";") if x)))
    out["recipient_set_bucket_id"]=[stable_bucket(value,"recipient",entity_buckets)/entity_buckets if active else 0 for value,active in zip(recipient_sets,is_email)]
    rc=pd.to_numeric(_safe_series(g,"recipient_count",0),errors="coerce").fillna(0); ec=pd.to_numeric(_safe_series(g,"external_count",0),errors="coerce").fillna(0)
    out["recipient_count_log1p"]=np.where(is_email,np.log1p(rc),0); out["external_recipient_ratio"]=np.where(is_email & rc.gt(0),ec/rc.replace(0,np.nan),0)
    out["recipient_novelty_ratio_30d"]=np.where(is_email,_safe_series(g,"recipient_novelty_30d",0).fillna(0),0)
    out["recipient_rarity_mean_30d"]=np.where(is_email,_safe_series(g,"recipient_rarity_30d",0).fillna(0),0)
    out["sender_context"]=np.where(is_email,_safe_series(g,"sender_context","MISSING").fillna("MISSING"),"MISSING")
    common=set(range(12)); groups={"file":set(range(12,14)),"http":set(range(14,18)),"email":set(range(18,24))}
    masks=[]
    for row_index,(source,pc) in enumerate(zip(g.source,g.pc)):
        active=common|groups.get(str(source),set())
        if pd.isna(pc) or not str(pc): active=active-{7,8,9}
        # Last-seen gap uses all prior days; unseen is missing, not a true zero.
        if str(source)=="http" and not bool(_safe_series(g,"hostname_revisit_valid",False).iloc[row_index]):
            active=active-{17}
        masks.append(json.dumps([i in active for i in range(24)],separators=(",",":")))
    out["attribute_mask"]=masks
    return out[["user","day","event_index"]+SEQUENCE_FIELDS_V2+["attribute_mask"]]


def add_pc_role_rarity(sequence: pd.DataFrame, roles: pd.DataFrame, history_days: int=30) -> pd.DataFrame:
    """Finalize role rarity across users without exposing raw PC identifiers."""
    out=sequence.copy(); out["day"]=pd.to_datetime(out.day).dt.normalize()
    role_frame=roles[["user","day","role"]].copy(); role_frame["day"]=pd.to_datetime(role_frame.day).dt.normalize()
    out=out.merge(role_frame,on=["user","day"],how="left"); out["role"]=out["role"].fillna("UNKNOWN")
    mapping=build_pc_role_rarity_mapping(out[["user","day","role","pc_bucket_id"]],history_days)
    return attach_pc_role_rarity_mapping(out.drop(columns="role"),role_frame,mapping)


def build_pc_role_rarity_mapping(usage: pd.DataFrame, history_days: int=30) -> pd.DataFrame:
    """Build a compact day-role-PC-user rarity lookup for streaming attachment."""
    # SPEC-003 v1.1: calculate once per unique day-role-PC-user, not once per
    # sequence event. History is evaluated before adding the current day.
    usage=usage.copy(); usage["day"]=pd.to_datetime(usage.day).dt.normalize(); usage["role"]=usage["role"].fillna("UNKNOWN").astype(str)
    usage=(usage.loc[usage.pc_bucket_id.ne(0),["user","day","role","pc_bucket_id"]]
           .drop_duplicates().sort_values(["day","role","pc_bucket_id","user"],kind="stable"))
    queues: dict[tuple[str,float],deque] = defaultdict(deque)
    counts: dict[tuple[str,float],Counter] = defaultdict(Counter)
    records=[]; day_groups=list(usage.groupby("day",sort=True))
    for day_number,(day,current) in enumerate(day_groups,1):
        cutoff=pd.Timestamp(day)-pd.Timedelta(days=history_days)
        for row in current.itertuples(index=False):
            key=(str(row.role),float(row.pc_bucket_id)); queue=queues[key]; counter=counts[key]
            while queue and queue[0][0] < cutoff:
                _,old_users=queue.popleft(); counter.subtract(old_users); counter+=Counter()
            n=len(counter)-(1 if counter.get(str(row.user),0)>0 else 0)
            records.append({"user":str(row.user),"day":pd.Timestamp(day),"role":str(row.role),
                            "pc_bucket_id":float(row.pc_bucket_id),"_role_rarity":1.0/(1.0+n)})
        for (role,pc),part in current.groupby(["role","pc_bucket_id"],sort=False):
            key=(str(role),float(pc)); users=Counter(map(str,part.user))
            queues[key].append((pd.Timestamp(day),users)); counts[key].update(users)
        if day_number == 1 or day_number % 30 == 0 or day_number == len(day_groups):
            print(f"[finalize-sequence] role rarity {day_number}/{len(day_groups)} days",flush=True)
    return pd.DataFrame(records)


def attach_pc_role_rarity_mapping(sequence: pd.DataFrame, roles: pd.DataFrame, mapping: pd.DataFrame) -> pd.DataFrame:
    """Attach compact rarity lookup to one bucket, bounding peak memory."""
    out=sequence.copy(); out["day"]=pd.to_datetime(out.day).dt.normalize()
    role_frame=roles[["user","day","role"]].copy(); role_frame["day"]=pd.to_datetime(role_frame.day).dt.normalize()
    out=out.merge(role_frame,on=["user","day"],how="left"); out["role"]=out["role"].fillna("UNKNOWN").astype(str)
    if len(mapping):
        out=out.merge(mapping,on=["user","day","role","pc_bucket_id"],how="left")
        out["pc_role_rarity_30d"]=out["_role_rarity"].fillna(0.0)
        out=out.drop(columns="_role_rarity")
    else: out["pc_role_rarity_30d"]=0.0
    return out.drop(columns="role")

