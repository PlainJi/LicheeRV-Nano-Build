#!/usr/bin/env python3
"""Record the sources needed by Buildroot's selected configuration."""

import argparse
import hashlib
import json
from pathlib import Path
import sys


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--info", required=True, type=Path,
                        help="JSON produced by make -s -C buildroot show-info")
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    packages = json.loads(args.info.read_text())
    files = {}
    local_sources = []
    for name, package in sorted(packages.items()):
        for download in package.get("downloads", []):
            if download["uris"][0].startswith("local+"):
                local_sources.append({
                    "package": name,
                    "version": package["version"],
                    "directory": download["uris"][0][len("local+"):],
                })
                continue
            relative = Path(package["dl_dir"]) / download["source"]
            key = relative.as_posix()
            entry = files.setdefault(key, {
                "path": key,
                "packages": [],
                "uris": [],
            })
            entry["packages"].append({
                "name": name,
                "version": package["version"],
            })
            for uri in download["uris"]:
                if uri not in entry["uris"]:
                    entry["uris"].append(uri)

    missing = []
    for relative, entry in files.items():
        path = args.cache / relative
        if path.is_file():
            entry["sha256"] = sha256(path)
            entry["bytes"] = path.stat().st_size
        else:
            missing.append(relative)

    args.output.write_text(json.dumps({
        "files": list(files.values()),
        "local_sources": local_sources,
        "missing": missing,
    }, indent=2) + "\n")
    print(f"{len(files) - len(missing)}/{len(files)} source files cached")
    if missing:
        print("Missing sources:\n" + "\n".join(missing), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
