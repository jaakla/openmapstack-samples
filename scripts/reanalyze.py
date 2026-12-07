#!/usr/bin/env python3
"""Prepare, run, and evaluate agent-driven OpenMapStack sample reanalyses.

Why "reanalyze" instead of "rerun"?
  ``openmapstack verify --rerun`` deterministically re-executes an existing
  ``pipeline.py`` with zero LLM tokens.  ``reanalyze.py`` orchestrates
  *agent-driven* work using a user-provided TUI or CLI coding agent in an
  isolated workspace (never mutating published samples in place):

  Modes:
    - upgrade    : Surgical upgrade of an existing sample to a target skill
                   version (e.g. adopt Findings tab, fix schema drift) while
                   keeping pinned ``data/source/`` and analytical results intact.
    - comparable : Greenfield reanalysis from the original problem prompt using
                   the *same* pinned ``data/source/`` snapshot (no new external
                   source discovery), enabling apples-to-apples skill evaluation.
    - full       : Complete greenfield reanalysis from the original problem
                   prompt with open source discovery (may select newer,
                   different, or weaker sources; source diffs are explicitly
                   audited in the post-run comparison report).

Subcommands:
  plan     Inspect the staged prompt, workspace plan, and invariants (0 tokens).
  run      Stage an isolated workspace, invoke (or hand off to) a TUI/CLI agent,
           verify the candidate project, and write a structured comparison report.
  compare  Compare any completed candidate workspace against the baseline sample.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "PyYAML is required to run scripts/reanalyze.py "
        "(use the Python environment with openmapstack installed)."
    ) from exc

# Reuse CLI helpers from oms_compat.py in the same directory.
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import oms_compat  # noqa: E402

SCHEMA = "openmapstack-reanalyze-report/v1"
MODES = ("upgrade", "comparable", "full")

# Default interactive / headless command templates for common TUI/CLI coding agents.
# Users can override any of these with --agent-cmd '... {workspace} {prompt_file} ...'.
AGENT_PRESETS: dict[str, dict[str, str]] = {
    "manual": {
        "interactive": "",
        "headless": "",
        "note": "Stage workspace and prompt only; attach your preferred TUI agent manually.",
    },
    "claude": {
        "interactive": "claude",
        "headless": "claude --print --dangerously-skip-permissions < {prompt_file}",
        "note": "Claude Code CLI/TUI (ensure target OpenMapStack skills are installed).",
    },
    "codex": {
        "interactive": "codex",
        "headless": "codex exec -C {workspace} - < {prompt_file}",
        "note": "OpenAI Codex CLI/TUI.",
    },
    "gemini": {
        "interactive": "gemini",
        "headless": "gemini -p \"$(cat {prompt_file})\"",
        "note": "Gemini CLI/TUI.",
    },
}

# Directories excluded when copying a sample for surgical upgrade.
COPY_IGNORE = shutil.ignore_patterns(
    "node_modules",
    ".venv",
    "__pycache__",
    "*.pyc",
    "dist",
    "_site",
    "playwright-report",
    "test-results",
    ".openmapstack",
)


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def utc_stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")


def get_sample_entry(registry: dict[str, Any], sample_id: str) -> dict[str, Any]:
    for entry in registry["samples"]:
        if entry.get("id") == sample_id:
            if entry.get("kind") != "local":
                raise SystemExit(f"Sample '{sample_id}' is external and cannot be reanalyzed locally.")
            return entry
    available = [s["id"] for s in registry["samples"] if s.get("kind") == "local"]
    raise SystemExit(f"Unknown sample '{sample_id}'. Local samples: {', '.join(available)}")


def list_pinned_sources(source_dir: Path) -> list[dict[str, Any]]:
    if not source_dir.exists():
        return []
    entries: list[dict[str, Any]] = []
    for p in sorted(source_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(source_dir).as_posix()
            entries.append({"path": rel, "bytes": p.stat().st_size})
    return entries


def build_prompt(
    entry: dict[str, Any],
    *,
    mode: str,
    target_skill: str,
    pinned_sources: list[dict[str, Any]],
) -> str:
    sid = entry["id"]
    title = entry.get("title", sid)
    re_cfg = entry.get("reanalyze") or {}
    problem = re_cfg.get("prompt") or f"Reproduce the '{title}' geospatial analysis."
    expected_crs = re_cfg.get("expected_crs") or "appropriate local metric CRS"
    invariants = re_cfg.get("invariants") or []
    skills = entry.get("skills") or {}
    created_with = skills.get("created_with") or "unknown"

    inv_lines = "\n".join(
        f"- **{inv['id']}**: {inv['description']}" for inv in invariants
    ) or "- Retain transparent provenance, metric CRS correctness, and clean reproducibility."

    if mode == "upgrade":
        mode_header = f"Surgical Upgrade of `{sid}` (`{created_with}` → OpenMapStack `{target_skill}`)"
        mode_rules = f"""## Mode: `upgrade` (Surgical Migration)

