"""Download immutable Linux ARM R binaries from the checked-in package lock."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent

def download(destination):
    lock = json.loads((ROOT / 'renderer-packages.lock.json').read_text())
    destination.mkdir(parents=True, exist_ok=True)
    def fetch(package):
        path = destination / package['filename']
        expected = package['sha256']
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
            return
        url = lock['repository'] + '/' + package['filename'] + '?sha256=' + expected
        subprocess.run(['curl', '--fail', '--location', '--retry', '3', '--silent', '--show-error', url, '-o', str(path)], check=True)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            path.unlink()
            raise ValueError(f"Package hash mismatch: {package['package']}")
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(fetch, lock['packages']))
    print(f"Verified {len(lock['packages'])} renderer packages", flush=True)

if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('destination', type=Path)
    download(p.parse_args().destination)
