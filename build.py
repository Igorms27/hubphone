#!/usr/bin/env python3
"""Script de build para gerar executável único offline (Windows .exe ou Linux)."""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

from hubphone import APP_NAME, APP_VERSION

ROOT = os.path.dirname(os.path.abspath(__file__))
IS_WINDOWS = sys.platform == "win32"
SCRCPY_RELEASES_API = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"
BUNDLE_MARKER = ".hubphone-bundle-id"


def _github_headers():
    headers = {"User-Agent": f"{APP_NAME}-Builder/{APP_VERSION}"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _fetch_latest_scrcpy(dest_dir):
    """Baixa o pacote oficial mais recente do scrcpy (com adb e scrcpy-server embutidos)."""
    pattern = r"^scrcpy-win64-v.*\.zip$" if IS_WINDOWS else r"^scrcpy-linux-x86_64-v.*\.tar\.gz$"
    req = urllib.request.Request(SCRCPY_RELEASES_API, headers=_github_headers())
    with urllib.request.urlopen(req, timeout=30) as resp:
        release = json.loads(resp.read().decode("utf-8"))

    asset = None
    for item in release.get("assets", []):
        if re.match(pattern, item.get("name", "")):
            asset = item
            break

    if not asset:
        raise RuntimeError(
            f"Asset '{pattern}' não encontrado na release {release.get('tag_name')} do scrcpy."
        )

    tag = release.get("tag_name", "latest")
    url = asset["browser_download_url"]
    print(f"[build] Baixando {asset['name']} ({tag})...")

    with tempfile.TemporaryDirectory(prefix="hubphone-scrcpy-") as tmp:
        archive_path = os.path.join(tmp, asset["name"])
        dl_req = urllib.request.Request(url, headers=_github_headers())
        with urllib.request.urlopen(dl_req, timeout=120) as r, open(archive_path, "wb") as out:
            shutil.copyfileobj(r, out)

        extract_dir = os.path.join(tmp, "extract")
        os.makedirs(extract_dir, exist_ok=True)
        if archive_path.endswith(".zip"):
            with zipfile.ZipFile(archive_path, "r") as zf:
                zf.extractall(extract_dir)
        else:
            with tarfile.open(archive_path, "r:gz") as tf:
                tf.extractall(extract_dir)

        entries = [os.path.join(extract_dir, e) for e in os.listdir(extract_dir)]
        src_root = entries[0] if len(entries) == 1 and os.path.isdir(entries[0]) else extract_dir
        _copy_dir_contents(src_root, dest_dir)
    return tag


def _copy_dir_contents(src_dir, dst_dir):
    os.makedirs(dst_dir, exist_ok=True)
    for name in os.listdir(src_dir):
        if name.endswith((".bat", ".vbs")) or name in ("open_a_terminal_here.bat", "scrcpy-noconsole.vbs"):
            continue
        src = os.path.join(src_dir, name)
        dst = os.path.join(dst_dir, name)
        if os.path.isdir(src):
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)


