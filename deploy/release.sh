#!/usr/bin/env bash
# Release fartemis to the dtac.io cluster. One command, source-pinned:
#
#   1. build the production image from the working tree (which becomes the commit)
#   2. (optional, --smoke) run the image and check it serves /
#   3. secret scan the working tree
#   4. commit the source tree and push origin
#   5. push the image to ghcr.io
#   6. bump the manifests image tag, commit + push master
#   7. wait for ArgoCD to sync the pushed commit, then the rollout
#
# Usage:  deploy/release.sh <TAG> [--no-source] [--smoke]
#         make release TAG=0.1.2
#
# Running this IS the operator approval to build, push, commit, and push.
# It never writes secrets and only edits the image tags.
#
# Env: MANIFESTS  homelab-manifests checkout (override if it moves).
set -euo pipefail

TAG="${1:-}"
shift || true
SOURCE=1
SMOKE=0
for arg in "$@"; do
  case "$arg" in
    --no-source) SOURCE=0 ;;
    --source) SOURCE=1 ;;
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
DOCKERFILE="${REPO_ROOT}/compose/production/django/Dockerfile"
CONTAINER_PORT=5000

die() { echo "release: $*" >&2; exit 1; }

[ -n "$TAG" ] || die "usage: deploy/release.sh <TAG> [--no-source] [--smoke]  (e.g. 0.1.2)"
case "$TAG" in
  latest | *[!0-9A-Za-z._-]*) die "refuse tag '$TAG' (semver only, never latest)" ;;
esac
[ -d "$MANIFESTS/.git" ] || die "manifests repo not found: $MANIFESTS"
[ -f "${FILES[0]}" ] || die "manifest not found: ${FILES[0]}"
[ -f "$DOCKERFILE" ] || die "dockerfile not found: $DOCKERFILE"

prev="$(grep -hoE "${REGISTRY}:[0-9]+\.[0-9]+\.[0-9]+" "${FILES[@]}" | head -1)"
[ -n "$prev" ] || die "no current tag found in ${FILES[*]}"
[ "$prev" != "${REGISTRY}:${TAG}" ] || die "tag ${TAG} already pinned; nothing to do"

echo "==> build ${REGISTRY}:${TAG}"
docker build -t "${REGISTRY}:${TAG}" -f "${DOCKERFILE}" "${REPO_ROOT}"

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

if [ "$SOURCE" = "1" ]; then
  echo "==> secret scan"
  if [ -x "${REPO_ROOT}/env/bin/detect-secrets" ]; then
    "${REPO_ROOT}/env/bin/detect-secrets" scan --exclude-files '\.env|\.secrets\.baseline' \
      | "${REPO_ROOT}/env/bin/python" -c 'import json,sys; d=json.load(sys.stdin); n=sum(len(v) for v in d.get("results",{}).values()); print("   findings:", n); sys.exit(1 if n else 0)' \
      || die "secret scan found issues; refusing to commit source"
  else
    echo "   (detect-secrets not found in env/; skipping scan)"
  fi
  echo "==> commit source (working tree) and push origin"
  git -C "$REPO_ROOT" add -A
  if git -C "$REPO_ROOT" diff --cached --quiet; then
    echo "   (working tree already clean; no source commit)"
  else
    git -C "$REPO_ROOT" commit -m "release ${TAG}"
  fi
  src_rev="$(git -C "$REPO_ROOT" rev-parse --short HEAD)"
  echo "   source rev ${src_rev}"
  git -C "$REPO_ROOT" push origin HEAD || echo "release: source push failed; commit is local (${src_rev})"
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

echo "==> wait for ArgoCD to sync ${rev:0:9}"
kubectl -n argocd annotate application "$APP" argocd.argoproj.io/refresh=hard --overwrite >/dev/null
cur=""
for _ in $(seq 1 36); do
  cur="$(kubectl get application "$APP" -n argocd -o jsonpath='{.status.sync.revision}' 2>/dev/null || true)"
  [ "$cur" = "$rev" ] && break
  sleep 5
done
[ "$cur" = "$rev" ] || die "ArgoCD did not sync ${rev:0:9} (saw '${cur:-none}')"

kubectl rollout status "deploy/${APP}" --timeout=120s
echo "==> done: ${REGISTRY}:${TAG} live (manifests rev ${rev:0:9})"
