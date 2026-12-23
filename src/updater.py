"""New versions from GitHub Releases. Nothing goes online unless the user presses the
button or switches the daily check on. A file is used only if its hash stands in
SHA256SUMS.txt and that list carries a signature made with the release key."""
import ctypes
import hashlib
import json
import msvcrt
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget

import journal
import languages
from languages import tr
from profiles import PROFILE
from version import VERSION

API = "https://api.github.com/repos/GODIS00/RainyStudio/releases?per_page=10"
PAGE = "https://github.com/GODIS00/RainyStudio/releases"
KEY = bytes.fromhex("a70417d0304b89474c32257c110b9478494a47003b724e5fb952ae1bef1f0d19")
SUMS, SIGNATURE = "SHA256SUMS.txt", "SHA256SUMS.txt.sig"
DAY = 24 * 3600
LIMIT = 200 << 20
SAVED = ("studio.json", "editor.json", "shortcuts.json", "language.json", "profile.json", "keymap-backup.json",
         "macros.json")


class Unsigned(ValueError):
    pass


class Forged(ValueError):
    pass


# -- Ed25519, the checking half of RFC 8032. Only public data goes through it. ------
P = 2**255 - 19
Q = 2**252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, -1, P) % P
ROOT = pow(2, (P - 1) // 4, P)


def _add(a, b):
    x = (a[1] - a[0]) * (b[1] - b[0]) % P
    y = (a[1] + a[0]) * (b[1] + b[0]) % P
    z, t = 2 * a[3] * b[3] * D % P, 2 * a[2] * b[2] % P
    e, f, g, h = y - x, t - z, t + z, y + x
    return e * f % P, g * h % P, f * g % P, e * h % P


def _times(n, point):
    total = (0, 1, 1, 0)
    while n:
        if n & 1:
            total = _add(total, point)
        point = _add(point, point)
        n >>= 1
    return total


def _point(data):
    y = int.from_bytes(data, "little")
    sign, y = y >> 255, y & (1 << 255) - 1
    if y >= P:
        return None
    square = (y * y - 1) * pow(D * y * y + 1, -1, P) % P
    if not square:
        return None if sign else (0, y, 1, 0)
    x = pow(square, (P + 3) // 8, P)
    if (x * x - square) % P:
        x = x * ROOT % P
    if (x * x - square) % P:
        return None
    if x & 1 != sign:
        x = P - x
    return x, y, 1, x * y % P


BASE = _point((4 * pow(5, -1, P) % P).to_bytes(32, "little"))


def signed(message, signature, key=None):
    key = KEY if key is None else key
    if len(signature) != 64 or len(key) != 32:
        return False
    a, r, s = _point(key), _point(signature[:32]), int.from_bytes(signature[32:], "little")
    if a is None or r is None or s >= Q:
        return False
    h = int.from_bytes(hashlib.sha512(signature[:32] + key + message).digest(), "little") % Q
    left, right = _times(s, BASE), _add(r, _times(h, a))
    return not ((left[0] * right[2] - right[0] * left[2]) % P or (left[1] * right[2] - right[1] * left[2]) % P)


# -- releases ------------------------------------------------------------------------
def number(text):
    """"v0.9.2-beta" as something to compare. A final version beats its beta."""
    if not isinstance(text, str):
        return None
    found = re.fullmatch(r"v?(\d{1,9})\.(\d{1,9})\.(\d{1,9})(?:-(beta|rc)(?:\.(\d{1,9}))?)?", text)
    if not found:
        return None
    major, minor, fix, stage, revision = found.groups()
    return (int(major), int(minor), int(fix), {None: 2, "rc": 1, "beta": 0}[stage], int(revision or 1))


def newest(releases, current=VERSION):
    """Stable builds stay on the stable channel. Beta builds may advance to RC and stable."""
    installed_rank = number(current)
    if installed_rank is None or not isinstance(releases, list):
        raise ValueError("Invalid release metadata")
    best = None
    for item in releases:
        if not isinstance(item, dict) or item.get("draft"):
            continue
        tag = item.get("tag_name")
        rank = number(tag)
        if not rank or rank <= installed_rank or (best and rank <= best["rank"]):
            continue
        if installed_rank[3] == 2 and (item.get("prerelease") or rank[3] != 2):
            continue
        if item.get("prerelease") and rank[3] == 2:
            continue
        assets = item.get("assets", [])
        if not isinstance(assets, list):
            continue
        files = {a["name"]: a["browser_download_url"] for a in assets if isinstance(a, dict)
                 and isinstance(a.get("name"), str) and isinstance(a.get("browser_download_url"), str)}
        best = {"rank": rank, "version": tag.removeprefix("v"), "files": files,
                "notes": str(item.get("body") or "")}
    return best


def notes(text, language):
    """Release notes hold Russian, a line of dashes, English."""
    parts = re.split(r"\r?\n-{3,}\r?\n", text, maxsplit=1)
    return parts[-1 if language else 0].strip()


def fetch(url, limit, progress=None, target=None):
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("Not https")
    ask = urllib.request.Request(url, headers={"User-Agent": "RainyStudio"})
    with urllib.request.urlopen(ask, timeout=20) as reply:
        if not reply.url.startswith("https://"):
            raise ValueError("Not https")
        size, got, parts = int(reply.headers.get("Content-Length") or 0), 0, []
        while chunk := reply.read(1 << 16):
            got += len(chunk)
            if got > limit:
                raise ValueError("Too large")
            if target:
                target.write(chunk)
            else:
                parts.append(chunk)
            if progress and size:
                progress(min(99, got * 100 // size))
    if size and got != size:
        raise OSError("Incomplete download")
    return b"".join(parts)


def digest(path):
    with open(path, "rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def installed():
    return getattr(sys, "frozen", False) and (Path(sys.executable).parent / "unins000.exe").exists()


def wanted(version):
    return f"RainyStudio-{version}-" + ("setup.exe" if installed() else "portable.zip")


def expected(sums, signature, name):
    """The hash of the file from the signed list. The name holds the version, so an
    old list with its good signature does not pass for a new release."""
    try:
        good = signed(sums, bytes.fromhex(signature.decode("ascii").strip()))
    except ValueError:
        good = False
    if not good:
        raise Forged(name)
    for line in sums.decode("ascii").splitlines():
        value, _, file = line.partition("  ")
        if file == name and re.fullmatch("[0-9a-f]{64}", value):
            return value
    raise Forged(name)


def download(release, progress=None, folder=None):
    """Returns the checked file and its hash."""
    if not number(release["version"]):
        raise ValueError("Invalid version")
    name, files = wanted(release["version"]), release["files"]
    if not {name, SUMS, SIGNATURE} <= files.keys():
        raise Unsigned(name)
    value = expected(fetch(files[SUMS], 65536), fetch(files[SIGNATURE], 1024), name)
    folder = Path(folder or PROFILE.parent / "updates")
    folder.mkdir(parents=True, exist_ok=True)
    # A failed download must never remove a previous verified file or unrelated data.
    fresh = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as target:
            fresh = Path(target.name)
            fetch(files[name], LIMIT, progress, target)
            target.flush()
            os.fsync(target.fileno())
        if digest(fresh) != value:
            raise Forged(name)
        done = fresh.replace(folder / name)
        for old in folder.iterdir():  # what earlier updates left, nothing else
            if old != done and re.fullmatch(r"RainyStudio-.+-(setup\.exe|portable\.zip)|tmp\w+\.part", old.name):
                try:
                    old.unlink()
                except OSError:
                    pass  # an installer that still runs
        return done, value
    finally:
        if fresh is not None:
            fresh.unlink(missing_ok=True)


def keep_settings(version=VERSION):
    folder = PROFILE.parent / "backups" / f"before-update-from-{version}"
    folder.mkdir(parents=True, exist_ok=True)
    for name in SAVED:
        if (PROFILE.parent / name).exists():
            shutil.copy2(PROFILE.parent / name, folder / name)


def hold(path):
    """Opens a file so that nobody can write, replace or delete it until it is closed."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    # GENERIC_READ, others may only read, the file must exist.
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY), "rb")


def launch(path, value):
    """Starts the installer after the program has finished. Checked once more: the file
    has been lying in a folder anybody may write to. It is held until it runs."""
    try:
        with hold(path) as src:
            if hashlib.file_digest(src, "sha256").hexdigest() != value:
                journal.LOG.error("The installer changed after the download")
                return False
            os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            return QProcess.startDetached(str(path), [])[0]
    except OSError:
        journal.LOG.exception("Installer unavailable")
        return False


class Updates(QWidget):
    """The "Updates" section of the settings."""

    checked = Signal(object, object)  # release or None, error or None
    moved = Signal(int)
    loaded = Signal(object, object)   # (file, hash) or None, error or None

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.release = None
        self.busy = self.asked = False
        self.said = ("", "")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        line = QHBoxLayout()
        box.addLayout(line)
        self.status = QLabel("")
        self.status.setObjectName("heading")
        self.status.setWordWrap(True)
        line.addWidget(self.status, 1)
        self.check_button = self.button(line, "Проверить обновления", lambda: self.check(True), "tonal")
        self.daily = QCheckBox("Проверять раз в день")
        self.daily.setChecked(host.updates["auto"])
        self.daily.toggled.connect(self.switch)
        box.addWidget(self.daily)
        hint = QLabel("Программа обращается только к GitHub. Если выключить, проверка идёт лишь по кнопке.")
        hint.setObjectName("sub")
        hint.setWordWrap(True)
        box.addWidget(hint)
        self.news = QLabel("")
        self.news.setTextFormat(Qt.PlainText)
        self.news.setWordWrap(True)
        self.news.setAlignment(Qt.AlignTop)
        self.view = QScrollArea()
        self.view.setWidgetResizable(True)
        self.view.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget {background:transparent; border:none;}")
        self.view.setWidget(self.news)
        box.addWidget(self.view, 1)
        self.bar = QProgressBar()
        self.bar.hide()
        box.addWidget(self.bar)
        line = QHBoxLayout()
        box.addLayout(line)
        self.get = self.button(line, "Скачать и установить" if installed() else "Скачать архив", self.load, "primary")
        self.get.hide()
        line.addStretch()
        self.button(line, "Страница выпусков", lambda: QDesktopServices.openUrl(QUrl(PAGE)))
        self.checked.connect(self.show_result)
        self.moved.connect(self.bar.setValue)
        self.loaded.connect(self.finish)
        self.timer = QTimer(self, interval=3600 * 1000)
        self.timer.timeout.connect(self.daily_check)
        if host.updates["auto"]:
            self.timer.start()
            QTimer.singleShot(15000, self.daily_check)
        self.say("Rainy Studio " + VERSION)

    def button(self, line, value, slot, kind=""):
        b = QPushButton(value)
        b.setObjectName(kind)
        b.setAutoDefault(False)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: slot())
        line.addWidget(b)
        return b

    def say(self, text, tail=""):
        self.said = (text, tail)
        self.status.setText(tr(text) + tail)

    def retranslate(self):
        self.say(*self.said)
        if self.release:
            self.news.setText(notes(self.release["notes"], languages.LANG))

    def switch(self, on):
        self.host.updates["auto"] = on
        self.host.persist()
        if on:
            self.timer.start()
            self.daily_check()
        else:
            self.timer.stop()

    def daily_check(self):
        if self.host.updates["auto"] and not 0 <= time.time() - self.host.updates["last"] < DAY:
            self.check(False)

    def check(self, asked):
        if self.busy or self.host.updating or self.host.exiting:
            return
        self.busy, self.asked = True, asked
        self.check_button.setEnabled(False)
        self.get.setEnabled(False)
        if asked:
            self.say("Проверяю обновления…")

        def work():
            try:
                self.checked.emit(newest(json.loads(fetch(API, 4 << 20))), None)
            except Exception as error:  # noqa: BLE001 - no network, strange answers
                self.checked.emit(None, error)

        threading.Thread(target=work, daemon=True, name="updates").start()

    def show_result(self, release, error):
        self.busy = False
        self.check_button.setEnabled(True)
        self.get.setEnabled(True)
        if error is not None:
            journal.LOG.info("No answer about updates: %s", error)
            if self.asked:
                self.say("Не удалось проверить обновления")
            return
        self.host.updates["last"] = int(time.time())
        self.host.persist()
        self.release = release
        self.get.setVisible(release is not None)
        if release is None:
            self.news.setText("")
            self.say("Установлена последняя версия", " · " + VERSION)
            return
        self.say("Доступна версия", " " + release["version"])
        self.news.setText(notes(release["notes"], languages.LANG))
        if not self.asked and self.host.updates["told"] != release["version"]:
            self.host.updates["told"] = release["version"]
            self.host.persist()
            message = tr("Доступна версия") + " " + release["version"]
            self.host.notify(message)
            if self.host.tray.isVisible():
                self.host.tray.showMessage("Rainy Studio", message)

    def load(self):
        if self.busy or not self.release or self.host.updating:
            return
        self.busy = True
        self.check_button.setEnabled(False)
        self.get.setEnabled(False)
        self.bar.setValue(0)
        self.bar.show()
        self.say("Скачиваю…")
        release = self.release

        def work():
            try:
                self.loaded.emit(download(release, self.moved.emit), None)
            except Exception as error:  # noqa: BLE001
                self.loaded.emit(None, error)

        threading.Thread(target=work, daemon=True, name="update").start()

    def finish(self, result, error):
        self.busy = False
        self.bar.hide()
        self.check_button.setEnabled(True)
        self.get.setEnabled(True)
        if error is not None:
            journal.LOG.error("Update not downloaded: %s %s", type(error).__name__, error)
            self.say("У этого выпуска нет подписи. Скачай его со страницы выпусков." if isinstance(error, Unsigned)
                     else "Подпись файла не совпала. Установка отменена." if isinstance(error, Forged)
                     else "Не удалось скачать обновление")
            return
        self.say("Файл скачан и проверен")
        path, value = result
        if not installed():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
            return
        host = self.host
        if host.updating or host.transfer.pending or host.transfer.writing:
            return
        if not host.settings_page.ask("Установить", tr(
                "Программа закроется и откроется установщик. Настройки сохранятся, их копия ляжет в папку backups.")):
            return
        try:
            keep_settings()
        except OSError as problem:
            self.say("Ошибка записи", f" · {problem}")
            return
        host.after_exit = (path, value)
        host.quit_app()
