#!/usr/bin/env python3
"""Generate the remote recovery manifest from an immutable Git revision."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess


REVISION = re.compile(r"[0-9a-f]{40}")
ENTRY = re.compile(r"RecoveryJson/([^/]+)\.json")


def git(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True
    ).stdout


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("revision")
    parser.add_argument("--output", type=Path, default=Path("RecoveryJson/manifest.json"))
    parser.add_argument("--base-manifest", type=Path)
    parser.add_argument("--base-tsv", type=Path)
    parser.add_argument("--base-revision")
    args = parser.parse_args()

    revision = git("rev-parse", f"{args.revision}^{{commit}}").decode().strip()
    if not REVISION.fullmatch(revision):
        raise RuntimeError("The recovery revision must resolve to a full commit hash.")

    heroes: dict[str, dict[str, object]] = {}
    if args.base_manifest:
        previous = json.loads(args.base_manifest.read_text(encoding="utf-8"))
        heroes.update(previous.get("heroes", {}))
        base_revision = args.base_revision or previous.get("revision")
    elif args.base_tsv:
        for line in args.base_tsv.read_text(encoding="utf-8").splitlines():
            name, hero_id, size, sha256 = line.split("\t")
            heroes[name] = {"id": int(hero_id), "size": int(size), "sha256": sha256}
        base_revision = args.base_revision
    else:
        base_revision = None

    if base_revision:
        base_revision = git("rev-parse", f"{base_revision}^{{commit}}").decode().strip()
        paths = git(
            "diff", "--name-only", base_revision, revision, "--", "RecoveryJson"
        ).decode().splitlines()
    else:
        paths = git("ls-tree", "-r", "--name-only", revision, "RecoveryJson").decode().splitlines()

    for path in paths:
        match = ENTRY.fullmatch(path)
        if not match or match.group(1) == "manifest":
            continue
        payload = git("show", f"{revision}:{path}")
        value = json.loads(payload)
        hero = match.group(1)
        hero_id = value.get("hero_id")
        if not isinstance(hero_id, int) or hero_id <= 0:
            raise RuntimeError(f"Invalid hero_id in {path}")
        heroes[hero] = {
            "id": hero_id,
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }

    if not heroes:
        raise RuntimeError("No recovery JSON files were found at the requested revision.")
    manifest = {
        "format": "nix-recovery-manifest-v1",
        "revision": revision,
        "heroes": dict(sorted(heroes.items(), key=lambda item: item[0].casefold())),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output} with {len(heroes)} verified heroes at {revision}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
