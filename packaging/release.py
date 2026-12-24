"""Builds everything for a release into dist: the installer, the portable archive, their hashes.

    release.py          all stages at once
    release.py build    the program
    release.py pack     the installer and the archive, from the program in dist
    release.py seal     the hashes of both and their signature, needs the author's key

The stages are apart because a Windows signature changes a file: the program is signed
before pack, the installer before seal. .github/workflows/release.yml does the first two.
The installer needs Inno Setup 7. Its ISCC.exe is looked up in ISCC, PATH and the usual folders."""
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT / "src"))
from version import VERSION  # noqa: E402

NAME = "RainyStudio-" + VERSION


def compiler():
    folders = [Path.home() / ".local" / "innosetup"] + [
        Path(os.environ[key]) / "Inno Setup 7" for key in ("ProgramFiles", "ProgramFiles(x86)") if key in os.environ]
    found = [os.environ.get("ISCC"), shutil.which("ISCC"), *(folder / "ISCC.exe" for folder in folders)]
    for path in found:
        if path and Path(path).exists():
            return str(path)
    raise SystemExit("Inno Setup 7 not found: https://jrsoftware.org/isdl.php")


def archive():
    target = DIST / (NAME + "-portable.zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for path in (DIST / "RainyStudio.exe", ROOT / "packaging" / "README.txt", ROOT / "LICENSE",
                     ROOT / "docs" / "THIRD-PARTY.md"):
            out.write(path, NAME + "/" + path.name)
    return target


def installer(iscc):
    numbers = VERSION.split("-")[0] + ".0"
    subprocess.run([iscc, "/Qp", "/DAppVersion=" + VERSION, "/DNumbers=" + numbers,
                    str(ROOT / "packaging" / "installer.iss")], check=True)
    return DIST / (NAME + "-setup.exe")


def sign(path):
    """The app installs only what this signature covers. The key never enters the repository;
    copies that are out there trust this one alone, so it must not get lost."""
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    import updater

    place = Path(os.environ.get("RAINY_KEY") or Path.home() / ".rainystudio" / "release-key.pem")
    if not place.exists():
        raise SystemExit(f"No release key at {place}: the app would refuse this release")
    data = path.read_bytes()
    signature = load_pem_private_key(place.read_bytes(), None).sign(data)
    if not updater.signed(data, signature):
        raise SystemExit("The key does not match updater.KEY")
    path.with_name(updater.SIGNATURE).write_text(signature.hex() + "\n", encoding="ascii", newline="\n")


def build():
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
                    str(ROOT / "packaging" / "RainyStudio.spec")], cwd=ROOT, check=True)


def pack():
    installer(compiler())
    archive()


def seal():
    files = [DIST / (NAME + end) for end in ("-setup.exe", "-portable.zip")]
    for path in files:
        if not path.exists():
            raise SystemExit(f"{path} is missing")
    lines = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in files]
    (DIST / "SHA256SUMS.txt").write_text("".join(lines), encoding="ascii", newline="\n")
    sign(DIST / "SHA256SUMS.txt")
    print("".join(lines), end="")


def main(names):
    stages = {"build": build, "pack": pack, "seal": seal}
    if not names:
        compiler()  # better to learn now than after the build
    elif len(names) > 1 or names[0] not in stages:
        raise SystemExit("Usage: release.py [build | pack | seal]")
    for name in names or stages:
        stages[name]()


if __name__ == "__main__":
    main(sys.argv[1:])
