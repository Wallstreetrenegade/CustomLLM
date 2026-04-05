# Deploy Gemma 4 on Kubernetes — One Command

> One script. 3 nodes. 3 AZs. Production-ready inference endpoint in 25 minutes.

![Deploy Gemma 4 on Kubernetes — One Command, 3 Nodes, 3 AZs, Production Ready](assets/diagram.png)

## What is this?

A **fully automated deployment** of Google's Gemma 4 on a 3-node AWS EKS cluster using Ollama. Run one script, get a load-balanced inference endpoint.

- **3 nodes** (m5.2xlarge) across 3 Availability Zones
- **3 Ollama pods** — one per node, anti-affinity enforced
- **Load Balancer** distributes requests across all pods
- **Auto-scaling** — HPA scales 3 → 9 pods on CPU usage
- **50GB persistent storage** per pod (model survives restarts)
- **Health checks**, liveness probes, rolling updates
- **One command to deploy, one command to destroy**

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Infrastructure | Terraform (VPC + EKS + Node Groups) |
| Orchestration | Kubernetes 1.30 (EKS) |
| Model Serving | Ollama (Gemma 4) |
| Compute | 3x m5.2xlarge (8 vCPU, 32GB RAM each) |
| Storage | EBS gp2 (50GB per pod + 100GB root) |
| Networking | VPC (3 AZs) + NLB + NAT Gateway |
| Auto-scaling | HPA (pods) + EKS Managed Node Group (nodes) |
| Frontend | Streamlit (Chat UI + Dashboard + Tests) |

---

## How It Works

You don't click through AWS Console. You don't edit YAML manually. You run one script.

```bash
./deploy.sh
```

The script handles everything:

1. **Terraform** creates the VPC, subnets, NAT, EKS cluster, and 3 nodes (~15 min)
2. **kubectl** configures cluster access and IAM permissions
3. **Kubernetes** deploys the StatefulSet, Load Balancer, and HPA
4. **Ollama** pulls Gemma 4 on all 3 pods in parallel (~10 min)
5. **You get** a public inference endpoint

**Done testing?** Run `./destroy.sh` — removes everything. $0 after destroy.

---

## Quick Start

### Prerequisites

```bash
brew install awscli terraform kubectl
aws configure  # Access key, secret, region: us-east-1
```

### Deploy

```bash
git clone https://github.com/aiagentwithdhruv/gemma4-eks-deploy.git
cd gemma4-eks-deploy
chmod +x deploy.sh destroy.sh
./deploy.sh
```

**Total time: ~25 minutes.** The script prints your endpoint when done.

### Use It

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
  "messages": [{"role": "user", "content": "Write a prime checker in Python"}],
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

Full chat interface with streaming responses, cluster dashboard, and test suite.

---

## Project Structure

```
gemma4-eks-deploy/
├── deploy.sh              # One-click deploy (run this)
├── destroy.sh             # One-click teardown
├── assets/
│   └── diagram.png        # Architecture diagram
├── terraform/
│   └── main.tf            # VPC + EKS + 3 nodes (all infrastructure)
├── k8s/
│   ├── ollama.yaml        # StatefulSet (3 pods) + LB + HPA
│   └── monitoring.yaml    # Metrics server
├── client/
│   ├── chat_app.py        # Streamlit chat interface
│   ├── test_inference.py  # Automated test suite (6 tests)
│   ├── load_test.py       # Load testing script
│   └── requirements.txt   # Python dependencies
└── docs/
    ├── COMPLETE-GUIDE.md  # Full technical documentation
    └── COST-ANALYSIS.md   # Detailed cost breakdown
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

**How it works:**
1. Load Balancer receives your API request
2. Distributes to one of the 3 Ollama pods (round-robin)
3. Each pod runs on a separate node in a different AZ
4. If CPU > 70%, HPA scales up more pods (up to 9)
5. EKS auto-scales nodes (up to 6) to fit new pods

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

83% of the bill is EC2 nodes. **Destroy when not using.**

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

## Why Kubernetes for LLMs?

| Problem (Single EC2) | Solution (EKS) |
|-----------------------|----------------|
| Server crashes = offline | Pod auto-restarts in seconds |
| Traffic spike = overload | HPA scales 3 → 9 pods automatically |
| Single point of failure | 3 pods across 3 Availability Zones |
| Manual SSH deploys | `kubectl apply` — declarative, versioned |
| Pay for idle capacity | Auto-scale down when traffic drops |

---

## Destroy

```bash
./destroy.sh
```

Removes everything — pods, volumes, nodes, cluster, VPC. **$0 after destroy.**

---

## The Philosophy

> The best infrastructure is the one you don't have to think about.

Most people think deploying LLMs on Kubernetes requires weeks of setup, deep DevOps knowledge, and complex YAML configurations.

**It doesn't.** All you need is:
- AWS credentials
- 3 tool installs (`awscli`, `terraform`, `kubectl`)
- One command: `./deploy.sh`

This repo proves it. From zero to a production inference cluster in 25 minutes.

---

## License

MIT — Use it, fork it, deploy it. Ship AI infrastructure faster.

---

Built by [Dhruv Tomar](https://aiwithdhruv.com) with [Claude Code](https://claude.ai/claude-code)

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Dhruv_Tomar-blue?logo=linkedin)](https://linkedin.com/in/dhruv-tomar)
[![Twitter](https://img.shields.io/badge/X-@Aiwithdhruv-black?logo=x)](https://x.com/Aiwithdhruv)
[![GitHub](https://img.shields.io/badge/GitHub-aiagentwithdhruv-black?logo=github)](https://github.com/aiagentwithdhruv)
