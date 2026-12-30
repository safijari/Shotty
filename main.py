import os

from click import get_app_dir
import decky_plugin
from pathlib import Path
import json
import os
import subprocess
import sys
import shutil
import time
import asyncio


def screenshot_filename(url):
    """Return the screenshot file name from Steam's strUrl, or "" if unusable."""
    if not isinstance(url, str) or not url:
        return ""
    cleaned = url.split("?", 1)[0].split("#", 1)[0].replace("\\", "/").rstrip("/")
    name = cleaned.split("/")[-1]
    if not name or name in (".", ".."):
        return ""
    return name


def userdata_roots(home):
    roots = []
    for relative in (".local/share/Steam/userdata", ".steam/steam/userdata"):
        path = Path(home) / relative
        if path not in roots:
            roots.append(path)
    return roots


def find_screenshot_files(home, app_id, filename):
    """Find a Steam screenshot on disk.

    Current Steam strUrl values look like
    screenshots/<appid>/screenshots/<name>.jpg. The on-disk file is still
    userdata/<id>/760/remote/<appid>/screenshots/<name>.jpg.
    """
    if not filename:
        return []
    patterns = []
    try:
        app_id = int(app_id)
    except (TypeError, ValueError):
        app_id = 0
    if app_id:
        patterns.append(f"**/760/remote/{app_id}/screenshots/{filename}")
    patterns.append(f"**/760/remote/*/screenshots/{filename}")

    found = []
    seen = set()
    for root in userdata_roots(home):
        if not root.is_dir():
            continue
        for pattern in patterns:
            for match in root.glob(pattern):
                resolved = match.resolve()
                if match.is_file() and resolved not in seen:
                    seen.add(resolved)
                    found.append(match)
            if found:
                return found
    return found


def link_screenshot(src, dest):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dest)
    except FileExistsError:
        if not dest.exists():
            raise


class Plugin:
    # A normal method. It can be called from JavaScript using call_plugin_function("method_1", argument1, argument2)
    _id_map = {}
    _id_map_frontend = {}
    _trunc_id_map = {}
    _dump_folder = Path.home() / "Pictures" / "Screenshots"
    _rescuer_task = None
    _current_app_name = "Unknown"
    _rescued = False

    async def screenshot_rescuer(self):
        png_path = "/tmp/gamescope.raw_encoded.png"
        raw_path = "/tmp/gamescope.raw"
        decky_plugin.logger.info("Rescuer started")
        while True:
            try:
                if os.path.exists(png_path):
                    dt = time.time() - os.path.getmtime(png_path)
                    if dt > 2:
                        path = (
                            Plugin._dump_folder
                            / Plugin._current_app_name.replace(":", " ")
                            / (str(int(time.time())) + ".png")
                        )
                        path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy(png_path, path)
                        shutil.copy(png_path, self._dump_folder / "most_recent.jpg")
                        os.unlink(png_path)
                        os.unlink(raw_path)
                        decky_plugin.logger.info(
                            f"Rescued screenshot for {Plugin._current_app_name}"
                        )
                        Plugin._rescued = True
            except Exception:
                decky_plugin.logger.exception("watchdog")
            await asyncio.sleep(0.5)

    async def aggregate_all(self, allapps):
        self._id_map_frontend = {a[0]: a[1] for a in allapps}
        try:
            res = await Plugin.sdsa_classic(self)
            decky_plugin.logger.info(f"Copied {res} files")
            return res
        except Exception:
            decky_plugin.logger.exception("could not")
            return -1

    async def was_rescued(self):
        if Plugin._rescued:
            Plugin._rescued = False
            return True
        return False

    async def set_current_app_name(self, app_name):
        decky_plugin.logger.info("setting app name to " + app_name)
        Plugin._current_app_name = app_name

    async def set_id_map_fronend(self, allapps):
        self._id_map_frontend = {a[0]: a[1] for a in allapps}
        decky_plugin.logger.info("Set frontend id map")

    async def copy_screenshot(self, app_id=0, url=""):
        try:
            decky_plugin.logger.info(f"Copy screenshot: {app_id}, {url}")
            fname = screenshot_filename(url)
            if not fname:
                decky_plugin.logger.info("Copy screenshot: missing file name")
                return False
            files = []
            # "written" can arrive slightly before the JPEG is visible on disk.
            for attempt in range(6):
                files = find_screenshot_files(Path.home(), app_id, fname)
                if files:
                    break
                if attempt < 5:
                    await asyncio.sleep(0.2)
            decky_plugin.logger.info(str(files))
            did = False
            for f in files:
                dest = Plugin.make_path(self, app_id, fname)
                link_screenshot(f, dest)
                most_recent_path = self._dump_folder / "most_recent.jpg"
                if most_recent_path.exists():
                    most_recent_path.unlink()
                link_screenshot(f, most_recent_path)
                decky_plugin.logger.info(f"Copied {f} to {dest}")
                did = True
            return did
        except Exception:
            decky_plugin.logger.exception(f"Copy screenshot: {app_id}, {url}")
            return False

    async def sdsa_classic(self):
        id_map = self._id_map
        path = Path.home() / ".local/share/Steam/userdata"
        files = list(path.glob("**/screenshots/*.jpg"))

        dump_folder = self._dump_folder

        total_copied = 0

        for f in files:
            app_id = int(f.parent.parent.name)
            final_path = Plugin.make_path(self, app_id, f.name)
            if not final_path.exists():
                os.link(f, final_path)
                total_copied += 1

        # clean up
        for f in dump_folder.glob("**/*.jpg"):
            if f.is_symlink() and not f.exists():
                decky_plugin.logger.info(f"Cleaning up broken symlink {f}")
                f.unlink()

        return total_copied

    def get_app_name(self, app_id):
        if app_id in self._id_map_frontend:
            return self._id_map_frontend[app_id]
        if app_id in self._id_map:
            return self._id_map[app_id]
        # At this point we probably have a non-steam app, where the ID in the screenshot is sent back wrong
        if app_id in self._trunc_id_map:
            return self._trunc_id_map[app_id]
        for _id, name in self._id_map_frontend.items():
            if bin(_id).endswith(bin(app_id)[2:]):
                self._trunc_id_map[app_id] = name
                decky_plugin.logger.info(f"Found name of {app_id} to be {name}")
                return name

    def make_path(self, app_id, fname):
        app_name = Plugin.get_app_name(self, app_id) or str(app_id)
        final_path = self._dump_folder / app_name.replace(":", " ") / fname
        final_path.parent.mkdir(parents=True, exist_ok=True)
        return final_path

    async def _main(self):
        try:
            loop = asyncio.get_event_loop()
            Plugin._rescuer_task = loop.create_task(Plugin.screenshot_rescuer(self))
            decky_plugin.logger.info("Loading appid translations")
            self._id_map = {
                i["appid"]: i["name"]
                for i in json.load(
                    open(Path(decky_plugin.DECKY_PLUGIN_DIR) / "appidmap.json")
                )["applist"]["apps"]
            }
            decky_plugin.logger.info("Initialized")
        except Exception:
            decky_plugin.logger.exception("main")
