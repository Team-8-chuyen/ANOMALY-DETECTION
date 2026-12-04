from __future__ import annotations

import argparse
import json
from pathlib import Path

from itd.data.model_data import prepare_model_index
from itd.utils.config import load_config
from itd.utils.io import atomic_json


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare chronological model index for SPEC-002")
    parser.add_argument("--config", default="configs/base.yaml")
    parser.add_argument("--processed-root")
    args = parser.parse_args()
    config = load_config(args.config)
    ratios = tuple(config.raw["split"]["ratios"])
    processed=(Path(args.processed_root).resolve() if args.processed_root else config.paths.processed)
    try:
        is_v2=processed.resolve().is_relative_to(config.paths.processed_v2.resolve())
    except AttributeError:
        is_v2=str(processed.resolve()).startswith(str(config.paths.processed_v2.resolve()))
    representation_manifest=processed/"manifests/spec003_manifest.json"
    if representation_manifest.exists():
        representation=json.loads(representation_manifest.read_text(encoding="utf-8"))
        if representation.get("partial",True):
            raise RuntimeError("Full model-data preparation requires a complete representation manifest")
        is_v2=is_v2 or representation.get("spec","").startswith(("SPEC-003","SPEC-004"))
    context_days=(config.representation_v2.sequence_context_days if is_v2 else 1)
    result = prepare_model_index(processed, config.paths.raw / "answers", ratios, context_days)
    destination = processed / "model_windows" / "manifest.json"
    atomic_json(destination, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
