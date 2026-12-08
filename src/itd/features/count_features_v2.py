"""Behaviour100 v2 registry and builder (SPEC-003 §6)."""
from __future__ import annotations

from collections import Counter, deque

import numpy as np
import pandas as pd

from itd.features.count_features import _base_row, _entropy, _minutes, _circular_distance
from itd.features.motifs import daily_motifs
from itd.features.tier_baselines import add_tier_deviations


LOGON_V2 = ["logon_count","logoff_count","distinct_logon_pc_count","after_hour_logon_count","foreign_pc_logon_count","foreign_pc_logon_ratio","new_pc_logon_count_30d","logon_count_deviation_30d","after_hour_logon_deviation_30d","foreign_pc_logon_deviation_30d","first_logon_time_deviation_30d","last_logoff_time_deviation_30d","work_span_minutes","work_span_deviation_30d","total_session_minutes","session_minutes_deviation_30d"]
DEVICE_V2 = ["connect_count","disconnect_count","device_session_count","device_active_minutes_total","device_distinct_pc_count","after_hour_connect_count","foreign_pc_connect_count","foreign_pc_connect_ratio","new_device_pc_count_30d","connect_count_deviation_30d","device_minutes_deviation_30d","after_hour_connect_deviation_30d","device_activity_trend_7d_30d","file_during_device_session_count","file_during_device_session_ratio","device_file_burst_count_5m"]
FILE_V2 = ["file_event_count","distinct_filename_count","distinct_extension_count","extension_entropy","repeated_filename_count","file_time_deviation_30d","after_hour_file_count","foreign_pc_file_ratio","file_count_deviation_30d","distinct_file_deviation_30d","after_hour_file_deviation_30d","file_activity_trend_7d_30d","file_burst_count_5m","file_burst_deviation_30d","rare_extension_count_30d","new_extension_count_30d"]
HTTP_V2 = ["http_request_count","distinct_url_count","distinct_hostname_count","distinct_path_count","repeated_url_count","repeated_hostname_count","new_hostname_count_7d","new_hostname_count_30d","new_hostname_ratio_30d","rare_hostname_request_count_30d","rare_hostname_ratio_30d","hostname_frequency_deviation_30d","hostname_revisit_streak_30d","http_activity_trend_7d_30d","distinct_hostname_trend_7d_30d","after_hour_http_deviation_30d"]
EMAIL_V2 = ["email_sent_count","recipient_total_count","unique_recipient_count","external_recipient_total","external_recipient_ratio","new_external_recipient_count_7d","new_external_recipient_count_30d","email_count_deviation_30d","recipient_count_deviation_30d","external_recipient_deviation_30d","email_activity_trend_7d_30d","mass_email_count","mass_email_deviation_30d","foreign_pc_email_count","new_recipient_ratio_30d","attachment_email_count"]
CROSS_V2 = ["total_event_count","active_source_count","source_transition_count","source_transition_entropy","inter_event_gap_p95_minutes","device_then_file_count_30m","file_then_http_count_30m","http_then_external_email_count_24h","foreign_logon_then_email_count_24h","device_file_http_motif_count_7d","foreign_pc_mass_email_motif_count","multi_source_escalation_7d_30d"]
HISTORY_V2 = ["active_days_last_7","active_days_last_30","total_events_mean_7d","total_events_mean_30d","total_events_std_30d","short_long_activity_ratio","days_since_last_active_day","days_in_current_role"]
FEATURE_NAMES_V2 = LOGON_V2 + DEVICE_V2 + FILE_V2 + HTTP_V2 + EMAIL_V2 + CROSS_V2 + HISTORY_V2
assert len(FEATURE_NAMES_V2) == len(set(FEATURE_NAMES_V2)) == 100


