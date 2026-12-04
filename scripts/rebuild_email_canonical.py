"""SPEC-004: rebuild email only into an isolated, resumable canonical overlay."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from itd.data.load_cert import USECOLS, infer_internal_domain, normalize_chunk
from itd.utils.config import load_config
from itd.utils.checkpoint import ProcessLock
from itd.utils.io import atomic_json, write_parquet


def file_hash(path: Path) -> str:
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(8*1024*1024),b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config",default="configs/base.yaml")
    parser.add_argument("--raw-email",type=Path)
    parser.add_argument("--output-root",type=Path,default=Path("data/interim_v3"))
    parser.add_argument("--resume",action="store_true")
    args=parser.parse_args(argv); cfg=load_config(ROOT/args.config)
    source=(args.raw_email or cfg.paths.raw/"email.csv").resolve()
    output=(ROOT/args.output_root).resolve()
    if output==cfg.paths.interim or cfg.paths.interim in output.parents:
        raise ValueError("Email overlay must not overwrite original canonical data")
    if not source.is_file(): raise FileNotFoundError(f"Supply --raw-email: {source}")
    with ProcessLock(output/"email.lock"):
        started=time.monotonic()
        domain=infer_internal_domain(cfg.paths.raw)
        if not domain: raise RuntimeError("LDAP required to determine internal email domain")
        provenance={"raw_email":str(source),"raw_sha256":file_hash(source),
                    "normalizer_sha256":file_hash(ROOT/"src/itd/data/load_cert.py"),
                    "data_config":cfg.raw["data"],"internal_domain":domain}
        signature=hashlib.sha256(json.dumps(provenance,sort_keys=True).encode()).hexdigest()
        manifest=output/"email_manifest.json"
        identity=output/"email_identity.json"
        if identity.exists():
            old=json.loads(identity.read_text(encoding="utf-8"))
            if old["signature"]!=signature: raise RuntimeError("Overlay input/code changed; choose a new --output-root")
            if not args.resume: raise FileExistsError("Overlay exists; use --resume")
        elif any((output/"canonical_events").rglob("*.parquet")):
            raise RuntimeError("Unversioned overlay; choose a new output root")
        else: atomic_json(identity,{"signature":signature,"provenance":provenance})
        manifest.unlink(missing_ok=True)  # never advertise incomplete output as complete
        total=0; outputs=[]; distribution={}
        for number,chunk in enumerate(pd.read_csv(source,usecols=USECOLS["email"],dtype=str,
                                                 chunksize=cfg.data.chunk_rows)):
            phase=time.monotonic(); checkpoint=output/"chunks"/f"{number:06d}.json"
            cached=json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.exists() and args.resume else None
            if cached and cached["signature"]==signature and all((output/p).is_file() and file_hash(output/p)==h for p,h in cached["outputs"].items()):
                record=cached; state="skipped"
            else:
                normalized=normalize_chunk(chunk,"email",cfg,domain); files={}
                for (month,bucket),group in normalized.groupby(["year_month","user_bucket"],sort=False):
                    target=output/"canonical_events/source=email"/f"year_month={month}"/f"user_bucket={int(bucket):03d}"/f"part-{number:06d}.parquet"
                    write_parquet(group.drop(columns=["year_month","user_bucket"]),target)
                    files[str(target.relative_to(output))]=file_hash(target)
                record={"signature":signature,"rows":len(normalized),"outputs":files,
                        "attachment_counts":{str(k):int(v) for k,v in normalized.attachment_count.value_counts().items()}}
                atomic_json(checkpoint,record); state="created"
            total+=record["rows"]; outputs.extend(record["outputs"])
            for key,count in record["attachment_counts"].items(): distribution[key]=distribution.get(key,0)+count
            print(f"[email-checkpoint] chunk={number} rows={record['rows']} {state}; seconds={time.monotonic()-phase:.1f}",flush=True)
        actual={str(p.relative_to(output)) for p in (output/"canonical_events").rglob("*.parquet")}
        if actual!=set(outputs): raise RuntimeError("Unexpected overlay partitions; choose a new output root")
        result={"spec":"SPEC-004","complete":True,"signature":signature,"provenance":provenance,
                "rows":total,"attachment_counts":distribution,"elapsed_seconds":round(time.monotonic()-started,2)}
        atomic_json(manifest,result); print(json.dumps(result,indent=2),flush=True)
    return 0


if __name__=="__main__": raise SystemExit(main())
