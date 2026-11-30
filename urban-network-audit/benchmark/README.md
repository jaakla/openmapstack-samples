# OpenMapBench Evaluation Pack — Urban Walking Network Audit

Artifact-first evaluation tasks for `OpenMapBench` (`jaakla/OpenMapBench`) targeting the Tartu + Riga Urban Walking Network Quality & Accessibility Audit.

## Tasks

1. **`scorecard-task/task.yaml`** (`kind: scalar` with JSON invariant checks)
   - Evaluates `benchmark-scores.json` produced from the pinned Tartu (`EPSG:3301`) and Riga (`EPSG:3059`) open datasets.
   - Verifies:
     - Both cities complete with real positive defect counts across all six classes;
     - Authoritative-to-OSM coverage ≥ 90% in both cities;
     - Topology-repaired accessibility is monotonically non-decreasing;
     - Tartu stratified desk-audit precision ≥ 80% on ≥ 60 reviewed items;
     - Riga portability adapter stays < 15% of total code with `0` core engine forks.
2. **`project-task/task.yaml`** (`kind: openmapstack_project`)
   - Evaluates the full `openmapstack-project/v1` + `openmapstack-delivery/v1` deliverable directory against `project-task/reference/checks.yaml` (`openmapbench-openmapstack-checks/v1`).
   - Verifies manifest schema, DAG resolution, pinned source SHA-256 integrity, native metric CRS (`EPSG:3301` & `EPSG:3059`), vector geometry validity, unique defect IDs, validation report parity, and delivery evidence bindings.

## Run with OpenMapBench

```bash
# Validate task contracts and pinned input checksums
openmapbench validate benchmark/scorecard-task/task.yaml
openmapbench validate benchmark/project-task/task.yaml

# Evaluate canonical outputs directly against reference criteria
openmapbench evaluate \
  --task benchmark/scorecard-task/task.yaml \
  --candidate data/derived/benchmark-scores.json \
  --reference benchmark/scorecard-task/reference/benchmark-scores.json
```
