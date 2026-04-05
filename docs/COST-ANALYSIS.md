# Cost Analysis — Minimum to Maximum Monthly Billing

## Your Actual Configuration

| Setting | Value |
|---------|-------|
| Region | us-east-1 |
| Instance type | m5.2xlarge (8 vCPU, 32 GB RAM) |
| Node group | min: 3, max: 6 |
| HPA | min: 3 pods, max: 9 pods |
| EBS per pod | 50 GB (gp2) — model storage |
| EBS per node | 100 GB (gp2) — root volume |
| NAT Gateway | 1 (single) |
| Load Balancer | 1 NLB |

---

## Scenario 1: MINIMUM Cost — Low Traffic, 3 Nodes, Idle Most of the Time

*This is what you pay when the cluster is running but barely used.*

| Resource | Calculation | Monthly Cost |
|----------|------------|-------------|
| **EKS Control Plane** | $0.10/hr × 730 hrs | **$73.00** |
| **m5.2xlarge × 3 nodes** | $0.384/hr × 3 × 730 hrs | **$840.96** |
| **EBS root volumes (3 × 100 GB)** | 300 GB × $0.10/GB | **$30.00** |
| **EBS model volumes (3 × 50 GB)** | 150 GB × $0.10/GB | **$15.00** |
| **NAT Gateway (fixed)** | $0.045/hr × 730 hrs | **$32.85** |
| **NAT Gateway (data)** | ~10 GB/mo × $0.045/GB | **$0.45** |
| **NLB (fixed)** | $0.0225/hr × 730 hrs | **$16.43** |
| **NLB (LCU)** | Minimal traffic ~$0.50 | **$0.50** |
| **Data Transfer** | ~5 GB out × $0.09/GB | **$0.45** |
| | | |
| **TOTAL (MINIMUM)** | | **$1,009.64/mo** |

---

## Scenario 2: NORMAL Cost — Moderate Traffic, 3 Nodes, HPA Occasionally Scales

*Typical usage: regular API calls, occasional bursts that trigger HPA but nodes stay at 3.*

| Resource | Calculation | Monthly Cost |
|----------|------------|-------------|
| **EKS Control Plane** | $0.10/hr × 730 hrs | **$73.00** |
| **m5.2xlarge × 3 nodes** | $0.384/hr × 3 × 730 hrs | **$840.96** |
| **EBS root volumes (3 × 100 GB)** | 300 GB × $0.10/GB | **$30.00** |
| **EBS model volumes (5 × 50 GB)** | 250 GB × $0.10/GB (HPA created 2 extra PVCs) | **$25.00** |
| **NAT Gateway (fixed)** | $0.045/hr × 730 hrs | **$32.85** |
| **NAT Gateway (data)** | ~50 GB/mo × $0.045/GB | **$2.25** |
| **NLB (fixed)** | $0.0225/hr × 730 hrs | **$16.43** |
| **NLB (LCU)** | Moderate traffic ~$5 | **$5.00** |
| **Data Transfer** | ~50 GB out × $0.09/GB | **$4.50** |
| | | |
| **TOTAL (NORMAL)** | | **$1,029.99/mo** |

---

## Scenario 3: HIGH Cost — Heavy Traffic, Nodes Scale to 6

*Sustained high traffic: HPA scales to 9 pods, node group scales from 3 to 6 nodes.*

| Resource | Calculation | Monthly Cost |
|----------|------------|-------------|
| **EKS Control Plane** | $0.10/hr × 730 hrs | **$73.00** |
| **m5.2xlarge × 6 nodes** | $0.384/hr × 6 × 730 hrs | **$1,681.92** |
| **EBS root volumes (6 × 100 GB)** | 600 GB × $0.10/GB | **$60.00** |
| **EBS model volumes (9 × 50 GB)** | 450 GB × $0.10/GB (9 pods = 9 PVCs) | **$45.00** |
| **NAT Gateway (fixed)** | $0.045/hr × 730 hrs | **$32.85** |
| **NAT Gateway (data)** | ~200 GB/mo × $0.045/GB | **$9.00** |
| **NLB (fixed)** | $0.0225/hr × 730 hrs | **$16.43** |
| **NLB (LCU)** | Heavy traffic ~$20 | **$20.00** |
| **Data Transfer** | ~500 GB out × $0.09/GB | **$45.00** |
| | | |
| **TOTAL (HIGH/MAX)** | | **$1,983.20/mo** |

