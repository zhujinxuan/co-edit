import json
import tempfile
import unittest
from pathlib import Path

from co_edit.workspace import WorkspaceSnapshot, load_workspace, load_workspace_snapshot
from tests.test_core_cli import write_docx


class WorkspaceSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.manifest_path = self.root / "coedit.json"
        self.group_path = self.root / "main.json"
        self.manifest = {"groups": [{"id": "main", "file": "main.json"}]}
        self.manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")

    def load(self, *hunks: dict) -> WorkspaceSnapshot:
        self.group_path.write_text(json.dumps(hunks, ensure_ascii=False), encoding="utf-8")
        return load_workspace_snapshot(self.root, assets_dir=None)

    def test_old_hunks_and_callback_fields_load_together(self) -> None:
        snapshot = self.load(
            {"id": "legacy", "proposal": "Draft"},
            {"id": "revised", "round": 2, "agent_reply": "Corrected the units", "reply_history": [
                {"round": 1, "comment": "Check the units", "reply": "Using MW", "at": "2026-12-11T09:00:00Z"},
                {"round": 2, "reply": "Corrected the units"},
            ]},
        )
        legacy, revised = snapshot.hunks["legacy"], snapshot.hunks["revised"]
        self.assertEqual((legacy["round"], legacy["agent_reply"], legacy["reply_history"]), (1, "", []))
        self.assertEqual((revised["round"], revised["agent_reply"]), (2, "Corrected the units"))
        self.assertEqual(revised["group_file"], self.group_path.resolve())
        self.assertEqual(revised["reply_history"], [
            {"round": 1, "comment": "Check the units", "reply": "Using MW", "at": "2026-12-11T09:00:00Z"},
            {"round": 2, "comment": "", "reply": "Corrected the units", "at": ""},
        ])

    def test_malformed_callback_fields_are_rejected_with_hunk_location(self) -> None:
        for fields, field in (
            ({"round": True}, "round"),
            ({"round": 0}, "round"),
            ({"agent_reply": []}, "agent_reply"),
            ({"reply_history": "not an array"}, "reply_history"),
            ({"reply_history": [{"round": 1}]}, r"reply_history\[0\]\.reply"),
        ):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, rf"main\[0\]\.{field}"):
                self.load({"id": "revised", **fields})

    def test_content_identity_is_stable_but_tracks_table_cells_and_each_callback_field(self) -> None:
        draft = {
            "id": "table",
            "notes": ["Verify the units"],
            "proposal": [{"type": "table", "headers": ["Unit"], "rows": [["MW"]], "caption": "Capacity"}],
        }
        other = {"id": "other", "proposal": "Unchanged"}
        original = self.load(draft, other)
        self.assertRegex(original.hunk_hashes["table"], r"^[0-9a-f]{64}$")
        equivalent_table = {"caption": "Capacity", "rows": [["MW"]], "headers": ["Unit"], "type": "table"}
        equivalent = self.load({
            "proposal": [equivalent_table], "round": 1, "id": "table", "notes": ["Verify the units"],
        }, other)
        self.assertEqual(equivalent.hunk_hashes, original.hunk_hashes)

        for change in (
            {"proposal": [{**equivalent_table, "rows": [["kW"]]}]},
            {"round": 2},
            {"agent_reply": "Changed the unit"},
            {"reply_history": [{"round": 1, "reply": "Changed the unit"}]},
            {"source": "Updated source"},
            {"source_html": "<strong>Updated source</strong>"},
            {"notes": ["Units verified"]},
            {"status": "Revised"},
        ):
            with self.subTest(change=change):
                updated = self.load({**draft, **change}, other)
                self.assertNotEqual(updated.hunk_hashes["table"], original.hunk_hashes["table"])
                self.assertEqual(updated.hunk_hashes["other"], original.hunk_hashes["other"])
                self.assertEqual(updated.structural_fingerprint, original.structural_fingerprint)

    def test_workspace_structure_tracks_column_group_order_and_baseline_changes(self) -> None:
        first, second = {"id": "first"}, {"id": "second"}
        original = self.load(first, second)
        reordered = self.load(second, first)
        self.assertEqual(reordered.hunk_hashes, original.hunk_hashes)
        self.assertNotEqual(reordered.structural_fingerprint, original.structural_fingerprint)

        groups = self.manifest["groups"]
        self.manifest_path.write_text(json.dumps({
            "groups": [{**groups[0], "title": "New section"}],
        }), encoding="utf-8")
        renamed = self.load(first, second)
        self.assertNotEqual(renamed.structural_fingerprint, original.structural_fingerprint)

        self.manifest_path.write_text(json.dumps({
            **self.manifest, "columns": [{"id": "proposal", "label": "Updated", "role": "proposal"}],
        }), encoding="utf-8")
        columns_changed = self.load(first, second)
        self.assertEqual(columns_changed.hunk_hashes, original.hunk_hashes)
        self.assertNotEqual(columns_changed.structural_fingerprint, original.structural_fingerprint)

        baseline = self.root / "baseline.docx"
        write_docx(baseline)
        self.manifest_path.write_text(json.dumps({**self.manifest, "baseline_docx": baseline.name}), encoding="utf-8")
        docx = self.load(first, second)
        write_docx(baseline, images=True)
        changed_docx = self.load(first, second)
        self.assertEqual(changed_docx.hunk_hashes, docx.hunk_hashes)
        self.assertNotEqual(changed_docx.structural_fingerprint, docx.structural_fingerprint)

    def test_different_anchor_rows_change_source_and_content_but_not_context_bounds(self) -> None:
        write_docx(self.root / "baseline.docx")
        self.manifest_path.write_text(json.dumps({
            **self.manifest, "baseline_docx": "baseline.docx",
        }), encoding="utf-8")
        first = self.load({"id": "table", "anchors": [{"tbl": 1, "rows": [1]}]})
        revised = self.load({"id": "table", "anchors": [{"tbl": 1, "rows": [3]}]})
        self.assertIn("Merged header", first.hunk_payload("table")["lanes"]["source"])
        self.assertIn("Included row", revised.hunk_payload("table")["lanes"]["source"])
        self.assertNotEqual(first.hunk_hashes["table"], revised.hunk_hashes["table"])
        self.assertEqual(first.structural_fingerprint, revised.structural_fingerprint)

    def test_inline_hunk_content_is_not_manifest_structure(self) -> None:
        def write_inline(proposal: str) -> WorkspaceSnapshot:
            self.manifest_path.write_text(json.dumps({
                "groups": [{"id": "main", "hunks": [{"id": "inline", "proposal": proposal}]}],
            }), encoding="utf-8")
            return load_workspace_snapshot(self.root, assets_dir=None)

        original = write_inline("Draft")
        revised = write_inline("Revision")
        self.assertIsNone(revised.hunks["inline"]["group_file"])
        self.assertEqual(revised.manifest_path, self.manifest_path)
        self.assertEqual(revised.structural_fingerprint, original.structural_fingerprint)
        self.assertNotEqual(revised.hunk_hashes["inline"], original.hunk_hashes["inline"])

    def test_callback_payload_reuses_full_page_lanes_for_structured_and_markdown_tables(self) -> None:
        hunk = {
            "id": "table",
            "status": "Changed <draft>",
            "source": ["Source <sample>"],
            "notes": ["Verify capacities"],
            "proposals": {
                "draft": [{"type": "table", "caption": "Capacity", "headers": ["Unit"], "rows": [["<ins>MW</ins>"]]}],
                "alternative": ["| Unit |", "| --- |", "| kW |"],
            },
            "round": 2,
            "agent_reply": "Changed the units",
            "reply_history": [{"round": 1, "reply": "Drafted the table"}],
        }
        snapshot = self.load(hunk)
        payload = snapshot.hunk_payload("table")
        self.assertEqual(payload["hunk_hash"], snapshot.hunk_hashes["table"])
        self.assertEqual((payload["round"], payload["agent_reply"]), (2, "Changed the units"))
        self.assertEqual(
            payload["reply_history"], [{"round": 1, "reply": "Drafted the table", "comment": "", "at": ""}]
        )
        self.assertIn("Changed &lt;draft&gt;", payload["status_badge"])
        lanes = payload["lanes"]
        self.assertEqual(set(lanes), {"source", "notes", "draft", "alternative"})
        self.assertIn("Source &lt;sample&gt;", lanes["source"])
        self.assertIn("Verify capacities", lanes["notes"])
        for name in ("draft", "alternative"):
            self.assertIn('class="proposal-table"', lanes[name])
        self.assertIn("<td><ins>MW</ins></td>", lanes["draft"])
        self.assertIn("<td>kW</td>", lanes["alternative"])

        html, _ = load_workspace(self.root, assets_dir=None)
        self.assertIn(f'data-hunk-hash="{payload["hunk_hash"]}" data-round="2"', html)
        for lane_html in lanes.values():
            self.assertIn(f'<div class="panel-content">{lane_html}</div>', html)
        self.assertIn(payload["status_badge"], html)