DEVIATION_METRICS = {
    "logon_count":"logon_count_deviation_30d", "after_hour_logon_count":"after_hour_logon_deviation_30d",
    "foreign_pc_logon_count":"foreign_pc_logon_deviation_30d", "work_span_minutes":"work_span_deviation_30d",
    "total_session_minutes":"session_minutes_deviation_30d", "connect_count":"connect_count_deviation_30d",
    "device_active_minutes_total":"device_minutes_deviation_30d", "after_hour_connect_count":"after_hour_connect_deviation_30d",
    "file_event_count":"file_count_deviation_30d", "distinct_filename_count":"distinct_file_deviation_30d",
    "after_hour_file_count":"after_hour_file_deviation_30d", "file_burst_count_5m":"file_burst_deviation_30d",
    "after_hour_http_count":"after_hour_http_deviation_30d", "email_sent_count":"email_count_deviation_30d",
    "recipient_total_count":"recipient_count_deviation_30d", "external_recipient_total":"external_recipient_deviation_30d",
    "max_recipient_count":"mass_email_deviation_30d",
}


def _ratio(a: float, b: float) -> float:
    return float(a / b) if b else 0.0


def _after_hour(frame: pd.DataFrame) -> pd.Series:
    return frame["calendar_context"].astype(str).eq("AFTER_HOUR")


def _device_file_overlap(group: pd.DataFrame) -> tuple[int, float, int]:
    device = group.loc[group["source"].astype(str).eq("device")].sort_values("timestamp")
    files = group.loc[group["source"].astype(str).eq("file")].sort_values("timestamp")
    opens: dict[str, list[pd.Timestamp]] = {}; intervals: list[tuple[str,pd.Timestamp,pd.Timestamp]] = []
    for row in device.itertuples():
        if row.event_token == "DEVICE_CONNECT":
            opens.setdefault(str(row.pc), []).append(pd.Timestamp(row.timestamp))
        elif row.event_token == "DEVICE_DISCONNECT" and opens.get(str(row.pc)):
            intervals.append((str(row.pc), opens[str(row.pc)].pop(0), pd.Timestamp(row.timestamp)))
    hit_times = []
    for row in files.itertuples():
        if any(str(row.pc) == pc and start <= row.timestamp <= end for pc, start, end in intervals):
            hit_times.append(pd.Timestamp(row.timestamp))
    bursts = 0
    if hit_times:
        ordered = pd.Series(sorted(hit_times)); bursts = int((ordered.diff().dt.total_seconds().div(60).fillna(999) > 5).sum())
    return len(hit_times), _ratio(len(hit_times), len(files)), bursts


def _trend(frame: pd.DataFrame, day: pd.Timestamp, column: str) -> float:
    p30 = frame.loc[(frame.day >= day - pd.Timedelta(days=30)) & (frame.day < day), column]
    p7 = frame.loc[(frame.day >= day - pd.Timedelta(days=7)) & (frame.day < day), column]
    return float(np.log((p7.mean() + 1) / (p30.mean() + 1))) if len(p30) else 0.0