---

## Scenario 4: MAXIMUM POSSIBLE — 6 Nodes Running 24/7 All Month

*Worst case: nodes scaled to max and never come back down.*

| Resource | Calculation | Monthly Cost |
|----------|------------|-------------|
| **EKS Control Plane** | $0.10/hr × 730 hrs | **$73.00** |
| **m5.2xlarge × 6 nodes (24/7)** | $0.384/hr × 6 × 730 hrs | **$1,681.92** |
| **EBS root volumes (6 × 100 GB)** | 600 GB × $0.10/GB | **$60.00** |
| **EBS model volumes (9 × 50 GB)** | 450 GB × $0.10/GB | **$45.00** |
| **NAT Gateway (fixed)** | $0.045/hr × 730 hrs | **$32.85** |
| **NAT Gateway (data)** | ~500 GB/mo × $0.045/GB | **$22.50** |
| **NLB (fixed)** | $0.0225/hr × 730 hrs | **$16.43** |
| **NLB (LCU)** | Max sustained ~$40 | **$40.00** |
| **Data Transfer** | ~1 TB out × $0.09/GB | **$92.16** |
| | | |
| **TOTAL (ABSOLUTE MAX)** | | **$2,063.86/mo** |

---

## Quick Summary

```
┌──────────────────────────────────────────────────────────────┐
│                    MONTHLY COST RANGE                         │
│                                                              │
│   MINIMUM ──────────────────────────────────── MAXIMUM       │
│   $1,010                                       $2,064        │
│     │                                            │           │
│     │    $1,030        $1,983                    │           │
│     │      │              │                      │           │
│     ▼      ▼              ▼                      ▼           │
│   ┌────┐ ┌────┐        ┌────┐                 ┌────┐        │
│   │ 3  │ │ 3  │        │ 6  │                 │ 6  │        │
│   │node│ │node│        │node│                 │node│        │
│   │idle│ │mod │        │busy│                 │max │        │
│   └────┘ └────┘        └────┘                 └────┘        │
│                                                              │
│   Low       Normal       High                  Worst         │
│   traffic   traffic      traffic               case          │
└──────────────────────────────────────────────────────────────┘
```

---

## Where Does the Money Go? (Breakdown by Category)

### At Minimum (3 nodes):

```
EC2 Nodes:     $841  ██████████████████████████████████████  83%
EKS Plane:      $73  ███████                                  7%
NAT Gateway:    $33  ███                                      3%
EBS Storage:    $45  ████                                     5%
Load Balancer:  $17  ██                                       2%
Data Transfer:  $0.5                                          0%
               ─────
Total:       $1,010
```

### At Maximum (6 nodes):

```
EC2 Nodes:   $1,682  ██████████████████████████████████████  82%
EKS Plane:      $73  ████                                     4%
Data Transfer:  $92  █████                                    4%
EBS Storage:   $105  █████                                    5%
NAT Gateway:    $55  ███                                      3%
Load Balancer:  $56  ███                                      3%
               ─────
Total:       $2,064
```

**Takeaway: 82-83% of your bill is EC2 nodes.** Everything else is relatively small.

---

## Hourly Cost (For Short-Term Usage)

If you run the cluster for a few hours (demo/testing) and then destroy it:

