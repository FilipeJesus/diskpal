import unittest
from types import SimpleNamespace
from unittest.mock import patch

from disk_manager import cli as disk_manager


class TestFmtBytes(unittest.TestCase):
    def test_bytes(self):
        self.assertEqual(disk_manager.fmt_bytes(999), "999 B")

    def test_kib(self):
        self.assertEqual(disk_manager.fmt_bytes(1024), "1.0 KiB")

    def test_gib(self):
        self.assertEqual(disk_manager.fmt_bytes(1024**3), "1.0 GiB")


class TestParseFreeRegions(unittest.TestCase):
    def test_parse_success(self):
        fake_out = """BYT;
/dev/sdb:2000398934016B:scsi:512:512:gpt:CT2000MX500SSD1:;
1:1048576B:1000000000000B:999998951425B:ntfs::;
:1000000000001B:2000398933503B:1000398933503B:free;
"""
        with patch.object(
            disk_manager,
            "run",
            return_value=SimpleNamespace(returncode=0, stdout=fake_out, stderr=""),
        ):
            regions, err = disk_manager.parse_free_regions("/dev/sdb")

        self.assertEqual(err, "")
        self.assertEqual(regions, [(1000000000001, 2000398933503, 1000398933503)])

    def test_parse_error(self):
        with patch.object(
            disk_manager,
            "run",
            return_value=SimpleNamespace(returncode=1, stdout="", stderr="permission denied"),
        ):
            regions, err = disk_manager.parse_free_regions("/dev/sda")

        self.assertEqual(regions, [])
        self.assertEqual(err, "permission denied")


if __name__ == "__main__":
    unittest.main()
