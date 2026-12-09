"""OpenMapStack 0.6.0 helper facade with exact-schema pure-Python fallback.

Uses ``openmapstack.credits``, ``openmapstack.delivery``, and
``openmapstack.findings`` directly whenever the ``openmapstack`` package is
importable in the active interpreter, and falls back to byte-compatible local
implementations when executed inside an isolated virtualenv during
``openmapstack run`` or ``openmapstack verify --rerun``.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import yaml

try:
    from openmapstack.credits import credit_payload, html_credits
    from openmapstack.delivery import metadata_json, write_evidence
    from openmapstack.findings import read_findings, write_findings
except ImportError:
    def _sha256_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        return "sha256:" + digest.hexdigest()

    def _get_in(mapping: Any, *keys: str, default: Any = None) -> Any:
        cur = mapping
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur

    def _shared_semantics(project: dict[str, Any]) -> dict[str, Any]:
        presentation = dict(project.get("presentation") or {})
        for key in ("layout", "provenance_ui", "editing"):
            presentation.pop(key, None)
        if isinstance(presentation.get("map"), dict):
            presentation["map"] = dict(presentation["map"])
            presentation["map"].pop("engine_preference", None)
            presentation["map"].pop("interaction", None)
        return {
            "project_id": _get_in(project, "project", "id"),
            "interpretation": project.get("interpretation"),
            "sources": project.get("sources"),
            "overrides": project.get("overrides"),
            "processing": project.get("processing"),
            "presentation": presentation,
            "output_definitions": {
                key: value
                for key, value in (project.get("outputs") or {}).items()
                if isinstance(value, dict) and value.get("kind", "geodata") in {"geodata", "table"}
            },
            "warnings": project.get("warnings") or [],
        }

    def _view_metadata(root: Path, project: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
        analytical = {
            key: _sha256_file(root / project["outputs"][key]["path"])
            for key in target["inputs"]
        }
        semantics = json.loads(json.dumps(_shared_semantics(project), default=str))
        return {
            "schema": "openmapstack-view/v1",
            "target": target["id"],
            "kind": target["kind"],
            "semantics": semantics,
            "analytical_outputs": analytical,
        }

    def metadata_json(root: Path, project: dict[str, Any], target: dict[str, Any]) -> str:
        return json.dumps(
            _view_metadata(root, project, target), sort_keys=True, ensure_ascii=False
        ).replace("<", "\\u003c")

    def write_evidence(root: Path, project: dict[str, Any]) -> None:
        for target in _get_in(project, "delivery", "targets", default=[]) or []:
            view_path = root / project["outputs"][target["output"]]["path"]
            ev_path = root / project["outputs"][target["evidence"]]["path"]
            payload = {
                "schema": "openmapstack-delivery-evidence/v1",
                "metadata": _view_metadata(root, project, target),
                "view_sha256": _sha256_file(view_path),
            }
            ev_path.parent.mkdir(parents=True, exist_ok=True)
            ev_path.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n",
                encoding="utf-8",
            )

    def credit_payload(project: dict[str, Any], *, completed_at: str | None = None) -> dict[str, Any]:
        latest = _get_in(project, "runs", "latest")
        fallback = completed_at is None and not latest
        value = (
            completed_at
            if completed_at is not None
            else (latest.get("completed_at") if latest else _get_in(project, "project", "updated_at"))
        )
        timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00")).isoformat()
        return {
            "author": dict(project["project"]["author"]),
            "generated_with": dict(project["project"]["generated_with"]),
            "analysis_at": timestamp,
            "fallback": fallback,
        }

    def html_credits(payload: dict[str, Any]) -> str:
        esc = html.escape
        author, tool = payload["author"], payload["generated_with"]
        timestamp = payload["analysis_at"]
        clock_source = "project.updated_at" if payload["fallback"] else "runs.latest.completed_at"
        fallback = " (project updated time; no canonical run yet)" if payload["fallback"] else ""
        website = (
            f' · <a data-oms-credit="author-url" href="{esc(author["url"], quote=True)}">Author website</a>'
            if author.get("url")
            else ""
        )
        return (
            f'<section data-openmapstack-credits aria-label="Delivery credits">'
            f'<p>Generated with AI using the free <a data-oms-credit="toolkit" href="{esc(tool["url"], quote=True)}">OpenMapStack</a> toolkit.</p>'
            f'<p>Analysis made: <time data-oms-credit="analysis" data-oms-clock-source="{clock_source}" datetime="{esc(timestamp, quote=True)}">{esc(timestamp)}</time>{fallback}</p>'
            f'<p>Author: <a data-oms-credit="author" href="mailto:{quote(author["email"], safe="@+.-_")}">{esc(author["name"])} ({esc(author["email"])})</a>{website}</p></section>'
        )

    def _declared_paths_for_output(output: dict[str, Any]) -> list[str]:
        base = Path(output["path"])
        rels = [base.as_posix()]
        for fmt in output.get("downloads") or []:
            rels.append(base.with_suffix("." + fmt).as_posix())
        return sorted(set(rels))

    def _link(root: Path, document: Path, target: Path) -> str:
        return quote(Path(os.path.relpath(target, document.parent)).as_posix(), safe="/.-_")

    def _render_findings(root: Path, document: Path, metadata: dict[str, Any]) -> str:
        lines = [
            "# Findings",
            "",
            metadata["question"],
            "",
            f"Scope: {metadata['scope']}. Run: `{metadata['run_id']}`. "
            f"Validation: **{metadata['validation']['status']}**.",
            "",
        ]
        for item in metadata["findings"]:
            lines.extend([f"## {item['id']}", "", item["statement"], "", "Evidence:", ""])
            for key in item["evidence"]:
                entry = metadata["evidence"][key]
                for file in entry["files"]:
                    href = _link(root, document, root / file["path"])
                    label = (
                        key
                        if file["path"] == entry["definition"]["path"]
                        else f"{key} ({Path(file['path']).suffix[1:]})"
                    )
                    lines.append(f"- [{label}]({href})")
            for limitation in item.get("limitations", []):
                lines.extend(["", f"Limitation: {limitation}"])
            lines.append("")
        lines.extend(["## Assumptions and limitations", ""])
        for assumption in metadata["assumptions"]:
            lines.append(f"- {assumption['statement']} {assumption['rationale']}")
        for warning in metadata["warnings"]:
            lines.append(f"- {warning['statement']}")
        lines.extend(
            [
                "",
                f"[Project, sources and definitions]({_link(root, document, root / 'project.yaml')})",
                f" · [Validation report]({_link(root, document, root / metadata['validation_report'])})",
                "",
            ]
        )
        return "\n".join(lines)

    def write_findings(
        root: Path,
        project: dict[str, Any],
        *,
        report: dict[str, Any],
        scope: str,
        findings: list[dict[str, Any]],
        validation_report: str = "validation/latest-report.json",
    ) -> Path:
        path = root / project["outputs"][project["findings"]["output"]]["path"]
        evidence: dict[str, Any] = {}
        for item in findings:
            for key in item.get("evidence", []):
                output = project["outputs"][key]
                rels = _declared_paths_for_output(output)
                evidence[key] = {
                    "definition": output,
                    "files": [{"path": r, "sha256": _sha256_file(root / r)} for r in rels],
                }
        context_encoded = json.dumps(
            _shared_semantics(project), sort_keys=True, default=str, ensure_ascii=False
        ).encode()
        metadata = {
            "schema": "openmapstack-findings/v1",
            "project_id": project["project"]["id"],
            "question": project["project"]["question"],
            "run_id": report["run_id"],
            "scope": scope,
            "validation": {
                "status": report["status"],
                "checks": [{"id": c["id"], "status": c["status"]} for c in report["checks"]],
            },
            "validation_report": validation_report,
            "context_sha256": "sha256:" + hashlib.sha256(context_encoded).hexdigest(),
            "assumptions": _get_in(project, "interpretation", "assumptions", default=[]),
            "warnings": project.get("warnings") or [],
            "findings": findings,
            "evidence": evidence,
        }
        text = (
            "---\n"
            + yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True)
            + "---\n"
            + _render_findings(root, path, metadata)
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read_findings(root: Path, project: dict[str, Any]) -> dict[str, Any] | None:
        if "findings" not in project:
            return None
        rel = project["outputs"][project["findings"]["output"]]["path"]
        path = root / rel
        if not path.is_file():
            return None
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        if not text.startswith("---\n") or "\n---\n" not in text[4:]:
            return None
        header, body = text[4:].split("\n---\n", 1)
        metadata = yaml.safe_load(header)
        return {
            "path": rel,
            "frontmatter_yaml": header.strip(),
            "metadata": json.loads(json.dumps(metadata, default=str)),
            "markdown": body.strip(),
        }
