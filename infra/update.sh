#!/usr/bin/env bash
# Install or update the app on the server, then wait until it is healthy.
# Usage, from anywhere on the server:
#   bash infra/update.sh             # the newest commit on main
#   bash infra/update.sh <commit>    # one particular version, such as an older one
# GitHub builds the image after CI passes on main; this script only downloads it.
set -euo pipefail

IMAGE=ghcr.io/ajruplinger/accessible-sidewalk-map

compose() {
  docker compose --env-file .env -f infra/docker-compose.prod.yml "$@"
}

main() {
  cd "$(dirname "$0")/.."
  if [ ! -f .env ]; then
    echo "There is no .env file here yet. See infra/README.md." >&2
    exit 1
  fi

  git fetch --quiet origin main
  local previous target
  previous=$(git rev-parse HEAD)
  # "^{commit}" makes git check that the commit exists and print its full hash.
  target=$(git rev-parse --verify "${1:-origin/main}^{commit}")

  # Download first. If this fails, nothing on the server has changed yet.
  echo "Downloading version $target"
  if ! docker pull --quiet "$IMAGE:$target"; then
    echo "Couldn't download that version. Nothing was changed." >&2
    echo "Check that its \"Publish image\" run on GitHub's Actions tab is green." >&2
    exit 1
  fi

  # Use the compose file from the same commit as the image. "--detach" checks out one exact commit
  # instead of a branch; git refuses if it would overwrite edits made on the server.
  git checkout --quiet --detach "$target"
  # docker-compose.prod.yml runs whichever image is called "installed".
  docker tag "$IMAGE:$target" "$IMAGE:installed"

  echo "Starting it (this can take a few minutes the first time)"
  if ! compose up -d --wait --wait-timeout 240; then
    compose logs --tail 40 app >&2 || true
    echo "The new version isn't healthy. The app's last log lines are above." >&2
    if [ "$previous" != "$target" ]; then
      echo "To go back: bash infra/update.sh $previous" >&2
    fi
    exit 1
  fi

  # Remove only the version just replaced. A general "docker image prune" could delete images that
  # belong to other things on this server.
  if [ "$previous" != "$target" ]; then
    docker image rm "$IMAGE:$previous" > /dev/null 2>&1 || true
  fi
  echo "Running version $target"
}

# Bash reads a script as it runs, and the checkout above can replace this file halfway through.
# Putting everything in a function makes bash read it all before starting.
main "$@"
exit
