#!/bin/bash
# Teardown everything — all 3 nodes, pods, volumes, VPC
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "This will DESTROY the entire EKS cluster (3 nodes) and all resources."
read -p "Type 'yes' to confirm: " confirm
[ "$confirm" = "yes" ] || { echo "Aborted."; exit 0; }

echo "Deleting Kubernetes resources..."
kubectl delete -f "$SCRIPT_DIR/k8s/ollama.yaml" --ignore-not-found 2>/dev/null || true
kubectl delete -f "$SCRIPT_DIR/k8s/monitoring.yaml" --ignore-not-found 2>/dev/null || true

# Delete PVCs (StatefulSet PVCs are not auto-deleted)
echo "Deleting persistent volumes..."
kubectl delete pvc -n ollama --all 2>/dev/null || true

echo "Destroying infrastructure..."
cd "$SCRIPT_DIR/terraform"
terraform destroy -auto-approve

echo "Done. Everything is destroyed."
