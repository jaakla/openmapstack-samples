"""Replay the original I3S selection/projection, exporting real faces to GeoPackage."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import fiona
import numpy as np
from pyproj import Transformer
import rasterio

BBOX = (541450, 6588400, 542650, 6589600)
ORIGIN = (542000, 6589000)
EXPECTED_BROWSER_MESH = '636a159731369ccabaae41d4e958bee88884d673'

def prepare(inputs, output):
    output.mkdir(parents=True, exist_ok=True)
    inventory = json.loads((inputs / 'inventory.json').read_text())
    lock = json.loads((Path(__file__).parent / 'inputs.lock.json').read_text())
    assert inventory['commit'] == lock['commit']
    expected = {item['path']: item for item in lock['files']}
    assert len(inventory['files']) == len(expected)
    assert {item['path'] for item in inventory['files']} == set(expected)
    for item in inventory['files']:
        assert all(item[key] == expected[item['path']][key] for key in ['git_blob_sha1', 'size'])
        if hashlib.sha256((inputs / item['path']).read_bytes()).hexdigest() != item['sha256']:
            raise ValueError(f"Changed input: {item['path']}")
    with rasterio.open(inputs / 'data/derived/terrain.tif') as dem:
        assert dem.crs.to_epsg() == 3301 and dem.shape == (601, 601)
        assert dem.res == (2, 2) and np.isfinite(dem.read(1)).all()
        assert dem.xy(0, 0) == (541450, 6589600)
        assert dem.xy(600, 600) == (542650, 6588400)
    transform = Transformer.from_crs(4326, 3301, always_xy=True)
    selection = json.loads((inputs / 'data/source/oldtown/selection.json').read_text())
    gpkg = output / 'buildings.gpkg'
    if gpkg.exists():
        gpkg.unlink()
    quantized = []
    nodes = []
    with fiona.open(gpkg, 'w', driver='GPKG', layer='survey_faces', crs='EPSG:3301',
                    schema={'geometry': '3D MultiPolygon', 'properties': {'node_id': 'str', 'triangles': 'int', 'height_datum': 'str'}}) as sink:
        for node_id in selection['selected']:
            folder = inputs / 'data/source/oldtown' / node_id
            node = json.loads((folder / 'node.json').read_text())
            data = (folder / 'geometry.bin').read_bytes()
            n, _ = struct.unpack_from('<II', data)
            assert n % 3 == 0
            geographic = np.frombuffer(data, '<f4', count=n*3, offset=8).reshape(n, 3).astype('float64')
            geographic += node['mbs'][:3]
            east, north = transform.transform(geographic[:, 0], geographic[:, 1])
            local = np.column_stack([east-ORIGIN[0], geographic[:, 2], ORIGIN[1]-north]).astype('<f4')
            triangles = local.reshape(-1, 3, 3)
            world_e = triangles[:, :, 0] + ORIGIN[0]
            world_n = ORIGIN[1] - triangles[:, :, 2]
            keep = ((world_e.max(1) >= BBOX[0]) & (world_e.min(1) <= BBOX[2]) &
                    (world_n.max(1) >= BBOX[1]) & (world_n.min(1) <= BBOX[3]))
            if not keep.any():
                continue
            # Exact replay of the existing browser compiler, used only for parity validation.
            quantized.append(np.round(triangles[keep].reshape(-1, 3) / .025).astype('<i2'))
            # Canonical spatial export keeps projected source doubles, without browser quantization.
            xyz = np.column_stack([east, north, geographic[:, 2]]).reshape(-1, 3, 3)[keep]
            assert np.isfinite(xyz).all()
            closed = np.concatenate([xyz, xyz[:, :1, :]], axis=1)
            sink.write({'geometry': {'type': 'MultiPolygon', 'coordinates': [[ring.tolist()] for ring in closed]},
                        'properties': {'node_id': node_id, 'triangles': len(xyz), 'height_datum': 'EGM96 (source declaration)'}})
            nodes.append({'id': node_id, 'triangles': len(xyz)})
    binary = np.concatenate(quantized).tobytes()
    browser_hash = hashlib.sha1(b'blob ' + str(len(binary)).encode() + b'\0' + binary).hexdigest()
    if browser_hash != EXPECTED_BROWSER_MESH:
        raise ValueError(f'Original browser mesh parity failed: {browser_hash}')
    for name in ['terrain.tif', 'orthophoto.tif', 'places.geojson']:
        shutil.copyfile(inputs / 'data/derived' / name, output / name)
    report = {'source_commit': inventory['commit'], 'crs': 'EPSG:3301', 'bbox': BBOX,
              'terrain_grid': [601, 601], 'terrain_cell_metres': 2,
              'terrain_height_datum': 'EH2000', 'building_height_datum': 'EGM96 (source declaration)',
              'vertical_datum_correction': None, 'nodes': nodes,
              'triangles': sum(n['triangles'] for n in nodes), 'browser_mesh_git_sha1': browser_hash,
              'browser_mesh_parity': True, 'inputs': inventory,
              'outputs': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir() if p.is_file() and p.name != 'provenance.json'}}
    (output / 'provenance.json').write_text(json.dumps(report, indent=2))
    print(f"Prepared {len(nodes)} survey nodes, {report['triangles']:,} real triangles; browser parity passed", flush=True)

if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('inputs', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    prepare(args.inputs, args.output)
