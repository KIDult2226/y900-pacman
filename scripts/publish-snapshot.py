#!/usr/bin/env python3
"""Build an unsigned pacman snapshot from pinned GitHub release packages.

The workflow signs every payload, database, files index, SHA256SUMS and this
snapshot manifest with the repository's existing pacman signing subkey before
uploading the release as a draft and publishing it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

PACKAGE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9@._+-]*$")
ARCH_RE = re.compile(r"^(aarch64|x86_64|any)$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ARCHIVE_RE = re.compile(r"^(.+)-(.+)-(aarch64|x86_64|any)\.pkg\.tar\.(zst|xz|gz)$")


class SnapshotError(RuntimeError):
    pass


def run(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None,
        capture: bool = False, text: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        check=False,
        text=text,
        capture_output=capture,
    )
    if completed.returncode != 0:
        stderr = completed.stderr if capture and text else ""
        raise SnapshotError(f"command failed ({completed.returncode}): {' '.join(cmd)}\n{stderr}")
    return completed


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"cannot read manifest {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise SnapshotError("sources manifest must be a JSON object")
    return value


def gh_json(args: list[str]) -> object:
    result = run(["gh", *args], capture=True)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise SnapshotError(f"gh returned invalid JSON for {' '.join(args)}") from exc


def read_pkginfo(path: Path) -> dict[str, list[str]]:
    commands = [
        ["bsdtar", "-xOf", str(path), ".PKGINFO"],
        ["tar", "-xOf", str(path), ".PKGINFO"],
        ["bash", "-o", "pipefail", "-c", 'zstd -dc -- "$1" | tar -xOf - .PKGINFO', "bash", str(path)],
        ["bash", "-o", "pipefail", "-c", 'xz -dc -- "$1" | tar -xOf - .PKGINFO', "bash", str(path)],
        ["bash", "-o", "pipefail", "-c", 'gzip -dc -- "$1" | tar -xOf - .PKGINFO', "bash", str(path)],
    ]
    output = None
    last_error = None
    for command in commands:
        result = subprocess.run(command, check=False, capture_output=True, text=True)
        if result.returncode == 0:
            output = result.stdout
            break
        last_error = result.stderr.strip()
    if output is None:
        raise SnapshotError(f"cannot read .PKGINFO from {path.name}: {last_error}")
    values: dict[str, list[str]] = {}
    for line in output.splitlines():
        if " = " in line:
            key, value = line.split(" = ", 1)
            values.setdefault(key, []).append(value)
    for key in ("pkgname", "pkgver", "arch"):
        if len(values.get(key, [])) != 1:
            raise SnapshotError(f"{path.name}: .PKGINFO must contain exactly one {key}")
    return values


def select_source_assets(source: dict, kind: str) -> list[dict]:
    repository = source.get("repository")
    tag = source.get("tag")
    packages = source.get("packages")
    arches = source.get("arches", ["aarch64", "x86_64"] if kind == "dux" else ["aarch64", "any"])
    if not isinstance(repository, str) or not REPO_RE.fullmatch(repository):
        raise SnapshotError("source.repository must be owner/repository")
    if not isinstance(tag, str) or not TAG_RE.fullmatch(tag):
        raise SnapshotError(f"{repository}: invalid source tag")
    if not isinstance(packages, list) or not packages or any(
            not isinstance(name, str) or not PACKAGE_NAME_RE.fullmatch(name) for name in packages):
        raise SnapshotError(f"{repository}@{tag}: packages must be a non-empty safe package-name list")
    if len(packages) != len(set(packages)):
        raise SnapshotError(f"{repository}@{tag}: duplicate package names in source manifest")
    if not isinstance(arches, list) or not arches or any(
            not isinstance(arch, str) or not ARCH_RE.fullmatch(arch) for arch in arches):
        raise SnapshotError(f"{repository}@{tag}: invalid arches")
    if kind == "y900" and "x86_64" in arches:
        raise SnapshotError(f"{repository}@{tag}: x86_64 packages are not allowed in y900-device")
    if len(arches) != len(set(arches)):
        raise SnapshotError(f"{repository}@{tag}: duplicate arches")
    release = gh_json(["api", f"repos/{repository}/releases/tags/{quote(tag, safe='')}"])
    if not isinstance(release, dict) or release.get("draft"):
        raise SnapshotError(f"{repository}@{tag}: source release is missing or is a draft")
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise SnapshotError(f"{repository}@{tag}: release assets are missing")
    selected: list[dict] = []
    used_names: set[str] = set()
    for package in packages:
        matches: list[dict] = []
        for arch in arches:
            pattern = re.compile(
                r"^" + re.escape(package) + r"-(.+)-" + re.escape(arch) + r"\.pkg\.tar\.(zst|xz|gz)$"
            )
            arch_matches = []
            for asset in assets:
                if not isinstance(asset, dict) or not isinstance(asset.get("name"), str):
                    raise SnapshotError(f"{repository}@{tag}: malformed asset record")
                name = asset["name"]
                if "-debug-" in name or name.endswith(".sig"):
                    continue
                if pattern.fullmatch(name):
                    arch_matches.append(asset)
            matches.extend(arch_matches)
        if not matches:
            raise SnapshotError(f"{repository}@{tag}: no asset found for package {package} in arches {arches}")
        for asset in matches:
            name = asset["name"]
            if name in used_names:
                continue
            used_names.add(name)
            selected.append({"repository": repository, "tag": tag, "asset": asset})
    return selected


def download_asset(source: dict, destination: Path) -> Path:
    repository, tag, asset = source["repository"], source["tag"], source["asset"]
    name = asset["name"]
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / name
    if target.exists():
        target.unlink()
    run([
        "gh", "release", "download", tag, "--repo", repository,
        "--pattern", name, "--dir", str(destination), "--clobber",
    ], capture=True)
    if not target.is_file() or target.is_symlink():
        raise SnapshotError(f"downloaded asset missing: {repository}@{tag}/{name}")
    expected_size = asset.get("size")
    if isinstance(expected_size, bool) or not isinstance(expected_size, int) or expected_size <= 0:
        raise SnapshotError(f"{repository}@{tag}/{name}: invalid source size")
    if target.stat().st_size != expected_size:
        raise SnapshotError(
            f"{repository}@{tag}/{name}: size mismatch ({target.stat().st_size} != {expected_size})"
        )
    digest = asset.get("digest")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        raise SnapshotError(f"{repository}@{tag}/{name}: source asset has no GitHub SHA-256 digest")
    expected_sha = digest.split(":", 1)[1].lower()
    actual_sha = sha256_file(target)
    if actual_sha != expected_sha:
        raise SnapshotError(f"{repository}@{tag}/{name}: SHA-256 mismatch")
    return target


def package_record(path: Path, source: dict, kind: str) -> dict:
    if re.fullmatch(r".+\.pkg\.tar\.(zst|xz|gz)", path.name) is None:
        raise SnapshotError(f"unexpected package filename: {path.name}")
    values = read_pkginfo(path)
    name = values["pkgname"][0]
    version = values["pkgver"][0]
    arch = values["arch"][0]
    if not PACKAGE_NAME_RE.fullmatch(name):
        raise SnapshotError(f"{path.name}: unsafe package name")
    if arch not in {"aarch64", "x86_64", "any"}:
        raise SnapshotError(f"{path.name}: unsupported package architecture {arch}")
    if kind == "y900" and arch == "x86_64":
        raise SnapshotError(f"{path.name}: x86_64 package cannot enter y900-device")
    extension = path.name.rsplit(".pkg.tar.", 1)[1]
    filename_version = version.split(":", 1)[-1]
    expected_name = f"{name}-{filename_version}-{arch}.pkg.tar.{extension}"
    if path.name != expected_name:
        raise SnapshotError(f"{path.name}: filename does not match .PKGINFO identity ({expected_name})")
    return {
        "name": name,
        "version": version,
        "arch": arch,
        "filename": path.name,
        "size": path.stat().st_size,
        "sha256": sha256_file(path),
        "source_repository": source["repository"],
        "source_tag": source["tag"],
        "source_asset": source["asset"]["name"],
    }


def build_database(key: str, package_files: list[Path], dist: Path, work: Path) -> dict:
    if not package_files:
        raise SnapshotError(f"{key}: refusing to create an empty database")
    db_work = work / key
    db_work.mkdir(parents=True)
    for package in package_files:
        shutil.copy2(package, db_work / package.name)
    names = sorted(package.name for package in package_files)
    if shutil.which("repo-add"):
        run(["repo-add", "--nocolor", "--remove", f"{key}.db.tar.gz", *names], cwd=db_work)
    else:
        run([
            "docker", "run", "--rm",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "-v", f"{db_work}:/repo",
            "-w", "/repo",
            "archlinux:base",
            "repo-add", "--nocolor", "--remove", f"{key}.db.tar.gz", *names,
        ])
    db_source = db_work / f"{key}.db.tar.gz"
    files_source = db_work / f"{key}.files.tar.gz"
    for required in (db_source, files_source):
        if not required.is_file() or required.is_symlink():
            raise SnapshotError(f"repo-add did not produce a regular archive: {required.name}")
    db_target = dist / f"{key}.db"
    files_target = dist / f"{key}.files"
    shutil.copy2(db_source, db_target)
    shutil.copy2(files_source, files_target)
    members = run(["bsdtar", "-tf", str(db_target)], capture=True).stdout.splitlines()
    desc_entries = [item for item in members if item.endswith("/desc")]
    if len(desc_entries) != len(package_files):
        raise SnapshotError(
            f"{key}: database has {len(desc_entries)} package entries; expected {len(package_files)}"
        )
    return {
        "db": db_target.name,
        "files": files_target.name,
        "packages": names,
    }


def write_sha256sums(dist: Path) -> None:
    names = sorted(
        path.name for path in dist.iterdir()
        if path.is_file() and not path.is_symlink() and path.name != "SHA256SUMS"
    )
    if not names:
        raise SnapshotError("no payload files to checksum")
    lines = [f"{sha256_file(dist / name)}  {name}" for name in names]
    sums = dist / "SHA256SUMS"
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    run(["sha256sum", "-c", "SHA256SUMS"], cwd=dist)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", required=True, help="pinned snapshot-sources.json")
    parser.add_argument("--kind", required=True, choices=("dux", "y900"))
    parser.add_argument("--output", required=True, help="output directory (must not exist or be empty)")
    parser.add_argument("--repository", default="", help="target GitHub repository (owner/name)")
    parser.add_argument("--notes", help="optional release-notes output path")
    args = parser.parse_args()

    manifest = load_json(Path(args.sources))
    if manifest.get("schema_version") != 1:
        raise SnapshotError("unsupported snapshot sources schema_version")
    sources = manifest.get("sources")
    if not isinstance(sources, list) or not sources:
        raise SnapshotError("sources must be a non-empty list")
    output = Path(args.output)
    if output.exists():
        if not output.is_dir() or any(output.iterdir()):
            raise SnapshotError(f"output directory is not empty: {output}")
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="snapshot-work-"))
    try:
        all_sources = []
        selected_sources = []
        requested_by_source: dict[tuple[str, str], set[str]] = {}
        seen_specs: set[tuple[str, str, str]] = set()
        for index, source in enumerate(sources):
            if not isinstance(source, dict):
                raise SnapshotError(f"sources[{index}] must be an object")
            selected = select_source_assets(source, args.kind)
            selected_sources.extend(selected)
            key = (source["repository"], source["tag"])
            if key in requested_by_source:
                raise SnapshotError(f"duplicate source entry: {key[0]}@{key[1]}")
            requested_by_source[key] = set(source["packages"])
            all_sources.append({
                "repository": source["repository"],
                "tag": source["tag"],
                "packages": source["packages"],
                "arches": source.get("arches", ["aarch64", "x86_64"] if args.kind == "dux" else ["aarch64", "any"]),
            })
        packages_by_key: dict[tuple[str, str], dict] = {}
        downloaded_files: dict[str, Path] = {}
        for source in selected_sources:
            spec_key = (source["repository"], source["tag"], source["asset"]["name"])
            if spec_key in seen_specs:
                continue
            seen_specs.add(spec_key)
            destination = work / "downloads" / source["repository"].replace("/", "__") / source["tag"]
            path = download_asset(source, destination)
            values = read_pkginfo(path)
            requested = requested_by_source[(source["repository"], source["tag"])]
            if values["pkgname"][0] not in requested:
                continue
            record = package_record(path, source, args.kind)
            key = (record["name"], record["arch"])
            existing = packages_by_key.get(key)
            if existing is not None:
                if existing["sha256"] != record["sha256"] or existing["size"] != record["size"]:
                    raise SnapshotError(f"duplicate package differs for {key}: {existing['filename']} vs {record['filename']}")
                continue
            packages_by_key[key] = record
            downloaded_files[record["filename"]] = path

        found_by_source: dict[tuple[str, str], dict[str, set[str]]] = {}
        for record in packages_by_key.values():
            source_key = (record["source_repository"], record["source_tag"])
            found_by_source.setdefault(source_key, {}).setdefault(record["name"], set()).add(record["arch"])
        for source_key, requested in requested_by_source.items():
            found = found_by_source.get(source_key, {})
            for package in sorted(requested):
                package_arches = found.get(package, set())
                if not package_arches:
                    raise SnapshotError(f"{source_key[0]}@{source_key[1]}: selected package missing after .PKGINFO validation: {package}")
                if args.kind == "dux":
                    if not (package_arches & {"aarch64", "any"}) or not (package_arches & {"x86_64", "any"}):
                        raise SnapshotError(
                            f"{source_key[0]}@{source_key[1]}: {package} lacks one of the two Dux architectures: {sorted(package_arches)}"
                        )

        dist = output
        for filename, path in sorted(downloaded_files.items()):
            shutil.copy2(path, dist / filename)

        groups: dict[str, list[Path]] = {}
        if args.kind == "dux":
            groups["dux-aarch64"] = [
                dist / rec["filename"] for rec in packages_by_key.values() if rec["arch"] in {"aarch64", "any"}
            ]
            groups["dux-x86_64"] = [
                dist / rec["filename"] for rec in packages_by_key.values() if rec["arch"] in {"x86_64", "any"}
            ]
        else:
            groups["y900-device"] = [
                dist / rec["filename"] for rec in packages_by_key.values() if rec["arch"] in {"aarch64", "any"}
            ]

        repository_entries = {
            key: build_database(key, sorted(files, key=lambda item: item.name), dist, work)
            for key, files in sorted(groups.items())
        }
        snapshot = {
            "schema_version": 1,
            "kind": "pacman-snapshot",
            "target_repository": args.repository or "(local)",
            "sources": all_sources,
            "packages": sorted(packages_by_key.values(), key=lambda item: (item["name"], item["arch"])),
            "repositories": repository_entries,
        }
        manifest_path = dist / "snapshot-manifest.json"
        manifest_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        write_sha256sums(dist)

        if args.notes:
            notes = [
                f"# Pacman snapshot {args.repository or '(local)'}",
                "",
                f"Architectures/databases: {', '.join(sorted(repository_entries))}",
                f"Packages: {len(packages_by_key)}",
                "",
                "Built from pinned public release assets:",
            ]
            for source in all_sources:
                notes.append(
                    f"- `{source['repository']}@{source['tag']}`: {len(source['packages'])} package(s)"
                )
            notes += [
                "",
                "All packages, database/files indexes, `SHA256SUMS` and `snapshot-manifest.json` are signed with the repository signing subkey.",
                "Signatures are detached `.sig` files; `signature-manifest.json` lists them.",
            ]
            Path(args.notes).write_text("\n".join(notes) + "\n", encoding="utf-8")
        print(json.dumps({
            "packages": len(packages_by_key),
            "repositories": {key: len(value["packages"]) for key, value in repository_entries.items()},
            "database_files": sorted(repository_entries),
        }, ensure_ascii=False))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SnapshotError as exc:
        print(f"snapshot error: {exc}", file=sys.stderr)
        raise SystemExit(1)