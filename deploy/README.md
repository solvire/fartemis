# deploy/

Deployment playbook for fartemis (dtac.io) in the homelab: k3s on node00/node01,
ArgoCD GitOps, Traefik ingress, public edge via an frp dial-out tunnel. This is
the operating procedure; nothing here is a build artifact.

## Contents

| File | What it holds |
|---|---|
| `release.sh` | One-command release: build the image, secret-scan, commit+push source, push the image, bump the manifests tag, commit+push, wait for ArgoCD. Run via `make release TAG=x.y.z`. |

The generic homelab build-and-release protocol lives in the mallow repo at
`deploy/build-and-release.md`; fartemis is a worked reference.

## How a release works

`make release TAG=x.y.z` runs `deploy/release.sh`:

1. Syncs the deployment's required secret keys from `.env` into the k8s Secret
   (`scripts/sync_secrets.py`); fails the release if a required key is
   unresolved.
2. Builds `ghcr.io/solvire/fartemis:x.y.z` from **HEAD (committed master)** - the
   build context is a `git archive` of HEAD, so uncommitted and untracked files
   are never shipped. Commit first, then release.
3. (optional `--smoke`) runs the image and checks `/`.
4. Pushes the image to GHCR.
5. Bumps the image tag in the manifests repo (`apps/fartemis/deployment.yaml`
   and `migrate-job.yaml`), commits and pushes `master`.
6. Forces an ArgoCD refresh, waits for the sync to *Succeed*, and verifies the
   deployed image matches the tag.

Running it **is** the operator approval to build, push, and deploy. It never
commits the source tree (a dirty tree is warned about, and its changes are not
shipped).

## Facts

| Field | Value |
|---|---|
| App / registry | `fartemis` / `ghcr.io/solvire/fartemis` |
| Dockerfile | `compose/production/django/Dockerfile` (context: repo root) |
| Container port | 5000 (`command: ["/start"]`, gunicorn; Whitenoise serves static) |
| Manifests checkout | `/home/solvire/Documents/projects/self_hosting/source/homelab-manifests` (override with `MANIFESTS=`) |
| Manifests files | `apps/fartemis/{deployment,db-service,service,ingress,migrate-job}.yaml` |
| ArgoCD app | `fartemis` (namespace `argocd`), registered in `applications.yaml`, tracks `master` -> `apps/fartemis`, automated sync (prune + selfHeal) |
| Public host | `dtac.io` (+ `www.dtac.io`) via the frp tunnel; cluster ingress uses the LAN alias `fartemis.dtac.io` |

There is no version file to bump; the image tag is the version.

## Public routing (how dtac.io reaches the cluster)

- The edge hub (`44.242.82.136`) terminates TLS and forwards to frps; the
  in-cluster `frpc` (`default/frpc`) dials out to the hub and forwards to
  Traefik. Routes are managed with `opslayer network tunnel-upsert` (see the
  opslayer repo). The `dtac.io` route maps `dtac.io` + `www.dtac.io` to
  `traefik.kube-system.svc.cluster.local` with
  `hostHeaderRewrite: fartemis.dtac.io`.
- Because of that rewrite, the cluster Ingress only needs the LAN alias
  `fartemis.dtac.io` (it matches the rewritten Host). Adding the apex to the
  Ingress is not required.

## Gotchas (read before changing deploy or the image)

- **`.env` must never be in the image.** `config/wsgi.py` does
  `env.read_env(..., overwrite=True)`, so a baked-in `.env` clobbers
  `DJANGO_SETTINGS_MODULE` and every secret with local values (this is exactly
  what broke the `0.1.2` deploy). `.dockerignore` excludes `.env*` and `env/`
  for this reason; do not remove those lines.
- **Migrations run as an ArgoCD PreSync hook** (`apps/fartemis/migrate-job.yaml`).
  A Job's pod template is immutable, so a tracked Job cannot be re-tagged; the
  hook is deleted and recreated on each sync.
- **ArgoCD can wedge on a failed sync.** If a sync fails it may get stuck
  retrying the old revision; clear it by removing the Application's finalizer,
  deleting the Application, and re-applying (the workloads are kept). Fix the
  manifests first, then reset.
- **Keep the image small.** `.dockerignore` holds the build context at ~23 MB
  (excludes `env/`, `.venv/`, `.git/`, `staticfiles/`, `docs/`, `tools/`).

## Secrets

`apps/fartemis/deployment.yaml` is the source of truth for which secret keys the
app needs (its `secretKeyRef` entries). `scripts/sync_secrets.py` (also
`make secrets-sync` / `make secrets-check`) reads those, checks the
`fartemis-secrets` Secret, and merges any **missing** key from the local `.env`
(by env name). It never prints values and never overwrites existing keys unless
`--force`. Values live only in `.env` (operator-owned) and the cluster Secret;
nothing secret is committed. The release runs the sync as its first step.

This is a stopgap until the sops flow lands (see the manifests README).

## Hard rules

- Semver tags only; never `:latest`, never overwrite a pushed tag.
- Secrets never enter git. `apps/fartemis/secret.yaml` stays untracked and is
  applied out-of-band by the operator. Never print secret values.
- `.env` files are operator-owned and untouchable: never read, write, copy, or
  display them.
- No destructive ops against prod; migrations run as the in-cluster hook Job.
- A deploy is a git commit that changes an image tag; a rollback reverts it.
  Never `kubectl set image` / `kubectl edit`.
- Operator approval gates every git commit, push, and deploy.
