import io
import json
import zipfile
import pytest
from infra.aws import sl13_recovery_package as p


def fixture(tmp,monkeypatch):
    frozen={"stocklens/paper.py":b"frozen-model"}
    monkeypatch.setattr(p.frozen,"PINNED_PUBLIC_MODULE_BLOBS",
                         {k:p.frozen.git_blob_sha(v) for k,v in frozen.items()})
    new={k:("reviewed "+k).encode() for k in p.OVERLAY}
    for k,v in {**frozen,**new}.items():
        f=tmp/k
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_bytes(v)
    (tmp/"ci_transfer_manifest.json").write_text(json.dumps(
        {"files":{k:p.frozen.git_blob_sha(v) for k,v in new.items()}}))
    files={**frozen,"vendor/data.bin":b"abc"*1000,
           "infra/aws/sl64_epoch5_lambda.py":b"old-entrypoint",
           "infra/aws/sl64_epoch5_prospective_runtime.py":b"old-runtime"}
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for k,v in files.items(): z.writestr(k,v)
    raw=stream.getvalue()
    cfg={"FunctionName":p.plan.OLD_FUNCTION,"State":"Active","LastUpdateStatus":"Successful",
         "Handler":"infra.aws.sl64_epoch5_lambda.handler","CodeSha256":p.b64sha(raw),
         "Environment":{"Variables":{"STOCKLENS_DATA_BUCKET":p.plan.BUCKET}}}
    return raw,cfg,files,new


def test_package_exact_unchanged_bytes_and_pinned_overlays(tmp_path,monkeypatch):
    raw,cfg,files,new=fixture(tmp_path,monkeypatch)
    pkg,report=p.build(raw,config=cfg,repo=tmp_path)
    with zipfile.ZipFile(io.BytesIO(pkg)) as z:
        assert z.read("stocklens/paper.py")==files["stocklens/paper.py"]
        assert z.read("vendor/data.bin")==files["vendor/data.bin"]
        assert all(z.read(k)==v for k,v in new.items())
        assert not set(z.namelist())&p.REMOVE
    assert report["aws_writes"] is False
    assert report["frozen_economics_unchanged"] is True
    assert p.build(raw,config=cfg,repo=tmp_path)[0]==pkg


def test_bad_package_sha_blocks(tmp_path,monkeypatch):
    raw,cfg,_,_=fixture(tmp_path,monkeypatch)
    cfg["CodeSha256"]="wrong"
    with pytest.raises(ValueError,match="BASE_PACKAGE_SHA_MISMATCH"):p.build(raw,config=cfg,repo=tmp_path)


def test_wrong_st_function_blocks(tmp_path,monkeypatch):
    raw,cfg,_,_=fixture(tmp_path,monkeypatch)
    cfg["FunctionName"]="prod"
    with pytest.raises(ValueError,match="BASE_PACKAGE_NOT_ACTIVE_ST_PAPER"):p.build(raw,config=cfg,repo=tmp_path)


def test_overlay_drift_blocks(tmp_path,monkeypatch):
    raw,cfg,_,_=fixture(tmp_path,monkeypatch)
    (tmp_path/p.OVERLAY[0]).write_text("unreviewed")
    with pytest.raises(ValueError,match="UNPINNED_OVERLAY"):p.build(raw,config=cfg,repo=tmp_path)


def test_frozen_drift_blocks(tmp_path,monkeypatch):
    raw,cfg,_,_=fixture(tmp_path,monkeypatch)
    (tmp_path/"stocklens/paper.py").write_text("changed")
    with pytest.raises(ValueError,match="FROZEN_ECONOMIC_DRIFT"):p.build(raw,config=cfg,repo=tmp_path)


def test_unsafe_member_blocks(tmp_path,monkeypatch):
    raw,cfg,_,_=fixture(tmp_path,monkeypatch)
    stream=io.BytesIO(raw)
    with zipfile.ZipFile(stream,"a") as z:z.writestr("../bad","x")
    raw=stream.getvalue()
    cfg["CodeSha256"]=p.b64sha(raw)
    with pytest.raises(ValueError,match="UNSAFE_OR_DUPLICATE_BASE_ZIP"):p.build(raw,config=cfg,repo=tmp_path)
