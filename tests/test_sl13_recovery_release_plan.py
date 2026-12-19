from datetime import datetime, timezone
from types import SimpleNamespace
import json
import pytest

from infra.aws import sl13_recovery_release_plan as r

RESUME="2026-12-18"
NOW=datetime(2026,12,17,16,tzinfo=timezone.utc)
ARTIFACT="deployment/recovery/"+"a"*64+".zip"
BASE={"Runtime":"python3.12","Architectures":["x86_64"]}


def test_dark_template_never_has_schedule_route_or_data_write():
    t=r.template(RESUME,artifact_key=ARTIFACT,artifact_version="version-1",original=BASE)
    assert len(t["Resources"])==6
    assert {v["Type"] for v in t["Resources"].values()}=={
        "AWS::IAM::Role","AWS::Logs::LogGroup","AWS::Lambda::Function"}
    for role in ("Writer","Reader"):
        p=t["Resources"][role+"Function"]["Properties"]
        assert p["Code"]["S3ObjectVersion"]=="version-1"
        assert p["Environment"]["Variables"]["STOCKLENS_RECOVERY_WRITER_ENABLED"]=="FALSE"
        assert p["ReservedConcurrentExecutions"]==1
        st=t["Resources"][role+"Role"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
        assert not any(x["Effect"]=="Allow" and "s3:PutObject" in x["Action"] for x in st)
        assert any(x["Effect"]=="Deny" and x["Action"]=="s3:PutObject" and x["Resource"]=="*" for x in st)


def test_active_policy_only_conditional_puts_in_one_segment():
    st=r.policy(RESUME,writer=True,active=True)["Statement"]
    allowed=[x for x in st if x["Effect"]=="Allow" and "s3:PutObject" in x["Action"]]
    assert len(allowed)==1
    root="arn:aws:s3:::"+r.BUCKET+"/"+r.seg.prefix(RESUME)
    assert allowed[0]["Resource"]==[root+"sessions/*",root+"continuity/*"]
    assert allowed[0]["Condition"]=={"StringEquals":{"s3:if-none-match":"*"}}
    assert any(x.get("NotResource")==allowed[0]["Resource"] and x["Effect"]=="Deny" for x in st)
    with pytest.raises(ValueError,match="READ_ROLE_CANNOT_WRITE"):
        r.policy(RESUME,writer=False,active=True)


@pytest.mark.parametrize("key,version,original",[
    ("deployment/recovery/latest.zip","v1",BASE),
    (ARTIFACT,"null",BASE),
    (ARTIFACT,"v1",{"Runtime":"nodejs22.x","Architectures":["x86_64"]}),
    (ARTIFACT,"v1",{**BASE,"Layers":[{"Arn":"unreviewed"}]}),
])
def test_unpinned_or_unsupported_package_rejected(key,version,original):
    with pytest.raises(ValueError):
        r.template(RESUME,artifact_key=key,artifact_version=version,original=original)


def clients(*,account=r.ACCOUNT,writer_state="ENABLED",target=None):
    base="arn:aws:lambda:"+r.REGION+":"+r.ACCOUNT+":function:"
    return {
        "sts":SimpleNamespace(get_caller_identity=lambda:{"Account":account}),
        "s3":SimpleNamespace(get_bucket_versioning=lambda **kw:{"Status":"Enabled"}),
        "lambda":SimpleNamespace(get_function_configuration=lambda **kw:{
            "FunctionName":r.OLD_FUNCTION,"State":"Active",
            "LastUpdateStatus":"Successful","CodeSha256":"fixture"}),
        "events":SimpleNamespace(
            describe_rule=lambda Name:{"State":writer_state if Name==r.OLD_RULE else "ENABLED"},
            list_targets_by_rule=lambda Rule:{"Targets":[{"Arn":
                (target or base+r.OLD_FUNCTION) if Rule==r.OLD_RULE else base+"stocklens-st-watchdog"}]}),
    }


def test_readonly_topology_never_approves_activation():
    out=r.inspect(clients(),resume=RESUME,now=NOW)
    assert out["old_writer_disabled"] is False
    assert out["aws_writes"] is False and out["activation_authorized"] is False
    assert r.inspect(clients(writer_state="DISABLED"),resume=RESUME,now=NOW)["old_writer_disabled"] is True


@pytest.mark.parametrize("args,reason",[
    ({"account":"other"},"WRONG_AWS_ACCOUNT"),
    ({"target":"arn:aws:lambda:eu-central-1:other:function:prod"},"NON_ST_RULE_TARGET"),
    ({"target":"arn:aws:lambda:"+r.REGION+":"+r.ACCOUNT+":function:stocklens-st-other"},"ORIGINAL_WRITER_TARGET_DRIFT"),
])
def test_wrong_topology_rejected(args,reason):
    with pytest.raises(ValueError,match=reason):
        r.inspect(clients(**args),resume=RESUME,now=NOW)


def test_expired_resume_rejected():
    with pytest.raises(ValueError,match="RESUME_WINDOW_ALREADY_CLOSED"):
        r.inspect(clients(),resume=RESUME,now=datetime(2026,12,18,14,30,tzinfo=timezone.utc))
