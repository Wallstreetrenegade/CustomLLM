# Gemma 4 on AWS EKS with Ollama — Complete Technical Documentation

## Table of Contents

1. [Why Kubernetes for ML Model Serving](#1-why-kubernetes-for-ml-model-serving)
2. [Architecture Overview](#2-architecture-overview)
3. [Terraform — Infrastructure as Code](#3-terraform--infrastructure-as-code)
4. [Kubernetes — Container Orchestration](#4-kubernetes--container-orchestration)
5. [Ollama — Model Serving](#5-ollama--model-serving)
6. [Autoscaling — How It Works](#6-autoscaling--how-it-works)
7. [Load Testing Results](#7-load-testing-results)
8. [Monitoring Guide](#8-monitoring-guide)
9. [Client Applications](#9-client-applications)
10. [Deployment Flow — Step by Step](#10-deployment-flow--step-by-step)
11. [Cost Breakdown](#11-cost-breakdown)
12. [Troubleshooting](#12-troubleshooting)

---

## 1. Why Kubernetes for ML Model Serving

### The Problem Without Kubernetes

If you run an ML model on a single EC2 instance:
- **Single point of failure** — if the instance crashes, your model goes offline
- **No auto-scaling** — sudden traffic spikes will overwhelm the server
- **Manual updates** — deploying a new model version requires SSH and manual restarts
- **No load distribution** — all requests hit one machine
- **Wasted resources** — you pay for a big instance even when traffic is low

### What Kubernetes Solves

| Problem | Kubernetes Solution |
|---------|-------------------|
| Server crashes | **Self-healing** — K8s automatically restarts failed pods |
| Traffic spikes | **HPA (Horizontal Pod Autoscaler)** — scales pods up/down based on CPU |
| Single point of failure | **Multi-node** — 3 pods across 3 Availability Zones |
| Load distribution | **Service + Load Balancer** — distributes requests across all pods |
| Manual deployments | **Declarative config** — `kubectl apply` handles rolling updates |
| Resource waste | **Auto-scaling** — scale down when traffic drops |
| Model updates | **Rolling updates** — zero-downtime model swaps |
| Storage | **Persistent Volumes** — model weights survive pod restarts |

### Why EKS Specifically (vs. Self-Managed K8s)

- **Managed control plane** — AWS handles etcd, API server, scheduler upgrades
- **IAM integration** — pods get AWS permissions via IRSA (no hardcoded keys)
- **Auto-scaling groups** — node group scales infrastructure automatically
- **Native Load Balancer** — EKS integrates directly with AWS NLB/ALB
- **CloudWatch** — built-in monitoring and logging
- **99.95% SLA** — on the control plane

---

## 2. Architecture Overview

```
                          ┌───────── AWS us-east-1 ──────────┐
                          │                                    │
                          │   VPC: 10.0.0.0/16                │
┌──────────┐              │                                    │
│          │   ┌──────┐   │   ┌──────────────────────────┐    │
│  Client  │──▶│ NLB  │───│──▶│  EKS Cluster (K8s 1.30)  │    │
│  (curl/  │   │      │   │   │                          │    │
│  Python/ │   │ Port │   │   │  ┌────────┐ us-east-1a   │    │
│  Streamlit)  │  80  │   │   │  │ollama-0│ ◀─┐          │    │
└──────────┘   └──────┘   │   │  │  Pod   │   │          │    │
                          │   │  └───┬────┘   │          │    │
                          │   │      │        │ 50Gi EBS │    │
                          │   │  ┌────────┐ us-east-1b   │    │
                          │   │  │ollama-1│ ◀─┤          │    │
                          │   │  │  Pod   │   │          │    │
                          │   │  └───┬────┘   │ 50Gi EBS │    │
                          │   │      │        │          │    │
                          │   │  ┌────────┐ us-east-1c   │    │
                          │   │  │ollama-2│ ◀─┘          │    │
                          │   │  │  Pod   │   50Gi EBS   │    │
                          │   │  └────────┘              │    │
                          │   │                          │    │
                          │   │  ┌─────┐ ┌────────────┐  │    │
                          │   │  │ HPA │ │metrics-srvr│  │    │
                          │   │  └─────┘ └────────────┘  │    │
                          │   └──────────────────────────┘    │
                          │                                    │
                          │   3x m5.2xlarge nodes              │
                          │   (8 vCPU, 32GB RAM each)          │
                          └────────────────────────────────────┘
```

### Component Map

```
┌──────────────────────────────────────────────────────┐
│                    TERRAFORM CREATES                  │
│                                                      │
│  VPC ──▶ Subnets ──▶ NAT Gateway ──▶ Route Tables   │
│                         │                            │
│  EKS Cluster ──▶ Node Group (3x m5.2xlarge)         │
│       │                 │                            │
│       ▼                 ▼                            │
│  OIDC Provider    EBS CSI Driver (addon)             │
│  CoreDNS (addon)  kube-proxy (addon)                 │
│  VPC-CNI (addon)                                     │
└──────────────────────────────────────────────────────┘
                         │
                         ▼
┌──────────────────────────────────────────────────────┐
│                   KUBERNETES CREATES                  │
│                                                      │
│  Namespace: ollama                                   │
│    ├── StatefulSet (3 replicas)                      │
│    │     ├── ollama-0 (Pod + PVC)                    │
│    │     ├── ollama-1 (Pod + PVC)                    │
│    │     └── ollama-2 (Pod + PVC)                    │
│    ├── Service (LoadBalancer → NLB)                  │
│    ├── Service (Headless → pod DNS)                  │
│    └── HPA (auto-scales 3→9 on CPU)                 │
│                                                      │
│  Namespace: kube-system                              │
│    ├── metrics-server                                │
│    ├── CoreDNS                                       │
│    ├── kube-proxy                                    │
│    └── EBS CSI driver                                │
└──────────────────────────────────────────────────────┘
```

---

## 3. Terraform — Infrastructure as Code

### What Is Terraform

Terraform is a tool that lets you define cloud infrastructure in code files (`.tf`). Instead of clicking through the AWS Console to create a VPC, subnets, EKS cluster, etc., you write it once in code, and Terraform creates everything automatically.

**Key concept**: You describe the *desired state* ("I want 3 nodes"), and Terraform figures out what to create, modify, or delete to reach that state.

### Our Terraform File Explained (`terraform/main.tf`)

#### Provider Block
```hcl
provider "aws" {
  region = "us-east-1"
}
```
**What**: Tells Terraform to use AWS and work in us-east-1.
**Why**: All resources (VPC, EKS, nodes) will be created in this region.

#### VPC Module
```hcl
module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  name    = "ollama-vpc"
  cidr    = "10.0.0.0/16"
  azs     = ["us-east-1a", "us-east-1b", "us-east-1c"]
  private_subnets = ["10.0.1.0/24", "10.0.2.0/24", "10.0.3.0/24"]
  public_subnets  = ["10.0.101.0/24", "10.0.102.0/24", "10.0.103.0/24"]
  enable_nat_gateway   = true
  single_nat_gateway   = true
  enable_dns_hostnames = true
}
```

| Parameter | Value | Why |
|-----------|-------|-----|
| `cidr` | `10.0.0.0/16` | Creates a virtual network with 65,536 IP addresses. Plenty of room. |
| `azs` | 3 AZs | Spread nodes across 3 physical data centers. If one AZ goes down, the other 2 keep running. |
| `private_subnets` | 3 subnets | Where EKS nodes run. Private = no direct internet access (more secure). |
| `public_subnets` | 3 subnets | Where the Load Balancer sits. Public = reachable from the internet. |
| `enable_nat_gateway` | true | Lets private nodes access the internet (to pull Docker images) without being directly exposed. |
| `single_nat_gateway` | true | Use 1 NAT gateway instead of 3 (saves ~$65/month, acceptable for non-HA NAT). |
| `enable_dns_hostnames` | true | Required for EKS nodes to register with the cluster by hostname. |

**Subnet tags** (`kubernetes.io/role/elb` and `kubernetes.io/role/internal-elb`) tell the AWS Load Balancer Controller which subnets to use for external vs. internal load balancers.

#### EKS Module
```hcl
module "eks" {
  source          = "terraform-aws-modules/eks/aws"
  cluster_name    = "ollama-gemma4"
  cluster_version = "1.30"
  vpc_id          = module.vpc.vpc_id
  subnet_ids      = module.vpc.private_subnets
  cluster_endpoint_public_access = true
  enable_irsa     = true
}
```

| Parameter | Value | Why |
|-----------|-------|-----|
| `cluster_name` | `ollama-gemma4` | Identifies the cluster in AWS. Used in all kubectl commands. |
| `cluster_version` | `1.30` | Kubernetes version. Must be a version AWS supports and has AMIs for. |
| `subnet_ids` | private subnets | Nodes run in private subnets (not directly internet-facing). |
| `cluster_endpoint_public_access` | true | Lets you run `kubectl` from your local machine. Set to false in production and use a VPN. |
| `enable_irsa` | true | IAM Roles for Service Accounts — lets pods assume IAM roles without static credentials. |

#### Cluster Addons
```hcl
cluster_addons = {
  coredns            = { most_recent = true }
  kube-proxy         = { most_recent = true }
  vpc-cni            = { most_recent = true }
  aws-ebs-csi-driver = { most_recent = true }
}
```

| Addon | What It Does | Why We Need It |
|-------|-------------|----------------|
| `coredns` | DNS server inside the cluster | Pods find each other by name (e.g., `ollama-0.ollama-headless`) |
| `kube-proxy` | Network routing rules | Routes traffic from Services to the right Pod |
| `vpc-cni` | Assigns VPC IPs to pods | Each pod gets a real VPC IP address (not just internal K8s IP) |
| `aws-ebs-csi-driver` | Creates EBS volumes | **Critical** — lets PersistentVolumeClaims create actual EBS disks for model storage |

#### Node Group
```hcl
eks_managed_node_groups = {
  inference = {
    instance_types = ["m5.2xlarge"]
    capacity_type  = "ON_DEMAND"
    subnet_ids     = module.vpc.private_subnets
    min_size     = 3
    max_size     = 6
    desired_size = 3
    disk_size    = 100
    labels = { role = "inference" }
  }
}
```

| Parameter | Value | Why |
|-----------|-------|-----|
| `instance_types` | `m5.2xlarge` | 8 vCPU + 32GB RAM per node. Gemma 4 (e4b) needs ~14GB RAM + CPU for inference. |
| `capacity_type` | `ON_DEMAND` | Reliable instances that won't be interrupted. (Spot is cheaper but can be terminated.) |
| `subnet_ids` | all 3 private subnets | Nodes spread across all 3 AZs for high availability. |
| `min_size` | 3 | Always have at least 3 nodes (one per AZ). Never scale below this. |
| `max_size` | 6 | Allow up to 6 nodes when HPA creates more pods than 3 nodes can handle. |
| `desired_size` | 3 | Start with 3 nodes on initial deployment. |
| `disk_size` | 100 GB | Root volume for OS + Docker images. Ollama image + model need ~30GB. |
| `labels` | `role=inference` | Kubernetes label. Used for node selection if you add different node types later. |

### What Terraform Creates (59 Resources)

```
VPC (1)
├── Internet Gateway (1)
├── NAT Gateway (1) + Elastic IP (1)
├── Public Subnets (3) + Route Tables (3)
├── Private Subnets (3) + Route Tables (3)
└── Security Groups (2)

EKS (1)
├── Cluster IAM Role (1) + Policies (3)
├── Node Group IAM Role (1) + Policies (4)
├── OIDC Provider (1)
├── Node Group (1) + Launch Template (1)
├── Addons: CoreDNS, kube-proxy, VPC-CNI, EBS-CSI (4)
└── KMS Key (1) for envelope encryption

Total: ~59 AWS resources
```

---

## 4. Kubernetes — Container Orchestration

### What Each K8s Resource Does (`k8s/ollama.yaml`)

#### Namespace
```yaml
apiVersion: v1
kind: Namespace
metadata:
  name: ollama
```
**What**: A logical partition inside the cluster.
**Why**: Isolates Ollama resources from system pods (kube-system). Makes cleanup easy (`kubectl delete ns ollama` removes everything).

#### StatefulSet (not Deployment)
```yaml
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: ollama
spec:
  serviceName: ollama-headless
  replicas: 3
  podManagementPolicy: Parallel
```

**Why StatefulSet instead of Deployment?**

| Feature | Deployment | StatefulSet |
|---------|-----------|-------------|
| Pod names | Random (`ollama-7f8b9-xkq2z`) | Ordered (`ollama-0`, `ollama-1`, `ollama-2`) |
| Storage | All pods share one PVC (problem!) | Each pod gets its own PVC |
| Startup order | All at once | Sequential (or Parallel with our config) |

We use StatefulSet because **each Ollama pod needs its own 50GB EBS volume** for model weights. EBS volumes are `ReadWriteOnce` — they can only attach to one node at a time. A Deployment with a single PVC would fail when pods land on different nodes.

| Parameter | Value | Why |
|-----------|-------|-----|
| `replicas` | 3 | One pod per node, one node per AZ. 3 pods = high availability. |
| `podManagementPolicy` | `Parallel` | Start all 3 pods simultaneously instead of waiting for each one. Faster deployment. |

#### Pod Anti-Affinity
```yaml
affinity:
  podAntiAffinity:
    preferredDuringSchedulingIgnoredDuringExecution:
      - weight: 100
        podAffinityTerm:
          labelSelector:
            matchLabels:
              app: ollama
          topologyKey: kubernetes.io/hostname
```
**What**: Tells Kubernetes "try hard (weight: 100) to put each Ollama pod on a different node."
**Why**: If 2 pods land on the same node and that node crashes, you lose 2/3 of capacity instead of 1/3.

#### Topology Spread
```yaml
topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: topology.kubernetes.io/zone
    whenUnsatisfiable: ScheduleAnyway
```
**What**: Spread pods evenly across Availability Zones.
**Why**: `maxSkew: 1` means the difference between the AZ with the most pods and the least is at most 1. Ensures balanced distribution.

#### Container Resources
```yaml
resources:
  requests:
    cpu: "4"
    memory: "16Gi"
  limits:
    cpu: "7"
    memory: "28Gi"
```

| Setting | Value | Why |
|---------|-------|-----|
| `requests.cpu` | 4 cores | Minimum guaranteed CPU. Kubernetes uses this for scheduling decisions. |
| `requests.memory` | 16Gi | Minimum guaranteed RAM. Ensures the model can load. |
| `limits.cpu` | 7 cores | Maximum CPU (out of 8 on m5.2xlarge). Leave 1 core for system processes. |
| `limits.memory` | 28Gi | Maximum RAM (out of 32GB). Leave 4GB for OS and kubelet. |

#### Volume Claim Templates
```yaml
volumeClaimTemplates:
  - metadata:
      name: ollama-data
    spec:
      accessModes: [ReadWriteOnce]
      storageClassName: gp2
      resources:
        requests:
          storage: 50Gi
```
**What**: Each pod gets its own 50GB EBS volume. Kubernetes creates `ollama-data-ollama-0`, `ollama-data-ollama-1`, `ollama-data-ollama-2`.
**Why**: Model weights persist across pod restarts. Without this, the model (~10GB) would re-download every time.

#### Health Probes
```yaml
readinessProbe:
  httpGet:
    path: /api/tags
    port: 11434
  initialDelaySeconds: 10
  periodSeconds: 10
livenessProbe:
  httpGet:
    path: /api/tags
    port: 11434
  initialDelaySeconds: 15
  periodSeconds: 30
```

| Probe | Purpose | If It Fails |
|-------|---------|-------------|
| `readinessProbe` | "Is this pod ready to serve traffic?" | Load Balancer stops sending requests to it |
| `livenessProbe` | "Is this pod still alive?" | Kubernetes kills and restarts the pod |

Both hit `/api/tags` — the Ollama endpoint that lists loaded models. If Ollama is healthy, it returns 200.

#### Services
```yaml
# Headless Service (required by StatefulSet)
kind: Service
metadata:
  name: ollama-headless
spec:
  clusterIP: None

# LoadBalancer Service (external access)
kind: Service
metadata:
  name: ollama
spec:
  type: LoadBalancer
  ports:
    - port: 80
      targetPort: 11434
```

| Service | Type | Purpose |
|---------|------|---------|
| `ollama-headless` | ClusterIP: None | Gives each pod a DNS name: `ollama-0.ollama-headless.ollama.svc.cluster.local`. Required by StatefulSet. |
| `ollama` | LoadBalancer | Creates an AWS NLB. External traffic on port 80 → Ollama on port 11434. Distributes across all healthy pods. |

#### HPA
```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
spec:
  scaleTargetRef:
    kind: StatefulSet
    name: ollama
  minReplicas: 3
  maxReplicas: 9
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 70
```

| Parameter | Value | Why |
|-----------|-------|-----|
| `minReplicas` | 3 | Never go below 3 pods (one per AZ for availability). |
| `maxReplicas` | 9 | Cap at 9 pods (3 per node × 3 nodes... but new nodes can be added up to max_size=6). |
| `averageUtilization` | 70% | When average CPU across all pods exceeds 70% of their `requests.cpu` (4 cores × 0.7 = 2.8 cores), scale up. |

---

## 5. Ollama — Model Serving

### What Is Ollama

Ollama is an open-source tool that runs large language models locally. It handles:
- Downloading and managing model weights
- Quantization (Q4_K_M in our case — reduces 16GB model to ~10GB with minimal quality loss)
- Serving an HTTP API for inference
- Memory management (loads/unloads models based on usage)

### Why Ollama (vs. vLLM, TGI, etc.)

| Feature | Ollama | vLLM | TGI |
|---------|--------|------|-----|
| Setup complexity | Very simple | Complex (needs specific CUDA) | Moderate |
| CPU support | Native | GPU required | GPU preferred |
| Model download | Built-in (`ollama pull`) | Manual (HuggingFace + S3) | Manual |
| API | Simple REST | OpenAI-compatible | OpenAI-compatible |
| GPU required | No | Yes | Recommended |
| Production ready | Good for small/medium | Best for high-throughput GPU | Good |

We chose Ollama because: **simplicity**. One Docker image, one command to pull a model, works on CPU.

### Ollama API Endpoints

| Endpoint | Method | What It Does |
|----------|--------|-------------|
| `/api/generate` | POST | Single-turn text generation. Send a prompt, get a response. |
| `/api/chat` | POST | Multi-turn conversation. Send message history, get next response. |
| `/api/tags` | GET | List all downloaded models. Used by health probes. |
| `/api/show` | POST | Show model details (size, parameters, quantization). |
| `/api/pull` | POST | Download a new model from Ollama registry. |

### Model Variants

| Model | Parameters | Download Size | RAM Needed | Best For |
|-------|-----------|---------------|-----------|----------|
| `gemma4:e2b` | 2.3B (effective) | 7 GB | ~10 GB | Fast responses, edge deployment |
| `gemma4:e4b` | 4.5B (effective) | 10 GB | ~14 GB | **Best balance** (our default) |
| `gemma4:26b` | 25.2B (MoE) | 18 GB | ~24 GB | Higher quality, needs bigger nodes |
| `gemma4:31b` | 30.7B (dense) | 20 GB | ~28 GB | Best quality, needs m5.4xlarge+ |

---

## 6. Autoscaling — How It Works

### The Autoscaling Chain

```
User traffic increases
        │
        ▼
CPU usage rises on existing pods
        │
        ▼
HPA detects CPU > 70%
        │
        ▼
HPA increases StatefulSet replicas (e.g., 3 → 6)
        │
        ▼
K8s tries to schedule new pods (ollama-3, ollama-4, ollama-5)
        │
        ├── If nodes have capacity → pods start on existing nodes
        │
        └── If no capacity → pods stay "Pending"
                │
                ▼
        EKS Node Group Autoscaler detects Pending pods
                │
                ▼
        Adds new m5.2xlarge nodes (up to max_size=6)
                │
                ▼
        New pods schedule on new nodes
                │
                ▼
        You run `ollama pull gemma4` on new pods
                │
                ▼
        New pods start serving traffic via Load Balancer
```

### Scale-Down (When Traffic Drops)

```
Traffic decreases
        │
        ▼
CPU drops below 70%
        │
        ▼
HPA waits for stabilization window (default: 5 min)
        │
        ▼
HPA reduces replicas (e.g., 6 → 3)
        │
        ▼
K8s terminates excess pods (ollama-5, ollama-4, ollama-3)
  Note: PVCs are NOT deleted (model weights preserved)
        │
        ▼
Node Group Autoscaler detects empty nodes
        │
        ▼
Removes unneeded nodes (back down to 3)
```

---

## 7. Load Testing Results

### Test Environment
- **Cluster**: 3x m5.2xlarge (8 vCPU, 32GB RAM each)
- **Model**: Gemma 4 E4B (Q4_K_M quantization, ~10GB)
- **Region**: us-east-1

### Results Summary

| Test | Metric | Result |
|------|--------|--------|
| **Single Request Latency** | Time for 1 short request | **1,873ms** |
| **Throughput (sequential)** | 6 requests one-by-one | Avg **2.76s** per request |
| **Throughput (5 concurrent)** | 5 parallel requests | **60.6s** total, 12.1s avg |
| **Throughput (10 concurrent)** | 10 parallel requests | **19.9s** wall time, 0.5 req/s |
| **Token Generation Speed** | Tokens per second | **8.3 tokens/sec** |
| **Streaming** | First token latency | ~2-3 seconds |
| **HPA Reaction** | Time to detect overload and scale | **~60 seconds** (3 → 8 replicas) |
| **HPA Scale-Up Trigger** | CPU threshold that triggers scaling | **CPU > 70%** (saw 147-172%) |
| **Pod Capacity** | Max concurrent requests per pod | ~5-7 (CPU-bound on m5.2xlarge) |

### HPA Scaling Timeline (Observed)

```
Time  │ CPU    │ Replicas │ Event
──────┼────────┼──────────┼──────────────────────────
0s    │ 10%    │ 3        │ Idle baseline
30s   │ 147%   │ 3        │ 15 requests hit cluster
60s   │ 172%   │ 8        │ HPA scaled 3→8 pods
90s   │ 14%    │ 8        │ Requests completed
180s  │ 0%     │ 8        │ Cooldown period
~10m  │ 0%     │ 3        │ HPA scales back down
```

### Performance Characteristics

**CPU-based inference** (our setup) is inherently slower than GPU:
- Single request: **~2-10 seconds** depending on output length
- Token speed: **~8 tokens/sec** (vs. ~100+ on GPU)
- Best for: Development, testing, low-traffic APIs, cost-sensitive workloads
- Not ideal for: Real-time chat with many concurrent users

**To increase performance**:
- Switch to GPU nodes (g5.xlarge) — 10-15x faster
- Use smaller model (gemma4:e2b) — 2-3x faster
- Add more CPU nodes — linear throughput scaling

---

## 8. Monitoring Guide

### Quick Commands

```bash
# Cluster overview
kubectl get nodes -o wide          # Are all 3 nodes healthy?
kubectl get pods -n ollama -o wide # Are all 3 pods running? Which node?
kubectl get hpa -n ollama          # What's the CPU%? How many replicas?
kubectl get pvc -n ollama          # Are all volumes bound?
kubectl get svc -n ollama          # What's the LoadBalancer URL?

# Resource usage
kubectl top nodes                  # CPU/memory per node
kubectl top pods -n ollama         # CPU/memory per pod

# Logs
kubectl logs ollama-0 -n ollama             # Pod 0 logs
kubectl logs ollama-1 -n ollama             # Pod 1 logs
kubectl logs -l app=ollama -n ollama --prefix  # All pods, prefixed

# Debugging
kubectl describe pod ollama-0 -n ollama     # Full pod details + events
kubectl describe node <node-name>           # Node details + capacity
kubectl get events -n ollama --sort-by=.lastTimestamp  # Recent events
```

### What to Watch For

| Metric | Healthy | Warning | Critical |
|--------|---------|---------|----------|
| Node status | `Ready` | — | `NotReady` |
| Pod status | `Running` | `Pending` (waiting for node) | `CrashLoopBackOff` |
| CPU usage | < 70% | 70-90% (HPA will scale) | > 90% sustained |
| Memory usage | < 80% | 80-95% | > 95% (OOMKill risk) |
| HPA replicas | = minReplicas | > minReplicas (scaling up) | = maxReplicas (maxed out) |
| PVC status | `Bound` | — | `Pending` (EBS CSI issue) |

### AWS Console Monitoring

1. **EKS Console**: `EKS > Clusters > ollama-gemma4 > Resources` — view pods, nodes, services
2. **EC2 Console**: `EC2 > Instances` — see the 3 m5.2xlarge nodes
3. **CloudWatch**: Enable Container Insights for detailed dashboards:
   ```bash
   aws eks create-addon --cluster-name ollama-gemma4 \
     --addon-name amazon-cloudwatch-observability --region us-east-1
   ```

---

## 9. Client Applications

### Test Script (`client/test_inference.py`)

Runs 6 automated tests:

| Test | What It Verifies |
|------|-----------------|
| Health Check | Ollama is running, model is loaded |
| Text Generation | `/api/generate` works, measures token speed |
| Chat API | `/api/chat` with system prompt + multi-turn |
| Streaming | Token-by-token streaming works |
| Load Balancer | Sequential requests hit different pods |
| Concurrency | 10 parallel requests all succeed |

```bash
python client/test_inference.py
```

### Streamlit Chat App (`client/chat_app.py`)

Full web-based chat interface:

```bash
pip install streamlit requests
streamlit run client/chat_app.py
# Opens at http://localhost:8501
```

Features:
- Real-time streaming (tokens appear as generated)
- System prompt customization
- Model selector (gemma4, e2b, e4b, 26b)
- Temperature and max token sliders
- Cluster health check button
- Response metadata (time, tokens, speed)

---

## 10. Deployment Flow — Step by Step

### What `deploy.sh` Does Internally

```
Step 1: terraform init + apply
  │  Creates: VPC → Subnets → NAT → EKS → Node Group → Addons
  │  Time: ~15 minutes
  │
Step 2: Configure access
  │  aws eks update-kubeconfig (sets up kubectl)
  │  Creates EKS access entry (so kubectl works)
  │  Attaches EBS CSI IAM policy (so PVCs work)
  │  Waits for all 3 nodes to be Ready
  │
Step 3: Deploy Kubernetes resources
  │  kubectl apply metrics-server (for kubectl top and HPA)
  │  kubectl apply ollama.yaml:
  │    Creates: Namespace → StatefulSet → Services → HPA
  │    StatefulSet creates: 3 Pods + 3 PVCs (50Gi EBS each)
  │    Waits for all 3 pods to be Running
  │
Step 4: Pull model on all pods (parallel)
  │  kubectl exec ollama-0 -- ollama pull gemma4  (in background)
  │  kubectl exec ollama-1 -- ollama pull gemma4  (in background)
  │  kubectl exec ollama-2 -- ollama pull gemma4  (in background)
  │  wait (all 3 finish)
  │  Time: ~5-10 minutes
  │
Step 5: Verify and print endpoint
     kubectl get svc ollama → LoadBalancer URL
     Print: http://<lb-url>
```

### What `destroy.sh` Does

```
Step 1: Delete K8s resources (ollama.yaml)
Step 2: Delete PVCs (StatefulSet PVCs don't auto-delete)
Step 3: terraform destroy (removes all 59 AWS resources)
```

---

## 11. Cost Breakdown

### Running Costs (3 nodes, 24/7)

| Resource | Unit Cost | Count | Monthly |
|----------|-----------|-------|---------|
| m5.2xlarge nodes | $0.384/hr | 3 | **$829** |
| EBS volumes (gp2, 50Gi) | $0.10/GB/mo | 3 × 50GB | **$15** |
| EBS root volumes (100Gi) | $0.10/GB/mo | 3 × 100GB | **$30** |
| NAT Gateway | $0.045/hr + $0.045/GB | 1 | **~$35** |
| EKS Control Plane | $0.10/hr | 1 | **$73** |
| Load Balancer (NLB) | $0.0225/hr + LCU | 1 | **~$20** |
| **Total** | | | **~$1,002/mo** |

### Cost Optimization Tips

| Strategy | Savings | Trade-off |
|----------|---------|-----------|
| Use Spot instances | ~60% on nodes | Pods may be interrupted |
| Scale to 1 node off-hours | ~66% on nodes | Single AZ during off-hours |
| Use smaller instances (m5.xlarge) | ~50% on nodes | Less headroom per pod |
| Use gemma4:e2b model | None directly | Faster inference = more requests per pod |

---

## 12. Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `kubectl` auth error | Access entry missing | `aws eks create-access-entry ...` (see deploy.sh) |
| PVCs stuck in `Pending` | EBS CSI driver missing | `aws eks create-addon --addon-name aws-ebs-csi-driver` + attach IAM policy |
| Pods stuck in `Pending` | No node capacity | Check `kubectl describe pod` — may need to increase `max_size` in Terraform |
| Pod `OOMKilled` | Model too large for node | Use smaller model (e2b) or bigger instance (m5.4xlarge) |
| LoadBalancer has no address | NLB provisioning | Wait 2-3 minutes. Check `kubectl describe svc ollama -n ollama` |
| Slow inference | CPU-bound | Expected on CPU. Switch to GPU (g5.xlarge) for 10x speed. |
| HPA not scaling | Metrics server not running | `kubectl get pods -n kube-system -l k8s-app=metrics-server` |
| Model not found | Not pulled on that pod | `kubectl exec ollama-X -n ollama -- ollama pull gemma4` |
| Node `NotReady` | Instance health issue | Check AWS EC2 console. K8s will reschedule pods automatically. |

---

## Project Files

```
kubernetiesmodeleployment/
├── deploy.sh                          # One-click deploy
├── destroy.sh                         # One-click teardown
├── README.md                          # Quick start guide
├── terraform/
│   └── main.tf                        # All AWS infrastructure (VPC + EKS + nodes)
├── k8s/
│   ├── ollama.yaml                    # StatefulSet + Services + HPA
│   └── monitoring.yaml                # Metrics server (legacy, now using official)
├── client/
│   ├── test_inference.py              # Automated test suite (6 tests)
│   ├── chat_app.py                    # Streamlit chat interface
│   └── requirements.txt               # Python dependencies
└── docs/
    └── COMPLETE-GUIDE.md              # This file
```
