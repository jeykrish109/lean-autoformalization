#!/usr/bin/env bash

set -u
FILE_PATH = "${1:-}$"

if [-z "$FILE_PATH"]; then 
    echo "usage: run_lean.sh /Users/jeyram/Downloads" >&2
    exit 2
fi
