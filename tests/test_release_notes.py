import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "update_feed.py"
SPEC = importlib.util.spec_from_file_location("release_notes_feed", SCRIPT)
feed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(feed)


class ReleaseNotesTests(unittest.TestCase):
    def setUp(self):
        self.app = {"name": "Lineup tvOS", "repo": "NullSports",
                    "bundle": "com.nulldev85.NullSports", "asset": "Lineup-tvOS-unsigned.ipa"}
        self.metadata = {
            "Source-App": "Lineup tvOS", "Source-Bundle-Identifier": self.app["bundle"],
            "Source-Version": "0.19.0", "Source-Build-Version": "99",
            "Source-Minimum-OS-Version": "18.0", "Source-Branch": "main",
            "Source-SHA": "e5fd885cd9db65ac2984db6142f0757bfbab43ef",
        }
        self.release = {"tag_name": "source-tvos-fixture", "body": "\n".join(
            f"{key}: {value}" for key, value in self.metadata.items())}

    def test_catalog_is_valid_and_latest_platform_notes_do_not_mix(self):
        records = feed.release_note_catalog()
        tv = feed.human_release_notes(self.app, self.release, self.metadata)
        phone_app = {**self.app, "name": "Lineup", "bundle": "com.nulldev85.NullSports.iOS"}
        phone = {**self.metadata, "Source-App": "Lineup", "Source-Bundle-Identifier": phone_app["bundle"],
                 "Source-Build-Version": "154"}
        ios = feed.human_release_notes(phone_app, self.release, phone)
        self.assertTrue(any("Search again" in note for note in ios))
        self.assertFalse(any("Search again" in note for note in tv))
        self.assertGreaterEqual(len(records), 117)
        merged = "1cf0567532099eac79e90b761b5a9bfc30a4e8f9"
        ios = feed.human_release_notes(phone_app, self.release, {
            **phone, "Source-SHA": merged, "Source-Build-Version": "1089"})
        tv = feed.human_release_notes(self.app, self.release, {
            **self.metadata, "Source-SHA": merged, "Source-Build-Version": "835"})
        self.assertTrue(any("My Teams" in note for note in ios))
        self.assertTrue(any("screensaver" in note for note in tv))
        self.assertFalse(set(ios).intersection(tv))
        latest = "bfc538ab2be6f50de70f9d40fb8ecab9efe2f89d"
        ios = feed.human_release_notes(phone_app, self.release, {
            **phone, "Source-SHA": latest, "Source-Build-Version": "1101"})
        tv = feed.human_release_notes(self.app, self.release, {
            **self.metadata, "Source-SHA": latest, "Source-Build-Version": "839"})
        self.assertTrue(any("TV Guide" in note for note in ios))
        self.assertTrue(any("Silo" in note for note in tv))
        self.assertFalse(any("TV Guide" in note for note in tv))
        self.assertFalse(set(ios).intersection(tv))
        round_fix = "cfad20121cbad28585e48f26fb50ffb2b26c2f88"
        ios = feed.human_release_notes(phone_app, self.release, {
            **phone, "Source-SHA": round_fix, "Source-Version": "0.20.0", "Source-Build-Version": "1245"})
        tv = feed.human_release_notes(self.app, self.release, {
            **self.metadata, "Source-SHA": round_fix, "Source-Version": "0.20.0", "Source-Build-Version": "986"})
        self.assertTrue(any("Up Next" in note for note in ios))
        self.assertTrue(any("TV Guide" in note for note in tv))
        self.assertFalse(any("Up Next" in note for note in tv))
        self.assertFalse(set(ios).intersection(tv))
        monitor = "24aa0f3fafb0e82c12f22105c14c5ab35dfc8c7f"
        ios = feed.human_release_notes(phone_app, self.release, {
            **phone, "Source-SHA": monitor, "Source-Version": "0.20.0", "Source-Build-Version": "1269"})
        tv = feed.human_release_notes(self.app, self.release, {
            **self.metadata, "Source-SHA": monitor, "Source-Version": "0.20.0", "Source-Build-Version": "1017"})
        self.assertTrue(any("Network Activity" in note for note in ios))
        self.assertTrue(any("Network Activity" in note for note in tv))
        self.assertFalse(set(ios).intersection(tv))

    def test_same_version_and_build_with_a_different_commit_does_not_borrow_notes(self):
        other = {**self.metadata, "Source-SHA": "a" * 40}
        with self.assertRaises(feed.ReleaseNotesUnavailable):
            feed.human_release_notes(self.app, self.release, other)

    def test_explicit_source_notes_are_accepted_without_copying_build_details(self):
        release = {"body": "## What's new\n\n- Fixed the Search button returning to the wrong page.\n\n"
                   "## Build details\nSource-SHA: " + "a" * 40}
        notes = feed.human_release_notes(self.app, release, {**self.metadata, "Source-SHA": "a" * 40})
        self.assertEqual(notes, ["Fixed the Search button returning to the wrong page."])

    def test_diagnostics_and_placeholders_cannot_become_user_notes(self):
        for note in ["error: invalid redeclaration of actual", "Source-SHA: abcdef1234567890",
                     "Release notes for this build are being prepared.", "xcodebuild returned status 65"]:
            with self.subTest(note=note), self.assertRaises(ValueError):
                feed.checked_notes([note])

    def test_distribution_body_keeps_machine_metadata_separate_and_parseable(self):
        notes = feed.human_release_notes(self.app, self.release, self.metadata)
        body = feed.distribution_notes(self.app, self.release, self.metadata, notes)
        self.assertTrue(body.startswith("## What's new\n"))
        self.assertLess(body.index(notes[0]), body.index("## Build details"))
        restored = feed.release_metadata(body)
        for key, value in self.metadata.items():
            self.assertEqual(restored[key], value)
        self.assertEqual(restored["Source-Origin-Tag"], self.release["tag_name"])

    def test_correcting_existing_notes_does_not_replace_the_ipa(self):
        mirrored = {"id": 123, "body": "Old technical-only notes", "published_at": "2026-10-26T00:00:00Z",
                    "assets": [{"id": 456, "name": self.app["asset"], "size": 1234}]}
        notes = feed.human_release_notes(self.app, self.release, self.metadata)
        with (patch.object(feed, "distribution_token", return_value="fixture"),
              patch.object(feed, "maybe_json", return_value=mirrored),
              patch.object(feed, "request_json", return_value=mirrored) as update,
              patch.object(feed, "request") as download):
            result = feed.distribution_release(self.app, self.release, self.metadata, {"size": 1234}, notes)
        self.assertEqual(result["assets"], mirrored["assets"])
        self.assertEqual(result["published_at"], mirrored["published_at"])
        download.assert_not_called()
        self.assertEqual(update.call_count, 1)
        self.assertEqual(update.call_args.kwargs["method"], "PATCH")
        payload = json.loads(update.call_args.kwargs["data"])
        self.assertEqual(set(payload), {"body"})
        self.assertIn(notes[0], payload["body"])

    def test_a_new_build_is_published_under_its_version_and_build(self):
        notes = feed.human_release_notes(self.app, self.release, self.metadata)
        created = {"id": 123, "body": "", "assets": [],
                   "upload_url": "https://uploads.example.invalid/releases/123/assets{?name,label}"}
        with (patch.object(feed, "distribution_token", return_value="fixture"),
              patch.object(feed, "source_token", return_value="fixture"),
              patch.object(feed, "maybe_json", return_value=None),
              patch.object(feed, "request_json", side_effect=[created, created]),
              patch.object(feed, "request", side_effect=[b"x" * 1234, b"{}"]) as transfer):
            feed.distribution_release(self.app, self.release, self.metadata,
                                      {"size": 1234, "url": "https://example.invalid/ipa"}, notes)
        upload = transfer.call_args_list[1].args[0]
        self.assertTrue(upload.endswith("?name=Lineup-tvOS-0.19.0-99.ipa"), upload)

    def test_a_build_mirrored_under_the_old_name_keeps_its_link(self):
        legacy = {**self.release, "draft": False, "prerelease": False,
                  "published_at": "2026-10-26T00:00:00Z",
                  "assets": [{"name": self.app["asset"], "url": "https://example.invalid/ipa", "size": 1234}]}
        mirrored = {"tag_name": "dist-known", "assets": [{"name": self.app["asset"], "size": 1234}]}
        with (patch.object(feed, "source_token", return_value="fixture"),
              patch.object(feed, "request_json", return_value=[legacy]),
              patch.object(feed, "distribution_release", return_value=mirrored)):
            versions = feed.app_versions(self.app)
        self.assertTrue(versions[0]["downloadURL"].endswith("/dist-known/Lineup-tvOS-unsigned.ipa"))
        self.assertEqual(feed.mirrored_asset_name(self.app, self.metadata, {"assets": []}),
                         "Lineup-tvOS-0.19.0-99.ipa")

    def test_identical_notes_are_not_patched_again(self):
        notes = feed.human_release_notes(self.app, self.release, self.metadata)
        mirrored = {"id": 123, "body": feed.distribution_notes(self.app, self.release, self.metadata, notes),
                    "assets": [{"name": self.app["asset"], "size": 1234}]}
        with (patch.object(feed, "distribution_token", return_value="fixture"),
              patch.object(feed, "maybe_json", return_value=mirrored),
              patch.object(feed, "request_json") as update):
            feed.distribution_release(self.app, self.release, self.metadata, {"size": 1234}, notes)
        update.assert_not_called()

    def test_unknown_new_release_keeps_the_existing_public_feed_available(self):
        previous = [{"version": "0.19.0", "buildVersion": "99", "localizedDescription": "• A written update."}]
        with patch.object(feed, "app_versions", side_effect=feed.ReleaseNotesUnavailable("Needs notes")):
            result = feed.app_versions_or_existing(self.app, [{"bundleIdentifier": self.app["bundle"], "versions": previous}])
        self.assertEqual(result, previous)

    def test_feed_uses_written_notes_and_skips_a_newer_build_with_only_diagnostics(self):
        known = {**self.release, "draft": False, "prerelease": False,
                 "published_at": "2026-10-26T00:00:00Z",
                 "assets": [{"name": self.app["asset"], "url": "https://example.invalid/ipa", "size": 1234}]}
        unknown = {**known, "tag_name": "source-newer", "published_at": "2026-10-27T00:00:00Z",
                   "body": known["body"].replace(self.metadata["Source-SHA"], "a" * 40)
                   + "\n\n## What's new\n- error: invalid redeclaration of actual"}
        with (patch.object(feed, "source_token", return_value="fixture"),
              patch.object(feed, "request_json", return_value=[unknown, known]),
              patch.object(feed, "distribution_release", return_value={"tag_name": "dist-known"}) as mirror):
            versions = feed.app_versions(self.app)
        self.assertEqual(len(versions), 1)
        self.assertEqual(mirror.call_count, 1)
        description = versions[0]["localizedDescription"]
        self.assertTrue(description.startswith("• "))
        self.assertIn("logos", description)
        self.assertNotIn("Source-SHA", description)
        self.assertNotIn("error:", description)
        self.assertNotIn(self.metadata["Source-SHA"][:7], description)

    def test_optional_header_renders_without_bullet_in_feed_and_centered_in_release(self):
        notes = ["Fixed a real bug cleanly and reliably."]
        header = "Happy Thanksgiving! 🦃"
        desc = feed.format_localized_description(notes, header)
        self.assertEqual(desc, "Happy Thanksgiving! 🦃\n\n• Fixed a real bug cleanly and reliably.")
        body = feed.distribution_notes(self.app, self.release, self.metadata, notes, header=header)
        self.assertTrue(body.startswith("## What's new\n\n<p align=\"center\"><strong>Happy Thanksgiving! 🦃</strong></p>\n\n- Fixed"))
        with self.assertRaises(ValueError):
            feed.checked_header("• Not allowed")

    def test_duplicate_commit_entries_are_rejected(self):
        record = feed.release_note_catalog()[0]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "release-notes.json"
            path.write_text(json.dumps({"schemaVersion": 1, "releases": [record, record]}), encoding="utf-8")
            with patch.object(feed, "NOTES_PATH", path), self.assertRaises(ValueError):
                feed.release_note_catalog()


if __name__ == "__main__":
    unittest.main()
