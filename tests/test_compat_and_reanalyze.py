"""Unit tests for samples.yaml, scripts/oms_compat.py, and scripts/reanalyze.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import oms_compat  # noqa: E402
import reanalyze  # noqa: E402


class RegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = oms_compat.load_registry(REPO_ROOT / "samples.yaml")
        self.index_html = (REPO_ROOT / "index.html").read_text(encoding="utf-8")

    def test_every_local_sample_exists_and_matches_gallery_marker(self) -> None:
        seen_ids: set[str] = set()
        for entry in self.registry["samples"]:
            sid = entry["id"]
            self.assertNotIn(sid, seen_ids)
            seen_ids.add(sid)
            self.assertIn(f"<!-- oms-meta:start:{sid} -->", self.index_html)
            self.assertIn(f"<!-- oms-meta:end:{sid} -->", self.index_html)
            if entry["kind"] == "local":
                self.assertTrue((REPO_ROOT / entry["path"]).is_dir(), sid)
                self.assertTrue((REPO_ROOT / entry["project_file"]).is_file(), sid)
                self.assertIn("reanalyze", entry, sid)
                self.assertTrue(entry["reanalyze"].get("prompt"), sid)

    def test_every_repo_project_yaml_is_registered(self) -> None:
        registered = {
            entry["path"]
            for entry in self.registry["samples"]
            if entry.get("kind") == "local"
        }
        discovered = {
            p.parent.name for p in REPO_ROOT.glob("*/project.yaml")
        }
        self.assertEqual(discovered, registered)


class CompatRenderingTests(unittest.TestCase):
    def test_gallery_update_and_unexpected_failure_policy(self) -> None:
        fake_report = {
            "schema": oms_compat.SCHEMA,
            "generated_at": "2026-12-07T00:00:00Z",
            "git_sha": "abcdef0",
            "cli_version": "0.6.0",
            "cli_ref": "openmapstack==0.6.0",
            "layers_executed": ["doctor", "validate", "verify_fast"],
            "doctor": {"status": "passed", "summary": "3 tools probed"},
            "samples": {
                "tallinn-tram-options": {
                    "id": "tallinn-tram-options",
                    "title": "Tallinn new tram line options",
                    "kind": "local",
                    "tier": "canary",
                    "skills": {"created_with": "0.5.0", "upgraded_to": None},
                    "baseline_mode": "committed_artifacts",
                    "note": "clean",
                    "layers": {
                        "doctor": {"status": "passed", "cli_version": "0.6.0", "summary": "ok"},
                        "validate": {"status": "warning", "cli_version": "0.6.0", "counts": {"passed": 50, "failed": 0}, "summary": "50 passed"},
                        "verify_fast": {"status": "warning", "cli_version": "0.6.0", "counts": {"passed": 57, "failed": 0}, "summary": "57 passed"},
                        "verify_rerun": {"status": "not_run", "cli_version": "0.6.0", "summary": "not run"},
                    },
                },
                "pv-location": {
                    "id": "pv-location",
                    "title": "Solar Atlas",
                    "kind": "local",
                    "tier": "canary",
                    "skills": {"created_with": "0.5.0-dev@a3df1cb8", "upgraded_to": None},
                    "baseline_mode": "requires_build",
                    "note": "dist/ gitignored",
                    "layers": {
                        "doctor": {"status": "passed", "cli_version": "0.6.0", "summary": "ok"},
                        "validate": {"status": "failed", "cli_version": "0.6.0", "counts": {"passed": 10, "failed": 2}, "summary": "2 failed"},
                        "verify_fast": {"status": "failed", "cli_version": "0.6.0", "counts": {"passed": 10, "failed": 2}, "summary": "2 failed"},
                        "verify_rerun": {"status": "not_run", "cli_version": "0.6.0", "summary": "not run"},
                    },
                },
                "tartu-sillad": {
                    "id": "tartu-sillad",
                    "title": "Tartu bridge analysis",
                    "kind": "external",
                    "tier": "external",
                    "skills": {"created_with": "external", "upgraded_to": None},
                    "baseline_mode": "external",
                    "note": "Cloudflare Worker",
                    "layers": {
                        k: {"status": "external", "cli_version": "0.6.0", "summary": "external"}
                        for k in oms_compat.ALL_LAYERS
                    },
                },
            },
        }

        # Non-strict mode tolerates requires_build preconditions, catches committed 0.5+ failures.
        self.assertEqual(oms_compat.check_unexpected_failures(fake_report), [])
        self.assertEqual(len(oms_compat.check_unexpected_failures(fake_report, strict_all=True)), 2)

        md = oms_compat.render_markdown_summary(fake_report)
        self.assertIn("CLI 0.6.0", md)
        self.assertIn("tallinn-tram-options", md)

        with tempfile.TemporaryDirectory() as tmp:
            gal = Path(tmp) / "index.html"
            gal.write_text((REPO_ROOT / "index.html").read_text(encoding="utf-8"), encoding="utf-8")
            updated = oms_compat.update_gallery_html(gal, fake_report)
            self.assertEqual(updated, 3)
            rendered = gal.read_text(encoding="utf-8")
            self.assertIn("CLI 0.6.0", rendered)
            self.assertIn("doctor ✓", rendered)
            self.assertIn("fast !", rendered)
            self.assertIn("rerun —", rendered)
            self.assertIn('id="compat-metadata"', rendered)


class ReanalyzeHarnessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = oms_compat.load_registry(REPO_ROOT / "samples.yaml")
        self.entry = reanalyze.get_sample_entry(self.registry, "tartu-school-walk")

    def test_stage_all_three_modes_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)

            # 1. upgrade mode copies project + sources
            spec_up = reanalyze.stage_workspace(
                self.entry,
                repo_root=REPO_ROOT,
                mode="upgrade",
                target_skill="0.6.0",
                work_dir=base / "upgrade",
            )
            ws_up = Path(spec_up["workspace_dir"])
            self.assertTrue((ws_up / "project.yaml").is_file())
            self.assertTrue((ws_up / "data" / "source").is_dir())
            self.assertIn("Surgical Upgrade", Path(spec_up["prompt_file"]).read_text(encoding="utf-8"))

            # 2. comparable mode copies ONLY data/source (no project.yaml/pipeline.py)
            spec_cmp = reanalyze.stage_workspace(
                self.entry,
                repo_root=REPO_ROOT,
                mode="comparable",
                target_skill="0.6.0",
                work_dir=base / "comparable",
            )
            ws_cmp = Path(spec_cmp["workspace_dir"])
            self.assertFalse((ws_cmp / "project.yaml").exists())
            self.assertTrue((ws_cmp / "data" / "source").is_dir())
            self.assertGreater(spec_cmp["pinned_source_count"], 0)
            self.assertIn("Locked Sources", Path(spec_cmp["prompt_file"]).read_text(encoding="utf-8"))

            # 3. full mode creates empty workspace
            spec_full = reanalyze.stage_workspace(
                self.entry,
                repo_root=REPO_ROOT,
                mode="full",
                target_skill="0.6.0",
                work_dir=base / "full",
            )
            ws_full = Path(spec_full["workspace_dir"])
            self.assertEqual(list(ws_full.iterdir()), [])
            self.assertEqual(spec_full["pinned_source_count"], 0)
            self.assertIn("Open Source Discovery", Path(spec_full["prompt_file"]).read_text(encoding="utf-8"))

            # 4. compare works without openmapstack binary when skipped
            cmp_report = reanalyze.compare_candidate(
                self.entry,
                repo_root=REPO_ROOT,
                candidate_dir=ws_up,
                oms_bin=None,
                mode="upgrade",
                target_skill="0.6.0",
            )
            self.assertEqual(cmp_report["schema"], reanalyze.SCHEMA)
            self.assertEqual(cmp_report["source_diff"]["added"], [])
            self.assertEqual(cmp_report["source_diff"]["removed"], [])
            self.assertTrue(cmp_report["expected_crs_present"])
            md = reanalyze.render_comparison_markdown(cmp_report)
            self.assertIn("Reanalysis Report: `tartu-school-walk`", md)

    def test_compat_latest_json_exists_and_valid_when_present(self) -> None:
        latest = REPO_ROOT / "compat" / "latest.json"
        if latest.exists():
            data = json.loads(latest.read_text(encoding="utf-8"))
            self.assertEqual(data.get("schema"), oms_compat.SCHEMA)
            self.assertIn("samples", data)
            self.assertIn("tartu-school-walk", data["samples"])


if __name__ == "__main__":
    unittest.main()
