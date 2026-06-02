#!/usr/bin/env bash
# Start the FLIYP web dashboard on http://localhost:8080
set -e

cd "$(dirname "$0")/.."

source .venv/bin/activate

echo "Starting FLIYP dashboard → http://localhost:8080"
uvicorn web.server:app --port 8080 --reload
