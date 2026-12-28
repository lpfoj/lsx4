"""Source-level UI and privacy checks; no network or gameplay submissions."""
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "android-app/app/src/main/java/app/lsx4/android"
RES = ROOT / "android-app/app/src/main/res"


class PublicReportContract(unittest.TestCase):
    def test_payload_has_no_private_telemetry_fields(self):
        source = (JAVA / "PublicGameReport.java").read_text(encoding="utf-8")
        fields = set(re.findall(r'\.put\("([A-Za-z]+)"', source))
        self.assertEqual(fields, {"gameTitle", "titleId", "platform", "device", "androidVersion", "appVersion", "result", "notes", "publicConsent"})
        for forbidden in ("ANDROID_ID", "Build.SERIAL", "getSerial(", "Log.", "DiagnosticsReporter"):
            self.assertNotIn(forbidden, source)
        self.assertIn("!consent.isChecked()", source)
        self.assertIn("NETWORK.execute", source)
        self.assertIn("setInstanceFollowRedirects(false)", source)
        self.assertIn("bytes.length > 8192", source)
        self.assertIn("output.size() + count > 16384", source)

    def test_hold_opens_dialog_only_after_release(self):
        source = (JAVA / "LauncherUi.java").read_text(encoding="utf-8")
        action = source.split("private void handleGameHoldAction", 1)[1].split("private final class GameHoldTouchListener", 1)[0]
        self.assertIn("showPublicGameReport(game);", action)
        ticker = source.split("private final Runnable elapsedTicker", 1)[1].split("GameHoldTouchListener(", 1)[0]
        self.assertNotIn("showPublicGameReport", ticker)
        console = (JAVA / "PlayStationHomeView.java").read_text(encoding="utf-8")
        self.assertIn("listener.onReport(items.get(index))", console)
        self.assertIn("listener.onSettings", console)

    def test_resource_xml_and_result_order(self):
        for path in RES.glob("values*/strings.xml"):
            tree = ET.parse(path)
            results = tree.find("string-array[@name='public_report_results']")
            if results is not None:
                self.assertEqual(len(results.findall("item")), 5, path)
        base = ET.parse(RES / "values/strings.xml")
        items = [el.text for el in base.find("string-array[@name='public_report_results']")]
        self.assertEqual(items[1:4], ["Playable", "Low FPS", "Not playable"])


if __name__ == "__main__":
    unittest.main()
