"""Read-only ST recovery release planning; no AWS mutations.

Build a DARK CloudFormation template (no S3 writes, no schedules, no
API routes). Active policy is produced for review only, never installed.
The operator must separately qualify market evidence and authorize a
future segment. Existing Signal and Paper Lambda configurations unchanged.
"""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import json
import re

from infra.aws import sl13_recovery_segment as seg

REGION = seg.proof.REGION
BUCKET = seg.proof.BUCKET
ACCOUNT = seg.proof.ACCOUNT
OLD_FUNCTION = "stocklens-st-epoch5-paper-dark"
OLD_RULE = "stocklens-st-epoch5-paper-eod"
OLD_WATCHDOG = "stocklens-st-epoch5-watchdog-eod"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def names(resume):
    seg.prefix(resume)
    stem = "stocklens-st-recovery-" + resume.replace("-", "")
    return {"writer":stem+"-paper", "reader":stem+"-audit", "stack":stem}


def policy(resume, *, writer, active=False):
    need(type(writer) is bool and type(active) is bool and (writer or not active),
         "READ_ROLE_CANNOT_WRITE")
    root="arn:aws:s3:::"+BUCKET
    base=seg.proof.PREFIX
    recovery=seg.prefix(resume)
    read_keys=[base+"sessions/*",base+"continuity/*","signals/*",
               recovery+"approval.json",recovery+"sessions/*",recovery+"continuity/*"]
    out=[
        {"Effect":"Allow","Action":["s3:GetObject","s3:GetObjectVersion"],
         "Resource":[root+"/"+x for x in read_keys]},
        {"Effect":"Allow","Action":["s3:ListBucketVersions"],"Resource":root,
         "Condition":{"StringLike":{"s3:prefix":read_keys}}},
    ]
    if active:
        out.append({"Effect":"Allow","Action":["s3:PutObject"],
                    "Resource":[root+"/"+recovery+"sessions/*",root+"/"+recovery+"continuity/*"],
                    "Condition":{"StringEquals":{"s3:if-none-match":"*"}}})
    # Explicitly deny destructive APIs, all writes outside this exact segment,
    # and every write on dark/read-only roles even if another policy is added.
    out.append({"Effect":"Deny","Action":["s3:DeleteObject","s3:DeleteObjectVersion"],
                "Resource":"*"})
    if active:
        out.append({"Effect":"Deny","Action":"s3:PutObject",
                    "NotResource":[root+"/"+recovery+"sessions/*",root+"/"+recovery+"continuity/*"]})
        out.append({"Effect":"Deny","Action":"s3:PutObject","Resource":"*",
                    "Condition":{"StringNotEquals":{"s3:if-none-match":"*"}}})
    else:
        out.append({"Effect":"Deny","Action":"s3:PutObject","Resource":"*"})
    name=names(resume)["writer" if writer else "reader"]
    out.append({"Effect":"Allow","Action":["logs:CreateLogStream","logs:PutLogEvents"],
                "Resource":"arn:aws:logs:"+REGION+":"+ACCOUNT+":log-group:/aws/lambda/"+name+":*"})
    return {"Version":"2012-10-17","Statement":out}