| Duration | 3 Nodes | 6 Nodes |
|----------|---------|---------|
| 1 hour | **$1.37** | **$2.53** |
| 4 hours | **$5.49** | **$10.11** |
| 8 hours | **$10.98** | **$20.22** |
| 24 hours | **$32.94** | **$60.66** |
| 1 week | **$230.58** | **$424.62** |

*Hourly breakdown: EKS $0.10 + Nodes ($0.384 × N) + NAT $0.045 + NLB $0.0225 + EBS ~$0.002/hr*

**Tip: Run `./destroy.sh` when done testing. You pay $0 when the cluster doesn't exist.**

---

## Cost Optimization Strategies

### 1. Destroy When Not Using (BIGGEST Saving)

```bash
# Done for the day? Destroy everything.
./destroy.sh

# Next day? Rebuild in 25 min.
./deploy.sh
```
**Saving**: If you only use the cluster 8 hrs/day on weekdays:
- Without: $1,010/mo
- With: ~$180/mo (**82% saving**)

### 2. Use Spot Instances (60% Savings on EC2)

Change in `terraform/main.tf`:
```hcl
capacity_type = "SPOT"  # instead of "ON_DEMAND"
```

| | On-Demand | Spot |
|--|-----------|------|
| m5.2xlarge | $0.384/hr | ~$0.12-0.15/hr |
| 3 nodes/month | $841 | ~$263-328 |
| **Total cluster** | **$1,010** | **~$430-500** |

**Trade-off**: Spot instances can be reclaimed with 2 minutes notice. Fine for dev/test, risky for production.

### 3. Use Smaller Instances

| Instance | vCPU | RAM | $/hr | 3 nodes/mo | Works With |
|----------|------|-----|------|-----------|------------|
| m5.xlarge | 4 | 16 GB | $0.192 | $420 | gemma4:e2b only |
| **m5.2xlarge** | **8** | **32 GB** | **$0.384** | **$841** | **gemma4:e4b (current)** |
| m5.4xlarge | 16 | 64 GB | $0.768 | $1,682 | gemma4:26b |

If you use `gemma4:e2b` (smaller model), you can switch to `m5.xlarge` and save **$420/mo**.

### 4. Reduce to 2 Nodes (Less HA)

Change in `terraform/main.tf`:
```hcl
min_size     = 2
desired_size = 2
```
And in `k8s/ollama.yaml`:
```yaml
replicas: 2
minReplicas: 2
```

**Saving**: ~$280/mo (one less m5.2xlarge)
**Trade-off**: Only 2 AZs covered. If one AZ fails, you have only 1 pod.

### 5. Schedule Scale-Down After Hours

Add a CronJob that scales down at night:
```bash
# Scale to 1 pod at 8 PM, back to 3 at 8 AM
kubectl scale statefulset ollama -n ollama --replicas=1  # nighttime
kubectl scale statefulset ollama -n ollama --replicas=3  # morning
```

Combined with node group scaling, this saves ~$560/mo on nodes during 12 hours of off-peak.

---

## Combined Optimization (Aggressive)

| Strategy | Monthly Saving |
|----------|---------------|
| Spot instances | -$550 |
| Smaller instances (m5.xlarge + e2b model) | -$420 |
| 2 nodes instead of 3 | -$280 |
| Destroy on weekends | -$200 |
| | |
| **Aggressive minimum** | **~$200-300/mo** |

**vs. current baseline of $1,010/mo**

---

## What You Are Paying RIGHT NOW

Your cluster has been running for ~2.5 hours. Current bill so far:

```
EKS Control Plane:  2.5 hr × $0.10    = $0.25
3× m5.2xlarge:      2.5 hr × $1.152   = $2.88
NAT Gateway:        2.5 hr × $0.045   = $0.11
NLB:                2.5 hr × $0.0225  = $0.06
EBS (450 GB total): prorated           = $0.03
                                        ──────
Total so far:                           ~$3.33
```

**Run `./destroy.sh` now to stop billing.**
