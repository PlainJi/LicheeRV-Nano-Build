#!/usr/bin/env bash
set -euo pipefail

sdk_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
network=host
if [[ ${LICHEERVNANO_OFFLINE:-0} == 1 ]]; then
  network=none
fi
docker_args=(
  --rm --init --interactive --pull never --network "$network"
  --user "$(id -u):$(id -g)"
  --env HOME=/tmp
  --env HTTP_PROXY= --env HTTPS_PROXY= --env ALL_PROXY=
  --env http_proxy= --env https_proxy= --env all_proxy=
  --volume "$sdk_dir:$sdk_dir"
  --workdir "$sdk_dir"
)

if [[ -t 0 && -t 1 ]]; then
  docker_args+=(-t)
fi

exec docker run "${docker_args[@]}" \
  "${LICHEERVNANO_BUILD_IMAGE:-licheervnano-build-ubuntu:22.04}" bash "$@"