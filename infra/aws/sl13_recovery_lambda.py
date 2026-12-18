"""Opt-in isolated ST recovery entrypoints; NOT deployed or scheduled.

The writer's IAM must permit PutObject only under the pinned recovery segment
sessions/continuity paths, never approval, original ledger, or signals.
The existing original writer must be disabled by a separate approved release.
No arbitrary date, event-supplied S3 bucket, broker, or PROD path is accepted.
"""
from datetime import datetime, timezone
import os

import exchange_calendars as xcals

from infra.aws import sl13_recovery_segment as segment
from infra.aws.sl13_recovery_market import strict_fetch

WRITE_MODE="STAGING_RECOVERY_SEGMENT_EOD"
READ_MODE="STAGING_RECOVERY_SEGMENT_AUDIT"


def config():
    if os.getenv("STOCKLENS_DATA_BUCKET")!=segment.proof.BUCKET:
        raise RuntimeError("RECOVERY_NOT_ST_BUCKET")
    resume=os.environ["STOCKLENS_RECOVERY_RESUME_SESSION"]
    segment.prefix(resume)
    return resume


def due_session(now,resume):
    cal=xcals.get_calendar("XNYS")
    slot=now.replace(hour=22,minute=0,second=0,microsecond=0)
    if slot>now:
        from datetime import timedelta
        slot-=timedelta(days=1)
    days=cal.sessions_in_range(resume,max(resume,slot.date().isoformat()))
    eligible=[d.date().isoformat() for d in days if cal.session_close(d).to_pydatetime()<slot]
    if not eligible:
        return None
    return eligible[-1]


def writer(event,context):
    if event!={"mode":WRITE_MODE}:
        raise RuntimeError("RECOVERY_WRITER_UNKNOWN_EVENT")
    resume=config()
    if os.getenv("STOCKLENS_RECOVERY_WRITER_ENABLED")!="TRUE":
        raise RuntimeError("RECOVERY_WRITER_DISABLED")
    import boto3
    now=datetime.now(timezone.utc)
    return segment.run_current(boto3.client("s3",region_name=segment.proof.REGION),
        resume=resume,now=now,market_fetch=strict_fetch)


def audit(event,context):
    if event!={"mode":READ_MODE}:
        raise RuntimeError("RECOVERY_AUDIT_UNKNOWN_EVENT")
    resume=config()
    now=datetime.now(timezone.utc)
    due=due_session(now,resume)
    if due is None:
        return {"status":"RECOVERY_NOT_YET_DUE","current_nav_usd":None,
                "continuous_paper_performance_verified":False,"broker_orders":False}
    import boto3
    return segment.summarize(boto3.client("s3",region_name=segment.proof.REGION),
        resume=resume,due_session=due,now=now)


def private_portal(event,context):
    import json
    def reply(code,body):
        return {"statusCode":code,"headers":{"content-type":"application/json",
                "cache-control":"no-store"},"body":json.dumps(body,allow_nan=False)}
    claims=event.get("requestContext",{}).get("authorizer",{}).get("jwt",{}).get("claims") or {}
    if event.get("routeKey")!="GET /v1/staging-recovery-segment" or not claims.get("sub"):
        return reply(403,{"error":"JWT_REQUIRED"})
    try:
        return reply(200,audit({"mode":READ_MODE},context))
    except Exception:
        # Never leak private bucket identifiers, exception bodies or stale NAV.
        return reply(503,{"status":"RECOVERY_SEGMENT_UNAVAILABLE","current_nav_usd":None,
                          "continuous_paper_performance_verified":False,"broker_orders":False})
