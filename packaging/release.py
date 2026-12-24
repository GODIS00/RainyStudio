"""Package the compiled Rust application. Sign checksums locally with seal."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
HERE = ROOT / "packaging"
VERSION = re.search(r'^version = "(.+)"', (ROOT / "Cargo.toml").read_text(encoding="utf-8"), re.M)[1]


def compiler():
    folders = [Path.home() / ".local" / "innosetup"] + [
        Path(os.environ[key]) / "Inno Setup 7" for key in ("ProgramFiles", "ProgramFiles(x86)") if key in os.environ]
    found = [os.environ.get("ISCC"), shutil.which("ISCC"), *(folder / "ISCC.exe" for folder in folders)]
    for path in found:
        if path and Path(path).exists():
            return str(path)
    raise SystemExit("Inno Setup 7 not found: https://jrsoftware.org/isdl.php")


def licenses():
    """The texts of everything that is inside the program: what cargo has linked, and the font."""
    raw = subprocess.run(["cargo", "metadata", "--locked", "--format-version", "1", "--filter-platform", "x86_64-pc-windows-gnu"],
                         cwd=ROOT, check=True, capture_output=True).stdout
    data = json.loads(raw)
    packages = {p["id"]: p for p in data["packages"]}
    nodes = {n["id"]: n for n in data["resolve"]["nodes"]}
    root = data["resolve"]["root"]
    seen, open_ = set(), [root]
    while open_:
        now = open_.pop()
        if now in seen:
            continue
        seen.add(now)
        for dep in nodes[now]["deps"]:
            macro = any("proc-macro" in t["kind"] for t in packages[dep["pkg"]]["targets"])
            if not macro and any(kind["kind"] is None for kind in dep["dep_kinds"]):
                open_.append(dep["pkg"])
    rows, texts = [], {}
    for package in sorted((packages[i] for i in seen if i != root), key=lambda p: (p["name"], p["version"])):
        name = f"{package['name']} {package['version']}"
        rows.append(f"{name}: {package['license'] or 'see its text'}, {package['repository'] or 'crates.io'}")
        for path in sorted(Path(package["manifest_path"]).parent.iterdir()):
            if path.is_file() and re.match(r"(licen[sc]e|copying|unlicense|notice)", path.name, re.I):
                text = path.read_text(encoding="utf-8", errors="replace").strip()
                texts.setdefault(text, []).append(name)
        for path in sorted((Path(package["manifest_path"]).parent / "LICENSES").glob("*Royalty-free*")):
            texts.setdefault(path.read_text(encoding="utf-8").strip(), []).append(name)
    texts.setdefault((ROOT / "ui" / "fonts" / "OFL.txt").read_text(encoding="utf-8").strip(), []).append("Nunito")
    line = "\n\n" + "=" * 80 + "\n"
    head = ("Rainy Studio is under the MIT License. It contains these components.\n\n"
            "Slint is used under the Slint Royalty-free Desktop, Mobile, and Web Applications License 2.0.\n"
            "Made with Slint: https://slint.dev\n"
            "Nunito: SIL Open Font License 1.1. The arrows, dots and the tick in it are ours.\n"
            "The standard library of Rust: MIT or Apache-2.0. The runtime of GCC: GPL-3.0 with the runtime exception.\n"
            "The factory firmware belongs to Wobkey and is not included.\n\n")
    whole = head + "\n".join(rows) + "".join(line + ", ".join(names) + "\n\n" + text for text, names in texts.items())
    (HERE / "THIRD-PARTY.txt").write_text(whole + "\n", encoding="utf-8")
    return len(rows), len(texts)


NAME = f"RainyStudio-{VERSION}"


def pack():
    name = NAME
    program = DIST / "RainyStudio.exe"
    if not program.exists():
        raise SystemExit(f"{program} is missing")
    print("licenses: %d components, %d texts" % licenses())
    subprocess.run([compiler(), "/Qp", "/DAppVersion=" + VERSION, "/DNumbers=" + VERSION.split("-")[0] + ".0", "/DBuild=" + name,
                    str(HERE / "installer.iss")], check=True)
    with zipfile.ZipFile(DIST / (name + "-portable.zip"), "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        out.write(program, name + "/RainyStudio.exe")
        for path in (HERE / "README.txt", HERE / "THIRD-PARTY.txt", ROOT / "LICENSE"):
            out.write(path, f"{name}/{path.name}")


def seal():
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    files = [DIST / (NAME + end) for end in ("-setup.exe", "-portable.zip")]
    data = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in files).encode("ascii")
    path = Path(os.environ.get("RAINY_KEY") or Path.home() / ".rainystudio" / "release-key.pem")
    key = load_pem_private_key(path.read_bytes(), None)
    if key.public_key().public_bytes_raw().hex() != "a70417d0304b89474c32257c110b9478494a47003b724e5fb952ae1bef1f0d19":
        raise SystemExit("Incorrect release key")
    signature = key.sign(data)
    key.public_key().verify(signature, data)
    (DIST / "SHA256SUMS.txt").write_bytes(data)
    (DIST / "SHA256SUMS.txt.sig").write_bytes(signature.hex().encode() + b"\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["pack"]:
        pack()
    elif sys.argv[1:] == ["seal"]:
        seal()
    else:
        raise SystemExit("Usage: release.py pack | seal")