def build_behaviour_base_v2(events: pd.DataFrame, role_days: pd.Series | None = None) -> pd.DataFrame:
    """Build raw/past-only daily values; tier deviations are finalized cross-user."""
    events = events.sort_values(["user","day","timestamp","event_id"], kind="stable").copy()
    rows = []
    for (user, day), group in events.groupby(["user","day"], sort=True):
        old = _base_row(group); logon = group.event_token.astype(str).eq("LOGON")
        connect = group.event_token.astype(str).eq("DEVICE_CONNECT")
        file_mask = group.source.astype(str).eq("file"); http = group.source.astype(str).eq("http"); email = group.source.astype(str).eq("email")
        overlap_count, overlap_ratio, overlap_bursts = _device_file_overlap(group)
        recipients = [item for value in group.loc[email,"recipient_hashes"].fillna("") for item in str(value).split(";") if item]
        external = [item for value in group.loc[email,"external_hashes"].fillna("") for item in str(value).split(";") if item]
        max_recipient = float(pd.to_numeric(group.loc[email,"recipient_count"], errors="coerce").fillna(0).max()) if email.any() else 0.0
        row = {"user":str(user),"day":pd.Timestamp(day), **old, **daily_motifs(group)}
        row.update(
            after_hour_logon_count=float((logon & _after_hour(group)).sum()),
            after_hour_connect_count=float((connect & _after_hour(group)).sum()),
            after_hour_file_count=float((file_mask & _after_hour(group)).sum()),
            after_hour_http_count=float((http & _after_hour(group)).sum()),
            file_during_device_session_count=float(overlap_count), file_during_device_session_ratio=float(overlap_ratio),
            device_file_burst_count_5m=float(overlap_bursts), foreign_pc_email_count=float((email & group.pc_context.astype(str).eq("FOREIGN")).sum()),
            max_recipient_count=max_recipient, _hosts=tuple(group.loc[http,"url_hostname"].fillna("").astype(str)),
            _extensions=tuple(group.loc[file_mask,"file_extension"].fillna("").astype(str)),
            _logon_pcs=tuple(group.loc[logon,"pc"].fillna("").astype(str)), _device_pcs=tuple(group.loc[connect,"pc"].fillna("").astype(str)),
            _recipients=tuple(recipients), _external=tuple(external),
            _recipient_counts=tuple(pd.to_numeric(group.loc[email,"recipient_count"],errors="coerce").fillna(0).astype(float)),
            _logon_minutes=tuple(_minutes(group.loc[logon,"timestamp"])),
            _logoff_minutes=tuple(_minutes(group.loc[group.event_token.eq("LOGOFF"),"timestamp"])),
            _file_minutes=tuple(_minutes(group.loc[file_mask,"timestamp"])),
        )
        rows.append(row)
    out = pd.DataFrame(rows).sort_values(["user","day"]).reset_index(drop=True)
    if out.empty:
        return out
    for user, indices in out.groupby("user").groups.items():
        ids = list(indices); history: deque[int] = deque()
        host_days: dict[str,list[pd.Timestamp]] = {}
        for idx in ids:
            day = pd.Timestamp(out.at[idx,"day"])
            while history and pd.Timestamp(out.at[history[0],"day"]) < day - pd.Timedelta(days=30): history.popleft()
            pids = list(history); p30 = out.loc[pids] if pids else out.iloc[0:0]; p7 = p30.loc[p30.day >= day-pd.Timedelta(days=7)] if len(p30) else p30
            # SPEC-004: compute missing time features here, before adding day D.
            for column, target, pick in (
                ("_logon_minutes", "first_logon_time_deviation", np.min),
                ("_logoff_minutes", "last_logoff_time_deviation", np.max),
                ("_file_minutes", "file_time_deviation_mean", None),
            ):
                now = np.asarray(out.at[idx,column], dtype=float)
                old = np.asarray([v for values in p30[column] for v in values], dtype=float)
                value = np.nan
                if len(now) and len(old):
                    current = np.asarray([pick(now)]) if pick is not None else now
                    value = float(_circular_distance(current,float(np.median(old))).mean())
                out.at[idx,target] = value
            def counter(column: str, source: pd.DataFrame) -> Counter:
                return Counter(item for values in source[column] for item in values if item)
            hosts30, hosts7 = counter("_hosts",p30), counter("_hosts",p7)
            ext30 = counter("_extensions",p30); pcs30 = counter("_logon_pcs",p30); devpcs30 = counter("_device_pcs",p30)
            recipients30, recipients7 = counter("_recipients",p30), counter("_recipients",p7)
            external30, external7 = counter("_external",p30), counter("_external",p7)
            current_hosts = [x for x in out.at[idx,"_hosts"] if x]
            current_ext = [x for x in out.at[idx,"_extensions"] if x]
            out.at[idx,"new_pc_logon_count_30d"] = len({x for x in out.at[idx,"_logon_pcs"] if x and pcs30[x]==0})
            out.at[idx,"new_device_pc_count_30d"] = len({x for x in out.at[idx,"_device_pcs"] if x and devpcs30[x]==0})
            out.at[idx,"rare_extension_count_30d"] = sum(ext30[x] <= 1 for x in current_ext)
            out.at[idx,"new_extension_count_30d"] = len({x for x in current_ext if ext30[x] == 0})
            out.at[idx,"new_hostname_count_7d"] = len({x for x in current_hosts if hosts7[x] == 0})
            out.at[idx,"new_hostname_count_30d"] = len({x for x in current_hosts if hosts30[x] == 0})
            out.at[idx,"new_hostname_ratio_30d"] = _ratio(sum(hosts30[x]==0 for x in current_hosts),len(current_hosts))
            out.at[idx,"rare_hostname_request_count_30d"] = sum(hosts30[x] <= 1 for x in current_hosts)
            out.at[idx,"rare_hostname_ratio_30d"] = _ratio(out.at[idx,"rare_hostname_request_count_30d"],len(current_hosts))
            deviations=[]
            for host,count in Counter(current_hosts).items():
                past_daily=np.mean([Counter(values)[host] for values in p30._hosts]) if len(p30) else 0
                deviations.extend([np.log1p(max(0,count-past_daily))]*count)
                host_days.setdefault(host,[]).append(day)
            out.at[idx,"hostname_frequency_deviation_30d"] = float(np.mean(deviations)) if deviations else 0
            streak=0
            for host in set(current_hosts):
                seen=sorted(set(value for value in host_days.get(host,[]) if value>=day-pd.Timedelta(days=30))); current=1
                for left,right in zip(seen,seen[1:]): current=current+1 if (right-left).days==1 else 1
                streak=max(streak,current)
            out.at[idx,"hostname_revisit_streak_30d"] = streak
            out.at[idx,"new_external_recipient_count_7d"] = len({x for x in out.at[idx,"_external"] if external7[x]==0})
            out.at[idx,"new_external_recipient_count_30d"] = len({x for x in out.at[idx,"_external"] if external30[x]==0})
            out.at[idx,"new_recipient_ratio_30d"] = _ratio(sum(recipients30[x]==0 for x in out.at[idx,"_recipients"]),len(out.at[idx,"_recipients"]))
            for raw,target in (("connect_count","device_activity_trend_7d_30d"),("file_event_count","file_activity_trend_7d_30d"),("http_request_count","http_activity_trend_7d_30d"),("distinct_hostname_count","distinct_hostname_trend_7d_30d"),("email_sent_count","email_activity_trend_7d_30d")):
                out.at[idx,target]=_trend(out.loc[ids],day,raw)
            recent=pd.concat([p7.loc[p7.day>=day-pd.Timedelta(days=6)],out.loc[[idx]]],ignore_index=False)
            out.at[idx,"device_file_http_motif_count_7d"]=float(min(recent.device_then_file_count_30m.sum(),recent.file_then_http_count_30m.sum()))
            out.at[idx,"active_days_last_7"]=len(p7); out.at[idx,"active_days_last_30"]=len(p30)
            out.at[idx,"total_events_mean_7d"]=p7.total_event_count.mean() if len(p7) else 0; out.at[idx,"total_events_mean_30d"]=p30.total_event_count.mean() if len(p30) else 0
            out.at[idx,"total_events_std_30d"]=p30.total_event_count.std(ddof=0) if len(p30) else 0; out.at[idx,"short_long_activity_ratio"]=(out.at[idx,"total_events_mean_7d"]+1)/(out.at[idx,"total_events_mean_30d"]+1)
            out.at[idx,"days_since_last_active_day"]=(day-p30.day.max()).days if len(p30) else 0
            history.append(idx)
    out["days_in_current_role"] = role_days.to_numpy() if role_days is not None and len(role_days)==len(out) else 0.0
    out["foreign_pc_mass_email_motif_count"] = 0.0
    out["multi_source_escalation_7d_30d"] = out[["device_activity_trend_7d_30d","file_activity_trend_7d_30d","http_activity_trend_7d_30d","email_activity_trend_7d_30d"]].mean(axis=1)
    return out


