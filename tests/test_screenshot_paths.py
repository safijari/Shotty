import asyncio
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock


def _install_stubs():
    if "decky_plugin" not in sys.modules:
        decky = types.ModuleType("decky_plugin")
        decky.logger = mock.Mock()
        decky.DECKY_PLUGIN_DIR = "/tmp"
        sys.modules["decky_plugin"] = decky
    if "click" not in sys.modules:
        click = types.ModuleType("click")
        click.get_app_dir = lambda *args, **kwargs: "/tmp"
        sys.modules["click"] = click


_install_stubs()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main  # noqa: E402


class ScreenshotPathTests(unittest.TestCase):
    def test_filename_from_current_steam_url(self):
        self.assertEqual(
            main.screenshot_filename(
                "screenshots/570/screenshots/20261230120000_1.jpg"
            ),
            "20261230120000_1.jpg",
        )

    def test_filename_from_bare_name_and_query(self):
        self.assertEqual(
            main.screenshot_filename("20261230120000_1.jpg"),
            "20261230120000_1.jpg",
        )
        self.assertEqual(
            main.screenshot_filename(
                "https://steamloopback.host/screenshots/570/screenshots/20261230120000_1.jpg?t=1"
            ),
            "20261230120000_1.jpg",
        )

    def test_filename_rejects_empty_and_dot_segments(self):
        self.assertEqual(main.screenshot_filename(""), "")
        self.assertEqual(main.screenshot_filename(None), "")
        self.assertEqual(main.screenshot_filename("screenshots/570/screenshots/.."), "")

    def test_finds_screenshot_under_userdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            shot = (
                home
                / ".local/share/Steam/userdata/123/760/remote/570/screenshots"
                / "20261230120000_1.jpg"
            )
            shot.parent.mkdir(parents=True)
            shot.write_bytes(b"jpeg")
            found = main.find_screenshot_files(
                home, 570, "20261230120000_1.jpg"
            )
            self.assertEqual(found, [shot])

    def test_falls_back_when_app_id_does_not_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            shot = (
                home
                / ".steam/steam/userdata/123/760/remote/570/screenshots"
                / "20261230120000_1.jpg"
            )
            shot.parent.mkdir(parents=True)
            shot.write_bytes(b"jpeg")
            found = main.find_screenshot_files(
                home, 0, "20261230120000_1.jpg"
            )
            self.assertEqual(found, [shot])

    def test_copy_screenshot_links_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            shot = (
                home
                / ".local/share/Steam/userdata/123/760/remote/570/screenshots"
                / "20261230120000_1.jpg"
            )
            shot.parent.mkdir(parents=True)
            shot.write_bytes(b"jpeg")
            dump = home / "Pictures" / "Screenshots"
            plugin = main.Plugin()
            plugin._id_map_frontend = {570: "Dota 2"}
            plugin._dump_folder = dump

            async def run():
                with mock.patch("main.Path.home", return_value=home):
                    first = await plugin.copy_screenshot(
                        570,
                        "screenshots/570/screenshots/20261230120000_1.jpg",
                    )
                    second = await plugin.copy_screenshot(
                        570,
                        "screenshots/570/screenshots/20261230120000_1.jpg",
                    )
                return first, second

            first, second = asyncio.run(run())
            linked = dump / "Dota 2" / "20261230120000_1.jpg"
            self.assertTrue(first)
            self.assertTrue(second)
            self.assertTrue(linked.exists())
            self.assertEqual(linked.read_bytes(), b"jpeg")
            self.assertEqual(os.stat(linked).st_ino, os.stat(shot).st_ino)

    def test_copy_screenshot_returns_false_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            plugin = main.Plugin()
            plugin._dump_folder = home / "Pictures" / "Screenshots"

            async def run():
                with mock.patch("main.Path.home", return_value=home):
                    with mock.patch("main.asyncio.sleep", new=mock.AsyncMock()):
                        return await plugin.copy_screenshot(
                            570, "screenshots/570/screenshots/missing.jpg"
                        )

            self.assertFalse(asyncio.run(run()))


if __name__ == "__main__":
    unittest.main()
