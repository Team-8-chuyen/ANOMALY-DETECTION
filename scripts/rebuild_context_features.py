"""Build SPEC-003 Behaviour100 v2 and Sequence24 v2 from canonical Parquet."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))

from itd.data.load_cert import load_bucket_polars
from itd.data.ldap import load_ldap_snapshots, role_days_asof
from itd.features.contexts import add_past_only_pc_context
from itd.features.count_features_v2 import FEATURE_NAMES_V2, build_behaviour_base_v2, finalize_behaviour_v2
from itd.features.sequence_tokens_v2 import (SEQUENCE_FIELDS_V2, attach_pc_role_rarity_mapping,
                                              build_pc_role_rarity_mapping, build_sequence_fields_v2)
from itd.features.tier_baselines import attach_roles_asof
from itd.utils.checkpoint import ProcessLock
from itd.utils.config import load_config
from itd.utils.io import atomic_json, write_parquet
from rebuild_email_canonical import file_hash


def _parse_buckets(value: str | None, total: int) -> list[int]:
    if not value:
        return list(range(total))
    result:set[int]=set()
    for part in value.split(","):
        if "-" in part:
            left,right=map(int,part.split("-",1)); result.update(range(left,right+1))
        else: result.add(int(part))
    if not result or min(result)<0 or max(result)>=total: raise ValueError("bucket outside configured range")
    return sorted(result)


def _checksum(cfg) -> str:
    source_files=[ROOT/"src/itd/features/count_features_v2.py",ROOT/"src/itd/features/sequence_tokens_v2.py",
                  ROOT/"src/itd/features/entity_history.py",ROOT/"src/itd/features/tier_baselines.py",ROOT/"src/itd/features/motifs.py"]
    payload={"spec":"SPEC-004-v1.0","representation_v2":cfg.raw["representation_v2"],
             "user_code_signature":_user_checkpoint_checksum(cfg),"cli_sha256":file_hash(Path(__file__)),
             "feature_registry":FEATURE_NAMES_V2,"sequence_registry":SEQUENCE_FIELDS_V2,
             "implementation":{path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in source_files}}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def _user_checkpoint_checksum(cfg) -> str:
    """Version only code that materializes per-user base/sequence checkpoints."""
    files=["features/count_features_v2.py","features/count_features.py","features/sequence_tokens_v2.py",
           "features/entity_history.py","features/contexts.py","features/motifs.py","data/load_cert.py","data/ldap.py"]
    payload={"schema":"SPEC-004-user-checkpoint-v1","representation_v2":cfg.raw["representation_v2"],
             "features":cfg.raw["features"],"sequence":cfg.raw["sequence"],"data":cfg.raw["data"],
             "code":{name:file_hash(ROOT/"src/itd"/name) for name in files},
             "ldap":{str(p):file_hash(p) for p in sorted((cfg.paths.raw/"LDAP").glob("*.csv"))},
             "feature_registry":FEATURE_NAMES_V2,"sequence_registry":SEQUENCE_FIELDS_V2}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def _bucket_input_checksum(cfg,bucket,email_interim):
    files=[]
    for source in ("logon","device","file","http","email"):
        root=email_interim if source=="email" else cfg.paths.interim
        files.extend(sorted((root/"canonical_events").glob(f"source={source}/year_month=*/user_bucket={bucket:03d}/*.parquet")))
    return hashlib.sha256(json.dumps({str(p):file_hash(p) for p in files},sort_keys=True).encode()).hexdigest()


def _roles(keys: pd.DataFrame, ldap: pd.DataFrame) -> pd.DataFrame:
    out=keys[["user","day"]].drop_duplicates().sort_values(["user","day"]).reset_index(drop=True)
    out["role"]=attach_roles_asof(out,ldap)
    return out


def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description="Rebuild SPEC-003 context features from canonical Parquet")
    parser.add_argument("--config",default="configs/base.yaml"); parser.add_argument("--resume",action="store_true")
    parser.add_argument("--buckets",help="diagnostic subset, e.g. 0 or 0-3")
    parser.add_argument("--smoke",action="store_true"); parser.add_argument("--max-users",type=int,default=2)
    parser.add_argument("--force-bucket",type=int,action="append",default=[])
    parser.add_argument("--output-root",type=Path,default=Path("data/processed_v3"))
    parser.add_argument("--email-interim",type=Path,default=Path("data/interim_v3"))
    args=parser.parse_args(argv); cfg=load_config(ROOT/args.config if not Path(args.config).is_absolute() else args.config)
    selected=_parse_buckets("0" if args.smoke and args.buckets is None else args.buckets,cfg.data.user_buckets)
    output=(ROOT/args.output_root).resolve()
    protected=cfg.paths.processed_v2.resolve()
    if output==protected or protected in output.parents:
        raise ValueError("SPEC-004 preserves processed_v2; use a new --output-root")
    if args.smoke: output=output/"smoke"
    args.email_interim=(ROOT/args.email_interim).resolve()
    email_manifest=args.email_interim/"email_manifest.json"
    if not email_manifest.exists() or not json.loads(email_manifest.read_text(encoding="utf-8")).get("complete"):
        raise RuntimeError("Run scripts/rebuild_email_canonical.py first; complete corrected email overlay required")
    lock=cfg.root/"data/artifacts/manifests/spec003.lock"
    with ProcessLock(lock): return _run(cfg,output,selected,args)


def _run(cfg,output:Path,buckets:list[int],args) -> int:
    run_started=time.monotonic(); signature=_checksum(cfg); user_signature=_user_checkpoint_checksum(cfg); checkpoint_root=output/".user_checkpoints"; manifest_path=output/"manifests/spec003_manifest.json"
    if manifest_path.exists() and not args.resume:
        raise FileExistsError("Output already exists; use --resume or a new --output-root")
    timings={"load_seconds":0.0,"base_seconds":0.0,"sequence_seconds":0.0,"checkpoint_write_seconds":0.0,
             "finalize_behaviour_seconds":0.0,"finalize_sequence_seconds":0.0,"output_write_seconds":0.0}
    if manifest_path.exists() and args.resume:
        old=json.loads(manifest_path.read_text(encoding="utf-8"))
        if not old.get("partial",False) and old.get("config_checksum") not in (None,signature) and not args.force_bucket:
            raise RuntimeError("stale SPEC-003 checkpoint: config/registry/implementation checksum changed; rerun with explicit --force-bucket")
    # A failed/interrupted rerun must never leave a complete manifest for stale outputs.
    if manifest_path.exists():
        previous=json.loads(manifest_path.read_text(encoding="utf-8"))
        previous["partial"]=True
        atomic_json(manifest_path,previous)
    for bucket in args.force_bucket:
        target=checkpoint_root/f"bucket-{bucket:03d}"
        if target.exists(): shutil.rmtree(target)
        for folder in ("user_day_features","user_day_sequences"):
            (output/folder/f"bucket-{bucket:03d}.parquet").unlink(missing_ok=True)
    ldap=load_ldap_snapshots(cfg.paths.raw/"LDAP")
    if ldap.empty:
        raise RuntimeError(f"LDAP snapshots not found under {cfg.paths.raw/'LDAP'}; link/copy CERT raw LDAP before rebuilding")
    started=time.monotonic(); base_parts=[]; seq_parts=[]; bucket_by_user={}
    completed_buckets=0
    for bucket in buckets:
        bucket_started=time.monotonic(); load_started=time.monotonic()
        input_checksum=_bucket_input_checksum(cfg,bucket,args.email_interim)
        bucket_signature=hashlib.sha256((user_signature+input_checksum).encode()).hexdigest()
        events=load_bucket_polars(cfg.paths.interim,bucket,args.email_interim)
        load_elapsed=time.monotonic()-load_started; timings["load_seconds"]+=load_elapsed
        if events.empty: continue
        events=add_past_only_pc_context(events,cfg.features.pc_history_days,cfg.features.own_pc_min_days)
        users=sorted(events.user.astype(str).unique())
        if args.smoke: users=users[:max(1,args.max_users)]
        root=checkpoint_root/f"bucket-{bucket:03d}"; print(f"[spec003-base] bucket {bucket:03d}: {len(users)} users",flush=True)
        for number,user in enumerate(users,1):
            safe=user.replace("/","_"); base_path=root/"base"/f"{safe}.parquet"; seq_path=root/"sequences"/f"{safe}.parquet"; signature_path=root/"signatures"/f"{safe}.json"
            user_started=time.monotonic(); checkpoint_valid=False
            if args.resume and base_path.is_file() and seq_path.is_file() and signature_path.is_file():
                try:
                    stored_signature=json.loads(signature_path.read_text(encoding="utf-8")).get("config_checksum")
                    checkpoint_valid=stored_signature==bucket_signature
                except (OSError,json.JSONDecodeError): checkpoint_valid=False
            if not checkpoint_valid:
                part=events.loc[events.user.astype(str).eq(user)].copy(); keys=part[["user","day"]].drop_duplicates().sort_values(["user","day"]).reset_index(drop=True)
                phase=time.monotonic(); base=build_behaviour_base_v2(part,role_days_asof(keys,ldap)); base_elapsed=time.monotonic()-phase; timings["base_seconds"]+=base_elapsed
                phase=time.monotonic(); seq=build_sequence_fields_v2(part,cfg.sequence.gap_bucket_minutes,cfg.sequence.run_gap_minutes,cfg.representation_v2.entity_buckets); sequence_elapsed=time.monotonic()-phase; timings["sequence_seconds"]+=sequence_elapsed
                phase=time.monotonic(); write_parquet(base,base_path); write_parquet(seq,seq_path); atomic_json(signature_path,{"config_checksum":bucket_signature,"user":user}); write_elapsed=time.monotonic()-phase; timings["checkpoint_write_seconds"]+=write_elapsed; state="created"
            else: state="skipped"
            user_elapsed=time.monotonic()-user_started
            detail=(f"; base={base_elapsed:.1f}s sequence={sequence_elapsed:.1f}s write={write_elapsed:.1f}s" if state=="created" else "")
            print(f"[user-checkpoint] bucket {bucket:03d}: {number}/{len(users)} {user} ({state}); total={user_elapsed:.1f}s{detail}",flush=True)
            base_parts.append(base_path); seq_parts.append(seq_path); bucket_by_user[user]=bucket
        completed_buckets+=1; bucket_elapsed=time.monotonic()-bucket_started
        mean_bucket=(time.monotonic()-started)/completed_buckets; eta=mean_bucket*(len(buckets)-completed_buckets)
        print(f"[bucket-timing] {bucket:03d}: load={load_elapsed:.1f}s total={bucket_elapsed:.1f}s; "
              f"completed={completed_buckets}/{len(buckets)} ETA={eta/60:.1f}min",flush=True)
    if not base_parts: raise RuntimeError("no users selected")
    print("[spec003-finalize] loading base checkpoints for tier and role statistics",flush=True)
    phase=time.monotonic(); base=pd.concat((pd.read_parquet(path) for path in base_parts),ignore_index=True,sort=False)
    role_frame=_roles(base[["user","day"]],ldap); roles=base[["user","day"]].merge(role_frame,on=["user","day"],how="left")["role"]
    features,audit=finalize_behaviour_v2(base,roles,cfg.representation_v2)
    timings["finalize_behaviour_seconds"]=time.monotonic()-phase; print(f"[phase-timing] finalize_behaviour={timings['finalize_behaviour_seconds']:.1f}s",flush=True)
    phase=time.monotonic()
    usage_parts=[]
    for number,path in enumerate(seq_parts,1):
        part=pd.read_parquet(path,columns=["user","day","pc_bucket_id"])
        usage_parts.append(part.drop_duplicates())
        if number==1 or number%100==0 or number==len(seq_parts):
            print(f"[finalize-sequence] usage scan {number}/{len(seq_parts)} users",flush=True)
    usage=pd.concat(usage_parts,ignore_index=True).drop_duplicates(); del usage_parts
    usage=usage.merge(role_frame,on=["user","day"],how="left"); usage["role"]=usage["role"].fillna("UNKNOWN")
    rarity_mapping=build_pc_role_rarity_mapping(usage,cfg.representation_v2.history_days); del usage
    timings["finalize_sequence_seconds"]=time.monotonic()-phase; print(f"[phase-timing] finalize_sequence_mapping={timings['finalize_sequence_seconds']:.1f}s",flush=True)
    phase=time.monotonic(); sequence_rows=0
    for bucket in buckets:
        users=[user for user,value in bucket_by_user.items() if value==bucket]
        if not users: continue
        write_parquet(features.loc[features.user.astype(str).isin(users)],output/"user_day_features"/f"bucket-{bucket:03d}.parquet")
        bucket_paths=[path for path in seq_parts if path.stem in set(users)]
        bucket_sequence=pd.concat((pd.read_parquet(path) for path in bucket_paths),ignore_index=True,sort=False)
        bucket_roles=role_frame.loc[role_frame.user.astype(str).isin(users)]
        bucket_sequence=attach_pc_role_rarity_mapping(bucket_sequence,bucket_roles,rarity_mapping)
        sequence_rows+=len(bucket_sequence); write_parquet(bucket_sequence,output/"user_day_sequences"/f"bucket-{bucket:03d}.parquet")
        print(f"[finalize-write] bucket {bucket:03d}: {len(bucket_sequence)} sequence rows",flush=True)
    write_parquet(audit,output/"manifests/baseline_levels.parquet")
    timings["output_write_seconds"]=time.monotonic()-phase
    total_elapsed=time.monotonic()-run_started; timings={key:round(value,2) for key,value in timings.items()}; timings["total_seconds"]=round(total_elapsed,2)
    output_hashes={str(p.relative_to(output)):file_hash(p) for folder in ("user_day_features","user_day_sequences","manifests") for p in sorted((output/folder).glob("*.parquet"))}
    manifest={"spec":"SPEC-004-v1.0","config_checksum":signature,"partial":bool(args.smoke) or buckets!=list(range(cfg.data.user_buckets)),"buckets":buckets,
              "email_manifest":json.loads((args.email_interim/"email_manifest.json").read_text(encoding="utf-8")),
              "output_sha256":output_hashes,
              "feature_count":len(FEATURE_NAMES_V2),"sequence_fields":len(SEQUENCE_FIELDS_V2),"rows":len(features),"sequence_rows":sequence_rows,
              "elapsed_seconds":round(time.monotonic()-started,2),"timings":timings,"raw_or_canonical_modified":False}
    print("[run-timing] "+" ".join(f"{key}={value:.1f}s" for key,value in timings.items()),flush=True)
    atomic_json(manifest_path,manifest); print(json.dumps(manifest,ensure_ascii=False,indent=2),flush=True); return 0


if __name__=="__main__": raise SystemExit(main())

