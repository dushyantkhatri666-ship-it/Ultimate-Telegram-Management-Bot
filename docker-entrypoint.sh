#!/bin/sh
set -eu

mkdir -p /app/data /app/backups
chown -R appuser:appuser /app/data /app/backups

exec gosu appuser "$@"
