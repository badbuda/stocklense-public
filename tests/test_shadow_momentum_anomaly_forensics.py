import csv
from datetime import date, timedelta
import hashlib
import io
import json
import zipfile
import pytest

from research import shadow_momentum_anomaly_forensics as a


def csv_bytes(rows):
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader();w.writerows(rows)
    return f.getvalue().encode()


def fixture(*, bad_close=False, broker=False, wrong_day=False, duplicate=False):
    days=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(330)]
    close=[100.0]*328+[102.0,107.0]
    mom=[close[i]/close[i-252]-1 for i in range(252,len(close))]
    pp=[{"date":d,"qqq_adjusted_close":c,"tqqq_adjusted_close":c} for d,c in zip(days,close)]
    rows=[{"asof_date":days[j],"close":close[j],"sma50":100,"sma200":100,
           "vol20":.3,"mom12":mom[j-252]} for j in range(252,len(days))]
    if bad_close:rows[-1]["close"]=999
    state=lambda i:{"asof_date":days[i],"features":{"close":close[i],"mom12":mom[i]}}
    signal={"latest":state(-1),"previous":state(-2),
            "mode":"SHADOW_ONLY_NO_BROKER_ACTIONS",
            "execution_plan":{"broker_actions_enabled":broker}}
    guard={"signal_date":days[-2] if wrong_day else days[-1],"status":"BLOCKED",
           "checks":{"paper_pipeline_ready":False}}
    health={"asof_date":days[-1],"status":"RED","problems":["FEATURE_ANOMALY_BLOCK"]}
    f=io.BytesIO()
    with zipfile.ZipFile(f,"w") as z:
        z.writestr(a.PRICE,csv_bytes(pp))
        z.writestr(a.REPLAY,csv_bytes(rows))
        z.writestr(a.SIGNAL,json.dumps(signal))
        z.writestr(a.GUARD,json.dumps(guard))
        z.writestr(a.HEALTH,json.dumps(health))
        if duplicate:z.writestr(a.SIGNAL,json.dumps(signal))
    raw=f.getvalue()
    return raw,hashlib.sha256(raw).hexdigest()


def test_reproduce_momentum_boundary_no_clear():
    r=a.audit(*fixture())
    assert r["momentum_change_pp"]==pytest.approx(5)
    assert r["relative_change"]==pytest.approx(2.5)
    assert r["numerator_effect_pp"]==pytest.approx(5)
    assert r["rolling_base_effect_pp"]==pytest.approx(0)
    assert r["reconstructed_guard"]["mom12"]["blocks"] is True
    assert r["anomaly_cleared"] is False and r["execution_authorized"] is False
    assert r["independent_vendor_verified"] is False


def test_archive_sha_drift():
    raw,_=fixture()
    with pytest.raises(ValueError,match="ARCHIVE_SHA_MISMATCH"):a.audit(raw,"a"*64)


@pytest.mark.parametrize("kwargs,reason",[
    ({"bad_close":True},"MOMENTUM_OR_PRICE_REPRODUCTION_FAILED"),
    ({"broker":True},"ARCHIVE_NOT_THE_BLOCKED_SIGNAL_RUN"),
    ({"wrong_day":True},"ARCHIVE_NOT_THE_BLOCKED_SIGNAL_RUN"),
    ({"duplicate":True},"DUPLICATE_ARCHIVE_NAMES"),
])
def test_fail_closed(kwargs,reason):
    with pytest.raises(ValueError,match=reason):a.audit(*fixture(**kwargs))
