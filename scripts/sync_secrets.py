#!/usr/bin/env python3
"""Sync the deployment's required secret keys into the k8s Secret, from .env.

The manifests deployment (apps/fartemis/deployment.yaml) is the source of truth
for which secret keys the app needs: its ``secretKeyRef`` entries. This tool:

  1. reads those (env name -> secret key) pairs from the deployment,
  2. reads the keys already present in the k8s Secret,
  3. for any MISSING key, takes the value from the repo-root .env (by env name)
     and merges it into the Secret,
  4. reports any required key it could not resolve (not set in .env).

Existing keys are never overwritten unless ``--force``. Values are never
printed. ``.env`` is read only through the sanctioned loader (tools.env).

Run from the workstation (kubectl is configured there):

    env/bin/python scripts/sync_secrets.py --check   # report only, write nothing
    env/bin/python scripts/sync_secrets.py           # sync missing keys
    env/bin/python scripts/sync_secrets.py --force    # overwrite all from .env

Exit code is non-zero if any required key is still unresolved.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFESTS = "/home/solvire/Documents/projects/self_hosting/source/homelab-manifests"


def _load_env() -> None:
    """Populate os.environ from the repo-root .env via the sanctioned loader."""
    sys.path.insert(0, str(REPO_ROOT))
    import tools.env

    tools.env.load_env()


def _secret_refs(deployment: Path) -> dict[str, str]:
    """Return {secret_key: env_name} for every secretKeyRef in the deployment."""
    import yaml

    refs: dict[str, str] = {}
    for doc in yaml.safe_load_all(deployment.read_text(encoding="utf-8")):
        if not isinstance(doc, dict) or doc.get("kind") != "Deployment":
            continue
        containers = (
            doc.get("spec", {}).get("template", {}).get("spec", {}).get("containers", [])
        )
        for container in containers:
            for entry in container.get("env", []) or []:
                ref = (entry.get("valueFrom") or {}).get("secretKeyRef") or {}
                if ref.get("name"):
                    refs[ref["key"]] = entry["name"]
    return refs


def _secret_keys(namespace: str, secret: str) -> set[str]:
    proc = subprocess.run(
        ["kubectl", "-n", namespace, "get", "secret", secret, "-o", "jsonpath={.data}"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.exit(f"kubectl get secret failed: {proc.stderr.strip()}")
    return set(json.loads(proc.stdout or "{}").keys())


def _patch(namespace: str, secret: str, values: dict[str, str]) -> str:
    """Merge values into the Secret. The payload goes over stdin, not argv."""
    proc = subprocess.run(
        [
            "kubectl", "-n", namespace, "patch", "secret", secret,
            "--type", "merge", "--patch-file", "/dev/stdin",
        ],
        input=json.dumps({"stringData": values}),
        text=True,
        capture_output=True,
    )
    if proc.returncode != 0:
        sys.exit(f"kubectl patch failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Sync the deployment's required secret keys into the k8s Secret, from .env."
    )
    ap.add_argument("--manifests", default=os.environ.get("MANIFESTS", DEFAULT_MANIFESTS))
    ap.add_argument("--deployment", default="apps/fartemis/deployment.yaml")
    ap.add_argument("--namespace", default="default")
    ap.add_argument("--secret", default="fartemis-secrets")
    ap.add_argument("--check", action="store_true", help="report only; write nothing")
    ap.add_argument("--force", action="store_true", help="overwrite existing keys from .env too")
    args = ap.parse_args()

    deployment = Path(args.manifests) / args.deployment
    if not deployment.is_file():
        sys.exit(f"deployment not found: {deployment}")

    _load_env()
    refs = _secret_refs(deployment)
    if not refs:
        sys.exit("no secretKeyRef entries found in the deployment")
    present = _secret_keys(args.namespace, args.secret)

    to_sync: dict[str, str] = {}
    unresolved: list[str] = []
    for key, env_name in sorted(refs.items()):
        if key in present and not args.force:
            continue
        value = os.environ.get(env_name)
        if value:
            to_sync[key] = value
        elif key not in present:
            unresolved.append(env_name)

    print(f"deployment needs {len(refs)} secret key(s); secret currently has {len(present)}")
    for key, env_name in sorted(refs.items()):
        if key in present and not args.force:
            status = "present"
        elif key in to_sync:
            status = "would sync" if args.check else "sync"
        else:
            status = f"MISSING (set {env_name} in .env)"
        print(f"  {key:28} {status}")

    if unresolved:
        print(f"\n{len(unresolved)} unresolved: {', '.join(unresolved)}")

    if args.check or not to_sync:
        if to_sync and args.check:
            print(f"\nrun without --check to sync {len(to_sync)} key(s)")
        return 1 if unresolved else 0

    _patch(args.namespace, args.secret, to_sync)
    print(f"\nsynced {len(to_sync)} key(s): {', '.join(sorted(to_sync))}")
    return 1 if unresolved else 0


if __name__ == "__main__":
    raise SystemExit(main())
