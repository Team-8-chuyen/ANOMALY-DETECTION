"""Load SPEC-002 model artifacts into PyTorch datasets."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch.utils.data import Dataset, TensorDataset

from itd.data.datasets import RobustStats, window_slices


FEATURE_COLUMNS = [f"f{i:03d}" for i in range(1, 101)]
MASK_COLUMNS = [f"m{i:03d}" for i in range(1, 101)]
SEQUENCE_EXCLUDE = {"user", "day", "event_index", "event_token", "attribute_mask"}


def smoke_index(split_path: Path, max_users: int = 20, max_days: int = 30) -> pd.DataFrame:
    """Select a deterministic train/validation-only smoke subset (SPEC-002 AC-10)."""
    index = pd.read_parquet(split_path, columns=["user", "day", "split"],
                            filters=[("split", "in", ["train", "validation"])])
    index["day"] = pd.to_datetime(index["day"]).dt.normalize()
    index = index.loc[index["split"].isin(["train", "validation"])].drop_duplicates()
    users = sorted(index.loc[index["split"].eq("train"), "user"].astype(str).unique())[:max_users]
    index = index.loc[index["user"].astype(str).isin(users)]
    train_budget = max_days // 2
    validation_budget = max_days - train_budget
    train_days = sorted(index.loc[index["split"].eq("train"), "day"].unique())[-train_budget:]
    validation_days = sorted(index.loc[index["split"].eq("validation"), "day"].unique())[:validation_budget]
    selected = index.loc[
        (index["split"].eq("train") & index["day"].isin(train_days))
        | (index["split"].eq("validation") & index["day"].isin(validation_days))
    ].reset_index(drop=True)
    if selected.empty or not {"train", "validation"}.issubset(set(selected["split"])):
        raise ValueError("smoke subset requires non-empty train and validation rows")
    return selected


def behaviour_datasets(path: Path, allowed_index: pd.DataFrame | None = None):
    frame = pd.read_parquet(path, filters=[("split", "in", ["train", "validation"])]) \
        if allowed_index is not None else pd.read_parquet(path)
    if allowed_index is not None:
        allowed = allowed_index[["user", "day", "split"]].copy()
        allowed["day"] = pd.to_datetime(allowed["day"]).dt.normalize()
        frame["day"] = pd.to_datetime(frame["day"]).dt.normalize()
        frame = frame.merge(allowed, on=["user", "day", "split"], how="inner")
    train = frame.split.eq("train")
    stats = RobustStats.fit(frame.loc[train, FEATURE_COLUMNS].to_numpy(float))
    result = {}; keys = {}
    for split in ("train", "validation", "test"):
        part = frame.loc[frame.split.eq(split)]
        values = torch.from_numpy(stats.transform(part[FEATURE_COLUMNS].to_numpy(float)))
        masks = torch.from_numpy(part[MASK_COLUMNS].to_numpy(np.float32))
        result[split] = TensorDataset(values, masks)
        keys[split] = part[["user", "day"]].reset_index(drop=True)
    return result, stats, keys


@dataclass(frozen=True)
class SequenceEncoding:
    token_vocab: dict[str, int]
    category_vocab: dict[str, dict[str, int]]
    continuous_columns: tuple[str, ...]
    stats: RobustStats


class SequenceWindowDataset(Dataset):
    def __init__(self, tokens: np.ndarray, continuous: np.ndarray, windows: list[tuple[int, int]],
                 keys: list[tuple[str, pd.Timestamp]], max_len: int):
        self.tokens = tokens
        self.continuous = continuous
        self.windows = windows
        self.keys = keys
        self.max_len = max_len

    def __len__(self):
        return len(self.windows)

    def __getitem__(self, index):
        start, stop = self.windows[index]
        length = stop - start
        tokens = np.zeros(self.max_len, dtype=np.int64)
        values = np.zeros((self.max_len, self.continuous.shape[1]), dtype=np.float32)
        padding = np.ones(self.max_len, dtype=bool)
        tokens[:length] = self.tokens[start:stop]
        values[:length] = self.continuous[start:stop]
        padding[:length] = False
        return {"tokens": torch.from_numpy(tokens), "continuous": torch.from_numpy(values),
                "padding_mask": torch.from_numpy(padding)}


class SequenceContextDataset(Dataset):
    """Seven-calendar-day context with an explicit target-token score mask."""
    def __init__(self, tokens: np.ndarray, continuous: np.ndarray,
                 samples: list[tuple[np.ndarray, np.ndarray]],
                 keys: list[tuple[str, pd.Timestamp]], max_len: int):
        self.tokens=tokens; self.continuous=continuous; self.samples=samples; self.keys=keys; self.max_len=max_len

    def __len__(self): return len(self.samples)

    def __getitem__(self,index):
        indices,target_flags=self.samples[index]; length=len(indices)
        tokens=np.zeros(self.max_len,dtype=np.int64); values=np.zeros((self.max_len,self.continuous.shape[1]),dtype=np.float32)
        padding=np.ones(self.max_len,dtype=bool); target=np.zeros(self.max_len,dtype=bool)
        tokens[:length]=self.tokens[indices]; values[:length]=self.continuous[indices]; padding[:length]=False; target[:length]=target_flags
        return {"tokens":torch.from_numpy(tokens),"continuous":torch.from_numpy(values),
                "padding_mask":torch.from_numpy(padding),"target_mask":torch.from_numpy(target)}


def _add_day_boundaries(frame: pd.DataFrame) -> pd.DataFrame:
    rows=[]
    payload_columns=[column for column in frame.columns if column not in {"user","day","event_index","event_token","split","attribute_mask"}]
    for (user,day),group in frame.groupby(["user","day"],sort=False):
        split=group["split"].iat[0]
        for event_index,token in ((-2,"DAY_START"),(-1,"DAY_END")):
            row={"user":user,"day":day,"event_index":event_index,"event_token":token,"split":split,"attribute_mask":"[false]"}
            for column in payload_columns: row[column]=0 if pd.api.types.is_numeric_dtype(frame[column]) else ""
            rows.append(row)
    boundary=pd.DataFrame(rows,columns=frame.columns)
    combined=pd.concat([frame,boundary],ignore_index=True,sort=False)
    combined["_boundary_order"]=combined.event_token.map({"DAY_START":-1,"DAY_END":1}).fillna(0)
    combined=combined.sort_values(["user","day","_boundary_order","event_index"],kind="stable").drop(columns="_boundary_order").reset_index(drop=True)
    return combined


def _context_samples(encoded: pd.DataFrame,max_len:int,context_days:int):
    samples={"train":([],[]),"validation":([],[]),"test":([],[])}
    by_user={str(user):part for user,part in encoded.groupby("user",sort=False)}
    for user,part in by_user.items():
        day_groups={pd.Timestamp(day).normalize():group.index.to_numpy(np.int64) for day,group in part.groupby("day",sort=True)}
        split_by_day={pd.Timestamp(day).normalize():group.split.iat[0] for day,group in part.groupby("day",sort=True)}
        for day,current_indices in day_groups.items():
            current_chunks=[current_indices[item] for item in window_slices(len(current_indices),max_len)]
            context_days_index=[day-pd.Timedelta(days=offset) for offset in range(context_days-1,0,-1)]
            context=np.concatenate([day_groups.get(value,np.empty(0,dtype=np.int64)) for value in context_days_index])
            for chunk in current_chunks:
                keep=max_len-len(chunk); prefix=context[-keep:] if keep>0 else np.empty(0,dtype=np.int64)
                indices=np.concatenate([prefix,chunk]); target=np.concatenate([np.zeros(len(prefix),dtype=bool),np.ones(len(chunk),dtype=bool)])
                split=str(split_by_day[day]); samples[split][0].append((indices,target)); samples[split][1].append((user,day))
    return samples


def sequence_datasets(processed: Path, split_path: Path, max_len: int,
                      allowed_index: pd.DataFrame | None = None, context_days: int = 1):
    index = (allowed_index[["user", "day", "split"]].copy() if allowed_index is not None
             else pd.read_parquet(split_path, columns=["user", "day", "split"]))
    index["day"] = pd.to_datetime(index["day"]).dt.normalize()
    frames = []
    for path in sorted((processed / "user_day_sequences").glob("*.parquet")):
        frame = pd.read_parquet(path)
        frame["day"] = pd.to_datetime(frame["day"]).dt.normalize()
        frames.append(frame.merge(index, on=["user", "day"], how="inner"))
    if not frames:
        raise FileNotFoundError("no Sequence parquet files found")
    frame = (pd.concat(frames, ignore_index=True)
             .sort_values(["user", "day", "event_index"])
             .reset_index(drop=True))
    if context_days > 1:
        frame=_add_day_boundaries(frame)
    train = frame.split.eq("train")
    token_values = sorted(frame.loc[train, "event_token"].astype(str).unique())
    token_vocab = {"<pad>": 0, "<unk>": 1, **{value: i + 2 for i, value in enumerate(token_values)}}
    category_columns = [column for column in frame.columns
                        if column not in SEQUENCE_EXCLUDE | {"split"}
                        and not pd.api.types.is_numeric_dtype(frame[column])]
    category_vocab = {}
    encoded = frame.copy()
    for column in category_columns:
        values = sorted(encoded.loc[train, column].fillna("").astype(str).unique())
        vocab = {"<unk>": 0, **{value: i + 1 for i, value in enumerate(values)}}
        category_vocab[column] = vocab
        encoded[column] = encoded[column].fillna("").astype(str).map(vocab).fillna(0).astype(float)
    continuous_columns = tuple(column for column in encoded.columns
                               if column not in SEQUENCE_EXCLUDE | {"split"})
    stats = RobustStats.fit(encoded.loc[train, continuous_columns].to_numpy(float))
    continuous = stats.transform(encoded.loc[:, continuous_columns].to_numpy(float))
    tokens = encoded.event_token.astype(str).map(token_vocab).fillna(1).to_numpy(np.int64)
    datasets = {}
    if context_days > 1:
        samples=_context_samples(encoded,max_len,context_days)
        for split in ("train","validation","test"):
            datasets[split]=SequenceContextDataset(tokens,continuous,samples[split][0],samples[split][1],max_len)
        return datasets, SequenceEncoding(token_vocab, category_vocab, continuous_columns, stats)
    for split in ("train", "validation", "test"):
        windows = []; keys = []
        for key, group in encoded.groupby(["user", "day"], sort=False):
            if group.split.iat[0] != split:
                continue
            start = int(group.index.min())
            for item in window_slices(len(group), max_len):
                windows.append((start + item.start, start + item.stop))
                keys.append((str(key[0]), pd.Timestamp(key[1])))
        datasets[split] = SequenceWindowDataset(tokens, continuous, windows, keys, max_len)
    return datasets, SequenceEncoding(token_vocab, category_vocab, continuous_columns, stats)
