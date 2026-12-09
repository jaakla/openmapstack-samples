#!/usr/bin/env python3
"""Run OpenMapStack CLI compatibility layers across registered samples.

Supports four verification layers without LLM tokens:
  - doctor       : ``openmapstack doctor --no-browser-probe --json``
  - validate     : ``openmapstack validate <project.yaml> --json``
  - verify_fast  : ``openmapstack verify <project.yaml> --fast --json``
  - verify_rerun : ``openmapstack verify <project.yaml> --rerun --json``

Outputs a machine-readable JSON snapshot (``compat/latest.json``), an optional
Markdown summary (for GitHub Actions ``$GITHUB_STEP_SUMMARY``), and optionally
updates the compact OpenMapStack version/compatibility metadata in ``index.html``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover - runtime dependency check
    raise SystemExit(
        "PyYAML is required to run scripts/oms_compat.py "
        "(run it with the same Python environment that has openmapstack installed)."
    ) from exc

SCHEMA = "openmapstack-samples-compat/v1"
ALL_LAYERS = ("doctor", "validate", "verify_fast", "verify_rerun")
DEFAULT_LAYERS = ("doctor", "validate", "verify_fast")
PRECONDITION_MODES = {"requires_build", "requires_raw_sources", "requires_lfs"}


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def git_head_sha(repo_root: Path) -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=repo_root,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return out or None
    except Exception:
        return None


def load_registry(registry_path: Path) -> dict[str, Any]:
    data = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("samples"), list):
        raise ValueError(f"Invalid samples registry: {registry_path}")
    return data


def detect_cli_version(oms_bin: str) -> str:
    proc = subprocess.run(
        [oms_bin, "--version"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    raw = (proc.stdout or proc.stderr or "").strip()
    m = re.search(r"(\d+\.\d+\.\d+(?:[a-zA-Z0-9.\-+]+)?)", raw)
    return m.group(1) if m else (raw or "unknown")


def _parse_json_stdout(stdout: str) -> dict[str, Any] | None:
    text = (stdout or "").strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        # Some tools may emit warnings before JSON; attempt to parse from first '{'.
        idx = text.find("{")
        if idx >= 0:
            try:
                parsed = json.loads(text[idx:])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
        return None


def run_doctor(oms_bin: str, repo_root: Path, *, timeout: int = 45) -> dict[str, Any]:
    checked_at = utc_now_iso()
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [oms_bin, "doctor", "--no-browser-probe", "--json"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "error",
            "checked_at": checked_at,
            "duration_s": round(time.monotonic() - t0, 2),
            "summary": f"timed out after {timeout}s",
            "tools_available": [],
        }

    duration = round(time.monotonic() - t0, 2)
    payload = _parse_json_stdout(proc.stdout)
    if not payload:
        return {
            "status": "error" if proc.returncode != 0 else "passed",
            "checked_at": checked_at,
            "duration_s": duration,
            "returncode": proc.returncode,
            "summary": (proc.stderr or proc.stdout or "no JSON output").strip()[:200],
            "tools_available": [],
        }

    tools = payload.get("tools") or {}
    available: list[str] = []
    total_tools = 0
    if isinstance(tools, dict):
        total_tools = len(tools)
        for name, info in sorted(tools.items()):
            if isinstance(info, dict) and (info.get("status") == "available" or info.get("available")):
                available.append(name)
    raw_status = str(payload.get("status") or ("passed" if proc.returncode == 0 else "failed"))
    # Normalize doctor status ("ok" -> "passed") for consistent layer badges.
    status = "passed" if raw_status in ("ok", "passed", "healthy") else raw_status
    return {
        "status": status,
        "package_version": payload.get("package_version"),
        "checked_at": checked_at,
        "duration_s": duration,
        "returncode": proc.returncode,
        "tools_available": available,
        "tools_total": total_tools,
        "summary": f"{len(available)}/{total_tools} optional GIS tools available ({raw_status})",
    }


def _extract_failure_samples(payload: dict[str, Any], limit: int = 5) -> list[dict[str, str]]:
    checks = payload.get("checks")
    if not isinstance(checks, list):
        return []
    out: list[dict[str, str]] = []
    for item in checks:
        if not isinstance(item, dict):
            continue
        if item.get("status") != "failed":
            continue
        out.append(
            {
                "check": str(item.get("check") or item.get("id") or "unknown"),
                "code": str(item.get("code") or ""),
                "message": str(item.get("message") or "")[:180],
            }
        )
        if len(out) >= limit:
            break
    return out


def run_cli_layer(
    oms_bin: str,
    repo_root: Path,
    project_file: str,
    layer: str,
    *,
    cli_version: str,
    timeout: int,
    rerun_timeout: int,
) -> dict[str, Any]:
    checked_at = utc_now_iso()
    if layer == "validate":
        cmd = [oms_bin, "validate", project_file, "--json"]
    elif layer == "verify_fast":
        cmd = [oms_bin, "verify", project_file, "--fast", "--json"]
    elif layer == "verify_rerun":
        cmd = [
            oms_bin,
            "verify",
            project_file,
            "--rerun",
            "--rerun-timeout",
            str(rerun_timeout),
            "--json",
        ]
    else:
        raise ValueError(f"Unsupported layer: {layer}")

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "error",
            "cli_version": cli_version,
            "checked_at": checked_at,
            "duration_s": round(time.monotonic() - t0, 2),
            "summary": f"timed out after {timeout}s",
        }

    duration = round(time.monotonic() - t0, 2)
    payload = _parse_json_stdout(proc.stdout)
    if not payload:
        return {
            "status": "error" if proc.returncode != 0 else "passed",
            "cli_version": cli_version,
            "checked_at": checked_at,
            "duration_s": duration,
            "returncode": proc.returncode,
            "summary": (proc.stderr or proc.stdout or "no JSON output").strip()[:220],
        }

    counts = payload.get("counts") if isinstance(payload.get("counts"), dict) else {}
    status = str(payload.get("status") or ("passed" if proc.returncode == 0 else "failed"))
    failures = _extract_failure_samples(payload)
    passed = counts.get("passed", 0)
    warn = counts.get("warning", 0)
    nt = counts.get("not_testable", 0)
    failed = counts.get("failed", 0)
    summary = f"{passed} passed, {warn} warning, {nt} not_testable, {failed} failed"
    result: dict[str, Any] = {
        "status": status,
        "cli_version": cli_version,
        "checked_at": checked_at,
        "duration_s": duration,
        "returncode": proc.returncode,
        "counts": counts,
        "summary": summary,
    }
    if failures:
        result["sample_failures"] = failures
    return result


def evaluate_samples(
    registry: dict[str, Any],
    *,
    repo_root: Path,
    oms_bin: str,
    cli_ref: str | None,
    layers: tuple[str, ...],
    selected_ids: set[str] | None,
    layer_timeout: int,
    rerun_timeout: int,
    include_ineligible_rerun: bool,
    previous_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cli_version = detect_cli_version(oms_bin)
    doctor_result: dict[str, Any]
    if "doctor" in layers:
        doctor_result = run_doctor(oms_bin, repo_root)
    else:
        doctor_result = {"status": "not_run", "summary": "doctor layer not selected"}

    prev_samples = (previous_report or {}).get("samples") or {}
    results: dict[str, Any] = {}

    for entry in registry["samples"]:
        sid = entry["id"]
        kind = entry.get("kind", "local")
        skills = entry.get("skills") or {}
        compat_cfg = entry.get("compat") or {}
        baseline_mode = compat_cfg.get("baseline_mode", "committed_artifacts")
        rerun_eligible = bool(compat_cfg.get("rerun_eligible_ci", False))

        sample_record: dict[str, Any] = {
            "id": sid,
            "title": entry.get("title", sid),
            "kind": kind,
            "tier": entry.get("tier", "sentinel"),
            "app_type": entry.get("app_type", "unknown"),
            "skills": {
                "created_with": skills.get("created_with"),
                "created_at": skills.get("created_at"),
                "upgraded_to": skills.get("upgraded_to"),
                "upgraded_at": skills.get("upgraded_at"),
                "pinned_cli": skills.get("pinned_cli"),
            },
            "baseline_mode": baseline_mode,
            "note": compat_cfg.get("note"),
            "layers": {},
        }

        if kind != "local" or not entry.get("project_file"):
            for lname in ALL_LAYERS:
                sample_record["layers"][lname] = {
                    "status": "external",
                    "cli_version": cli_version,
                    "summary": compat_cfg.get("note") or "external demo",
                }
            results[sid] = sample_record
            continue

        if selected_ids and sid not in selected_ids:
            if sid in prev_samples:
                results[sid] = prev_samples[sid]
            else:
                for lname in ALL_LAYERS:
                    sample_record["layers"][lname] = {
                        "status": "not_run",
                        "cli_version": cli_version,
                        "summary": "excluded by --samples filter",
                    }
                results[sid] = sample_record
            continue

        sample_record["layers"]["doctor"] = {
            "status": doctor_result["status"],
            "cli_version": cli_version,
            "checked_at": doctor_result.get("checked_at"),
            "summary": doctor_result.get("summary", ""),
        }

        project_file = entry["project_file"]
        for lname in ("validate", "verify_fast", "verify_rerun"):
            if lname not in layers:
                # Preserve prior layer result only if it was tested with the same CLI version.
                prev_layer = ((prev_samples.get(sid) or {}).get("layers") or {}).get(lname)
                if (
                    isinstance(prev_layer, dict)
                    and prev_layer.get("cli_version") == cli_version
                    and prev_layer.get("status") not in (None, "not_run")
                ):
                    sample_record["layers"][lname] = prev_layer
                else:
                    sample_record["layers"][lname] = {
                        "status": "not_run",
                        "cli_version": cli_version,
                        "summary": "layer not run in this invocation",
                    }
                continue

            if lname == "verify_rerun" and not rerun_eligible and not include_ineligible_rerun:
                sample_record["layers"][lname] = {
                    "status": "skipped_precondition",
                    "cli_version": cli_version,
                    "checked_at": utc_now_iso(),
                    "summary": compat_cfg.get("note") or f"rerun skipped ({baseline_mode})",
                }
                continue

            timeout = rerun_timeout + 60 if lname == "verify_rerun" else layer_timeout
            sample_record["layers"][lname] = run_cli_layer(
                oms_bin,
                repo_root,
                project_file,
                lname,
                cli_version=cli_version,
                timeout=timeout,
                rerun_timeout=rerun_timeout,
            )

        results[sid] = sample_record

    return {
        "schema": SCHEMA,
        "generated_at": utc_now_iso(),
        "git_sha": git_head_sha(repo_root),
        "cli_version": cli_version,
        "cli_ref": cli_ref or f"openmapstack=={cli_version}",
        "layers_executed": list(layers),
        "doctor": doctor_result,
        "samples": results,
    }


def _status_badge_md(status: str, counts: dict[str, Any] | None = None) -> str:
    icons = {
        "passed": "✅ pass",
        "warning": "⚠️ warn",
        "degraded": "⚠️ degraded",
        "failed": "❌ fail",
        "error": "💥 err",
        "not_testable": "⚪ n/a",
        "not_run": "➖ —",
        "skipped_precondition": "⏭️ skip",
        "external": "🌐 ext",
    }
    label = icons.get(status, status)
    if counts and status in ("passed", "warning", "failed"):
        p = counts.get("passed", 0)
        f = counts.get("failed", 0)
        return f"{label} ({p}✓/{f}✗)"
    return label


def render_markdown_summary(report: dict[str, Any]) -> str:
    lines = [
        f"## OpenMapStack Compatibility Report (`CLI {report['cli_version']}`)",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        f"- **CLI ref:** `{report['cli_ref']}`",
        f"- **Layers executed:** `{', '.join(report['layers_executed'])}`",
        f"- **Doctor:** `{report['doctor'].get('status')}` — {report['doctor'].get('summary', '')}",
        "",
        "| Sample | Tier | Created | Upgraded | `doctor` | `validate` | `verify --fast` | `verify --rerun` | Notes |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for sid, rec in report["samples"].items():
        sk = rec["skills"]
        layers = rec["layers"]
        created = sk.get("created_with") or "—"
        upgraded = sk.get("upgraded_to") or "—"
        doc_cell = _status_badge_md(layers["doctor"]["status"])
        val_cell = _status_badge_md(layers["validate"]["status"], layers["validate"].get("counts"))
        vf_cell = _status_badge_md(layers["verify_fast"]["status"], layers["verify_fast"].get("counts"))
        vr_cell = _status_badge_md(layers["verify_rerun"]["status"], layers["verify_rerun"].get("counts"))
        note = (rec.get("note") or "").replace("|", "\\|")
        lines.append(
            f"| `{sid}` | {rec['tier']} | `{created}` | `{upgraded}` | "
            f"{doc_cell} | {val_cell} | {vf_cell} | {vr_cell} | {note} |"
        )
    lines.append("")
    return "\n".join(lines)


def _pill_class(status: str, baseline_mode: str) -> str:
    if status == "passed":
        return "oms-pill oms-pass"
    if status in ("warning", "degraded"):
        return "oms-pill oms-warn"
    if status in ("failed", "error"):
        if baseline_mode in PRECONDITION_MODES:
            return "oms-pill oms-precond"
        return "oms-pill oms-fail"
    return "oms-pill oms-muted"


def _pill_symbol(status: str, baseline_mode: str) -> str:
    if status == "passed":
        return "✓"
    if status in ("warning", "degraded"):
        return "!"
    if status in ("failed", "error"):
        return "△" if baseline_mode in PRECONDITION_MODES else "×"
    if status == "skipped_precondition":
        return "·"
    return "—"


def render_card_meta_html(rec: dict[str, Any], cli_version: str) -> str:
    sk = rec["skills"]
    created = html.escape(str(sk.get("created_with") or "—"))
    upgraded_raw = sk.get("upgraded_to")
    upgraded = html.escape(str(upgraded_raw)) if upgraded_raw else "—"
    upgraded_cls = "oms-val oms-upgraded" if upgraded_raw else "oms-val"

    if rec.get("kind") != "local":
        note = html.escape(str(rec.get("note") or "Hosted externally."))
        return (
            f'<div class="oms-meta" lang="en" aria-label="OpenMapStack skill metadata">'
            f'<div class="oms-meta-row">'
            f'<span class="oms-kv"><span class="oms-k">Created</span> <span class="oms-val">{created}</span></span>'
            f'<span class="oms-kv"><span class="oms-k">Upgraded</span> <span class="{upgraded_cls}">{upgraded}</span></span>'
            f'<span class="oms-pill oms-muted" title="{note}">external</span>'
            f"</div></div>"
        )

    baseline_mode = str(rec.get("baseline_mode") or "committed_artifacts")
    note_suffix = f" ({rec['note']})" if rec.get("note") else ""
    layer_defs = [
        ("doctor", "doctor"),
        ("validate", "validate"),
        ("verify_fast", "verify --fast"),
        ("verify_rerun", "verify --rerun"),
    ]
    pills: list[str] = []
    for key, label in layer_defs:
        layer = rec["layers"].get(key) or {"status": "not_run", "summary": "not run"}
        st = str(layer.get("status") or "not_run")
        lver = str(layer.get("cli_version") or cli_version)
        summary = str(layer.get("summary") or st)
        tip = f"{label} (CLI {lver}): {st} — {summary}"
        if st in ("failed", "error") and baseline_mode in PRECONDITION_MODES:
            tip += note_suffix
        cls = _pill_class(st, baseline_mode)
        sym = _pill_symbol(st, baseline_mode)
        short = {"doctor": "doctor", "validate": "validate", "verify_fast": "fast", "verify_rerun": "rerun"}[key]
        pills.append(
            f'<span class="{cls}" title="{html.escape(tip, quote=True)}">'
            f"{html.escape(short)} {sym}</span>"
        )

    cli_label = html.escape(cli_version)
    return (
        f'<div class="oms-meta" lang="en" aria-label="OpenMapStack skill and CLI compatibility metadata">'
        f'<div class="oms-meta-row">'
        f'<span class="oms-kv"><span class="oms-k">Created</span> <span class="oms-val">{created}</span></span>'
        f'<span class="oms-kv"><span class="oms-k">Upgraded</span> <span class="{upgraded_cls}">{upgraded}</span></span>'
        f"</div>"
        f'<div class="oms-meta-row">'
        f'<span class="oms-k">CLI {cli_label}</span>'
        f'<span class="oms-pills">{"".join(pills)}</span>'
        f"</div>"
        f"</div>"
    )


def update_gallery_html(gallery_path: Path, report: dict[str, Any]) -> int:
    content = gallery_path.read_text(encoding="utf-8")
    updated = 0
    cli_version = str(report.get("cli_version") or "unknown")

    for sid, rec in report["samples"].items():
        start_marker = f"<!-- oms-meta:start:{sid} -->"
        end_marker = f"<!-- oms-meta:end:{sid} -->"
        pattern = re.compile(
            re.escape(start_marker) + r".*?" + re.escape(end_marker),
            re.S,
        )
        snippet = f"{start_marker}{render_card_meta_html(rec, cli_version)}{end_marker}"
        if pattern.search(content):
            content = pattern.sub(lambda _: snippet, content, count=1)
            updated += 1

    # Also update embedded JSON metadata script if present.
    compact_meta = {
        "schema": report["schema"],
        "generated_at": report["generated_at"],
        "cli_version": report["cli_version"],
        "cli_ref": report["cli_ref"],
        "doctor_status": report["doctor"].get("status"),
        "samples": {
            sid: {
                "created_with": rec["skills"].get("created_with"),
                "upgraded_to": rec["skills"].get("upgraded_to"),
                "tier": rec.get("tier"),
                "baseline_mode": rec.get("baseline_mode"),
                "layers": {
                    k: {"status": v.get("status"), "cli_version": v.get("cli_version")}
                    for k, v in rec["layers"].items()
                },
            }
            for sid, rec in report["samples"].items()
        },
    }
    json_blob = json.dumps(compact_meta, separators=(",", ":"), ensure_ascii=False)
    meta_pattern = re.compile(
        r'(<script id="compat-metadata" type="application/json">).*?(</script>)',
        re.S,
    )
    if meta_pattern.search(content):
        content = meta_pattern.sub(lambda m: f"{m.group(1)}{json_blob}{m.group(2)}", content, count=1)

    gallery_path.write_text(content, encoding="utf-8")
    return updated


def check_unexpected_failures(report: dict[str, Any], *, strict_all: bool = False) -> list[str]:
    problems: list[str] = []
    for sid, rec in report["samples"].items():
        if rec.get("kind") != "local":
            continue
        baseline_mode = rec.get("baseline_mode")
        if not strict_all and baseline_mode in PRECONDITION_MODES:
            continue
        # Legacy pre-0.5 committed samples (like tartu-school-walk at 0.4.0) are tracked
        # unless upgraded_to >= tested cli_version or strict_all is requested.
        created = str((rec.get("skills") or {}).get("created_with") or "")
        upgraded = (rec.get("skills") or {}).get("upgraded_to")
        is_legacy_04 = created.startswith("0.4.") and not upgraded
        if not strict_all and is_legacy_04:
            continue
        for lname in ("validate", "verify_fast", "verify_rerun"):
            layer = rec["layers"].get(lname) or {}
            if layer.get("status") in ("failed", "error"):
                problems.append(f"{sid}.{lname}: {layer.get('status')} ({layer.get('summary')})")
    return problems


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry", type=Path, default=Path("samples.yaml"), help="Path to samples.yaml")
    p.add_argument("--repo-root", type=Path, default=Path("."), help="Repository root directory")
    p.add_argument(
        "--openmapstack-bin",
        default=shutil.which("openmapstack") or "openmapstack",
        help="Path to openmapstack executable",
    )
    p.add_argument("--cli-ref", default=None, help="Human-readable pip/git ref recorded in report")
    p.add_argument(
        "--layers",
        default=",".join(DEFAULT_LAYERS),
        help=f"Comma-separated layers from {','.join(ALL_LAYERS)} (default: {','.join(DEFAULT_LAYERS)})",
    )
    p.add_argument("--samples", default=None, help="Optional comma-separated sample IDs to check")
    p.add_argument("--layer-timeout", type=int, default=120, help="Per-check timeout in seconds (default: 120)")
    p.add_argument("--rerun-timeout", type=int, default=1800, help="Timeout for verify --rerun (default: 1800)")
    p.add_argument(
        "--include-ineligible-rerun",
        action="store_true",
        help="Also run verify --rerun on samples marked rerun_eligible_ci: false",
    )
    p.add_argument("--output", type=Path, default=Path("compat/latest.json"), help="Output JSON report path")
    p.add_argument("--markdown-summary", type=Path, default=None, help="Optional Markdown summary output path")
    p.add_argument("--update-gallery", type=Path, default=None, help="Optional index.html path to update in place")
    p.add_argument(
        "--fail-on-unexpected",
        action="store_true",
        help="Exit non-zero if committed 0.5+/upgraded samples fail checked layers",
    )
    p.add_argument(
        "--strict-all",
        action="store_true",
        help="With --fail-on-unexpected, treat every local sample failure as fatal",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    registry_path = (repo_root / args.registry) if not args.registry.is_absolute() else args.registry
    registry = load_registry(registry_path)

    layers = tuple(x.strip() for x in args.layers.split(",") if x.strip())
    unknown_layers = [x for x in layers if x not in ALL_LAYERS]
    if unknown_layers:
        raise SystemExit(f"Unknown layers: {unknown_layers}. Allowed: {ALL_LAYERS}")

    selected_ids = (
        {x.strip() for x in args.samples.split(",") if x.strip()} if args.samples else None
    )

    output_path = (repo_root / args.output) if not args.output.is_absolute() else args.output
    previous_report = None
    if output_path.exists():
        try:
            previous_report = json.loads(output_path.read_text(encoding="utf-8"))
        except Exception:
            previous_report = None

    report = evaluate_samples(
        registry,
        repo_root=repo_root,
        oms_bin=args.openmapstack_bin,
        cli_ref=args.cli_ref,
        layers=layers,
        selected_ids=selected_ids,
        layer_timeout=args.layer_timeout,
        rerun_timeout=args.rerun_timeout,
        include_ineligible_rerun=args.include_ineligible_rerun,
        previous_report=previous_report,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    md = render_markdown_summary(report)
    if args.markdown_summary:
        md_path = (
            (repo_root / args.markdown_summary)
            if not args.markdown_summary.is_absolute()
            else args.markdown_summary
        )
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(md, encoding="utf-8")
    else:
        print(md)

    if args.update_gallery:
        gal_path = (
            (repo_root / args.update_gallery)
            if not args.update_gallery.is_absolute()
            else args.update_gallery
        )
        count = update_gallery_html(gal_path, report)
        print(f"Updated {count} sample cards in {gal_path}", file=sys.stderr)

    if args.fail_on_unexpected:
        problems = check_unexpected_failures(report, strict_all=args.strict_all)
        if problems:
            print("Unexpected compatibility failures:", file=sys.stderr)
            for prob in problems:
                print(f"  - {prob}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
