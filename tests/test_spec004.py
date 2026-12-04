"""Regression examples for SPEC-004, including true zero versus missing."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from itd.data.load_cert import attachment_count
from itd.features.count_features_v2 import build_behaviour_base_v2, finalize_behaviour_v2
from itd.features.sequence_tokens_v2 import build_sequence_fields_v2
from itd.features.tier_baselines import add_tier_deviations
from itd.utils.config import RepresentationV2Config
from test_spec003 import events_fixture


@pytest.mark.parametrize("raw,expected",[("0",0),("3",3),("0.0",0),(None,0),("",0),("a.pdf;b.txt",2)])
def test_attachment_numeric_or_list(raw,expected):
    assert attachment_count(raw)==expected


@pytest.mark.parametrize("raw",["-1","1.5"])
def test_attachment_rejects_invalid_counts(raw):
    with pytest.raises(ValueError): attachment_count(raw)


def test_time_features_masks_and_future_invariance():
    events=events_fixture()
    # Existing logon 08:00, logoff 17:00; shift only the final day's events.
    target=events.day.max()
    events.loc[events.day.eq(target),"timestamp"]+=pd.Timedelta(hours=2)
    # FILE seen yesterday at 10:00, today at 11:00: distance = 60 minutes.
    files=events.iloc[[0,0]].copy()
    files["day"]=[target-pd.Timedelta(days=1),target]
    files["timestamp"]=[target-pd.Timedelta(days=1)+pd.Timedelta(hours=10),target+pd.Timedelta(hours=11)]
    files["event_id"]=["F1","F2"]; files["source"]="file"; files["event_token"]="FILE"
    files["filename_hash"]="file"; files["file_extension"]="txt"
    events=pd.concat([events,files],ignore_index=True)
    base=build_behaviour_base_v2(events)
    cfg=RepresentationV2Config(30,7,7,2048,20,5,100)
    features,audit=finalize_behaviour_v2(base,pd.Series("Engineer",index=base.index),cfg)
    row=features.loc[features.day.eq(target)].iloc[0]
    assert row.f011==120 and row.f012==120 and row.f038==60
    assert row.m011 and row.m012 and row.m038
    first=features.sort_values("day").iloc[0]
    assert first.f033==0 and first.m033  # zero events is observed, not missing
    assert first.f038==0 and not first.m038
    assert first.f008==0 and not first.m008  # no other user history at cold start
    assert not first.m011 and not first.m012
    assert row.f037==0 and row.m037  # no repeated filename is a valid zero
    assert audit.iloc[-1].baseline_level=="PERSONAL"
    future=events.iloc[[0]].copy(); future["day"]=target+pd.Timedelta(days=1)
    future["timestamp"]=future.day+pd.Timedelta(hours=23); future["event_id"]="FUTURE"
    changed=build_behaviour_base_v2(pd.concat([events,future],ignore_index=True))
    pd.testing.assert_frame_equal(base,changed.loc[changed.day.le(target)].reset_index(drop=True))


def test_role_baseline_remains_valid_when_personal_is_short():
    frame=pd.DataFrame({"user":["B","C","A"],"day":pd.to_datetime(["2010-01-01","2010-01-01","2010-01-02"]),
                        "role":["R"]*3,"count":[1.,3.,10.]})
    out,audit=add_tier_deviations(frame,{"count":"deviation"},30,20,2,2)
    assert audit.iloc[-1].baseline_level=="ROLE"
    assert audit.iloc[-1].baseline_user_days==2
    assert np.isfinite(out.iloc[-1].deviation)
    assert out.iloc[:2].deviation.isna().all()


def test_revisit_missing_and_gap_over_thirty_days():
    frame=events_fixture().loc[lambda x:x.source.eq("http")].iloc[[0,0]].copy().reset_index(drop=True)
    frame.loc[1,"day"]=frame.loc[0,"day"]+pd.Timedelta(days=40)
    frame.loc[1,"timestamp"]=frame.loc[0,"timestamp"]+pd.Timedelta(days=40)
    frame.loc[1,"event_id"]="LATER"
    seq=build_sequence_fields_v2(frame)
    assert not json.loads(seq.iloc[0].attribute_mask)[17]
    assert json.loads(seq.iloc[1].attribute_mask)[17]
    assert seq.iloc[1].hostname_novelty_30d==1
    assert np.expm1(seq.iloc[1].hostname_revisit_gap_log1p)==pytest.approx(40*1440)


def test_seven_day_motif_excludes_day_minus_seven(monkeypatch):
    import itd.features.count_features_v2 as module
    frame=events_fixture().loc[lambda x:x.event_token.eq("LOGON")].iloc[:8].copy()
    monkeypatch.setattr(module,"daily_motifs",lambda g:{"device_then_file_count_30m":1.,"file_then_http_count_30m":1.,
                                                       "http_then_external_email_count_24h":0.,"foreign_logon_then_email_count_24h":0.})
    base=build_behaviour_base_v2(frame)
    assert base.iloc[-1].device_file_http_motif_count_7d==7


def test_time_distance_across_midnight():
    events=events_fixture().loc[lambda x:x.event_token.eq("LOGON")].iloc[:2].copy()
    events["timestamp"]=events.day+pd.to_timedelta([1430,10],unit="m")
    base=build_behaviour_base_v2(events)
    assert base.iloc[1].first_logon_time_deviation==20


def test_isolated_overlay_cli_and_resume(tmp_path,monkeypatch):
    """Exercise both CLIs on real CSV/Parquet I/O without touching CERT outputs."""
    import yaml
    root=Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root/"scripts"))
    import rebuild_context_features as rebuild
    import rebuild_email_canonical as email
    from itd.utils.config import load_config
    config=yaml.safe_load((root/"configs/base.yaml").read_text(encoding="utf-8"))
    config["data"]["chunk_rows"]=10
    config["data"]["user_buckets"]=1
    for name,value in {"raw":"raw","interim":"interim","processed_v2":"processed_v2"}.items():
        config["paths"][name]=str(tmp_path/value)
    config_dir=tmp_path/"configs"; config_dir.mkdir()
    path=config_dir/"base.yaml"; path.write_text(yaml.safe_dump(config),encoding="utf-8")
    raw=tmp_path/"raw"; (raw/"LDAP").mkdir(parents=True)
    pd.DataFrame({"user_id":["U1"],"email":["u1@org.com"],"role":["Engineer"]}).to_csv(raw/"LDAP/2009-12.csv",index=False)
    pd.DataFrame({"id":["E0","E1"],"date":["01/01/2010 10:00:00","01/02/2010 10:00:00"],
                  "user":["U1"]*2,"pc":["PC1"]*2,"to":["x@org.com"]*2,"cc":[""]*2,"bcc":[""]*2,
                  "from":["u1@org.com"]*2,"size":[100]*2,"attachments":[0,3]}).to_csv(raw/"email.csv",index=False)
    overlay=tmp_path/"interim_v3"
    args=["--config",str(path),"--output-root",str(overlay)]
    assert email.main(args)==0
    assert email.main(args+["--resume"])==0
    events=events_fixture().loc[lambda x:x.source.ne("email")].iloc[:12].copy()
    for source,part in events.groupby("source"):
        target=tmp_path/f"interim/canonical_events/source={source}/year_month=2010-01/user_bucket=000/part.parquet"
        target.parent.mkdir(parents=True,exist_ok=True); part.to_parquet(target,index=False)
    monkeypatch.setattr(rebuild,"ROOT",root)
    output=tmp_path/"processed_v3"
    args=["--config",str(path),"--email-interim",str(overlay),"--output-root",str(output),"--smoke","--max-users","1"]
    assert rebuild.main(args)==0
    assert rebuild.main(args+["--resume"])==0
    features=pd.read_parquet(output/"smoke/user_day_features/bucket-000.parquet").sort_values("day")
    assert features.iloc[0].f065==1 and features.iloc[0].f080==0
    assert features.iloc[1].f080==1
    manifest=json.loads((output/"smoke/manifests/spec003_manifest.json").read_text())
    assert manifest["partial"] and manifest["output_sha256"]
    cfg=load_config(path)
    before=rebuild._bucket_input_checksum(cfg,0,overlay)
    target=next(overlay.glob("canonical_events/**/*.parquet"))
    part=pd.read_parquet(target); part.loc[0,"attachment_count"]=8; part.to_parquet(target,index=False)
    assert rebuild._bucket_input_checksum(cfg,0,overlay)!=before
