"""Brain mode: Kullanıcı picks who answers (Telegram commands, app selector, one-message prefix)."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import triage  # noqa: E402


class ModeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.p = mock.patch.object(triage, "MODE_FILE", Path(self.tmp.name) / "brain-mode")
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def mode(self):
        return triage.get_mode()

    def cmd(self, text):
        return triage.mode_command(text)

    def test_switch_commands(self):
        for text, want in [("claude ile konuş", "claude"), ("Claude'a geç", "claude"), ("/claude", "claude"),
                           ("yerel", "local"), ("qwen ile konuşalım", "local"), ("Yerel beyine geç", "local"),
                           ("otomatik", "auto"), ("otomatiğe geç", "auto"), ("/oto", "auto")]:
            self.assertEqual(self.cmd(text)["mode"], want, text)
            self.assertEqual(self.mode(), want, text)

    def test_status_does_not_change_mode(self):
        self.cmd("claude ile konuş")
        r = self.cmd("hangi beyin")
        self.assertEqual(r["mode"], "claude")
        self.assertIn("Claude", r["reply"])

    def test_normal_messages_are_not_commands(self):
        for text in ["naber", "claude'un fikri ne", "yerel hava durumu", "İstanbul'a otomatik", "otomatik başvuru neden yok"]:
            self.assertIsNone(self.cmd(text), text)

    def test_prefix_forces_one_message(self):
        m = triage._PREFIX_RE.match("claude: bu planı değerlendir")
        self.assertEqual((m.group(1), m.group(2)), ("claude", "bu planı değerlendir"))
        self.assertEqual(triage._PREFIX_RE.match("Qwen: naber").group(1).lower(), "qwen")

    def test_chosen_mode_skips_classifier(self):
        triage.set_mode("local")
        with mock.patch.object(triage, "classify", side_effect=AssertionError("classifier must not run")):
            r = triage.route("bu planı değerlendir", "app", state_file=Path(self.tmp.name) / "s.json")
        self.assertEqual((r["brain"], r["forced"]), ("local", True))


if __name__ == "__main__":
    unittest.main()
