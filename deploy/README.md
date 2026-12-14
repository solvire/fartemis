# deploy/

Deployment playbook for fartemis in the dtac.io homelab (k3s on `node00` /
`node01`, ArgoCD GitOps, Traefik ingress, public edge via an frp dial-out
tunnel). Nothing here is a build artifact; it is the operating procedure.

## Contents

| File | What it holds |
|---|---|
| `release.sh` | One-command release: build the image, secret-scan, commit+push source, push the image, bump the manifests tag, commit+push, wait for ArgoCD. Run via `make release TAG=x.y.z`. |

The generic homelab build-and-release protocol (inputs, target environment,
deploy contract, worked references) lives in the mallow repo at
`deploy/build-and-release.md`; fartemis is one of its worked references.

## How a release works

`make release TAG=x.y.z` runs `deploy/release.sh`, which:

1. Builds `ghcr.io/solvire/fartemis:x.y.z` from `compose/production/django/Dockerfile`.
2. (optional `--smoke`) runs the image and checks it serves `/`.
3. Runs a `detect-secrets` scan (excludes `.env`).
4. Commits the source tree and pushes `origin` (so the image is source-pinned).
5. Pushes the image to GHCR.
6. Bumps the image tag in the manifests repo (`apps/fartemis/deployment.yaml`
   and `migrate-job.yaml`), commits and pushes `master`.
7. Forces an ArgoCD refresh and waits for the synced revision + rollout.

Running it **is** the operator approval to build, push, commit, and push.

## Facts

| Field | Value |
|---|---|
| App / registry | `fartemis` / `ghcr.io/solvire/fartemis` |
| Dockerfile | `compose/production/django/Dockerfile` (context: repo root) |
| Container port | 5000 (`command: ["/start"]`, gunicorn) |
| Manifests checkout | `/home/solvire/Documents/projects/self_hosting/source/homelab-manifests` (override with `MANIFESTS=`) |
| Manifests files | `apps/fartemis/deployment.yaml`, `apps/fartemis/migrate-job.yaml` |
| ArgoCD app | `fartemis` (namespace `argocd`) |
| Public host | `dtac.io` (+ `www`); LAN alias `fartemis.dtac.io` |

There is no version file to bump; the image tag is the version.

## Hard rules

- Semver tags only; never `:latest`, never overwrite a pushed tag.
- Secrets never enter git. `apps/fartemis/secret.yaml` stays untracked and is
  applied out-of-band by the operator. Never print secret values.
- `.env` files are operator-owned and untouchable: never read, write, copy, or
  display them.
- No destructive ops against prod; migrations run as an in-cluster Job
  (`migrate-job.yaml`).
- A deploy is a git commit that changes an image tag; a rollback reverts it.
  Never `kubectl set image` / `kubectl edit`.
- Operator approval gates every git commit, push, and deploy.
