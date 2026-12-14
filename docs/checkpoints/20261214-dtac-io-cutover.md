# 20261214 - dtac.io cutover: ArgoCD GitOps + 0.1.3

Date: 2026-12-14. On wormhole. Goal: make fartemis deploy like the other homelab
apps and get the public site back up at dtac.io.

## Outcome

- `fartemis` is now an ArgoCD Application (registered in the homelab-manifests
  repo) and deploys like mallow / kidecon: an image-tag bump in `apps/fartemis`
  is the deploy.
- `dtac.io` (and `www.dtac.io`) serve the app: `https://dtac.io/` -> 200,
  `https://dtac.io/users/contact/` -> 200 with the Calendly link.
- Live image: `ghcr.io/solvire/fartemis:0.1.3`. ArgoCD Synced / Healthy;
  `fartemis-migrate` Job Complete.

## What was wrong (the outage)

`dtac.io` returned 503. In-cluster, Traefik with `Host: fartemis.dtac.io` also
returned 503 (mallow returned 200), so it was the app, not the edge. The web pod
was crash-looping:

    ModuleNotFoundError: No module named 'debug_toolbar'

Cause: the `0.1.2` image had **baked in the local `.env`** (the old
`.dockerignore` did not exclude it). `config/wsgi.py:46` calls
`env.read_env(..., overwrite=True)`, so the container loaded
`DJANGO_SETTINGS_MODULE=config.settings.local` -> local settings pull in
`debug_toolbar` (a local-only dep) -> crash. `0.1.1` predated the `.env`, which
is why it had worked.

## Fixes

1. `.dockerignore` rewritten to exclude `env/`, `.venv/`, `.git/`, `.env*`,
   `staticfiles/`, `docs/`, `tools/`, `deploy/`, `Makefile`, `docker-compose*.yml`,
   `*.sql*`, etc. Build context: 794 MB -> 23 MB. `.env` / `env/` can no longer
   bake in. `.gitignore` tidied too (`.envs/`, `.env.*`, `*.sql*`).
2. Registered the ArgoCD Application (homelab-manifests `applications.yaml`,
   mirroring mallow) and applied it.
3. Fixed `apps/fartemis/migrate-job.yaml`, which had never worked:
   - `apiVersion: apps/v1` -> `batch/v1`
   - dropped the invalid `spec.selector` (not valid on a Job)
   - added `spec.template.spec.restartPolicy: Never`
   - made it a PreSync hook (`argocd.argoproj.io/hook: PreSync` +
     `hook-delete-policy: BeforeHookCreation`) so the immutable Job is
     recreated each sync.
4. Cut a clean `0.1.3` with `make release TAG=0.1.3`.

## Public routing (how dtac.io reaches the cluster)

The edge hub (`44.242.82.136`) terminates TLS and forwards to frps; the
in-cluster `frpc` (`default/frpc`) dials out and forwards to Traefik. Routes are
managed by `opslayer network tunnel-upsert` (opslayer repo). The `dtac.io` route
maps `dtac.io` + `www.dtac.io` -> `traefik.kube-system.svc.cluster.local` with
`hostHeaderRewrite: fartemis.dtac.io`. Because of the rewrite, the cluster
Ingress only needs the LAN alias `fartemis.dtac.io`.

## Operational notes / gotchas

- ArgoCD got stuck retrying a failed sync revision several times; clearing it
  meant removing the Application's finalizer, deleting the Application, and
  re-applying (workloads are kept). Fix manifests first, then reset.
- The legacy Docker builder was used (no BuildKit). Layers cache; only the
  `COPY . .` layer changes when source changes.
- `make release` auto-commits the working tree (SOURCE=1, like mallow).

## Repos / commits

- `homelab-manifests`: register Application + Job fixes (through `6f1ca81`).
- `fartemis`: `.dockerignore` / `.gitignore` (`3a2e13b`), release script fix
  (`ff75d08`), Makefile + docs, this checkpoint.

## Left for the operator

- Prune the bloated `0.1.1` and `0.1.2` images from GHCR (GitHub Packages).
- Consider removing the now-unused `docker-compose.db.yml` (local DB moved to
  the host cluster).