def _stage_system_linux_tools(dest_dir):
    """Copia scrcpy, adb e scrcpy-server instalados no Linux atual (build local offline)."""
    scrcpy_bin = shutil.which("scrcpy")
    adb_bin = shutil.which("adb")
    if not scrcpy_bin or not adb_bin:
        raise RuntimeError("scrcpy ou adb não encontrados no PATH do sistema.")

    server_candidates = [
        "/usr/share/scrcpy/scrcpy-server",
        "/usr/local/share/scrcpy/scrcpy-server",
        os.path.join(os.path.dirname(os.path.realpath(scrcpy_bin)), "scrcpy-server"),
    ]
    server_path = next((p for p in server_candidates if os.path.isfile(p)), None)
    if not server_path:
        raise RuntimeError("Arquivo scrcpy-server não encontrado no sistema.")

    os.makedirs(dest_dir, exist_ok=True)
    for src, name in ((scrcpy_bin, "scrcpy"), (adb_bin, "adb"), (server_path, "scrcpy-server")):
        dst = os.path.join(dest_dir, name)
        shutil.copy2(os.path.realpath(src), dst)
        if name in ("scrcpy", "adb"):
            mode = os.stat(dst).st_mode
            os.chmod(dst, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return "system"


def _write_bundle_marker(vendor_dir, tag):
    h = hashlib.sha256()
    h.update(f"{APP_VERSION}:{tag}".encode("utf-8"))
    for root, dirs, files in os.walk(vendor_dir):
        dirs.sort()
        for fname in sorted(files):
            if fname == BUNDLE_MARKER:
                continue
            fpath = os.path.join(root, fname)
            rel = os.path.relpath(fpath, vendor_dir)
            h.update(rel.encode("utf-8"))
            h.update(str(os.path.getsize(fpath)).encode("utf-8"))
    marker = f"{APP_VERSION}-{tag}-{h.hexdigest()[:12]}"
    with open(os.path.join(vendor_dir, BUNDLE_MARKER), "w", encoding="utf-8") as f:
        f.write(marker + "\n")
    return marker


def _prepare_icon(build_dir):
    png_path = os.path.join(ROOT, "assets", "icon.png")
    if not os.path.isfile(png_path):
        return None
    if not IS_WINDOWS:
        return png_path
    ico_path = os.path.join(build_dir, "icon.ico")
    try:
        from PIL import Image

        img = Image.open(png_path)
        img.save(ico_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
        return ico_path
    except Exception:  # noqa: BLE001
        return None


def main():
    parser = argparse.ArgumentParser(description="Compila executável único offline do HubPhone.")
    parser.add_argument("--vendor-dir", help="Pasta local com scrcpy/adb prontos para embutir.")
    parser.add_argument(
        "--use-system-tools",
        action="store_true",
        help="No Linux, embute scrcpy/adb já instalados no sistema (build offline).",
    )
    args = parser.parse_args()

    build_dir = os.path.join(ROOT, "build")
    dist_dir = os.path.join(ROOT, "dist")
    vendor_dir = os.path.join(build_dir, "vendor_bin")

    if os.path.isdir(vendor_dir):
        shutil.rmtree(vendor_dir)
    os.makedirs(vendor_dir, exist_ok=True)

    if args.vendor_dir:
        print(f"[build] Copiando ferramentas de {args.vendor_dir}...")
        _copy_dir_contents(args.vendor_dir, vendor_dir)
        tag = "local"
    elif args.use_system_tools and not IS_WINDOWS:
        print("[build] Empacotando scrcpy/adb do sistema...")
        tag = _stage_system_linux_tools(vendor_dir)
    else:
        tag = _fetch_latest_scrcpy(vendor_dir)

    marker = _write_bundle_marker(vendor_dir, tag)
    print(f"[build] Bundle preparado: {marker}")

    exe_name = APP_NAME if IS_WINDOWS else f"{APP_NAME}-linux"
    sep = ";" if IS_WINDOWS else ":"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        exe_name,
        "--distpath",
        dist_dir,
        "--workpath",
        os.path.join(build_dir, "pyinstaller"),
        "--specpath",
        build_dir,
        "--add-data",
        f"{vendor_dir}{sep}bin",
    ]

    icon_png = os.path.join(ROOT, "assets", "icon.png")
    if os.path.isfile(icon_png):
        cmd.extend(["--add-data", f"{icon_png}{sep}assets"])

    icon_file = _prepare_icon(build_dir)
    if icon_file:
        cmd.extend(["--icon", icon_file])

    cmd.append(os.path.join(ROOT, "main.py"))

    print("[build] Executando PyInstaller...")
    subprocess.run(cmd, check=True, cwd=ROOT)

    out_path = os.path.join(dist_dir, f"{exe_name}.exe" if IS_WINDOWS else exe_name)
    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    print(f"[build] Concluído: {out_path} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
