"""Record all repository Application sources and reject preparation consumption."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess

import yaml

BASELINE = "d21d2c2bc9ae01504f6973a01168bb747cb0e5f9"
PREPARATION = "preparation/trail-supply"


def git(*args):
    return subprocess.check_output(["git", *args])


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def analyze():
    # Git applies the repository's checkout filters (including Windows CRLF).
    # Compare active Git content, not platform-specific working-file newlines.
    subprocess.run(["git", "diff", "--exit-code", BASELINE, "--", "argocd", "environments", "charts"], check=True)
    names = git("ls-tree", "-r", "--name-only", BASELINE).decode().splitlines()
    references = []
    hashes = {}
    for name in names:
        if name.startswith(("argocd/", "environments/", "charts/")):
            raw = git("show", BASELINE + ":" + name)
            hashes[name] = sha(raw)
        if not name.endswith((".yaml", ".yml")) or "/templates/" in name:
            continue
        raw = git("show", BASELINE + ":" + name)
        for document in yaml.safe_load_all(raw):
            if not isinstance(document, dict):
                continue
            kind = document.get("kind")
            assert kind != "ApplicationSet", "Review newly discovered generator before proceeding"
            if kind != "Application":
                continue
            spec = document["spec"]
            sources = spec.get("sources", [spec["source"]] if "source" in spec else [])
            for source in sources:
                path = source.get("path")
                if path:
                    clean = PurePosixPath(path)
                    candidate = PurePosixPath(PREPARATION)
                    assert clean != PurePosixPath("."), "Repository-wide source requires review"
                    assert clean != candidate and clean not in candidate.parents and candidate not in clean.parents
                assert PREPARATION not in json.dumps(source), "Preparation referenced by an existing Application"
            references.append({"file": name, "name": document["metadata"]["name"],
                               "destination": spec.get("destination"), "sources": sources,
                               "syncPolicy": spec.get("syncPolicy", {})})
    # Any additional tracked Application outside the candidate requires review too.
    current = git("ls-files").decode().splitlines()
    assert not [n for n in current if n not in names and not n.startswith(PREPARATION + "/")]
    return {"baseline": BASELINE, "preparationRoot": PREPARATION,
            "applicationSets": [], "applications": references,
            "unchangedActiveInputSha256": hashes,
            "conclusion": "No existing Application source consumes the preparation root; active inputs match baseline exactly",
            "scope": "Repository static references only; no cluster or cloud inspection"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(analyze(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
