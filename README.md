# Gemma 4 on AWS EKS with Ollama — One-Click Multi-Node Deploy

Deploy Google's **Gemma 4** on a **3-node Kubernetes cluster** with a single command. CPU-based, fully automated, production-ready.

```
One script. 25 minutes. Inference endpoint.
```

---

## Architecture

```
                         ┌─────── us-east-1 EKS Cluster ───────┐
                         │                                      │
                         │   ┌──────────┐  Node 1 (us-east-1a) │
                    ┌───▶│   │ ollama-0 │  m5.2xlarge           │
                    │    │   │ (Gemma4) │  8 vCPU, 32GB RAM     │
┌────────┐    ┌─────┤    │   └──────────┘  50GB EBS             │
│ Client │───▶│ NLB │    │                                      │
│  /App  │    │ (LB)├───▶│   ┌──────────┐  Node 2 (us-east-1b) │
└────────┘    └─────┤    │   │ ollama-1 │  m5.2xlarge           │
                    │    │   │ (Gemma4) │  8 vCPU, 32GB RAM     │
                    │    │   └──────────┘  50GB EBS             │
                    │    │                                      │
                    └───▶│   ┌──────────┐  Node 3 (us-east-1c) │
                         │   │ ollama-2 │  m5.2xlarge           │
                         │   │ (Gemma4) │  8 vCPU, 32GB RAM     │
                         │   └──────────┘  50GB EBS             │
                         │                                      │
                         │   HPA: auto-scales 3 → 9 pods       │
                         └──────────────────────────────────────┘
```

## What Gets Created

| Resource | Details |
|----------|---------|
| EKS Cluster | `ollama-gemma4` in us-east-1 |
| Nodes | 3x `m5.2xlarge` (8 vCPU, 32GB RAM each) |
| Pods | 3 Ollama replicas (StatefulSet, 1 per node) |
| Storage | 3x 50GB EBS volumes (model persists across restarts) |
| Load Balancer | NLB — distributes requests across all 3 pods |
| Autoscaling | HPA: 3-9 pods on CPU | Node group: 3-6 nodes |
| Network | VPC with 3 AZs, public + private subnets, NAT gateway |

---

## Prerequisites

```bash
brew install awscli terraform kubectl
aws configure  # Access key, secret, region: us-east-1
```

---

## Deploy

```bash
git clone https://github.com/aiagentwithdhruv/gemma4-eks-deploy.git
cd gemma4-eks-deploy
chmod +x deploy.sh
./deploy.sh
```

**That's it.** The script handles everything:

1. Creates VPC with 3 Availability Zones
2. Creates EKS cluster with 3 nodes (~15 min)
3. Deploys 3 Ollama pods (one per node, anti-affinity enforced)
4. Downloads Gemma 4 on all 3 pods in parallel (~10 min)
5. Sets up Load Balancer + HPA auto-scaling
6. Prints your inference endpoint

**Total time: ~25 minutes.**

---

## Use It

```bash
# Get your endpoint
export URL=$(kubectl get svc ollama -n ollama -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')

# Text generation
curl http://$URL/api/generate -d '{
  "model": "gemma4",
  "prompt": "Explain Kubernetes in 3 sentences.",
  "stream": false
}'

# Chat
curl http://$URL/api/chat -d '{
  "model": "gemma4",
  "messages": [
    {"role": "user", "content": "Write a prime checker in Python"}
  ],
  "stream": false
}'
```

### Python

```python
import requests

URL = "http://<your-load-balancer-url>"
resp = requests.post(f"{URL}/api/chat", json={
    "model": "gemma4",
    "messages": [{"role": "user", "content": "Hello!"}],
    "stream": False
})
print(resp.json()["message"]["content"])
```

### Streamlit Chat UI (included)

```bash
pip install streamlit requests
streamlit run client/chat_app.py
```

Full chat interface with streaming, cluster dashboard, and test suite.

---

## Monitor

```bash
kubectl get pods -n ollama -o wide     # Pods + which node
kubectl get nodes -o wide              # All 3 nodes
kubectl top pods -n ollama             # CPU/memory per pod
kubectl top nodes                      # CPU/memory per node
kubectl get hpa -n ollama              # Autoscaler status
kubectl logs ollama-0 -n ollama        # Pod logs
```

---

## Cost

| Duration | Cost (3 nodes) |
|----------|---------------|
| 1 hour | **$1.37** |
| 8 hours | **$10.98** |
| 24 hours | **$32.94** |
| 1 month (24/7) | **~$1,010** |
| **Destroyed** | **$0** |

83% of the bill is EC2 nodes. Destroy when not using.

---

## Destroy

```bash
./destroy.sh
```

Removes everything — pods, volumes, nodes, cluster, VPC. **$0 after destroy.**

---

## Switch Models

```bash
# Pull a different model on all pods
for i in 0 1 2; do
  kubectl exec -n ollama ollama-$i -- ollama pull gemma4:e2b &
done
wait
```

| Model | Size | RAM | Speed |
|-------|------|-----|-------|
| `gemma4:e2b` | 7 GB | ~10 GB | Fastest |
| `gemma4:e4b` | 10 GB | ~14 GB | Balanced (default) |
| `gemma4:26b` | 18 GB | ~24 GB | Slower, smarter |

---

## Project Structure

```
gemma4-eks-deploy/
├── deploy.sh              # One-click deploy
├── destroy.sh             # One-click teardown
├── terraform/
│   └── main.tf            # VPC + EKS + 3 nodes (all infrastructure)
├── k8s/
│   ├── ollama.yaml        # StatefulSet + LB + HPA
│   └── monitoring.yaml    # Metrics server
├── client/
│   ├── chat_app.py        # Streamlit chat interface
│   ├── test_inference.py  # Automated test suite
│   └── requirements.txt
└── docs/
    ├── COMPLETE-GUIDE.md  # Full technical documentation
    └── COST-ANALYSIS.md   # Detailed cost breakdown
```

---

## Why Kubernetes for LLMs?

| Problem (Single EC2) | Solution (EKS) |
|-----------------------|----------------|
| Server crashes = offline | Pod auto-restarts in seconds |
| Traffic spike = overload | HPA scales 3 → 9 pods automatically |
| Single point of failure | 3 pods across 3 Availability Zones |
| Manual SSH deploys | `kubectl apply` — declarative, versioned |
| Pay for idle capacity | Auto-scale down when traffic drops |

---

## Built by

**Dhruv Tomar** — [aiwithdhruv.com](https://aiwithdhruv.com)

Building AI systems that ship. Follow for more production AI infrastructure.

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Dhruv_Tomar-blue?logo=linkedin)](https://linkedin.com/in/dhruv-tomar)
[![Twitter](https://img.shields.io/badge/X-@Aiwithdhruv-black?logo=x)](https://x.com/Aiwithdhruv)
[![GitHub](https://img.shields.io/badge/GitHub-aiagentwithdhruv-black?logo=github)](https://github.com/aiagentwithdhruv)
