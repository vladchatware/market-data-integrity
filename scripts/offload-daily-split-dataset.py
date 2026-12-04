#!/usr/bin/env python3
"""Gated offload of a monthly exchange archive to a PUBLIC Kaggle dataset as daily splits.

Proven 2026-10/11 on 9 BTCUSDT bookTicker months (2023-05..2024-02): 28-31 members per
dataset, 9-68 GB decompressed, every member MD5-verified against GCS before locals die.

Why this shape (measured, see references/kaggle-offsite-verification-and-space.md):
  * single decompressed members of 68-89 GB NEVER materialize; 59.4 GB is fine
  * dataset totals 9-112 GB materialize; 130-157 GB did not
  * a create that prints "being created" + URL and exits 0 proves nothing: poll
    `datasets status` until `ready` (observed 6-20 min; plan for an hour)

Gate order is the whole point. Do not reorder:
  free-space floor -> split -> create -> wait ready -> verify EVERY member -> delete locals

A failure at any gate halts with the work dir intact. Nothing is deleted on a partial verdict.

Requires a module exposing `create_range_zips(source_zip, start_day, days, out_dir)`
(see daily_shard.py in the Kaggle working dir) returning per-day dicts with
day_utc / rows / csv_bytes / payload_bytes / content_sha256 / path.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

KAGGLE = str(Path.home() / '.hermes/venvs/loop/bin/kaggle')
MIN_FREE_GB = 10.0


def log(path, msg):
    line = f'{time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())} {msg}'
    print(line, flush=True)
    with Path(path).open('a') as f:
        f.write(line + '\n')


def free_gb(mount='/System/Volumes/Data'):
    out = subprocess.check_output(['df', '-g', mount], text=True)
    return float(out.splitlines()[1].split()[3])


def kaggle(*args, timeout=14400):
    return subprocess.run([KAGGLE, *args], capture_output=True, text=True, timeout=timeout)


def wait_ready(ref, logp, max_wait=5400, step=180):
    waited = 0
    while waited <= max_wait:
        r = kaggle('datasets', 'status', ref, timeout=180)
        if 'ready' in (r.stdout + r.stderr):
            return True, waited
        waited += step
        time.sleep(step)
    return False, waited


def verify_members(ref, work, built, logp):
    """Remote length + GCS MD5 of every member against the local daily split."""
    from kaggle.api.kaggle_api_extended import ApiDownloadDatasetRequest, KaggleApi
    api = KaggleApi()
    api.authenticate()
    owner, slug = ref.split('/')
    ok = bad = 0
    for zp in sorted(Path(work).glob('*.zip')):
        day = zp.stem.replace('BTCUSDT-bookTicker-', '')
        inner = f'BTCUSDT-bookTicker-{day}'
        req = ApiDownloadDatasetRequest()
        req.owner_slug, req.dataset_slug = owner, slug
        req.file_name = f'{inner}/{inner}.csv'      # Kaggle decompresses into a per-zip dir
        try:
            with api.build_kaggle_client() as c:
                r = c.datasets.dataset_api_client.download_dataset(req)
                try:
                    rlen = int(r.headers.get('Content-Length', '-1'))
                    rmd5 = next((p.split('=', 1)[1] for p in r.headers.get('x-goog-hash', '').split(',')
                                 if p.strip().startswith('md5=')), None)
                finally:
                    r.close()
        except Exception as e:
            log(logp, f'  {day} REMOTE_ERR {type(e).__name__} {str(e)[:60]}')
            bad += 1
            continue
        md5 = hashlib.md5()
        n = 0
        with zipfile.ZipFile(zp) as z, z.open(z.namelist()[0]) as f:
            while chunk := f.read(1 << 22):
                md5.update(chunk)
                n += len(chunk)
        good = rlen == n == built[day]['csv_bytes'] and \
            rmd5 == base64.b64encode(md5.digest()).decode()
        ok += good
        bad += not good
        if not good:
            log(logp, f'  {day} FAIL len={rlen == n} md5={rmd5}')
    return ok, bad


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--source', required=True, help='monthly ZIP to split')
    p.add_argument('--start-day', required=True, help='YYYY-MM-DD of first member')
    p.add_argument('--days', type=int, required=True)
    p.add_argument('--dataset-id', required=True, help='owner/slug (created PUBLIC)')
    p.add_argument('--title', required=True)
    p.add_argument('--subtitle', default='')
    p.add_argument('--description', required=True)
    p.add_argument('--license', default='Other')
    p.add_argument('--work-dir', required=True, help='scratch for splits + publish dir')
    p.add_argument('--shard-module', required=True, help='path to daily_shard.py')
    p.add_argument('--log', default='offload.log')
    a = p.parse_args()

    spec = importlib.util.spec_from_file_location('ds', a.shard_module)
    ds = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ds)

    work = Path(a.work_dir) / 'split'
    pub = Path(a.work_dir) / 'publish'
    gb = free_gb()
    if gb < MIN_FREE_GB:
        log(a.log, f'ABORT: free {gb}G < {MIN_FREE_GB}G')
        return 2

    work.mkdir(parents=True, exist_ok=True)
    pub.mkdir(parents=True, exist_ok=True)
    log(a.log, f'split start days={a.days} free={gb}G')
    built = ds.create_range_zips(Path(a.source), a.start_day, a.days, work)
    bmap = {b['day_utc']: b for b in built}
    (Path(a.work_dir) / 'manifest.json').write_text(json.dumps(built, indent=1))
    log(a.log, f'split done files={len(built)} rows={sum(b["rows"] for b in built)} '
               f'csv_bytes={sum(b["csv_bytes"] for b in built)} '
               f'payload={sum(b["payload_bytes"] for b in built)}')

    meta = {'title': a.title, 'id': a.dataset_id, 'subtitle': a.subtitle,
            'description': a.description, 'licenses': [{'name': a.license}]}
    (pub / 'dataset-metadata.json').write_text(json.dumps(meta, indent=2))
    for zp in sorted(work.glob('*.zip')):
        dst = pub / zp.name
        dst.unlink(missing_ok=True)
        dst.hardlink_to(zp)          # hardlink: no second copy, but du will double-count

    log(a.log, f'create start {a.dataset_id}')
    r = kaggle('datasets', 'create', '-p', str(pub), '-u', timeout=14400)   # -u = PUBLIC
    print(r.stdout[-1500:], flush=True)
    if r.returncode != 0:
        log(a.log, f'create rc={r.returncode} — halt, work dir kept')
        return 3

    ready, waited = wait_ready(a.dataset_id, a.log)
    log(a.log, f'ready={ready} waited={waited}s')
    if not ready:
        log(a.log, 'NOT READY — halt, work dir kept (do NOT re-upload blind)')
        return 4

    ok, bad = verify_members(a.dataset_id, work, bmap, a.log)
    log(a.log, f'verify ok={ok} bad={bad}')
    if bad or ok != len(built):
        log(a.log, 'VERIFY FAILED — locals kept')
        return 5

    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(pub, ignore_errors=True)    # remove BOTH links or df will not move
    log(a.log, f'VERIFIED and locals removed, free={free_gb()}G')
    return 0


if __name__ == '__main__':
    sys.exit(main())
