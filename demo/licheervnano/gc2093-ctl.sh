#!/bin/sh
set -eu

test_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$test_dir/gc2093-photo" --gc2093-control "$@"
