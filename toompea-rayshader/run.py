#!/usr/bin/env python3
"""Optional renderer entry point; never changes the existing sample or its manifest."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid

ROOT = Path(__file__).resolve().parent

def start_container(name):
    # Docker Desktop can accept a start request but leave the CLI waiting.
    # Inspect state before retrying; never launch a duplicate render container.
    for attempt in range(2):
        try:
            subprocess.run(['docker', 'start', name], check=True, timeout=15)
        except subprocess.TimeoutExpired:
            print('Docker start response timed out; checking container state', flush=True)
        status = subprocess.check_output(['docker', 'inspect', '--format', '{{.State.Status}}', name], text=True).strip()
        if status in ('running', 'exited'):
            return
        if attempt == 1:
            raise RuntimeError(f'Docker did not start the rendering container (state: {status})')

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--canonical', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--renderer', choices=['rayshader'], default='rayshader')
    p.add_argument('--runtime', choices=['docker', 'native'], default='docker')
    p.add_argument('--image', default='toompea-rayshader:1.0.0')
    p.add_argument('--quality', choices=['preview', 'high'], default='high')
    p.add_argument('--terrain', choices=['neutral', 'orthophoto'], default='neutral')
    args = p.parse_args()
    canonical = args.canonical.resolve()
    provenance = json.loads((canonical / 'provenance.json').read_text())
    for name, expected in provenance['outputs'].items():
        if hashlib.sha256((canonical / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Changed canonical input: {name}')
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError('Use a new or empty output directory to preserve previous renders')
    output.mkdir(parents=True, exist_ok=True)
    config = dict(width=1800 if args.quality == 'high' else 720,
                  height=1350 if args.quality == 'high' else 540,
                  samples=256 if args.quality == 'high' else 16,
                  seed=20261129, terrain=args.terrain,
                  output_dir='/render-output' if args.runtime == 'docker' else str(output))
    with tempfile.TemporaryDirectory(prefix='toompea-render-') as temporary:
        settings = Path(temporary) / 'settings.json'
        settings.write_text(json.dumps(config))
        if args.runtime == 'native':
            subprocess.run(['Rscript', str(ROOT / 'render.R'), str(canonical), str(settings)], check=True)
        else:
            name = 'toompea-render-' + uuid.uuid4().hex[:12]
            try:
                subprocess.run(['docker', 'create', '--platform', 'linux/arm64', '--network', 'none',
                                '--name', name, args.image, 'Rscript', '/poc/render.R', '/canonical', '/settings.json'], check=True)
                subprocess.run(['docker', 'cp', str(canonical), name + ':/canonical'], check=True)
                subprocess.run(['docker', 'cp', str(settings), name + ':/settings.json'], check=True)
                start_container(name)
                subprocess.run(['docker', 'logs', '--follow', name], check=True)
                status = subprocess.check_output(['docker', 'inspect', '--format', '{{.State.ExitCode}}', name], text=True).strip()
                if status != '0':
                    raise RuntimeError(f'Render container exited with status {status}')
                subprocess.run(['docker', 'cp', name + ':/render-output/.', str(output)], check=True)
            finally:
                subprocess.run(['docker', 'rm', '-f', name], check=False)
    image = output / 'toompea.png'
    if not image.is_file() or image.stat().st_size < 1000:
        raise RuntimeError('Renderer did not produce a valid-size image')
    shutil.copyfile(canonical / 'provenance.json', output / 'data-provenance.json')
    shutil.copyfile(ROOT / 'renderer-packages.lock.json', output / 'renderer-packages.lock.json')
    (output / 'source-hashes.json').write_text(json.dumps({name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in ['render.R', 'run.py', 'prepare.py', 'Dockerfile', 'apt-packages.lock', 'requirements.lock']}, indent=2))
    (output / 'output-hashes.json').write_text(json.dumps({f.name: hashlib.sha256(f.read_bytes()).hexdigest()
        for f in output.iterdir() if f.is_file() and f.name != 'output-hashes.json'}, indent=2))
    print(image)

if __name__ == '__main__':
    main()