You are working in an isolated copy of the existing sample `{sid}` (created with OpenMapStack `{created_with}`).

### Mandatory boundaries
1. **Do NOT change analytical methodology, thresholds, or pinned `data/source/` inputs.** Headline numbers and derived analytical outputs must remain consistent with the baseline.
2. **Start with runtime probing:** run `openmapstack doctor --json` before modifying dependencies.
3. **Upgrade project contracts to OpenMapStack `{target_skill}`:**
   - Update `openmapstack` dependency pins to `openmapstack=={target_skill}` (or the target RC pin if pre-release).
   - Resolve any `openmapstack validate` or `openmapstack verify --fast` failures (for example, schema updates, table download links, credit headers, or missing delivery targets).
   - For built-in web dashboards, adopt the canonical `{target_skill}` **Findings** sidebar tab (`id: findings`, `openmapstack.findings.read_findings(...)`) per `reproducible-gis-project`.
   - Record the upgrade in `project.yaml` metadata/run evidence via the canonical `pipeline.py` (never hand-edit run records or output hashes).
4. **Fast feedback loop:** iterate with `openmapstack verify project.yaml --fast`, then finish with a clean `openmapstack validate project.yaml` and `openmapstack verify project.yaml --rerun`."""

    elif mode == "comparable":
        src_list = "\n".join(
            f"  - `data/source/{item['path']}` ({item['bytes']:,} bytes)"
            for item in pinned_sources[:40]
        ) or "  - *(no committed source files found in baseline)*"
        if len(pinned_sources) > 40:
            src_list += f"\n  - *... and {len(pinned_sources) - 40} more files under `data/source/`*"

        mode_header = f"Comparable Greenfield Reanalysis of `{sid}` (Pinned Sources, OpenMapStack `{target_skill}`)"
        mode_rules = f"""## Mode: `comparable` (Greenfield Reanalysis on Locked Sources)

You are building a **fresh OpenMapStack `{target_skill}` project from scratch** in this workspace to validate the `{target_skill}` skills on a real-world problem **without source-drift confounding**.

### Mandatory boundaries
1. **Use ONLY the pre-staged pinned inputs under `data/source/`.** Do NOT download newer or alternative primary datasets from the network (basemap tiles for viewing are fine if documented per `web-delivery.md`).
2. **Author cleanly from OpenMapStack `{target_skill}` skills:** run `openmapstack doctor --json`, follow `open-map-stack` / `reproducible-gis-project` (`project.yaml`, `delivery/v1`, `findings.md`, canonical `pipeline.py`, built-in dashboard with Findings tab).
3. **Iterate fast, verify clean:** use `openmapstack verify project.yaml --fast` during authoring and finish only when `openmapstack validate project.yaml` and `openmapstack verify project.yaml --rerun` pass.

### Pre-staged `data/source/` inventory
{src_list}"""

    elif mode == "full":
        mode_header = f"Full Greenfield Reanalysis of `{sid}` (Open Source Discovery, OpenMapStack `{target_skill}`)"
        mode_rules = f"""## Mode: `full` (Complete Greenfield Reanalysis)

