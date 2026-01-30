#\!/bin/bash
NAMESPACE="${1:-codebase_b1429_app}"
docker build -t "$NAMESPACE" .