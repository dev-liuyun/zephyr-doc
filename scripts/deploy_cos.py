#!/usr/bin/env python3
"""
Incremental sync of dist/ to Tencent Cloud COS (origin for EdgeOne)
and optional EdgeOne cache purge for root redirect & versions.json.

Required environment variables:
  COS_SECRET_ID
  COS_SECRET_KEY
  COS_REGION        e.g. ap-shanghai / ap-guangzhou
  COS_BUCKET        e.g. zephyr-docs-zh-1250000000

Optional environment variables:
  EDGEONE_ZONE_ID   e.g. zone-xxxxxxxx (if set, purges / and /versions.json)
  SITE_URL          default https://zephyr.lyiot.cn
"""

import argparse
import concurrent.futures
import hashlib
import mimetypes
import os
import sys
from pathlib import Path

from qcloud_cos import CosConfig, CosS3Client


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def guess_headers(rel_key: str) -> tuple[str, str]:
    ctype, _ = mimetypes.guess_type(rel_key)
    if not ctype:
        if rel_key.endswith(".pagefind") or rel_key.endswith(".pf_fragment") or rel_key.endswith(".pf_index") or rel_key.endswith(".pf_meta"):
            ctype = "application/octet-stream"
        elif rel_key.endswith(".wasm"):
            ctype = "application/wasm"
        else:
            ctype = "application/octet-stream"
    if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "image/svg+xml"):
        ctype = f"{ctype}; charset=utf-8"

    if rel_key in ("index.html", "versions.json"):
        cache_ctrl = "public, max-age=300"
    elif any(seg in rel_key for seg in ("/_static/", "/_images/", "/_pagefind/")):
        cache_ctrl = "public, max-age=2592000, immutable"
    else:
        cache_ctrl = "public, max-age=3600"
    return ctype, cache_ctrl


def list_remote_etags(client: CosS3Client, bucket: str, prefix: str) -> dict[str, str]:
    etags: dict[str, str] = {}
    marker = ""
    while True:
        resp = client.list_objects(Bucket=bucket, Prefix=prefix, Marker=marker, MaxKeys=1000)
        for item in resp.get("Contents", []) or []:
            key = item["Key"]
            etag = (item.get("ETag") or "").strip('"').lower()
            etags[key] = etag
        if resp.get("IsTruncated") == "true":
            marker = resp.get("NextMarker") or resp["Contents"][-1]["Key"]
        else:
            break
    return etags


def purge_edgeone(secret_id: str, secret_key: str, zone_id: str, urls: list[str]) -> None:
    try:
        from tencentcloud.common import credential
        from tencentcloud.teo.v20220901 import models, teo_client
    except ImportError:
        print("INFO: tencentcloud-sdk-python-teo not installed; skipping EdgeOne purge.", flush=True)
        return

    cred = credential.Credential(secret_id, secret_key)
    client = teo_client.TeoClient(cred, "")
    req = models.CreatePurgeTaskRequest()
    req.ZoneId = zone_id
    req.Type = "purge_url"
    req.Targets = urls
    resp = client.CreatePurgeTask(req)
    print(f"EdgeOne purge submitted: JobId={resp.JobId} urls={urls}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist-dir", default="dist", help="Local built site root")
    parser.add_argument("--version", default=None, help="Sync only /<version>/ plus root files")
    parser.add_argument("--workers", type=int, default=16, help="Concurrent upload threads")
    parser.add_argument("--dry-run", action="store_true", help="Show upload plan without uploading")
    args = parser.parse_args()

    secret_id = os.environ["COS_SECRET_ID"]
    secret_key = os.environ["COS_SECRET_KEY"]
    region = os.environ["COS_REGION"]
    bucket = os.environ["COS_BUCKET"]
    edgeone_zone_id = os.environ.get("EDGEONE_ZONE_ID", "").strip()
    site_url = os.environ.get("SITE_URL", "https://zephyr.lyiot.cn").rstrip("/")

    dist_dir = Path(args.dist_dir).resolve()
    if not dist_dir.exists():
        raise RuntimeError(f"dist directory does not exist: {dist_dir}")

    config = CosConfig(Region=region, SecretId=secret_id, SecretKey=secret_key, Scheme="https")
    client = CosS3Client(config)

    # Collect target files
    local_files: list[tuple[str, Path]] = []
    if args.version:
        for root_name in ("index.html", "versions.json"):
            p = dist_dir / root_name
            if p.is_file():
                local_files.append((root_name, p))
        ver_dir = dist_dir / args.version
        for p in sorted(ver_dir.rglob("*")):
            if p.is_file():
                local_files.append((p.relative_to(dist_dir).as_posix(), p))
        remote_etags = list_remote_etags(client, bucket, f"{args.version}/")
        for root_name in ("index.html", "versions.json"):
            remote_etags.update(list_remote_etags(client, bucket, root_name))
    else:
        for p in sorted(dist_dir.rglob("*")):
            if p.is_file():
                local_files.append((p.relative_to(dist_dir).as_posix(), p))
        remote_etags = list_remote_etags(client, bucket, "")

    to_upload: list[tuple[str, Path]] = []
    unchanged = 0
    for key, path in local_files:
        local_md5 = md5_file(path)
        if remote_etags.get(key) == local_md5:
            unchanged += 1
        else:
            to_upload.append((key, path))

    print(
        f"COS sync plan: total={len(local_files)} | upload={len(to_upload)} | unchanged={unchanged}",
        flush=True,
    )
    if args.dry_run or not to_upload:
        return

    def upload_one(item: tuple[str, Path]) -> str:
        key, path = item
        ctype, cache_ctrl = guess_headers(key)
        with path.open("rb") as fp:
            client.put_object(
                Bucket=bucket,
                Key=key,
                Body=fp,
                ContentType=ctype,
                CacheControl=cache_ctrl,
            )
        return key

    uploaded = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        for _ in pool.map(upload_one, to_upload):
            uploaded += 1
            if uploaded % 200 == 0 or uploaded == len(to_upload):
                print(f"Uploaded {uploaded}/{len(to_upload)} files...", flush=True)

    if edgeone_zone_id:
        purge_urls = [f"{site_url}/", f"{site_url}/index.html", f"{site_url}/versions.json"]
        if args.version:
            purge_urls.append(f"{site_url}/{args.version}/")
        purge_edgeone(secret_id, secret_key, edgeone_zone_id, purge_urls)


if __name__ == "__main__":
    try:
        main()
    except KeyError as exc:
        print(f"Missing required environment variable: {exc}", file=sys.stderr)
        sys.exit(1)
