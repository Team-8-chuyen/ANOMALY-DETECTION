"""Patch SPEC-004 columns from processed_v2 without rebuilding unrelated features."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import polars as pl

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from itd.data.ldap import load_ldap_snapshots
from itd.features.patch_features import (PATCH_VALUE_COLUMNS, TIME_COLUMNS, load_time_events,
                                        patch_behaviour, patch_sequence, time_patch)
from itd.utils.checkpoint import ProcessLock
from itd.utils.config import load_config
from itd.utils.io import atomic_json, write_parquet
from rebuild_email_canonical import file_hash


BASE_COLUMNS=["user","day","matched_session_count","device_session_count","work_span_minutes",
              "total_session_minutes","device_then_file_count_30m","file_then_http_count_30m"]


def fingerprint(files):
    return hashlib.sha256(json.dumps({str(p.resolve()):file_hash(p) for p in sorted(set(files))},sort_keys=True).encode()).hexdigest()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config",default="configs/base.yaml")
    parser.add_argument("--source-root",type=Path,default=Path("data/processed_v2"))
    parser.add_argument("--base-root",type=Path,default=None,
                        help="processed root containing base checkpoints/audit; defaults to source-root")
    parser.add_argument("--output-root",type=Path,default=Path("data/processed_v3_patch"))
    parser.add_argument("--email-interim",type=Path,default=Path("data/interim_v3"))
    parser.add_argument("--buckets",type=int,nargs="+",help="diagnostic subset; global baselines still use ALL users")
    parser.add_argument("--resume",action="store_true")
    args=parser.parse_args(argv); cfg=load_config(ROOT/args.config)
    source=(ROOT/args.source_root).resolve(); base_root=(ROOT/(args.base_root or args.source_root)).resolve()
    output=(ROOT/args.output_root).resolve(); email=(ROOT/args.email_interim).resolve()
    if source==output or source in output.parents or output in source.parents:
        raise ValueError("Patch output must be separate from source")
    if output==cfg.paths.processed_v2.resolve(): raise ValueError("Cannot overwrite processed_v2")
    if (output/".user_checkpoints").exists(): raise ValueError("Use a separate directory from the running full rebuild")
    if not (email/"email_manifest.json").is_file():
        raise RuntimeError("Corrected email overlay missing; run rebuild_email_canonical.py first")
    email_manifest=json.loads((email/"email_manifest.json").read_text(encoding="utf-8"))
    if not email_manifest.get("complete"): raise RuntimeError("Corrected email overlay is incomplete")
    source_manifest=source/"manifests/spec003_manifest.json"
    if not source_manifest.exists() or json.loads(source_manifest.read_text()).get("partial",True):
        raise RuntimeError("Source processed_v2 must be complete")
    buckets=sorted(set(args.buckets)) if args.buckets is not None else list(range(cfg.data.user_buckets))
    if not buckets or min(buckets)<0 or max(buckets)>=cfg.data.user_buckets: raise ValueError("Invalid buckets")
    with ProcessLock(output/"patch.lock"):
        return run(cfg,source,base_root,output,email,buckets,args.resume)


def run(cfg,source,base_root,output,email,buckets,resume):
    started=time.monotonic(); code_root=ROOT/"src/itd"
    all_features=sorted((source/"user_day_features").glob("bucket-*.parquet"))
    base_files=sorted((base_root/".user_checkpoints").glob("bucket-*/base/*.parquet"))
    audit_path=base_root/"manifests/baseline_levels.parquet"
    if not all_features or not base_files: raise RuntimeError("Old Behaviour and base checkpoints are required")
    code=[Path(__file__),code_root/"features/patch_features.py",code_root/"features/count_features_v2.py",code_root/"features/tier_baselines.py"]
    ldap_files=sorted((cfg.paths.raw/"LDAP").glob("*.csv"))
    if not ldap_files: raise RuntimeError("LDAP required")
    print("[patch] fingerprinting original features/base and corrected email",flush=True)
    email_files=sorted((email/"canonical_events/source=email").rglob("*.parquet"))
    signature=fingerprint([*all_features,*base_files,source/"manifests/spec003_manifest.json",audit_path,*ldap_files,*code,email/"email_manifest.json",*email_files])
    signature=hashlib.sha256((signature+json.dumps(cfg.raw,sort_keys=True)).encode()).hexdigest()
    manifest=output/"manifests/spec003_manifest.json"
    if manifest.exists():
        previous=json.loads(manifest.read_text())
        if not resume: raise FileExistsError("Patch output exists; use --resume")
        if previous.get("config_checksum")!=signature: raise RuntimeError("Patch inputs/code changed; use a new output root")
    atomic_json(manifest,{"spec":"SPEC-004-patch-v1","partial":True,"config_checksum":signature})
    phase=time.monotonic()
    frames=[]
    for path in all_features:
        part=pd.read_parquet(path); part["_bucket"]=int(path.stem.split("-")[-1]); frames.append(part)
    values=pd.concat(frames,ignore_index=True); bucket_ids=values.pop("_bucket"); del frames
    if len(values)!=json.loads((source/"manifests/spec003_manifest.json").read_text())["rows"]:
        raise ValueError("Source Behaviour row count does not match complete manifest")
    base=pd.concat((pd.read_parquet(p,columns=BASE_COLUMNS) for p in base_files),ignore_index=True)
    ldap=load_ldap_snapshots(cfg.paths.raw/"LDAP").rename(columns={"user_id":"user"})
    keys=base[["user","day"]].copy(); keys["_order"]=np.arange(len(keys))
    role_keys=ldap[["user","snapshot_month","role"]].copy()
    role_keys["user"]=role_keys.user.astype(str); keys["user"]=keys.user.astype(str)
    merged=pd.merge_asof(keys.sort_values("day"),role_keys.sort_values("snapshot_month"),left_on="day",right_on="snapshot_month",by="user")
    base["role"]=merged.sort_values("_order").role.fillna("UNKNOWN").to_numpy()
    audit=pd.read_parquet(audit_path)
    time_values=values[["user","day"]].copy()
    for col in TIME_COLUMNS.values(): time_values[col]=np.nan
    timings={"load_seconds":round(time.monotonic()-phase,2)}; patched_buckets=[]; file_outputs={}; time_signatures={}
    # Time column checkpoints let interruptions reuse completed work per bucket.
    for bucket in buckets:
        phase=time.monotonic(); target=output/".patch_checkpoints"/f"time-{bucket:03d}.parquet"
        identity=target.with_suffix(".json")
        canonical=sorted((cfg.paths.interim/"canonical_events").glob(f"source=*/year_month=*/user_bucket={bucket:03d}/*.parquet"))
        canonical=[p for p in canonical if "source=logon" in p.parts or "source=file" in p.parts]
        time_signature=hashlib.sha256((signature+fingerprint(canonical)).encode()).hexdigest()
        time_signatures[str(bucket)]=time_signature
        cached=json.loads(identity.read_text()) if identity.exists() and resume else {}
        if target.exists() and cached.get("signature")==time_signature and cached.get("sha256")==file_hash(target):
            patch=pd.read_parquet(target); state="skipped"
        else:
            keys=values.loc[bucket_ids.eq(bucket),["user","day"]]
            patch=time_patch(load_time_events(cfg.paths.interim,bucket),keys,cfg.representation_v2.history_days)
            write_parquet(patch,target); atomic_json(identity,{"signature":time_signature,"sha256":file_hash(target)})
            state="created"
        loc=bucket_ids.eq(bucket)
        indexed=patch.set_index(["user","day"]).reindex(pd.MultiIndex.from_frame(values.loc[loc,["user","day"]]))
        time_values.loc[loc,list(TIME_COLUMNS.values())]=indexed[list(TIME_COLUMNS.values())].to_numpy()
        print(f"[patch-time] bucket={bucket:03d} {state}; seconds={time.monotonic()-phase:.1f}",flush=True)
    phase=time.monotonic()
    attachment=(pl.scan_parquet(email_files).group_by(["user","day"])
                .agg((pl.col("attachment_count")>0).sum().alias("attachment_email_count"),pl.len().alias("_email_count"))
                .collect(engine="streaming").to_pandas())
    if attachment._email_count.sum()!=values.f065.sum():
        raise ValueError("Email overlay contains missing/extra events relative to source Behaviour")
    attachments=values[["user","day"]].merge(attachment,on=["user","day"],how="left",validate="one_to_one")
    attachments[["attachment_email_count","_email_count"]]=attachments[["attachment_email_count","_email_count"]].fillna(0)
    if not np.array_equal(attachments._email_count.to_numpy(),values.f065.to_numpy()):
        raise ValueError("Email overlay event counts differ from source Behaviour")
    print("[patch] deriving masks; recalculating only affected session deviations",flush=True)
    result=patch_behaviour(values,base,time_values,attachments,audit,cfg.representation_v2)
    untouched=[c for c in values.columns if c.startswith("f") and c not in PATCH_VALUE_COLUMNS]
    # SPEC-008 permits stale payloads to be cleared only where the new mask is
    # false; observed cells outside the patch whitelist must remain exact.
    for col in untouched:
        idx=int(col[1:])
        mask=result[f"m{idx:03d}"].astype(bool).to_numpy()
        pd.testing.assert_series_equal(
            values.loc[mask,col].reset_index(drop=True),
            result.loc[mask,col].reset_index(drop=True),
            check_exact=True, check_names=False,
        )
    timings["behaviour_patch_seconds"]=round(time.monotonic()-phase,2)
    selected_rows=0; sequence_rows=0
    for bucket in buckets:
        phase=time.monotonic(); old_sequence=source/"user_day_sequences"/f"bucket-{bucket:03d}.parquet"
        sequence_signature=hashlib.sha256((signature+time_signatures[str(bucket)]+file_hash(old_sequence)).encode()).hexdigest()
        checkpoint=output/".patch_checkpoints"/f"done-{bucket:03d}.json"
        record=json.loads(checkpoint.read_text()) if checkpoint.exists() and resume else {}
        if record.get("signature")==sequence_signature and len(record.get("outputs",{}))==2 and all((output/p).exists() and file_hash(output/p)==h for p,h in record.get("outputs",{}).items()):
            state="skipped"
        else:
            sequence=pd.read_parquet(old_sequence); patched=patch_sequence(sequence)
            pd.testing.assert_frame_equal(sequence.drop(columns="attribute_mask"),patched.drop(columns="attribute_mask"),check_exact=True)
            feature=result.loc[bucket_ids.eq(bucket)]
            feature_target=output/"user_day_features"/f"bucket-{bucket:03d}.parquet"
            sequence_target=output/"user_day_sequences"/f"bucket-{bucket:03d}.parquet"
            write_parquet(feature,feature_target); write_parquet(patched,sequence_target)
            record={"signature":sequence_signature,"rows":len(feature),"sequence_rows":len(patched),
                    "outputs":{str(p.relative_to(output)):file_hash(p) for p in (feature_target,sequence_target)}}
            atomic_json(checkpoint,record); state="created"
        selected_rows+=record["rows"]; sequence_rows+=record["sequence_rows"]
        file_outputs.update(record["outputs"]); patched_buckets.append(bucket)
        print(f"[patch-write] bucket={bucket:03d} {state}; rows={record['rows']} sequence_rows={record['sequence_rows']} seconds={time.monotonic()-phase:.1f}",flush=True)
    write_parquet(audit,output/"manifests/baseline_levels.parquet")
    file_outputs["manifests/baseline_levels.parquet"]=file_hash(output/"manifests/baseline_levels.parquet")
    timings["total_seconds"]=round(time.monotonic()-started,2)
    report={"spec":"SPEC-004-patch-v1","partial":buckets!=list(range(cfg.data.user_buckets)),
            "config_checksum":signature,"rows":selected_rows,"sequence_rows":sequence_rows,
            "feature_count":100,"sequence_fields":24,"buckets":patched_buckets,
            "patch_value_columns":sorted(PATCH_VALUE_COLUMNS),"untouched_values_exact":True,
            "sequence_values_exact":True,"source_root":str(source),"email_interim":str(email),
            "output_sha256":file_outputs,"time_input_signatures":time_signatures,"timings":timings,"raw_or_canonical_modified":False}
    atomic_json(manifest,report); print(json.dumps(report,indent=2),flush=True)
    return 0


if __name__=="__main__": raise SystemExit(main())