def template(resume, *, artifact_key, artifact_version, original):
    n=names(resume)
    need(re.fullmatch(r"deployment/recovery/[0-9a-f]{64}\.zip",artifact_key) is not None
         and seg.version(artifact_version),"UNPINNED_RECOVERY_ARTIFACT")
    need(original.get("Runtime") in ("python3.12","python3.13")
         and original.get("Architectures") in (["x86_64"],["arm64"]),
         "BASE_RUNTIME_OR_ARCH_UNSUPPORTED")
    need(not original.get("Layers"),"BASE_LAYERS_REQUIRE_EXPLICIT_PACKAGE_REVIEW")
    resources={}
    for role,handler in (("Writer","writer"),("Reader","private_portal")):
        is_writer=role=="Writer"
        name=n["writer" if is_writer else "reader"]
        resources[role+"Role"]={"Type":"AWS::IAM::Role","Properties":{
            "AssumeRolePolicyDocument":{"Version":"2012-10-17","Statement":[{
                "Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},
                "Action":"sts:AssumeRole"}]},
            "Policies":[{"PolicyName":"RecoveryDarkOnly","PolicyDocument":
                         policy(resume,writer=is_writer)}]}}
        resources[role+"Logs"]={"Type":"AWS::Logs::LogGroup","Properties":{
            "LogGroupName":"/aws/lambda/"+name,"RetentionInDays":14}}
        resources[role+"Function"]={"Type":"AWS::Lambda::Function",
            "DependsOn":[role+"Role",role+"Logs"],"Properties":{
                "FunctionName":name,"Runtime":original["Runtime"],
                "Architectures":original["Architectures"],
                "Handler":"infra.aws.sl13_recovery_lambda."+handler,
                "Role":{"Fn::GetAtt":[role+"Role","Arn"]},
                "Code":{"S3Bucket":BUCKET,"S3Key":artifact_key,
                        "S3ObjectVersion":artifact_version},
                "MemorySize":1024,"Timeout":120,"ReservedConcurrentExecutions":1,
                "Environment":{"Variables":{"STOCKLENS_DATA_BUCKET":BUCKET,
                    "STOCKLENS_ST_FIRST_SESSION":"2026-11-24",
                    "STOCKLENS_RECOVERY_RESUME_SESSION":resume,
                    "STOCKLENS_RECOVERY_WRITER_ENABLED":"FALSE"}}}}
    return {"AWSTemplateFormatVersion":"2010-09-09",
            "Description":"DARK isolated ST recovery; no S3 writes or scheduling",
            "Resources":resources}


def inspect(clients,*,resume,now):
    n=names(resume)
    cal=seg.xcals.get_calendar("XNYS")
    need(now.tzinfo is not None and now<cal.session_open(resume).to_pydatetime(),
         "RESUME_WINDOW_ALREADY_CLOSED")
    need(clients["sts"].get_caller_identity()["Account"]==ACCOUNT,"WRONG_AWS_ACCOUNT")
    need(clients["s3"].get_bucket_versioning(Bucket=BUCKET).get("Status")=="Enabled",
         "ST_BUCKET_VERSIONING_REQUIRED")
    old=clients["lambda"].get_function_configuration(FunctionName=OLD_FUNCTION)
    need(old.get("FunctionName")==OLD_FUNCTION and old.get("State")=="Active"
         and old.get("LastUpdateStatus")=="Successful","ORIGINAL_FUNCTION_NOT_STABLE")
    states={}
    for rule in (OLD_RULE,OLD_WATCHDOG):
        r=clients["events"].describe_rule(Name=rule)
        targets=clients["events"].list_targets_by_rule(Rule=rule)
        need(not targets.get("NextToken") and len(targets["Targets"])==1,
             "ORIGINAL_RULE_TARGET_AMBIGUOUS")
        target=targets["Targets"][0]["Arn"]
        need(target.startswith("arn:aws:lambda:"+REGION+":"+ACCOUNT+":function:stocklens-st-"),
             "NON_ST_RULE_TARGET")
        if rule==OLD_RULE:
            need(target=="arn:aws:lambda:"+REGION+":"+ACCOUNT+":function:"+OLD_FUNCTION,
                 "ORIGINAL_WRITER_TARGET_DRIFT")
        states[rule]={"state":r["State"],"target":target}
    return {"status":"RECOVERY_RELEASE_TOPOLOGY_READONLY",
            "resume_session":resume,"new_names":n,
            "original_rules":states,"original_code_sha256":old["CodeSha256"],
            "old_writer_disabled":states[OLD_RULE]["state"]=="DISABLED",
            "activation_authorized":False,"aws_writes":False,"broker_orders":False,
            "blocking_requirements":["QUALIFIED_RAW_SOURCE_AND_ACTION_REVIEW",
                "PINNED_PREOPEN_OPERATOR_APPROVAL","VERIFIED_PACKAGE_AND_DARK_SMOKE",
                "OLD_WRITER_DISABLED_AND_INFLIGHT_DRAINED",
                "SEPARATE_ACTIVE_IAM_REVIEW_AND_GAP_AWARE_ALARMS",
                "AUTHENTICATED_ROUTE_AND_DASHBOARD_ACCEPTANCE"]}


if __name__=="__main__":
    import argparse
    import boto3
    p=argparse.ArgumentParser()
    p.add_argument("--resume",required=True)
    args=p.parse_args()
    aws=boto3.Session(region_name=REGION)
    print(json.dumps(inspect({k:aws.client(k) for k in ("sts","s3","lambda","events")},
        resume=args.resume,now=datetime.now(timezone.utc)),sort_keys=True))
