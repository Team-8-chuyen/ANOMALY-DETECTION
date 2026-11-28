"""Past-only entity encodings for SPEC-003 §5.3 and §7.1."""
from __future__ import annotations

import hashlib
from collections import Counter, deque
from typing import Iterable

import numpy as np
import pandas as pd


def stable_bucket(value: object, namespace: str, buckets: int = 2048) -> int:
    """Return a deterministic, namespaced bucket; zero is reserved for missing."""
    text = "" if pd.isna(value) else str(value).strip().lower()
    if not text:
        return 0
    digest = hashlib.sha256(f"{namespace}:{text}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % buckets + 1


def split_entities(value: object) -> tuple[str, ...]:
    if pd.isna(value) or not str(value).strip():
        return ()
    return tuple(sorted({item for item in str(value).split(";") if item}))


def add_past_entity_stats(
    frame: pd.DataFrame,
    entity_column: str,
    prefix: str,
    history_days: int = 30,
    multi: bool = False,
) -> pd.DataFrame:
    """Attach day-exclusive frequency, novelty, rarity and revisit gap per user."""
    out = frame.sort_values(["user", "day", "timestamp", "event_id"], kind="stable").copy()
    positions = pd.Series(np.arange(len(out), dtype=np.int64), index=out.index)
    frequency = np.zeros(len(out), dtype=np.float64)
    novelty = np.zeros(len(out), dtype=np.float64)
    rarity = np.zeros(len(out), dtype=np.float64)
    revisit = np.full(len(out), np.nan, dtype=np.float64)

    for _, user_part in out.groupby("user", sort=False):
        window: deque[tuple[pd.Timestamp, Counter[str], dict[str, pd.Timestamp]]] = deque()
        counts: Counter[str] = Counter()
        last_seen: dict[str, pd.Timestamp] = {}
        for day, day_part in user_part.groupby("day", sort=True):
            day = pd.Timestamp(day).normalize()
            cutoff = day - pd.Timedelta(days=history_days)
            while window and window[0][0] < cutoff:
                _, old_counts, _ = window.popleft()
                counts.subtract(old_counts)
                counts += Counter()  # remove zero/negative entries
            current_counts: Counter[str] = Counter()
            current_last: dict[str, pd.Timestamp] = {}
            parsed: list[tuple[str, ...]] = []
            for raw in day_part[entity_column].tolist():
                entities: Iterable[str] = split_entities(raw) if multi else (
                    () if pd.isna(raw) or not str(raw) else (str(raw),)
                )
                parsed.append(tuple(str(item).lower() for item in entities))
            cached_counts = {item: counts[item] for entities in parsed for item in entities}
            for row, entities in zip(day_part.itertuples(), parsed):
                if not entities:
                    continue
                pos = int(positions.at[row.Index])
                past = [cached_counts[item] for item in entities]
                frequency[pos] = float(np.mean(past))
                novelty[pos] = float(np.mean([value == 0 for value in past]))
                rarity[pos] = float(np.mean([1.0 / (1.0 + value) for value in past]))
                gaps = [(pd.Timestamp(row.timestamp) - last_seen[item]).total_seconds() / 60
                        for item in entities if item in last_seen]
                if gaps:
                    revisit[pos] = float(min(gaps))
                current_counts.update(entities)
                for item in entities:
                    current_last[item] = pd.Timestamp(row.timestamp)
            window.append((day, current_counts, current_last))
            counts.update(current_counts)
            last_seen.update(current_last)

    out[f"{prefix}_frequency_30d"] = frequency
    out[f"{prefix}_novelty_30d"] = novelty
    out[f"{prefix}_rarity_30d"] = rarity
    out[f"{prefix}_revisit_gap_log1p"] = np.nan_to_num(np.log1p(np.clip(revisit, 0, None)), nan=0.0)
    out[f"{prefix}_revisit_valid"] = ~np.isnan(revisit)
    return out