def finalize_behaviour_v2(base: pd.DataFrame, roles: pd.Series, config) -> tuple[pd.DataFrame,pd.DataFrame]:
    frame=base.copy(); frame["role"]=roles.astype(str).to_numpy()
    # Undefined measurements must not enter baseline statistics as observed zero.
    for name, dependency in {"work_span_minutes":"matched_session_count",
                             "total_session_minutes":"matched_session_count"}.items():
        frame.loc[frame[dependency].le(0),name]=np.nan
    frame,audit=add_tier_deviations(frame,DEVIATION_METRICS,config.history_days,config.personal_min_days,config.role_min_users,config.role_min_user_days)
    frame["first_logon_time_deviation_30d"]=frame["first_logon_time_deviation"]
    frame["last_logoff_time_deviation_30d"]=frame["last_logoff_time_deviation"]
    frame["file_time_deviation_30d"]=frame["file_time_deviation_mean"]
    # SPEC-003 §6.5: Q99 is selected from the same past-only tier fallback.
    frame["mass_email_count"]=0.0
    day_groups=list(frame.groupby("day",sort=True))
    for day_number,(day,current) in enumerate(day_groups,1):
        history=frame.loc[(frame.day>=day-pd.Timedelta(days=config.history_days))&(frame.day<day)]
        personal_groups={str(user):part for user,part in history.groupby("user",sort=False)}
        role_groups={str(role):part for role,part in history.groupby("role",sort=False)}
        for idx,row in current.iterrows():
            personal=personal_groups.get(str(row.user),history.iloc[0:0])
            role_history=role_groups.get(str(row.role),history.iloc[0:0])
            role_pool=role_history.loc[~role_history.user.astype(str).eq(str(row.user))]
            if len(personal)>=config.personal_min_days: pool=personal
            elif role_pool.user.nunique()>=config.role_min_users and len(role_pool)>=config.role_min_user_days: pool=role_pool
            else: pool=history.loc[~history.user.astype(str).eq(str(row.user))]
            past=[float(value) for values in pool.get("_recipient_counts",[]) for value in values]
            q99=float(np.quantile(past,.99)) if past else float("inf")
            frame.at[idx,"mass_email_count"]=(float(sum(float(value)>q99 for value in row.get("_recipient_counts",()))) if past else np.nan)
        if day_number == 1 or day_number % 30 == 0 or day_number == len(day_groups):
            print(f"[finalize-behaviour] mass-email {day_number}/{len(day_groups)} days",flush=True)
    frame["foreign_pc_mass_email_motif_count"]=frame["foreign_pc_email_count"]*frame["mass_email_count"]
    return encode_behaviour_v2(frame),audit


