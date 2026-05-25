#!/bin/bash
# =============================================================================
#  ONE-CLICK DEPLOY: Ollama + Gemma 4 on EKS — Multi-Node (3 Nodes, 3 AZs)
#  Region: us-east-1
# =============================================================================
set -euo pipefail

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

log()  { echo -e "${GREEN}[OK]${NC} $1"; }
warn() { echo -e "${YELLOW}[!!]${NC} $1"; }
fail() { echo -e "${RED}[FAIL]${NC} $1"; exit 1; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo ""
echo "========================================"
echo "  Ollama + Gemma 4 on EKS (Multi-Node)"
echo "  Region: us-east-1"
echo "  Nodes:  3x m5.2xlarge across 3 AZs"
echo "========================================"
echo ""

# ---- Pre-checks ----
command -v aws       >/dev/null || fail "Install AWS CLI: https://aws.amazon.com/cli/"
command -v terraform >/dev/null || fail "Install Terraform: https://terraform.io/downloads"
command -v kubectl   >/dev/null || fail "Install kubectl: https://kubernetes.io/docs/tasks/tools/"

aws sts get-caller-identity > /dev/null 2>&1 || fail "AWS not configured. Run: aws configure"
log "AWS credentials OK"

# ---- Step 1: Terraform ----
echo ""
echo "Step 1/5: Creating EKS cluster with 3 nodes (takes ~15 min)..."
cd "$SCRIPT_DIR/terraform"
terraform init -upgrade
terraform apply -auto-approve
cd "$SCRIPT_DIR"
log "EKS cluster created"

# ---- Step 2: kubectl + cluster access ----
echo ""
echo "Step 2/5: Configuring kubectl and cluster access..."
aws eks update-kubeconfig --name ollama-gemma4 --region us-east-1

# Grant current IAM user cluster admin access
CALLER_ARN=$(aws sts get-caller-identity --query Arn --output text)
aws eks create-access-entry --cluster-name ollama-gemma4 --principal-arn "$CALLER_ARN" --region us-east-1 2>/dev/null || true
aws eks associate-access-policy --cluster-name ollama-gemma4 --principal-arn "$CALLER_ARN" \
  --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy \
  --access-scope type=cluster --region us-east-1 2>/dev/null || true

# Attach EBS CSI policy to node role
NODEGROUP=$(aws eks list-nodegroups --cluster-name ollama-gemma4 --region us-east-1 --query 'nodegroups[0]' --output text)
NODE_ROLE_ARN=$(aws eks describe-nodegroup --cluster-name ollama-gemma4 --nodegroup-name "$NODEGROUP" --region us-east-1 --query 'nodegroup.nodeRole' --output text)
NODE_ROLE_NAME=$(echo "$NODE_ROLE_ARN" | awk -F'/' '{print $NF}')
aws iam attach-role-policy --role-name "$NODE_ROLE_NAME" --policy-arn arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy 2>/dev/null || true

echo ""
echo "Waiting for all 3 nodes to be ready..."
kubectl wait --for=condition=Ready nodes --all --timeout=600s
echo ""
echo "Nodes:"
kubectl get nodes -o wide
log "All nodes connected"

# ---- Step 3: Deploy Ollama ----
echo ""
echo "Step 3/5: Deploying metrics-server and Ollama (3 pods across 3 nodes)..."
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
kubectl apply -f "$SCRIPT_DIR/k8s/ollama.yaml"
log "Ollama StatefulSet deployed — waiting for all 3 pods..."
kubectl rollout status statefulset/ollama -n ollama --timeout=300s
log "All 3 Ollama pods are running"

# ---- Step 4: Pull default models on ALL pods ----
echo ""
echo "Step 4/5: Pulling default models on all 3 pods..."
echo "  (This runs in parallel across all pods)"

for model in gemma4 gpt-oss; do
  echo "  Pulling $model on all pods..."
  for i in 0 1 2; do
    (
      echo "  Pod ollama-$i: starting $model download..."
      kubectl exec -n ollama "ollama-$i" -- ollama pull "$model"
      echo -e "  ${GREEN}Pod ollama-$i: $model ready!${NC}"
    ) &
  done
  wait
  echo "  $model is available on all 3 pods"
done
log "Default models downloaded on all 3 pods!"

# ---- Step 5: Verify multi-node spread ----
echo ""
echo "Step 5/5: Verifying multi-node deployment..."
echo ""
echo "Pod placement across nodes:"
kubectl get pods -n ollama -o wide
echo ""
echo "Node resource usage:"
kubectl top nodes 2>/dev/null || echo "(metrics-server may need a minute to start)"

# ---- Get LB ----
echo ""
echo "Waiting for LoadBalancer address..."
LB=""
for i in {1..30}; do
  LB=$(kubectl get svc ollama -n ollama -o jsonpath='{.status.loadBalancer.ingress[0].hostname}' 2>/dev/null || echo "")
  if [ -n "$LB" ]; then break; fi
  sleep 10
done

echo ""
echo -e "${GREEN}========================================"
echo "  MULTI-NODE DEPLOYMENT COMPLETE!"
echo "========================================${NC}"
echo ""
echo "  Cluster:  ollama-gemma4"
echo "  Nodes:    3x m5.2xlarge (us-east-1a, 1b, 1c)"
echo "  Pods:     3 Ollama replicas (1 per node)"
echo "  Models:   Gemma 4 + gpt-oss"
echo ""

if [ -n "$LB" ]; then
  echo "  Inference endpoint (load-balanced across all 3 pods):"
  echo "    http://$LB"
  echo ""
  echo "  Quick test:"
  echo "    curl http://$LB/api/generate -d '{\"model\":\"gpt-oss\",\"prompt\":\"Hello!\",\"stream\":false}'"
else
  echo "  LoadBalancer still provisioning. Get it with:"
  echo "    kubectl get svc ollama -n ollama"
fi

echo ""
echo "  Useful commands:"
echo "    kubectl get pods -n ollama -o wide    # Pods + which node they're on"
echo "    kubectl get nodes -o wide             # All 3 nodes"
echo "    kubectl top pods -n ollama            # CPU/memory per pod"
echo "    kubectl top nodes                     # CPU/memory per node"
echo "    kubectl get hpa -n ollama             # Autoscaler status"
echo "    kubectl logs ollama-0 -n ollama       # Logs for pod 0"
echo "    kubectl logs ollama-1 -n ollama       # Logs for pod 1"
echo "    kubectl logs ollama-2 -n ollama       # Logs for pod 2"
echo ""
