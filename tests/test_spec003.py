from __future__ import annotations

import numpy as np
import pandas as pd

from itd.features.contexts import add_past_only_pc_context
from itd.features.count_features_v2 import FEATURE_NAMES_V2, build_behaviour_base_v2, finalize_behaviour_v2
from itd.features.entity_history import add_past_entity_stats, stable_bucket
from itd.features.sequence_tokens_v2 import SEQUENCE_FIELDS_V2, build_sequence_fields_v2
from itd.training.loaders import _add_day_boundaries, _context_samples
from itd.utils.config import RepresentationV2Config


def events_fixture() -> pd.DataFrame:
    rows=[]
    for offset in range(24):
        day=pd.Timestamp("2010-01-01")+pd.Timedelta(days=offset)
        rows.extend([
            (f"L{offset}",day+pd.Timedelta(hours=8),"U1","PC1","logon","LOGON"),
            (f"H{offset}",day+pd.Timedelta(hours=9),"U1","PC1","http","HTTP"),
            (f"E{offset}",day+pd.Timedelta(hours=10),"U1","PC1","email","EMAIL"),
            (f"O{offset}",day+pd.Timedelta(hours=17),"U1","PC1","logon","LOGOFF"),
        ])
    frame=pd.DataFrame(rows,columns=["event_id","timestamp","user","pc","source","event_token"])
    frame["day"]=frame.timestamp.dt.normalize(); frame["calendar_context"]="WORK_HOUR"
    frame["url_hash"]=np.where(frame.source.eq("http"),"url",""); frame["url_hostname"]=np.where(frame.source.eq("http"),"example.com",""); frame["url_path_hash"]="path"
    frame["file_extension"]=""; frame["filename_hash"]=""; frame["filename_length"]=0; frame["multi_dot"]=False
    frame["recipient_hashes"]=np.where(frame.source.eq("email"),"r1",""); frame["external_hashes"]=np.where(frame.source.eq("email"),"r1","")
    for column in ("recipient_count","external_count","to_count","cc_count","bcc_count","attachment_count","email_size"):
        frame[column]=np.where(frame.source.eq("email"),1,0)
    frame["sender_context"]="INTERNAL"; frame["url_scheme"]="http"; frame["url_query_keys"]=""; frame["hostname_length"]=11; frame["url_length"]=20; frame["path_depth"]=1; frame["query_present"]=False; frame["https"]=False
    return add_past_only_pc_context(frame,30,1)


def test_v2_registries_are_locked_and_unique():
    assert len(FEATURE_NAMES_V2)==len(set(FEATURE_NAMES_V2))==100
    assert len(SEQUENCE_FIELDS_V2)==len(set(SEQUENCE_FIELDS_V2))==24


def test_entity_hash_is_deterministic_namespaced_and_past_only():
    assert stable_bucket("example.com","host")==stable_bucket("example.com","host")
    assert stable_bucket("example.com","host")!=stable_bucket("example.com","pc")
    frame=events_fixture().loc[lambda value:value.source.eq("http")].copy()
    before=add_past_entity_stats(frame,"url_hostname","hostname")
    assert before.iloc[0].hostname_novelty_30d==1
    assert before.iloc[-1].hostname_novelty_30d==0
    future=frame.iloc[[0]].copy(); future["timestamp"]=pd.Timestamp("2011-01-01"); future["day"]=future.timestamp.dt.normalize(); future["event_id"]="FUTURE"
    after=add_past_entity_stats(pd.concat([frame,future],ignore_index=True),"url_hostname","hostname")
    pd.testing.assert_series_equal(before.hostname_novelty_30d.reset_index(drop=True),after.iloc[:len(before)].hostname_novelty_30d.reset_index(drop=True))


def test_v2_builders_have_expected_shapes_and_personal_fallback():
    events=events_fixture(); base=build_behaviour_base_v2(events)
    roles=pd.Series("Engineer",index=base.index)
    cfg=RepresentationV2Config(30,7,7,2048,20,5,100)
    features,audit=finalize_behaviour_v2(base,roles,cfg)
    assert features.filter(regex=r"^f\d{3}$").shape[1]==100
    assert features.filter(regex=r"^m\d{3}$").shape[1]==100
    assert audit.iloc[-1].baseline_level=="PERSONAL"
    sequence=build_sequence_fields_v2(events)
    assert all(column in sequence for column in SEQUENCE_FIELDS_V2)
    assert float(sequence.loc[sequence.event_token.eq("HTTP"),"hostname_bucket_id"].iloc[0])>0


def test_seven_day_context_scores_each_target_once():
    rows=[]
    for offset in range(8):
        day=pd.Timestamp("2010-01-01")+pd.Timedelta(days=offset)
        for event_index in range(3):
            rows.append({"user":"U1","day":day,"event_index":event_index,"event_token":"HTTP","split":"train","x":float(event_index),"attribute_mask":"[]"})
    frame=_add_day_boundaries(pd.DataFrame(rows))
    frame.index=np.arange(len(frame))
    samples=_context_samples(frame,16,7)["train"][0]
    target_counts={index:0 for index in frame.index}
    for indices,flags in samples:
        for index,flag in zip(indices,flags):
            if flag: target_counts[int(index)]+=1
    assert set(target_counts.values())=={1}
    assert all(len(indices)<=16 for indices,_ in samples)

