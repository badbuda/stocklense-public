"""Build a private local recovery ZIP from authenticated ST code; NO upload.

Overlay only the explicitly reviewed modules pinned in the CI manifest.
Frozen economic modules must already match exactly. Check every unaffected
member byte-for-byte and remove old executable Lambda entrypoints. The
caller owns local artifacts; never send the downloaded ZIP to GitHub.
"""
from __future__ import annotations
import base64
from copy import copy
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import zipfile

from infra.aws import sl13_recovery_release_plan as plan
from infra.aws import sl63_deployed_paper_source_parity as frozen

MAX_BYTES=100_000_000
MAX_RAW=250*1024*1024
OVERLAY=(
    "infra/aws/sl13_recovery_lambda.py",
    "infra/aws/sl13_recovery_segment.py",
    "infra/aws/sl13_recovery_market.py",
    "infra/aws/sl11_sl13_deployed_readonly.py",
    "infra/aws/sl64_epoch5_paper_economic_adapter.py",
    "infra/aws/sl64_epoch5_immutable_store.py",
    "infra/aws/sl64_epoch5_prospective_runtime.py",
    "infra/aws/epoch5_daily_audit.py",
    "infra/aws/epoch5_report.py",
    "infra/aws/epoch5_portal_reader.py",
    "market_calendar.py",
)
REMOVE={"infra/aws/independent_pipeline.py","infra/aws/independent_paper.py",
        "infra/aws/sl64_epoch5_lambda.py","infra/aws/sl64_epoch5_watchdog.py"}


def need(ok,reason):
    if not ok:raise ValueError(reason)


def b64sha(raw):
    return base64.b64encode(hashlib.sha256(raw).digest()).decode()


def build(raw,*,config,repo):
    need(config.get("FunctionName")==plan.OLD_FUNCTION
         and config.get("State")=="Active" and config.get("LastUpdateStatus")=="Successful"
         and config.get("Handler")=="infra.aws.sl64_epoch5_lambda.handler"
         and config.get("Environment",{}).get("Variables",{}).get("STOCKLENS_DATA_BUCKET")==plan.BUCKET,
         "BASE_PACKAGE_NOT_ACTIVE_ST_PAPER")
    need(0<len(raw)<=MAX_BYTES and b64sha(raw)==config.get("CodeSha256"),"BASE_PACKAGE_SHA_MISMATCH")
    manifest=json.loads((repo/"ci_transfer_manifest.json").read_text())["files"]
    new={}
    for path in OVERLAY:
        data=(repo/path).read_bytes()
        need(frozen.git_blob_sha(data)==manifest.get(path),"UNPINNED_OVERLAY:"+path)
        new[path]=data
    with zipfile.ZipFile(io.BytesIO(raw)) as old:
        infos=old.infolist()
        names=[x.filename for x in infos]
        need(len(names)==len(set(names)) and len(names)<100000
             and all(n and not n.startswith("/") and "\\" not in n and ".." not in PurePosixPath(n).parts for n in names),
             "UNSAFE_OR_DUPLICATE_BASE_ZIP")
        need(all(x.file_size>=0 for x in infos) and sum(x.file_size for x in infos)<=MAX_RAW,
             "BASE_PACKAGE_UNCOMPRESSED_LIMIT")
        need(old.testzip() is None,"BASE_PACKAGE_CRC")
        for path,sha in frozen.PINNED_PUBLIC_MODULE_BLOBS.items():
            need(path in names and frozen.git_blob_sha(old.read(path))==sha
                 and frozen.git_blob_sha((repo/path).read_bytes())==sha,"FROZEN_ECONOMIC_DRIFT:"+path)
        keep=[x for x in infos if x.filename not in new and x.filename not in REMOVE]
        need(sum(x.file_size for x in keep)+sum(map(len,new.values()))<=MAX_RAW,
             "RECOVERY_PACKAGE_UNCOMPRESSED_LIMIT")
        output=io.BytesIO()
        with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED) as z:
            for x in keep:z.writestr(copy(x),old.read(x.filename))
            for name,data in sorted(new.items()):
                z.writestr(zipfile.ZipInfo(name),data,compress_type=zipfile.ZIP_DEFLATED)
        pkg=output.getvalue()
        need(0<len(pkg)<=MAX_BYTES,"RECOVERY_PACKAGE_COMPRESSED_LIMIT")
        with zipfile.ZipFile(io.BytesIO(pkg)) as z:
            need(z.testzip() is None and set(z.namelist())=={x.filename for x in keep}|set(new),
                 "RECOVERY_PACKAGE_MEMBER_OR_CRC")
            need(all(z.read(x.filename)==old.read(x.filename) for x in keep),
                 "UNRELATED_BASE_MEMBER_CHANGED")
            need(all(z.read(k)==v for k,v in new.items()),"RECOVERY_OVERLAY_MISMATCH")
    return pkg,{"status":"RECOVERY_PACKAGE_LOCAL_INSPECT_PASS_NOT_DEPLOYED",
                "base_code_sha256_b64":b64sha(raw),"recovery_code_sha256_b64":b64sha(pkg),
                "recovery_sha256":hashlib.sha256(pkg).hexdigest(),
                "overlay_files":list(OVERLAY),"frozen_economics_unchanged":True,
                "aws_writes":False,"broker_orders":False}
