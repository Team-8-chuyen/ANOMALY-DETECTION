import json
import math

import pandas as pd
import pytest

from itd.features.extended_v4 import build_extensions, js_divergence


def fixture_events():
    rows = []
    for day in ("2020-01-01", "2020-01-02", "2020-01-03"):
        for j,(minute, token, source) in enumerate([(0,"DEVICE_CONNECT","device"),(2,"FILE","file"),
                (3,"FILE","file"),(4,"DEVICE_DISCONNECT","device"),(6,"FILE","file"),(8,"HTTP","http"),(10,"EMAIL","email")]):
            rows.append(dict(user="u", day=day, timestamp=pd.Timestamp(day)+pd.Timedelta(hours=9,minutes=minute),
                event_id=day+str(j), event_token=token, source=source, pc="p", url_hostname="a.test" if source=="http" else "",
                file_extension="txt" if source=="file" else "", recipient_hashes="r1;r2" if source=="email" else ""))
    return pd.DataFrame(rows)


def test_js_known_values():
    assert js_divergence({"a":2},{"a":10}) == (0.,True)
    assert js_divergence({"a":1},{"b":1})[0] == pytest.approx(math.log(2))
    assert js_divergence({}, {"a":1}) == (0.,False)


def test_masks_run_alignment_and_usb_state():
    daily, seq = build_extensions(fixture_events())
    assert len(daily)==3 and len(seq)==18
    assert not daily.iloc[0][[f"m{i}" for i in range(101,106)]].any()
    first = seq[seq.day.eq(pd.Timestamp("2020-01-01"))]
    # Connect is at index 0; FILE run at index 1 starts two minutes later.
    assert first.iloc[1]["_values"][3] == pytest.approx(math.log1p(2))
    assert first.iloc[1]._masks[3]
    assert not first.iloc[3]._masks[3]  # FILE after disconnect
    assert all(not x[0] for x in first._masks)
    assert daily.iloc[1].f101 == 0


def test_future_and_other_user_do_not_change_past():
    original = fixture_events()
    daily, seq = build_extensions(original)
    changed = original.copy()
    changed.loc[changed.day.eq("2020-01-03"),"pc"]="future-pc"
    extra = original.copy(); extra["user"]="another"; extra["url_hostname"]="different"
    after_d, after_s = build_extensions(pd.concat([changed,extra],ignore_index=True))
    cutoff=pd.Timestamp("2020-01-03")
    pd.testing.assert_frame_equal(daily[daily.day<cutoff].reset_index(drop=True),after_d[(after_d.user=="u")&(after_d.day<cutoff)].reset_index(drop=True))
    pd.testing.assert_frame_equal(seq[seq.day<cutoff].reset_index(drop=True),after_s[(after_s.user=="u")&(after_s.day<cutoff)].reset_index(drop=True))


def test_day_d_never_updates_its_own_baseline_and_window_expires():
    events=fixture_events()
    # Replace every historical day by one older than the rolling window.
    events.loc[events.day.eq("2020-01-03"),"day"]="2020-03-03"
    select=events.day.eq("2020-03-03")
    events.loc[select,"timestamp"] += pd.Timedelta(days=60)
    daily, seq=build_extensions(events)
    assert not daily.iloc[-1][[f"m{i}" for i in range(101,106)]].any()
    assert all(not m[4] for m in seq.loc[seq.day.eq(pd.Timestamp("2020-03-03")),"_masks"])
