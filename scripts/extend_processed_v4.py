"""Build Behaviour105/Sequence29 additively from v4_fast and canonical logs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from itd.features.extended_v4 import BEHAVIOUR_NEW, SEQUENCE_NEW, build_extensions
from itd.utils.io import atomic_json, write_parquet
from itd.utils.checkpoint import ProcessLock


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4*1024*1024), b""): h.update(block)
    return h.hexdigest()


def read_events(paths):
    required = ["user", "day", "timestamp", "event_id", "event_token", "source", "pc"]
    optional = ["url_hostname", "file_extension", "recipient_hashes"]
    frames = []
    for path in paths:
        file = pq.ParquetFile(path)
        fields = file.schema_arrow.names
        if set(required)-set(fields): raise ValueError(f"Missing canonical keys in {path}")
        frame = file.read(columns=required+[c for c in optional if c in fields]).to_pandas()
        for c in optional:
            if c not in frame: frame[c] = ""
        frames.append(frame)
    if not frames: raise ValueError("No canonical events for bucket")
    return pd.concat(frames, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path("data/processed_v4_fast"))
    parser.add_argument("--interim-root", type=Path, default=Path("data/interim"))
    parser.add_argument("--output-root", type=Path, default=Path("data/processed_v4_extended"))
    parser.add_argument("--history-days", type=int, default=30)
    parser.add_argument("--alpha", type=float, default=1.)
    parser.add_argument("--run-gap-minutes", type=float, default=5.)
    parser.add_argument("--buckets", type=int, nargs="+")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    source, interim, output = args.source_root.resolve(), args.interim_root.resolve(), args.output_root.resolve()
    if source == output or source in output.parents or output in source.parents: raise ValueError("Separate output required")
    manifest_path = source/"manifests/spec008_manifest.json"
    source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if source_manifest.get("partial", True): raise ValueError("Complete v4_fast required")
    buckets = sorted(set(args.buckets if args.buckets is not None else source_manifest["buckets"]))
    if not buckets or not set(buckets) <= set(source_manifest["buckets"]): raise ValueError("Invalid buckets")
    signature = hashlib.sha256(json.dumps({"script": digest(Path(__file__)),
        "module": digest(ROOT/"src/itd/features/extended_v4.py"), "source_manifest": digest(manifest_path),
        "source": str(source), "interim": str(interim), "history": args.history_days,
        "alpha": args.alpha, "run_gap": args.run_gap_minutes}, sort_keys=True).encode()).hexdigest()
    target_manifest = output/"manifests/spec009_manifest.json"
    if output.exists() and any(output.iterdir()) and not target_manifest.exists(): raise ValueError("Choose unused output folder")
    started = time.monotonic()
    with ProcessLock(output/"extend.lock"):
        if target_manifest.exists():
            prior = json.loads(target_manifest.read_text())
            if not args.resume or prior["signature"] != signature: raise ValueError("Use --resume with unchanged inputs/code or new output")
        atomic_json(target_manifest, {"spec": "SPEC-009", "signature": signature, "partial": True})
        records = []
        for bucket in buckets:
            tick = time.monotonic()
            names = [Path(k)/f"bucket-{bucket:03d}.parquet" for k in ("user_day_features", "user_day_sequences")]
            paths = sorted((interim/"canonical_events").glob(f"source=*/year_month=*/user_bucket={bucket:03d}/*.parquet"))
            if not paths: raise ValueError(f"Canonical missing: bucket {bucket}")
            inputs = {str(p): digest(p) for p in [*(source/n for n in names), *paths]}
            checkpoint = output/".checkpoints"/f"bucket-{bucket:03d}.json"
            cached = json.loads(checkpoint.read_text()) if checkpoint.exists() and args.resume else {}
            if cached.get("inputs") == inputs and cached.get("signature") == signature and len(cached.get("outputs", {})) == 2 and all((output/p).is_file() and digest(output/p) == h for p,h in cached["outputs"].items()):
                records.append(cached)
                print(f"[extended] bucket={bucket:03d} skipped", flush=True)
                continue
            print(f"[extended] bucket={bucket:03d} loading canonical", flush=True)
            events = read_events(paths)
            # Validate required entities by source before filling missing values.
            for src, field in (("http", "url_hostname"), ("file", "file_extension"), ("email", "recipient_hashes")):
                if not events.source.astype(str).eq(src).any():
                    print(f"[extended] bucket={bucket:03d}: no {src} events", flush=True)
            daily_parts, seq_parts = [], []
            for number, (user, group) in enumerate(events.groupby("user", sort=True), 1):
                daily, sequence = build_extensions(group, args.history_days, args.alpha, args.run_gap_minutes)
                daily_parts.append(daily); seq_parts.append(sequence)
                print(f"[extended-user] bucket={bucket:03d} user={user} ({number}); elapsed={time.monotonic()-tick:.1f}s", flush=True)
            daily, extra = pd.concat(daily_parts, ignore_index=True), pd.concat(seq_parts, ignore_index=True)
            old = pd.read_parquet(source/names[0]); old["day"] = pd.to_datetime(old.day)
            merged = old.merge(daily, on=["user", "day"], how="left", validate="one_to_one", indicator=True, sort=False)
            if not merged._merge.eq("both").all() or len(old) != len(daily): raise ValueError("Behaviour coverage mismatch")
            merged = merged.drop(columns="_merge")
            pd.testing.assert_frame_equal(old.reset_index(drop=True), merged[old.columns].reset_index(drop=True), check_exact=True)
            seq = pd.read_parquet(source/names[1]); seq["day"] = pd.to_datetime(seq.day)
            keys = ["user", "day", "event_index"]
            joined = seq.merge(extra, on=keys, how="left", validate="one_to_one", indicator=True, sort=False)
            if len(seq) != len(extra) or not joined._merge.eq("both").all() or not joined.event_token.astype(str).eq(joined._token).all():
                raise ValueError("Compressed run alignment mismatch; no output published")
            for i, name in enumerate(SEQUENCE_NEW): joined[name] = joined["_values"].map(lambda x: x[i]).astype(float)
            old_masks = joined.attribute_mask.map(json.loads)
            if not old_masks.map(len).eq(24).all(): raise ValueError("Expected Sequence24 source")
            joined["attribute_mask"] = [json.dumps(a+b, separators=(",", ":")) for a,b in zip(old_masks, joined._masks)]
            joined = joined.drop(columns=["_token", "_values", "_masks", "_merge"])
            unchanged = [c for c in seq if c != "attribute_mask"]
            pd.testing.assert_frame_equal(seq[unchanged].reset_index(drop=True), joined[unchanged].reset_index(drop=True), check_exact=True)
            write_parquet(merged, output/names[0]); write_parquet(joined, output/names[1])
            record = {"signature": signature, "inputs": inputs, "bucket": bucket, "rows": len(merged),
                      "sequence_rows": len(joined), "seconds": round(time.monotonic()-tick,2),
                      "outputs": {str(n): digest(output/n) for n in names}}
            atomic_json(checkpoint, record); records.append(record)
            elapsed = time.monotonic()-started
            print(f"[extended] {len(records)}/{len(buckets)}; bucket={record['seconds']}s total={elapsed:.1f}s ETA={elapsed/len(records)*(len(buckets)-len(records))/60:.1f}min", flush=True)
        report = {"spec": "SPEC-009", "signature": signature, "partial": buckets != sorted(source_manifest["buckets"]),
                  "buckets": buckets, "rows": sum(r["rows"] for r in records), "sequence_rows": sum(r["sequence_rows"] for r in records),
                  "feature_count": 105, "sequence_fields": 29, "history_days": args.history_days, "alpha": args.alpha,
                  "run_gap_minutes": args.run_gap_minutes, "source_root": str(source), "old_values_exact": True,
                  "raw_or_canonical_modified": False, "labels_used": False,
                  "behaviour_added": {f"f{i:03d}": n for i,n in enumerate(BEHAVIOUR_NEW,101)},
                  "sequence_added": SEQUENCE_NEW, "elapsed_seconds": round(time.monotonic()-started,2),
                  "output_sha256": {p:h for r in records for p,h in r["outputs"].items()}}
        if not report["partial"] and (report["rows"] != source_manifest["rows"] or report["sequence_rows"] != source_manifest["sequence_rows"]): raise ValueError("Full row counts mismatch")
        atomic_json(target_manifest, report)
        print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__": main()
