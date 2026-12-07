import tempfile
import unittest
from pathlib import Path

from act_decoder_core import AreaLogWatcher, choices, logged_area, resolve_area


class ActDecoderTests(unittest.TestCase):
    def test_generated_zone(self):
        line = '2026/12/06 10:30:00 [DEBUG Client 321] Generating level 15 area "g1_5" with seed 123'
        self.assertEqual(logged_area(line), "g1_5")
        self.assertEqual(logged_area("You have entered Red Vale."), "Red Vale")
        self.assertEqual(resolve_area("The Grelwood", {"g1_4": {"name": "grelwood"}}), "g1_4")

    def test_area_alias(self):
        zones = {"g1_5": {}, "g2_8": {}}
        self.assertEqual(resolve_area("c_g1_5", zones), "g1_5")
        self.assertIsNone(resolve_area("hideout", zones))

    def test_layout_drilldown(self):
        names = ["g1_5 1.jpg", "g1_5 1_1.jpg", "g1_5 1_2.jpg", "g1_5 2.jpg", "g1_5 x.jpg"]
        self.assertEqual([t for t, _ in choices(names, "g1_5")], ["1", "2", "x"])
        self.assertEqual([t for t, _ in choices(names, "g1_5", ("1",))], ["1", "2"])
        self.assertEqual(choices(names, "g1_5", ("1", "1")), [])

    def test_tail_tracks_changes_and_partial_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "Client.txt"
            log.write_bytes(b'old unrelated line\nGenerating level 10 area "g1_5" with seed 1\n')
            watch = AreaLogWatcher()
            self.assertEqual(watch.poll(log), "g1_5")
            self.assertIsNone(watch.poll(log))
            with log.open("ab") as stream:
                stream.write(b'Generating level 20 area "g2_8"')
            self.assertIsNone(watch.poll(log))
            with log.open("ab") as stream:
                stream.write(b" with seed 2\n")
            self.assertEqual(watch.poll(log), "g2_8")

    def test_tail_truncation(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "Client.txt"
            watch = AreaLogWatcher()
            log.write_text('Generating level 99 area "g3_4" with seed 9\n')
            self.assertEqual(watch.poll(log), "g3_4")
            log.write_text('Generating level 1 area "g1_2" with seed 2\n')
            self.assertEqual(watch.poll(log), "g1_2")


if __name__ == "__main__":
    unittest.main()
