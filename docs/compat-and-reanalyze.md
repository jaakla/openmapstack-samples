# OpenMapStack Compatibility & Reanalysis Guide

This repository separates **zero-token CLI compatibility verification** from
**agent-driven sample upgrades and greenfield reanalyses** so published demos
do not drift silently while still serving as real-world validation for new
OpenMapStack releases.

## 1. Registry & gallery metadata (`samples.yaml` + `compat/latest.json`)

[`samples.yaml`](../samples.yaml) is the single source of truth for every card
on the samples gallery ([`index.html`](../index.html)):

- **Lifecycle tier:**
  - `canary` — actively migrated across `0.x` releases to showcase current
    OpenMapStack contracts (e.g. `0.6.0`'s Findings sidebar tab).
  - `sentinel` — intentionally kept on its original architecture/schema to act
    as a backward-compatibility test for newer `openmapstack` CLI versions.
  - `external` — hosted outside this repository (Cloudflare Workers).
- **Skill provenance:** `skills.created_with`, `skills.upgraded_to`, and
  `skills.pinned_cli`.
- **CLI re-test layers:** recorded in [`compat/latest.json`](../compat/latest.json)
  and deterministically injected into [`index.html`](../index.html) for each
  sample: `doctor`, `validate`, `verify --fast`, and `verify --rerun`.

## 2. Mechanical compatibility checks (`scripts/oms_compat.py`)

Zero LLM tokens. Run against any released or pre-release `openmapstack` CLI:

```bash
python3 -m venv /tmp/oms-060
/tmp/oms-060/bin/pip install "openmapstack==0.6.0"
# Or against an untagged release branch / commit:
# /tmp/oms-060/bin/pip install "openmapstack @ git+https://github.com/jaakla/openmapstack-skills.git@main"

/tmp/oms-060/bin/python scripts/oms_compat.py \
  --openmapstack-bin /tmp/oms-060/bin/openmapstack \
  --cli-ref "openmapstack==0.6.0" \
  --layers doctor,validate,verify_fast \
  --output compat/latest.json \
  --update-gallery index.html \
  --fail-on-unexpected
```

To also run deterministic clean reruns (`verify --rerun`) on eligible samples
with committed `data/source/` snapshots:

```bash
/tmp/oms-060/bin/python scripts/oms_compat.py \
  --openmapstack-bin /tmp/oms-060/bin/openmapstack \
  --layers doctor,validate,verify_fast,verify_rerun \
  --samples tartu-school-walk,tallinn-tram-options \
  --output compat/latest.json \
  --update-gallery index.html
```

In GitHub Actions, trigger [`.github/workflows/oms-compat.yml`](../.github/workflows/oms-compat.yml)
via **Actions → OpenMapStack compatibility check → Run workflow** with any
`oms_spec` (such as a release candidate branch/SHA before tagging a release in
`openmapstack-skills`). Set `open_pr: true` to open a PR refreshing
`compat/latest.json` and `index.html`.

## 3. Agent-driven reanalysis (`scripts/reanalyze.py`)

Unlike `openmapstack verify --rerun` (which deterministically re-executes an
existing `pipeline.py`), **`reanalyze.py`** orchestrates LLM/TUI agent work in
an isolated staging directory (`.openmapstack/reanalyze/<timestamp>-<sample>-<mode>/`)
so published demos on `main` are never mutated directly.

Three modes are supported:

| Mode | Workspace contents | Sources policy | Purpose |
| :--- | :--- | :--- | :--- |
| `upgrade` | Isolated copy of existing sample | Keep `data/source/` and analytical core frozen | Surgical migration to newer skill version (e.g. Findings tab, schema fixes) without changing headline metrics |
| `comparable` | Only the sample's pinned `data/source/` | Strictly reuse pinned `data/source/` (no new primary downloads) | Apples-to-apples greenfield evaluation of a new skill version without source-drift confounding |
| `full` | Empty workspace | Open source discovery via the target skill | End-to-end greenfield test; may pick newer, different, or weaker sources (explicitly audited in `source_diff`) |

### Preview a prompt (0 tokens)

```bash
python3 scripts/reanalyze.py plan tartu-school-walk --mode upgrade --target-skill 0.6.0
python3 scripts/reanalyze.py plan tartu-school-walk --mode comparable --target-skill 0.6.0
python3 scripts/reanalyze.py plan tartu-school-walk --mode full --target-skill 0.6.0
```

### Stage for a local TUI agent (recommended)

```bash
python3 scripts/reanalyze.py run tartu-school-walk \
  --mode comparable \
  --target-skill 0.6.0 \
  --agent manual
```

Open your preferred TUI coding agent (`claude`, `codex`, `gemini`, etc.) inside
the printed `workspace/` directory with `REANALYZE_PROMPT.md`, or pass
`--agent claude --interactive` / `--agent-cmd 'my-agent --cwd {workspace} --prompt {prompt_file}'`.

### Compare a completed candidate against baseline

```bash
/tmp/oms-060/bin/python scripts/reanalyze.py compare \
  tartu-school-walk \
  .openmapstack/reanalyze/<run-id>/workspace \
  --mode comparable \
  --target-skill 0.6.0 \
  --rerun
```

The comparator emits both Markdown and JSON (`openmapstack-reanalyze-report/v1`)
summarizing schema changes, Findings tab adoption, `sources.*` additions/removals/changes,
CLI verification layers, and the sample's declared analytical invariants.

Manual GitHub Actions dispatch is prepared in
[`.github/workflows/oms-reanalyze.yml`](../.github/workflows/oms-reanalyze.yml)
(defaulting to `dry_run: true`).