You are starting from an **empty workspace** with only the analytical problem statement below. Use the OpenMapStack `{target_skill}` skills (`open-map-stack`, `geospatial-data-discovery`, `spatial-sql`, `reproducible-gis-project`) end-to-end.

### Mandatory boundaries
1. **Discover and pin authoritative sources yourself** according to `{target_skill}` guidance. Document every source URL, version/release date, license, retrieval date, and selection rationale in `project.yaml`.
2. **Expect honest differences:** you may discover newer or different sources (or find limitations/regressions compared to older runs). Record source limitations and assumptions transparently in `findings.md`.
3. **Run `openmapstack doctor --json`** first, build one canonical `pipeline.py` with `delivery/v1`, `findings.md`, and the `{target_skill}` Findings tab, iterate with `openmapstack verify project.yaml --fast`, and finish with passing `openmapstack validate project.yaml` and `openmapstack verify project.yaml --rerun`."""
    else:
        raise ValueError(f"Unsupported mode: {mode}")

    return f"""# {mode_header}

## Analysis problem
{problem}

## Expected spatial reference & analytical invariants
- **Expected metric CRS:** `{expected_crs}`
{inv_lines}

{mode_rules}

## Deliverable checklist (evaluated automatically after your run)
- `project.yaml` conforming to `openmapstack-project/v1` (with `openmapstack-delivery/v1` and `openmapstack-findings/v1` where applicable).
- Canonical `pipeline.py` reproducing all derived outputs, `findings.md`, dashboard/views, and run evidence.
- Passing `openmapstack validate project.yaml` and `openmapstack verify project.yaml --rerun`.
"""


def stage_workspace(
    entry: dict[str, Any],
    *,
    repo_root: Path,
    mode: str,
    target_skill: str,
    work_dir: Path,
) -> dict[str, Any]:
    sid = entry["id"]
    baseline_dir = repo_root / entry["path"]
    if not baseline_dir.exists():
        raise SystemExit(f"Baseline sample directory missing: {baseline_dir}")

    project_workspace = work_dir / "workspace"
    if work_dir.exists():
        raise SystemExit(f"Work directory already exists (refusing to overwrite): {work_dir}")
    project_workspace.mkdir(parents=True, exist_ok=True)

    pinned_sources: list[dict[str, Any]] = []
    if mode == "upgrade":
        shutil.copytree(baseline_dir, project_workspace, dirs_exist_ok=True, ignore=COPY_IGNORE)
        pinned_sources = list_pinned_sources(project_workspace / "data" / "source")
    elif mode == "comparable":
        src_rel = (entry.get("reanalyze") or {}).get("pinned_sources_dir") or f"{entry['path']}/data/source"
        src_abs = repo_root / src_rel
        if not src_abs.exists():
            raise SystemExit(f"Comparable mode requires pinned sources at {src_abs}, which does not exist.")
        dest_src = project_workspace / "data" / "source"
        shutil.copytree(src_abs, dest_src)
        pinned_sources = list_pinned_sources(dest_src)
    elif mode == "full":
        # Intentionally empty workspace for open source discovery.
        pass

    prompt_text = build_prompt(
        entry,
        mode=mode,
        target_skill=target_skill,
        pinned_sources=pinned_sources,
    )
    prompt_file = work_dir / "REANALYZE_PROMPT.md"
    prompt_file.write_text(prompt_text, encoding="utf-8")

    spec = {
        "schema": "openmapstack-reanalyze-spec/v1",
        "created_at": utc_now_iso(),
        "sample_id": sid,
        "mode": mode,
        "target_skill": target_skill,
        "baseline_dir": str(baseline_dir),
        "workspace_dir": str(project_workspace),
        "prompt_file": str(prompt_file),
        "baseline_skills": entry.get("skills") or {},
        "pinned_source_count": len(pinned_sources),
        "invariants": (entry.get("reanalyze") or {}).get("invariants") or [],
    }
    spec_file = work_dir / "reanalyze-spec.json"
    spec_file.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return spec


def _summarize_project_yaml(project_dir: Path) -> dict[str, Any]:
    pf = project_dir / "project.yaml"
    if not pf.exists():
        return {"exists": False}
    try:
        data = yaml.safe_load(pf.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        return {"exists": True, "parse_error": str(exc)}

    sources_raw = data.get("sources") or {}
    sources: dict[str, dict[str, Any]] = {}
    if isinstance(sources_raw, dict):
        for k, v in sorted(sources_raw.items()):
            if isinstance(v, dict):
                sources[k] = {
                    "url": v.get("url") or v.get("uri"),
                    "version": v.get("version") or v.get("release"),
                    "license": v.get("license"),
                }

    pres = data.get("presentation") or {}
    tabs = []
    sidebar = (pres.get("layout") or {}).get("sidebar") or {}
    for t in sidebar.get("tabs") or []:
        if isinstance(t, dict) and t.get("id"):
            tabs.append(t["id"])

    raw_text = pf.read_text(encoding="utf-8")
    import re

    epsg_codes = sorted(set(re.findall(r"EPSG:\d+", raw_text)))
    return {
        "exists": True,
        "schema": data.get("schema"),
        "delivery_schema": (data.get("delivery") or {}).get("schema"),
        "findings_schema": (data.get("findings") or {}).get("schema"),
        "has_findings_md": (project_dir / "findings.md").exists(),
        "has_findings_tab": "findings" in tabs or "findings_metadata" in raw_text,
        "sidebar_tabs": tabs,
        "epsg_codes": epsg_codes,
        "source_keys": sorted(sources.keys()),
        "sources": sources,
    }


def compare_candidate(
    entry: dict[str, Any],
    *,
    repo_root: Path,
    candidate_dir: Path,
    oms_bin: str | None = None,
    run_rerun: bool = False,
    mode: str = "unknown",
    target_skill: str | None = None,
    agent_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    baseline_dir = repo_root / entry["path"]
    base_meta = _summarize_project_yaml(baseline_dir)
    cand_meta = _summarize_project_yaml(candidate_dir)

    base_sources = base_meta.get("sources") or {}
    cand_sources = cand_meta.get("sources") or {}
    base_keys = set(base_sources.keys())
    cand_keys = set(cand_sources.keys())

    changed_sources: dict[str, dict[str, Any]] = {}
    for key in sorted(base_keys & cand_keys):
        if base_sources[key] != cand_sources[key]:
            changed_sources[key] = {"baseline": base_sources[key], "candidate": cand_sources[key]}

    source_diff = {
        "added": sorted(cand_keys - base_keys),
        "removed": sorted(base_keys - cand_keys),
        "changed": changed_sources,
        "unchanged_count": len((base_keys & cand_keys) - set(changed_sources.keys())),
    }

    verification: dict[str, Any] = {}
    if oms_bin and shutil.which(oms_bin) or (oms_bin and Path(oms_bin).exists()):
        cli_ver = oms_compat.detect_cli_version(oms_bin)
        verification["cli_version"] = cli_ver
        verification["doctor"] = oms_compat.run_doctor(oms_bin, candidate_dir)
        if cand_meta.get("exists"):
            verification["validate"] = oms_compat.run_cli_layer(
                oms_bin,
                candidate_dir,
                "project.yaml",
                "validate",
                cli_version=cli_ver,
                timeout=120,
                rerun_timeout=1800,
            )
            verification["verify_fast"] = oms_compat.run_cli_layer(
                oms_bin,
                candidate_dir,
                "project.yaml",
                "verify_fast",
                cli_version=cli_ver,
                timeout=120,
                rerun_timeout=1800,
            )
            if run_rerun:
                verification["verify_rerun"] = oms_compat.run_cli_layer(
                    oms_bin,
                    candidate_dir,
                    "project.yaml",
                    "verify_rerun",
                    cli_version=cli_ver,
                    timeout=1860,
                    rerun_timeout=1800,
                )
        else:
            verification["note"] = "candidate project.yaml not found"

    expected_crs = (entry.get("reanalyze") or {}).get("expected_crs")
    crs_ok = expected_crs in (cand_meta.get("epsg_codes") or []) if expected_crs else None

    return {
        "schema": SCHEMA,
        "generated_at": utc_now_iso(),
        "sample_id": entry["id"],
        "mode": mode,
        "target_skill": target_skill,
        "baseline_dir": str(baseline_dir),
        "candidate_dir": str(candidate_dir),
        "agent": agent_info or {},
        "baseline": {k: v for k, v in base_meta.items() if k != "sources"},
        "candidate": {k: v for k, v in cand_meta.items() if k != "sources"},
        "expected_crs": expected_crs,
        "expected_crs_present": crs_ok,
        "source_diff": source_diff,
        "invariants": (entry.get("reanalyze") or {}).get("invariants") or [],
        "verification": verification,
    }


def render_comparison_markdown(report: dict[str, Any]) -> str:
    sd = report["source_diff"]
    ver = report.get("verification") or {}
    lines = [
        f"# Reanalysis Report: `{report['sample_id']}` (`{report['mode']}`)",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        f"- **Target skill:** `{report.get('target_skill') or 'unspecified'}`",
        f"- **Candidate workspace:** `{report['candidate_dir']}`",
        f"- **Expected CRS (`{report.get('expected_crs')}`):** `{report.get('expected_crs_present')}`",
        "",
        "## Structural comparison",
        "",
        "| Field | Baseline | Candidate |",
        "| :--- | :--- | :--- |",
        f"| `schema` | `{report['baseline'].get('schema')}` | `{report['candidate'].get('schema')}` |",
        f"| `delivery.schema` | `{report['baseline'].get('delivery_schema')}` | `{report['candidate'].get('delivery_schema')}` |",
        f"| `findings.md` | `{report['baseline'].get('has_findings_md')}` | `{report['candidate'].get('has_findings_md')}` |",
        f"| Findings sidebar tab | `{report['baseline'].get('has_findings_tab')}` | `{report['candidate'].get('has_findings_tab')}` |",
        f"| Source count | `{len(report['baseline'].get('source_keys') or [])}` | `{len(report['candidate'].get('source_keys') or [])}` |",
        "",
        "## Source provenance diff",
        "",
        f"- **Added sources ({len(sd['added'])}):** {', '.join(f'`{s}`' for s in sd['added']) or 'none'}",
        f"- **Removed sources ({len(sd['removed'])}):** {', '.join(f'`{s}`' for s in sd['removed']) or 'none'}",
        f"- **Modified sources ({len(sd['changed'])}):** {', '.join(f'`{s}`' for s in sd['changed']) or 'none'}",
        f"- **Unchanged sources:** {sd['unchanged_count']}",
        "",
    ]

    if ver:
        lines.append(f"## OpenMapStack CLI verification (`{ver.get('cli_version', 'n/a')}`)")
        lines.append("")
        for lname in ("doctor", "validate", "verify_fast", "verify_rerun"):
            if lname in ver and isinstance(ver[lname], dict):
                lres = ver[lname]
                lines.append(f"- **`{lname}`:** `{lres.get('status')}` — {lres.get('summary', '')}")
        lines.append("")

    if report.get("invariants"):
        lines.append("## Analytical invariants to review")
        lines.append("")
        for inv in report["invariants"]:
            lines.append(f"- [ ] **`{inv['id']}`**: {inv['description']}")
        lines.append("")

    return "\n".join(lines)


def _format_agent_command(
    agent: str,
    *,
    agent_cmd: str | None,
    interactive: bool,
    workspace: Path,
    prompt_file: Path,
) -> str:
    template = agent_cmd
    if not template:
        preset = AGENT_PRESETS.get(agent)
        if not preset:
            raise SystemExit(f"Unknown --agent '{agent}'. Choose from {', '.join(AGENT_PRESETS)} or pass --agent-cmd.")
        template = preset["interactive"] if interactive else preset["headless"]
    if not template:
        return ""
    return template.format(
        workspace=shlex.quote(str(workspace)),
        prompt_file=shlex.quote(str(prompt_file)),
    )


def cmd_plan(args: argparse.Namespace) -> int:
    repo_root = args.repo_root.resolve()
    registry = oms_compat.load_registry(repo_root / args.registry)
    entry = get_sample_entry(registry, args.sample)
    src_rel = (entry.get("reanalyze") or {}).get("pinned_sources_dir") or f"{entry['path']}/data/source"
    pinned = list_pinned_sources(repo_root / src_rel) if args.mode in ("upgrade", "comparable") else []
    prompt = build_prompt(entry, mode=args.mode, target_skill=args.target_skill, pinned_sources=pinned)
    print(prompt)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    repo_root = args.repo_root.resolve()
    registry = oms_compat.load_registry(repo_root / args.registry)
    entry = get_sample_entry(registry, args.sample)

    if args.work_dir:
        work_dir = args.work_dir.resolve()
    else:
        work_dir = repo_root / ".openmapstack" / "reanalyze" / f"{utc_stamp()}-{args.sample}-{args.mode}"

    spec = stage_workspace(
        entry,
        repo_root=repo_root,
        mode=args.mode,
        target_skill=args.target_skill,
        work_dir=work_dir,
    )
    workspace = Path(spec["workspace_dir"])
    prompt_file = Path(spec["prompt_file"])

    cmd_str = _format_agent_command(
        args.agent,
        agent_cmd=args.agent_cmd,
        interactive=args.interactive,
        workspace=workspace,
        prompt_file=prompt_file,
    )

    print(f"Staged isolated reanalysis workspace: {work_dir}")
    print(f"  Mode         : {args.mode}")
    print(f"  Target skill : {args.target_skill}")
    print(f"  Workspace    : {workspace}")
    print(f"  Prompt file  : {prompt_file}")

    agent_info: dict[str, Any] = {
        "agent": args.agent,
        "interactive": args.interactive,
        "command": cmd_str,
        "dry_run": args.dry_run,
    }

    if args.dry_run or args.agent == "manual" or not cmd_str:
        print("\nNext steps (manual / TUI handoff):")
        print(f"  1. Open your TUI coding agent in: {workspace}")
        print(f"  2. Feed it the prompt at:        {prompt_file}")
        print(
            f"  3. When finished, evaluate with:\n"
            f"     python scripts/reanalyze.py compare {args.sample} {workspace} "
            f"--mode {args.mode} --target-skill {args.target_skill} --rerun"
        )
        # Write initial dry-run comparison baseline so artifacts always exist.
        report = compare_candidate(
            entry,
            repo_root=repo_root,
            candidate_dir=workspace,
            oms_bin=None if args.skip_verify else args.openmapstack_bin,
            run_rerun=False,
            mode=args.mode,
            target_skill=args.target_skill,
            agent_info=agent_info,
        )
        (work_dir / "reanalyze-report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (work_dir / "REANALYZE_REPORT.md").write_text(
            render_comparison_markdown(report), encoding="utf-8"
        )
        return 0

    print(f"\nInvoking agent command in {workspace}:\n  {cmd_str}\n")
    t0 = time.monotonic()
    proc = subprocess.run(cmd_str, cwd=workspace, shell=True)
    duration = round(time.monotonic() - t0, 2)
    agent_info["returncode"] = proc.returncode
    agent_info["duration_s"] = duration

    report = compare_candidate(
        entry,
        repo_root=repo_root,
        candidate_dir=workspace,
        oms_bin=None if args.skip_verify else args.openmapstack_bin,
        run_rerun=args.verify_rerun,
        mode=args.mode,
        target_skill=args.target_skill,
        agent_info=agent_info,
    )
    report_json = work_dir / "reanalyze-report.json"
    report_md = work_dir / "REANALYZE_REPORT.md"
    report_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_text = render_comparison_markdown(report)
    report_md.write_text(md_text, encoding="utf-8")
    print(md_text)
    return 0 if proc.returncode == 0 else proc.returncode


def cmd_compare(args: argparse.Namespace) -> int:
    repo_root = args.repo_root.resolve()
    registry = oms_compat.load_registry(repo_root / args.registry)
    entry = get_sample_entry(registry, args.sample)
    candidate_dir = args.candidate.resolve()
    report = compare_candidate(
        entry,
        repo_root=repo_root,
        candidate_dir=candidate_dir,
        oms_bin=None if args.skip_verify else args.openmapstack_bin,
        run_rerun=args.rerun,
        mode=args.mode,
        target_skill=args.target_skill,
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md = render_comparison_markdown(report)
    if args.markdown_output:
        args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_output.write_text(md, encoding="utf-8")
    else:
        print(md)
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--registry", type=Path, default=Path("samples.yaml"), help="Path to samples.yaml")
    p.add_argument("--repo-root", type=Path, default=Path("."), help="Repository root directory")
    sub = p.add_subparsers(dest="command", required=True)

    p_plan = sub.add_parser("plan", help="Print the generated prompt and plan without creating files")
    p_plan.add_argument("sample", help="Sample ID from samples.yaml")
    p_plan.add_argument("--mode", choices=MODES, required=True)
    p_plan.add_argument("--target-skill", default="0.6.0", help="Target OpenMapStack skill version")
    p_plan.set_defaults(handler=cmd_plan)

    p_run = sub.add_parser("run", help="Stage an isolated workspace and run (or hand off to) a TUI/CLI agent")
    p_run.add_argument("sample", help="Sample ID from samples.yaml")
    p_run.add_argument("--mode", choices=MODES, required=True)
    p_run.add_argument("--target-skill", default="0.6.0", help="Target OpenMapStack skill version")
    p_run.add_argument(
        "--agent",
        choices=tuple(AGENT_PRESETS.keys()),
        default="manual",
        help="Agent preset (default: manual TUI handoff)",
    )
    p_run.add_argument(
        "--agent-cmd",
        default=None,
        help="Custom shell command template supporting {workspace} and {prompt_file}",
    )
    p_run.add_argument(
        "--interactive",
        action="store_true",
        help="Launch the preset in interactive TUI mode instead of headless print/exec mode",
    )
    p_run.add_argument("--work-dir", type=Path, default=None, help="Explicit isolated staging directory")
    p_run.add_argument("--dry-run", action="store_true", help="Stage workspace and prompt without running agent")
    p_run.add_argument("--skip-verify", action="store_true", help="Skip post-run openmapstack CLI verification")
    p_run.add_argument("--verify-rerun", action="store_true", help="Include openmapstack verify --rerun after agent completes")
    p_run.add_argument(
        "--openmapstack-bin",
        default=shutil.which("openmapstack") or "openmapstack",
        help="Path to openmapstack executable",
    )
    p_run.set_defaults(handler=cmd_run)

    p_cmp = sub.add_parser("compare", help="Compare a completed candidate workspace against the baseline sample")
    p_cmp.add_argument("sample", help="Sample ID from samples.yaml")
    p_cmp.add_argument("candidate", type=Path, help="Path to candidate project directory")
    p_cmp.add_argument("--mode", default="unknown", help="Mode label recorded in report")
    p_cmp.add_argument("--target-skill", default=None, help="Target skill version label")
    p_cmp.add_argument("--rerun", action="store_true", help="Also run openmapstack verify --rerun on candidate")
    p_cmp.add_argument("--skip-verify", action="store_true", help="Skip openmapstack CLI checks during compare")
    p_cmp.add_argument(
        "--openmapstack-bin",
        default=shutil.which("openmapstack") or "openmapstack",
        help="Path to openmapstack executable",
    )
    p_cmp.add_argument("--output", type=Path, default=None, help="Optional JSON report path")
    p_cmp.add_argument("--markdown-output", type=Path, default=None, help="Optional Markdown report path")
    p_cmp.set_defaults(handler=cmd_compare)

    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
