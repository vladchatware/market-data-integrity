#!/usr/bin/env python3
"""Delete local source archives ONLY after re-proving each one exists offsite, byte for byte.

The law (the operator, Oct 2026): every data asset gets verify-before-prune offsite. An earlier
"verified" verdict is not evidence — the remote copy is re-hashed now, from the local file's
own content, and the unlink happens in the same pass as the match. Any mismatch keeps the file.

Design notes that matter:
  * verify the DECOMPRESSED inner member, not the ZIP wrapper: Kaggle ingests the archive,
    decompresses it, and stores `<zip-stem>/<inner-file>`. The remote MD5 is the CSV's MD5.
  * GCS exposes it as `x-goog-hash: md5=<base64>`; a HEAD-style stream request gets it with
    no download. Match both length and MD5.
  * hardlink staging means the source inode can survive the unlink of the "source" path.
    After pruning, check `ls -l` link counts and remove the staging dirs too, or `df` will
    not move. Report `df`, never `du`.

Usage:
  prune-verified-offsite-sources.py --stage DIR --map month=owner/slug[,owner/slug] ...

Exit codes: 0 all targets verified+removed (or already absent); 1 something was kept.
"""
import argparse
import base64
import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path


def remote_len_md5(api, ref, file_name):
    from kaggle.api.kaggle_api_extended import ApiDownloadDatasetRequest
    owner, slug = ref.split('/')
    req = ApiDownloadDatasetRequest()
    req.owner_slug, req.dataset_slug = owner, slug
    req.file_name = file_name
    with api.build_kaggle_client() as c:
        r = c.datasets.dataset_api_client.download_dataset(req)
        try:
            return (int(r.headers.get('Content-Length', '-1')),
                    next((p.split('=', 1)[1] for p in r.headers.get('x-goog-hash', '').split(',')
                          if p.strip().startswith('md5=')), None))
        finally:
            r.close()


def local_inner(zp):
    with zipfile.ZipFile(zp) as z:
        name = z.namelist()[0]
        md5 = hashlib.md5()
        n = 0
        with z.open(name) as f:
            while chunk := f.read(1 << 22):
                md5.update(chunk)
                n += len(chunk)
    return name, n, base64.b64encode(md5.digest()).decode()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--stage', required=True, help='directory holding the source ZIPs')
    p.add_argument('--pattern', default='{stem}.zip',
                   help='filename template relative to --stage; {stem} is the month/key')
    p.add_argument('--map', nargs='+', required=True,
                   help='key=owner/slug entries, one per source file (key = {stem} value)')
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args()

    from kaggle.api.kaggle_api_extended import KaggleApi
    api = KaggleApi()
    api.authenticate()

    stage = Path(a.stage)
    deleted, kept = [], []
    for entry in a.map:
        key, ref = entry.split('=', 1)
        zp = stage / a.pattern.format(stem=key)
        if not zp.exists():
            print(f'{key} already gone')
            continue
        inner, n, lmd5 = local_inner(zp)
        try:
            rlen, rmd5 = remote_len_md5(api, ref, f'{zp.stem}/{inner}')
        except Exception as e:
            print(f'{key} KEEP — remote lookup failed: {type(e).__name__} {str(e)[:60]}')
            kept.append(key)
            continue
        good = rlen == n and rmd5 == lmd5
        print(f'{key} {inner} len={n:,} len_match={rlen == n} md5_match={rmd5 == lmd5} '
              f'{"VERIFIED" if good else "MISMATCH"}')
        if not good:
            kept.append(key)
            continue
        if a.dry_run:
            print(f'{key} would delete (dry run)')
            continue
        zp.unlink()
        zp.with_suffix('.zip.CHECKSUM').unlink(missing_ok=True)
        deleted.append(key)
        print(f'{key} source deleted')

    print(f'\nDELETED: {", ".join(deleted) or "none"}')
    print(f'KEPT:    {", ".join(kept) or "none"}')
    print(subprocess.check_output(['df', '-h', '/System/Volumes/Data'],
                                  text=True).splitlines()[1])
    return 0 if not kept else 1


if __name__ == '__main__':
    sys.exit(main())
