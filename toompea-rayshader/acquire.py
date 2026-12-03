"""Fetch only immutable inputs; verify Git object hashes before accepting bytes."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent

def acquire(destination):
    lock = json.loads((ROOT / 'inputs.lock.json').read_text())
    def fetch(item):
        path = destination / item['path']
        def valid(data):
            return len(data) == item['size'] and hashlib.sha1(
                b'blob ' + str(len(data)).encode() + b'\0' + data
            ).hexdigest() == item['git_blob_sha1']
        if path.exists() and valid(path.read_bytes()):
            return
        url = f"https://raw.githubusercontent.com/{lock['repository']}/{lock['commit']}/{lock['root']}/{item['path']}"
        with urllib.request.urlopen(url, timeout=180) as response:
            data = response.read()
        if not valid(data):
            raise ValueError(f"Input hash mismatch: {item['path']}")
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + '.partial')
        temporary.write_bytes(data)
        temporary.replace(path)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(fetch, lock['files']))
    inventory = [{**item, 'sha256': hashlib.sha256((destination / item['path']).read_bytes()).hexdigest()} for item in lock['files']]
    (destination / 'inventory.json').write_text(json.dumps({'commit': lock['commit'], 'files': inventory}, indent=2))
    print(f"Verified {len(inventory)} inputs in {destination}", flush=True)

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('destination', type=Path)
    acquire(parser.parse_args().destination)
