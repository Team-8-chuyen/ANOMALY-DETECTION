"""SPEC-009: five daily and five run-level features; baselines exclude day D."""
from collections import Counter, defaultdict, deque
import math

import numpy as np
import pandas as pd

BEHAVIOUR_NEW = ["hostname_distribution_js_30d", "extension_distribution_js_30d",
                 "recipient_distribution_js_30d", "source_transition_surprisal_30d",
                 "file_new_activity_pc_ratio_30d"]
SEQUENCE_NEW = ["token_transition_surprisal_30d", "transition_gap_deviation_30d",
                "activity_pc_surprisal_30d", "usb_elapsed_log1p",
                "activity_hour_surprisal_30d"]


def js_divergence(current, past):
    if not current or not past:
        return 0., False
    n, h = sum(current.values()), sum(past.values())
    score = 0.
    for key in current.keys() | past.keys():
        p, q = current.get(key, 0) / n, past.get(key, 0) / h
        midpoint = (p + q) / 2
        if p: score += .5 * p * math.log(p / midpoint)
        if q: score += .5 * q * math.log(q / midpoint)
    return score, True


def surprise(count, total, categories, alpha):
    return -math.log((count + alpha) / (total + alpha * categories))


def build_extensions(events, history_days=30, alpha=1., run_gap_minutes=5.):
    """Return additive tables keyed by user/day and user/day/event_index.

    Run-level transitions and gap statistics use exactly the compressed run
    representation. Raw events supply entity distributions and active USB state.
    Each run receives context at its first event. USB context is day-local and
    tracks the most recent connection until its corresponding disconnect.
    """
    if history_days < 1 or alpha <= 0 or run_gap_minutes < 0:
        raise ValueError("Invalid feature parameters")
    required = {"user", "day", "timestamp", "event_id", "event_token", "source", "pc",
                "url_hostname", "file_extension", "recipient_hashes"}
    if required - set(events):
        raise ValueError(f"Missing canonical fields: {sorted(required - set(events))}")
    frame = events.copy()
    frame["day"] = pd.to_datetime(frame.day).dt.normalize()
    frame["timestamp"] = pd.to_datetime(frame.timestamp)
    frame = frame.sort_values(["user", "day", "timestamp", "event_id"], kind="stable")
    daily_rows, sequence_rows = [], []
    for user, part in frame.groupby("user", sort=False):
        window = deque()
        counters = {k: Counter() for k in ("host", "ext", "recipient", "file_pc", "pc", "activity_pc",
                                            "token_pair", "token_from", "source_pair", "source_from", "hour", "activity")}
        for day, current in part.groupby("day", sort=True):
            while window and window[0][0] < day - pd.Timedelta(days=history_days):
                _, old, _ = window.popleft()
                for key in counters:
                    counters[key].subtract(old[key])
                    counters[key] += Counter()
            now = {k: Counter() for k in counters}
            times = defaultdict(list)
            history_gaps = defaultdict(list)
            for _, _, old_gaps in window:
                for key, values in old_gaps.items(): history_gaps[key].extend(values)
            gap_stats = {k: (float(np.median(v)), float(np.quantile(v, .75)-np.quantile(v, .25)))
                         for k, v in history_gaps.items()}
            previous_event = previous_run = None
            connections = defaultdict(deque)
            index = -1
            source_scores = []
            new_file_pc = file_total = 0
            for row in current.itertuples(index=False):
                token, source = str(row.event_token), str(row.source)
                pc = "" if pd.isna(row.pc) else str(row.pc)
                stamp = row.timestamp
                if source == "http" and pd.notna(row.url_hostname) and str(row.url_hostname):
                    now["host"][str(row.url_hostname)] += 1
                if source == "file":
                    if pd.notna(row.file_extension) and str(row.file_extension): now["ext"][str(row.file_extension)] += 1
                    if pc:
                        now["file_pc"][pc] += 1
                        file_total += 1
                        new_file_pc += counters["file_pc"][pc] == 0
                if source == "email" and pd.notna(row.recipient_hashes):
                    now["recipient"].update(x for x in str(row.recipient_hashes).split(";") if x)
                if previous_event is not None:
                    last_source = str(previous_event.source)
                    now["source_pair"][(last_source, source)] += 1
                    now["source_from"][last_source] += 1
                    if counters["source_from"][last_source]:
                        source_scores.append(surprise(counters["source_pair"][(last_source, source)],
                            counters["source_from"][last_source], 5, alpha))
                gap_event = ((stamp-previous_event.timestamp).total_seconds()/60) if previous_event is not None else None
                new_run = previous_event is None or token != str(previous_event.event_token) or pc != ("" if pd.isna(previous_event.pc) else str(previous_event.pc)) or gap_event > run_gap_minutes
                # USB duration refers to a connection strictly preceding the event.
                usb_valid = bool(pc and connections[pc])
                usb = math.log1p((stamp-connections[pc][-1]).total_seconds()/60) if usb_valid else 0.
                if new_run:
                    index += 1
                    values, masks = [0.] * 5, [False] * 5
                    if previous_run is not None:
                        pair = (previous_run[0], token)
                        now["token_pair"][pair] += 1
                        now["token_from"][previous_run[0]] += 1
                        log_gap = math.log1p((stamp-previous_run[1]).total_seconds()/60)
                        times[pair].append(log_gap)
                        total = counters["token_from"][previous_run[0]]
                        if total:
                            values[0] = surprise(counters["token_pair"][pair], total, 7, alpha)
                            masks[0] = True
                        if pair in gap_stats:
                            median, iqr = gap_stats[pair]
                            values[1] = abs(log_gap-median)/(iqr+1.)
                            masks[1] = True
                    total = counters["activity"][token]
                    if pc and total and counters["pc"]:
                        values[2] = surprise(counters["activity_pc"][(token, pc)], total, len(counters["pc"])+1, alpha)
                        masks[2] = True
                    values[3], masks[3] = usb, usb_valid
                    if total:
                        values[4] = surprise(counters["hour"][(token, stamp.hour)], total, 24, alpha)
                        masks[4] = True
                    now["activity"][token] += 1
                    now["hour"][(token, stamp.hour)] += 1
                    if pc:
                        now["pc"][pc] += 1
                        now["activity_pc"][(token, pc)] += 1
                    sequence_rows.append({"user": user, "day": day, "event_index": index,
                                          "_token": token, "_values": values, "_masks": masks})
                    previous_run = (token, stamp)
                if token == "DEVICE_CONNECT" and pc: connections[pc].append(stamp)
                elif token == "DEVICE_DISCONNECT" and pc and connections[pc]: connections[pc].popleft()
                previous_event = row
            values, masks = [], []
            for key in ("host", "ext", "recipient"):
                value, valid = js_divergence(now[key], counters[key])
                values.append(value); masks.append(valid)
            values += [float(np.mean(source_scores)) if source_scores else 0., new_file_pc/file_total if file_total and counters["file_pc"] else 0.]
            masks += [bool(source_scores), bool(file_total and counters["file_pc"])]
            daily = {"user": user, "day": day}
            for j, (value, valid) in enumerate(zip(values, masks), 101):
                daily[f"f{j:03d}"], daily[f"m{j:03d}"] = value, valid
            daily_rows.append(daily)
            window.append((day, now, times))
            for key in counters: counters[key].update(now[key])
    return pd.DataFrame(daily_rows), pd.DataFrame(sequence_rows)
