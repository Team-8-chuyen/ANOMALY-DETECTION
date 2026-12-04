import json

import numpy as np
import pandas as pd

from itd.features.count_features_v2 import FEATURE_NAMES_V2, build_behaviour_base_v2, finalize_behaviour_v2
from itd.features.patch_features import PATCH_VALUE_COLUMNS, patch_behaviour, patch_sequence, pool_support, time_patch
from itd.features.sequence_tokens_v2 import build_sequence_fields_v2
from itd.utils.config import RepresentationV2Config
from test_spec003 import events_fixture


def test_column_patch_matches_corrected_features_and_preserves_others():
    events=events_fixture()
    files=events.loc[events.event_token.eq("LOGON")].iloc[:3].copy()
    files["event_token"]="FILE"; files["source"]="file"; files["event_id"]="F"+files.event_id
    files["timestamp"]+=pd.to_timedelta([1,2,3],unit="h")
    events=pd.concat([events,files],ignore_index=True)
    base=build_behaviour_base_v2(events); roles=pd.Series("R",index=base.index)
    config=RepresentationV2Config(30,7,7,2048,20,5,100)
    expected,audit=finalize_behaviour_v2(base,roles,config)
    source=expected.copy(); source[["f011","f012","f038"]]=0.; source["f080"]=source.f065
    for col in source.filter(regex=r"^m\d{3}$"): source[col]=True
    base["role"]=roles
    times=time_patch(events.loc[events.source.isin(["logon","file"])],base[["user","day"]])
    attachments=base[["user","day","attachment_email_count"]]
    actual=patch_behaviour(source,base,times,attachments,audit,config)
    untouched=[c for c in source.columns if c.startswith("f") and c not in PATCH_VALUE_COLUMNS]
    pd.testing.assert_frame_equal(actual[untouched],source[untouched],check_exact=True)
    pd.testing.assert_frame_equal(actual,expected)


def test_sequence_patch_only_changes_missing_revisit_mask():
    seq=build_sequence_fields_v2(events_fixture())
    # Simulate original mask=true for HTTP with no prior host.
    original=seq.copy()
    select=original.event_token.eq("HTTP") & original.hostname_revisit_gap_log1p.eq(0)
    for idx in original.index[select]:
        mask=json.loads(original.at[idx,"attribute_mask"]); mask[17]=True
        original.at[idx,"attribute_mask"]=json.dumps(mask,separators=(",",":"))
    patched=patch_sequence(original)
    pd.testing.assert_frame_equal(patched.drop(columns="attribute_mask"),original.drop(columns="attribute_mask"))
    pd.testing.assert_frame_equal(patched,seq)


def test_support_excludes_same_day_and_target_user_in_role():
    frame=pd.DataFrame({"user":["A","B","C","A"],"day":pd.to_datetime(["2010-01-01","2010-01-01","2010-01-02","2010-01-02"]),
                        "role":["R"]*4,"x":[1.,2.,100.,999.]})
    levels=pd.Series(["GLOBAL","GLOBAL","ROLE","ROLE"])
    got=pool_support(frame,"x",levels,30)
    np.testing.assert_array_equal(got,[0.,0.,3.,2.])


def test_patch_cli_resumes_and_invalidates_changed_time_input(tmp_path,monkeypatch):
    from pathlib import Path
    import yaml
    from itd.utils.io import atomic_json
    root=Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root/"scripts"))
    import patch_processed_features as cli
    events=events_fixture(); base=build_behaviour_base_v2(events)
    config=RepresentationV2Config(30,7,7,2048,20,5,100)
    features,audit=finalize_behaviour_v2(base,pd.Series("R",index=base.index),config)
    features["f011"]=0.; features["f012"]=0.
    source=tmp_path/"source"; overlay=tmp_path/"overlay"; interim=tmp_path/"interim"
    def save(frame,path):
        path.parent.mkdir(parents=True,exist_ok=True); frame.to_parquet(path,index=False)
    save(features,source/"user_day_features/bucket-000.parquet")
    save(base,source/".user_checkpoints/bucket-000/base/U1.parquet")
    save(build_sequence_fields_v2(events),source/"user_day_sequences/bucket-000.parquet")
    save(audit,source/"manifests/baseline_levels.parquet")
    atomic_json(source/"manifests/spec003_manifest.json",{"partial":False,"rows":len(features)})
    logon_path=interim/"canonical_events/source=logon/year_month=2010-01/user_bucket=000/part.parquet"
    save(events.loc[events.source.eq("logon")],logon_path)
    save(events.loc[events.source.eq("email")],overlay/"canonical_events/source=email/year_month=2010-01/user_bucket=000/part.parquet")
    atomic_json(overlay/"email_manifest.json",{"complete":True})
    raw=tmp_path/"raw"
    ldap=pd.DataFrame({"user_id":["U1"],"role":["R"],"email":["u1@org.com"]})
    (raw/"LDAP").mkdir(parents=True); ldap.to_csv(raw/"LDAP/2009-12.csv",index=False)
    cfg=yaml.safe_load((root/"configs/base.yaml").read_text(encoding="utf-8"))
    cfg["data"]["user_buckets"]=1
    for name,value in {"raw":raw,"interim":interim,"processed_v2":source}.items(): cfg["paths"][name]=str(value)
    config_dir=tmp_path/"configs"; config_dir.mkdir(); path=config_dir/"base.yaml"
    path.write_text(yaml.safe_dump(cfg),encoding="utf-8")
    output=tmp_path/"patched"
    args=["--config",str(path),"--source-root",str(source),"--email-interim",str(overlay),"--output-root",str(output),"--resume"]
    assert cli.main(args)==0
    assert cli.main(args)==0
    result=pd.read_parquet(output/"user_day_features/bucket-000.parquet")
    pd.testing.assert_series_equal(result.f049,features.f049)
    manifest=json.loads((output/"manifests/spec003_manifest.json").read_text())
    assert not manifest["partial"] and manifest["sequence_values_exact"]
    logons=pd.read_parquet(logon_path)
    select=logons.day.eq(logons.day.max()) & logons.event_token.eq("LOGON")
    logons.loc[select,"timestamp"]+=pd.Timedelta(hours=2); save(logons,logon_path)
    assert cli.main(args)==0
    result=pd.read_parquet(output/"user_day_features/bucket-000.parquet")
    assert result.sort_values("day").iloc[-1].f011==120
