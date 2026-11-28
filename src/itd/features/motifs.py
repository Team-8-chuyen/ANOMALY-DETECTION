"""Generic cross-source temporal motifs for SPEC-003 §5.4 and §6.6."""
from __future__ import annotations

import pandas as pd


def count_ordered_pairs(events: pd.DataFrame, first_mask: pd.Series, second_mask: pd.Series,
                        minutes: float) -> int:
    first = events.loc[first_mask, "timestamp"].sort_values()
    second = events.loc[second_mask, "timestamp"].sort_values()
    total = 0
    for timestamp in first:
        total += int(((second >= timestamp) & (second <= timestamp + pd.Timedelta(minutes=minutes))).sum())
    return total


def daily_motifs(events: pd.DataFrame) -> dict[str, float]:
    source = events["source"].astype(str)
    device = source.eq("device") & events["event_token"].astype(str).eq("DEVICE_CONNECT")
    file_event = source.eq("file")
    http = source.eq("http")
    external_email = source.eq("email") & pd.to_numeric(events.get("external_count", 0), errors="coerce").fillna(0).gt(0)
    foreign_logon = events["event_token"].astype(str).eq("LOGON") & events["pc_context"].astype(str).eq("FOREIGN")
    email = source.eq("email")
    return {
        "device_then_file_count_30m": float(count_ordered_pairs(events, device, file_event, 30)),
        "file_then_http_count_30m": float(count_ordered_pairs(events, file_event, http, 30)),
        "http_then_external_email_count_24h": float(count_ordered_pairs(events, http, external_email, 24 * 60)),
        "foreign_logon_then_email_count_24h": float(count_ordered_pairs(events, foreign_logon, email, 24 * 60)),
    }