def encode_behaviour_v2(frame: pd.DataFrame) -> pd.DataFrame:
    """Encode values and semantic masks without recomputing any feature."""
    values=frame[["user","day"]+FEATURE_NAMES_V2].copy()
    values[FEATURE_NAMES_V2]=values[FEATURE_NAMES_V2].apply(pd.to_numeric,errors="coerce")
    masks={"user":values.user,"day":values.day}
    dependencies = {
        "foreign_pc_logon_ratio":"logon_count", "foreign_pc_connect_ratio":"connect_count",
        "file_during_device_session_ratio":"file_event_count", "extension_entropy":"file_event_count",
        "foreign_pc_file_ratio":"file_event_count", "new_hostname_ratio_30d":"http_request_count",
        "rare_hostname_ratio_30d":"http_request_count", "hostname_frequency_deviation_30d":"http_request_count",
        "external_recipient_ratio":"recipient_total_count", "new_recipient_ratio_30d":"recipient_total_count",
        "source_transition_entropy":"source_transition_count",
        "total_events_mean_7d":"active_days_last_7", "total_events_mean_30d":"active_days_last_30",
        "total_events_std_30d":"active_days_last_30", "short_long_activity_ratio":"active_days_last_30",
        "days_since_last_active_day":"active_days_last_30", "days_in_current_role":"days_in_current_role",
    }
    for name in FEATURE_NAMES_V2:
        if name.endswith("_trend_7d_30d") or name=="multi_source_escalation_7d_30d":
            dependencies[name]="active_days_last_7"
    dependencies["hostname_revisit_streak_30d"]="http_request_count"
    multiple_events={"inter_event_gap_p95_minutes"}
    for i,name in enumerate(FEATURE_NAMES_V2,1):
        valid=np.isfinite(values[name].to_numpy(float))
        if name in dependencies: valid &= frame[dependencies[name]].gt(0).to_numpy()
        if name in multiple_events: valid &= frame.total_event_count.ge(2).to_numpy()
        masks[f"m{i:03d}"]=valid
        values.loc[~valid,name]=0.0
    values[FEATURE_NAMES_V2]=values[FEATURE_NAMES_V2].replace([np.inf,-np.inf],np.nan).fillna(0)
    values=values.rename(columns={name:f"f{i:03d}" for i,name in enumerate(FEATURE_NAMES_V2,1)})
    return values.merge(pd.DataFrame(masks),on=["user","day"])

