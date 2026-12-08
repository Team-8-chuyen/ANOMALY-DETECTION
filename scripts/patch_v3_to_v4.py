"""SPEC-008: patch v3 validity in one bucket at a time, without raw logs."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from itd.utils.checkpoint import ProcessLock
from itd.utils.io import atomic_json, write_parquet


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def patch_frame(frame):
    """Only clear invalid values and require HTTP for the daily host streak."""
    import pandas as pd
    out = frame.copy()
    out.loc[out.f049.eq(0), "m061"] = False
    changes = {}
    for column in frame.columns:
        if len(column) != 4 or not column.startswith("f") or not column[1:].isdigit():
            continue
        mask = out["m" + column[1:]]
        if mask.isna().any() or not pd.api.types.is_bool_dtype(mask):
            raise ValueError(f"Expected non-null boolean mask for {column}")
        invalid = ~mask
        count = int((invalid & out[column].ne(0)).sum())
        if count:
            changes[column] = count
        out.loc[invalid, column] = 0
        pd.testing.assert_series_equal(out.loc[mask, column], frame.loc[mask, column], check_exact=True)
    changed_masks = int(frame.m061.ne(out.m061).sum())
    if changed_masks:
        changes["m061"] = changed_masks
    pd.testing.assert_frame_equal(frame.drop(columns=[*changes]), out.drop(columns=[*changes]), check_exact=True)
    return out, changes


def main():
    import pandas as pd
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT / "data/processed_v3_patch")
    parser.add_argument("--output-root", type=Path, default=ROOT / "data/processed_v4_fast")
    parser.add_argument("--buckets", nargs="+", type=int)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    source, output = args.source_root.resolve(), args.output_root.resolve()
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("Source and output must be separate")
    source_manifest = source / "manifests/spec003_manifest.json"
    metadata = json.loads(source_manifest.read_text(encoding="utf-8"))
    if metadata.get("partial", True):
        raise ValueError("Source v3 must be complete")
    files = sorted((source / "user_day_features").glob("bucket-*.parquet"))
    available = {int(p.stem.split("-")[-1]) for p in files}
    if available != set(metadata["buckets"]):
        raise ValueError("Source bucket coverage differs from manifest")
    selected = available if args.buckets is None else set(args.buckets)
    if not selected or not selected <= available:
        raise ValueError("Invalid bucket selection")
    if output.exists() and any(output.iterdir()) and not (output / "manifests/spec008_manifest.json").exists():
        raise ValueError("Use a new output directory; this folder belongs to another pipeline")
    identity = hashlib.sha256((sha256(Path(__file__)) + sha256(source_manifest) + str(source)).encode()).hexdigest()
    started = time.monotonic()
    with ProcessLock(output / "patch.lock"):
        manifest = output / "manifests/spec008_manifest.json"
        if manifest.exists():
            prior = json.loads(manifest.read_text())
            if not args.resume or prior["identity"] != identity:
                raise ValueError("Use --resume with unchanged code/source, or choose a new output")
        atomic_json(manifest, {"spec": "SPEC-008-v4-maskfix", "partial": True, "identity": identity})
        records = []
        for number, bucket in enumerate(sorted(selected), 1):
            tick = time.monotonic()
            relative = Path("user_day_features") / f"bucket-{bucket:03d}.parquet"
            sequence = Path("user_day_sequences") / f"bucket-{bucket:03d}.parquet"
            inputs = {str(p): sha256(source / p) for p in (relative, sequence)}
            checkpoint = output / ".patch_checkpoints" / f"bucket-{bucket:03d}.json"
            cached = json.loads(checkpoint.read_text()) if args.resume and checkpoint.exists() else {}
            if cached.get("inputs") == inputs and cached.get("identity") == identity and all(
                (output / p).exists() and sha256(output / p) == h for p, h in cached.get("outputs", {}).items()
            ) and len(cached.get("outputs", {})) == 2:
                record = cached
                state = "skipped"
            else:
                frame, changes = patch_frame(pd.read_parquet(source / relative))
                write_parquet(frame, output / relative)
                target = output / sequence
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_suffix(".parquet.tmp")
                shutil.copyfile(source / sequence, temporary)
                os.replace(temporary, target)
                if sha256(target) != inputs[str(sequence)]:
                    raise ValueError("Sequence copy checksum mismatch")
                record = {"identity": identity, "bucket": bucket, "inputs": inputs,
                          "rows": len(frame), "changes": changes,
                          "outputs": {str(p): sha256(output / p) for p in (relative, sequence)}}
                atomic_json(checkpoint, record)
                state = "created"
            records.append(record)
            elapsed = time.monotonic() - started
            print(f"[v4-fast] bucket={bucket:03d} {state}; {number}/{len(selected)}; "
                  f"bucket={time.monotonic()-tick:.1f}s total={elapsed:.1f}s "
                  f"ETA={elapsed/number*(len(selected)-number)/60:.1f}min", flush=True)
        changed = {}
        for record in records:
            for key, count in record["changes"].items():
                changed[key] = changed.get(key, 0) + count
        report = {"spec": "SPEC-008-v4-maskfix", "identity": identity,
                  "partial": selected != available, "buckets": sorted(selected),
                  "rows": sum(r["rows"] for r in records), "feature_count": 100,
                  "sequence_fields": 24, "sequence_rows": metadata.get("sequence_rows") if selected == available else None,
                  "source_root": str(source), "changed_cells": changed,
                  "sequence_files_byte_identical": True, "valid_values_exact": True,
                  "new_candidate_features_included": False, "raw_or_canonical_modified": False,
                  "output_sha256": {p: h for r in records for p, h in r["outputs"].items()},
                  "elapsed_seconds": round(time.monotonic()-started, 2)}
        if selected == available and report["rows"] != metadata["rows"]:
            raise ValueError("Output row count mismatch")
        atomic_json(manifest, report)
        print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
