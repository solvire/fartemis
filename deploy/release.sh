#!/usr/bin/env bash
# Release fartemis to the dtac.io cluster.
#
# Ships ONLY what is committed on HEAD (master). Uncommitted and untracked files
# are never built into the image: the build context is a `git archive` of HEAD,
# not the working tree. Commit first, then release.
#
#   1. build the production image from HEAD (git archive | docker build)
#   2. (optional, --smoke) run the image and check it serves /
#   3. push the image to ghcr.io
#   4. bump the manifests image tag, commit + push master
#   5. wait for ArgoCD to sync the pushed commit, then verify the rollout
#
# Usage:  deploy/release.sh <TAG> [--smoke]
#         make release TAG=0.1.5
#
# Running this IS the operator approval to build, push, and deploy.
# It never writes secrets and only edits the image tags.
#
# Env: MANIFESTS  homelab-manifests checkout (override if it moves).
set -euo pipefail

TAG="${1:-}"
shift || true
SMOKE=0
for arg in "$@"; do
  case "$arg" in
    --smoke) SMOKE=1 ;;
    *) echo "release: unknown arg '$arg'" >&2; exit 2 ;;
  esac
done

APP="fartemis"
REGISTRY="ghcr.io/solvire/${APP}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFESTS="${MANIFESTS:-/home/solvire/Documents/projects/self_hosting/source/homelab-manifests}"
APP_DIR="${MANIFESTS}/apps/${APP}"
FILES=("${APP_DIR}/deployment.yaml" "${APP_DIR}/migrate-job.yaml")
DOCKERFILE="compose/production/django/Dockerfile"   # relative to the HEAD archive root
CONTAINER_PORT=5000

die() { echo "release: $*" >&2; exit 1; }

[ -n "$TAG" ] || die "usage: deploy/release.sh <TAG> [--smoke]  (e.g. 0.1.5)"
case "$TAG" in
  latest | *[!0-9A-Za-z._-]*) die "refuse tag '$TAG' (semver only, never latest)" ;;
esac
[ -d "$MANIFESTS/.git" ] || die "manifests repo not found: $MANIFESTS"
[ -f "${FILES[0]}" ] || die "manifest not found: ${FILES[0]}"
git -C "$REPO_ROOT" rev-parse --verify HEAD >/dev/null || die "no HEAD commit"

head_rev="$(git -C "$REPO_ROOT" rev-parse --short HEAD)"
if [ -n "$(git -C "$REPO_ROOT" status --porcelain)" ]; then
  echo "==> note: working tree has uncommitted/untracked changes; they are NOT shipped (building from HEAD ${head_rev})"
fi
if git -C "$REPO_ROOT" ls-files --error-unmatch .env >/dev/null 2>&1; then
  die ".env is tracked in git; refusing to build"
fi

prev="$(grep -hoE "${REGISTRY}:[0-9]+\.[0-9]+\.[0-9]+" "${FILES[@]}" | head -1)"
[ -n "$prev" ] || die "no current tag found in ${FILES[*]}"
[ "$prev" != "${REGISTRY}:${TAG}" ] || die "tag ${TAG} already pinned; nothing to do"

echo "==> sync required secret keys from .env"
"${REPO_ROOT}/env/bin/python" "${REPO_ROOT}/scripts/sync_secrets.py" \
  || die "secret sync incomplete (missing values in .env); fix and re-run"

echo "==> build ${REGISTRY}:${TAG} from HEAD ${head_rev}"
git -C "$REPO_ROOT" archive --format=tar HEAD | docker build -t "${REGISTRY}:${TAG}" -f "${DOCKERFILE}" -

if [ "$SMOKE" = "1" ]; then
  echo "==> smoke ${REGISTRY}:${TAG} (best effort; the app needs runtime env)"
  cid="$(docker run --rm -d -p 18080:${CONTAINER_PORT} "${REGISTRY}:${TAG}" || true)"
  if [ -n "$cid" ]; then
    trap 'docker rm -f "${cid:-}" >/dev/null 2>&1 || true' EXIT
    code=""
    for _ in $(seq 1 20); do
      code="$(curl -s -o /dev/null -w '%{http_code}' http://localhost:18080/ || true)"
      [ "$code" = "200" ] && break
      sleep 1
    done
    docker rm -f "$cid" >/dev/null 2>&1 || true
    trap - EXIT
    echo "   home returned '$code' (200 expected; non-200 often means missing runtime env)"
  fi
fi

echo "==> push ${REGISTRY}:${TAG}"
docker push "${REGISTRY}:${TAG}"

echo "==> bump manifests tag ${prev} -> ${REGISTRY}:${TAG}"
sed -i "s#${prev}#${REGISTRY}:${TAG}#g" "${FILES[@]}"
grep -n "${REGISTRY}:" "${FILES[@]}"

echo "==> commit + push manifests (master)"
git -C "$MANIFESTS" add "apps/${APP}/deployment.yaml" "apps/${APP}/migrate-job.yaml"
git -C "$MANIFESTS" commit -m "${APP}: deploy ${TAG}"
git -C "$MANIFESTS" push origin master
rev="$(git -C "$MANIFESTS" rev-parse HEAD)"

echo "==> wait for ArgoCD to sync ${rev:0:9} and finish"
kubectl -n argocd annotate application "$APP" argocd.argoproj.io/refresh=hard --overwrite >/dev/null
cur=""
phase=""
for _ in $(seq 1 60); do
  cur="$(kubectl get application "$APP" -n argocd -o jsonpath='{.status.sync.revision}' 2>/dev/null || true)"
  phase="$(kubectl get application "$APP" -n argocd -o jsonpath='{.status.operationState.phase}' 2>/dev/null || true)"
  [ "$cur" = "$rev" ] && [ "$phase" = "Succeeded" ] && break
  sleep 5
done
[ "$cur" = "$rev" ] || die "ArgoCD did not sync ${rev:0:9} (saw '${cur:-none}')"
[ "$phase" = "Succeeded" ] || die "ArgoCD sync for ${rev:0:9} did not succeed (phase '${phase:-none}')"

kubectl rollout status "deploy/${APP}" --timeout=180s
live="$(kubectl -n default get deploy "$APP" -o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null || true)"
[ "$live" = "${REGISTRY}:${TAG}" ] || die "deployment image is '${live}', expected ${REGISTRY}:${TAG}"
echo "==> done: ${REGISTRY}:${TAG} live (manifests rev ${rev:0:9})"
