"""
Cluster Max-Utilization Load Test
Ramps concurrent traffic against Ollama/Gemma4 to trigger HPA scaling (3→9 pods)
and measure maximum cluster throughput.

Usage:
    python load_test.py                          # defaults
    python load_test.py --url http://YOUR_LB     # custom endpoint
    python load_test.py --max-workers 60 --phase-duration 120
"""

import argparse
import concurrent.futures
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field

import requests

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
DEFAULT_URL = "http://a6bcd1331426d41da91d76420823b193-504835947.us-east-1.elb.amazonaws.com"

PROMPTS = [
    "Explain the theory of relativity in detail with examples.",
    "Write a Python implementation of a red-black tree with insert and delete.",
    "Describe the history of the Roman Empire from founding to fall.",
    "What are the main differences between TCP and UDP? Give examples of when to use each.",
    "Write a detailed tutorial on building a REST API with FastAPI.",
    "Explain how transformers work in machine learning, step by step.",
    "Compare and contrast microservices vs monolithic architecture.",
    "Write a bash script that sets up a complete CI/CD pipeline.",
    "Explain quantum computing to someone who knows classical computing.",
    "Describe the process of photosynthesis at the molecular level.",
    "Write a comprehensive guide to Kubernetes networking.",
    "Explain the CAP theorem with real-world database examples.",
]

# Phases: (concurrency, description)
PHASES = [
    (5,  "Warm-up — baseline with 3 pods"),
    (15, "Medium load — start triggering HPA"),
    (30, "High load — scaling towards 6-9 pods"),
    (45, "Stress — sustain pressure on all pods"),
    (60, "Peak — find max throughput at full scale"),
]


# ---------------------------------------------------------------------------
# Metrics collector (thread-safe)
# ---------------------------------------------------------------------------
@dataclass
class PhaseMetrics:
    name: str
    concurrency: int
    latencies: list = field(default_factory=list)
    errors: int = 0
    tokens_generated: int = 0
    start_time: float = 0.0
    end_time: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def record(self, latency: float, tokens: int, error: bool = False):
        with self.lock:
            if error:
                self.errors += 1
            else:
                self.latencies.append(latency)
                self.tokens_generated += tokens

    def summary(self) -> dict:
        duration = self.end_time - self.start_time
        n = len(self.latencies)
        if n == 0:
            return {"phase": self.name, "concurrency": self.concurrency,
                    "requests": 0, "errors": self.errors, "duration": duration}

        sorted_lat = sorted(self.latencies)
        return {
            "phase": self.name,
            "concurrency": self.concurrency,
            "requests": n,
            "errors": self.errors,
            "duration_s": round(duration, 1),
            "throughput_rps": round(n / duration, 2),
            "tokens_total": self.tokens_generated,
            "tokens_per_sec": round(self.tokens_generated / duration, 1),
            "latency_avg_s": round(statistics.mean(sorted_lat), 2),
            "latency_p50_s": round(sorted_lat[n // 2], 2),
            "latency_p90_s": round(sorted_lat[int(n * 0.9)], 2),
            "latency_p99_s": round(sorted_lat[int(n * 0.99)], 2),
            "latency_max_s": round(sorted_lat[-1], 2),
        }


# ---------------------------------------------------------------------------
# Single request
# ---------------------------------------------------------------------------
def send_request(url: str, prompt: str, timeout: int = 300) -> dict:
    start = time.time()
    try:
        resp = requests.post(
            f"{url}/api/generate",
            json={
                "model": "gemma4",
                "prompt": prompt,
                "stream": False,
                "options": {"num_predict": 256},
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        latency = time.time() - start
        tokens = data.get("eval_count", 0)
        return {"latency": latency, "tokens": tokens, "error": False}
    except Exception as e:
        latency = time.time() - start
        return {"latency": latency, "tokens": 0, "error": True, "reason": str(e)}


# ---------------------------------------------------------------------------
# Cluster status (optional — requires kubectl)
# ---------------------------------------------------------------------------
def get_cluster_status() -> str:
    lines = []
    try:
        hpa = subprocess.run(
            ["kubectl", "get", "hpa", "-n", "ollama", "--no-headers"],
            capture_output=True, text=True, timeout=10,
        )
        if hpa.returncode == 0 and hpa.stdout.strip():
            lines.append(f"  HPA: {hpa.stdout.strip()}")

        pods = subprocess.run(
            ["kubectl", "get", "pods", "-n", "ollama", "--no-headers"],
            capture_output=True, text=True, timeout=10,
        )
        if pods.returncode == 0:
            running = pods.stdout.strip().count("Running")
            total = len(pods.stdout.strip().splitlines())
            lines.append(f"  Pods: {running}/{total} Running")

        top = subprocess.run(
            ["kubectl", "top", "nodes", "--no-headers"],
            capture_output=True, text=True, timeout=10,
        )
        if top.returncode == 0 and top.stdout.strip():
            lines.append("  Node Resource Usage:")
            for node_line in top.stdout.strip().splitlines():
                lines.append(f"    {node_line}")
    except FileNotFoundError:
        lines.append("  (kubectl not available — skipping cluster metrics)")
    except Exception:
        pass
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Run a single phase
# ---------------------------------------------------------------------------
def run_phase(url: str, concurrency: int, duration: int, phase_name: str) -> PhaseMetrics:
    metrics = PhaseMetrics(name=phase_name, concurrency=concurrency)
    stop_event = threading.Event()
    request_count = [0]
    prompt_idx = [0]
    idx_lock = threading.Lock()

    def worker():
        while not stop_event.is_set():
            with idx_lock:
                idx = prompt_idx[0]
                prompt_idx[0] = (prompt_idx[0] + 1) % len(PROMPTS)
            prompt = PROMPTS[idx]
            result = send_request(url, prompt)
            metrics.record(result["latency"], result["tokens"], result["error"])
            with idx_lock:
                request_count[0] += 1

    metrics.start_time = time.time()

    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(worker) for _ in range(concurrency)]

        # Print live stats every 15 seconds
        elapsed = 0
        while elapsed < duration:
            time.sleep(min(15, duration - elapsed))
            elapsed = time.time() - metrics.start_time
            with idx_lock:
                count = request_count[0]
            n_ok = len(metrics.latencies)
            avg_lat = f"{statistics.mean(metrics.latencies[-20:]):.1f}s" if metrics.latencies else "N/A"
            print(f"    [{elapsed:5.0f}s] requests={count}  ok={n_ok}  errors={metrics.errors}  "
                  f"avg_latency(last20)={avg_lat}  rps={n_ok/max(elapsed,1):.2f}")

        stop_event.set()
        # Let in-flight requests finish (up to 60s grace)
        for f in concurrent.futures.as_completed(futures, timeout=60):
            pass

    metrics.end_time = time.time()
    return metrics


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Cluster max-utilization load test")
    parser.add_argument("--url", default=DEFAULT_URL, help="Ollama LB endpoint")
    parser.add_argument("--max-workers", type=int, default=60, help="Max concurrency in final phase")
    parser.add_argument("--phase-duration", type=int, default=90, help="Seconds per phase")
    parser.add_argument("--skip-warmup", action="store_true", help="Jump straight to high load")
    args = parser.parse_args()

    url = args.url.rstrip("/")

    print()
    print("=" * 70)
    print("  CLUSTER MAX-UTILIZATION LOAD TEST")
    print("=" * 70)
    print(f"  Endpoint:       {url}")
    print(f"  Phase duration: {args.phase_duration}s each")
    print(f"  Phases:         {len(PHASES)} (concurrency 5 → {args.max_workers})")
    print(f"  Model:          gemma4")
    print(f"  Prompt count:   {len(PROMPTS)} (rotated)")
    print("=" * 70)

    # Health check
    print("\nPre-flight health check...")
    try:
        resp = requests.get(f"{url}/api/tags", timeout=10)
        resp.raise_for_status()
        models = resp.json().get("models", [])
        if not models:
            print("  WARNING: No models loaded. Requests may fail.")
        else:
            for m in models:
                print(f"  Model: {m['name']} ({m['size']/1e9:.1f} GB)")
        print("  Endpoint is healthy.\n")
    except Exception as e:
        print(f"  FAILED: {e}")
        print("  Cannot reach endpoint. Aborting.")
        sys.exit(1)

    # Initial cluster status
    print("Cluster status before test:")
    print(get_cluster_status())
    print()

    # Scale up the phases if user set a custom max
    phases = list(PHASES)
    if args.max_workers != 60:
        step = args.max_workers // len(phases)
        phases = [(step * (i + 1), desc) for i, (_, desc) in enumerate(phases)]

    if args.skip_warmup:
        phases = phases[-2:]

    all_metrics = []

    for i, (concurrency, description) in enumerate(phases):
        print("-" * 70)
        print(f"  PHASE {i+1}/{len(phases)}: {description}")
        print(f"  Concurrency: {concurrency} workers | Duration: {args.phase_duration}s")
        print("-" * 70)

        metrics = run_phase(url, concurrency, args.phase_duration, f"Phase {i+1}")
        all_metrics.append(metrics)

        s = metrics.summary()
        print(f"\n  Phase {i+1} results:")
        print(f"    Requests:    {s.get('requests', 0)} OK / {s.get('errors', 0)} errors")
        print(f"    Throughput:  {s.get('throughput_rps', 0)} req/s")
        print(f"    Tokens/sec:  {s.get('tokens_per_sec', 0)}")
        print(f"    Latency avg: {s.get('latency_avg_s', 'N/A')}s  |  p50: {s.get('latency_p50_s', 'N/A')}s  |  p90: {s.get('latency_p90_s', 'N/A')}s  |  p99: {s.get('latency_p99_s', 'N/A')}s")
        print()

        # Check cluster status between phases
        print("  Cluster status:")
        print(get_cluster_status())
        print()

        # Brief pause between phases to let HPA react
        if i < len(phases) - 1:
            print("  Pausing 30s for HPA to adjust...\n")
            time.sleep(30)

    # ---------------------------------------------------------------------------
    # Final report
    # ---------------------------------------------------------------------------
    print()
    print("=" * 70)
    print("  FINAL REPORT")
    print("=" * 70)
    print()
    print(f"  {'Phase':<12} {'Conc':>5} {'Reqs':>6} {'Errs':>5} {'RPS':>7} {'Tok/s':>8} "
          f"{'Avg':>7} {'P50':>7} {'P90':>7} {'P99':>7} {'Max':>7}")
    print("  " + "-" * 95)

    total_requests = 0
    total_errors = 0
    total_tokens = 0
    total_duration = 0

    for m in all_metrics:
        s = m.summary()
        total_requests += s.get("requests", 0)
        total_errors += s.get("errors", 0)
        total_tokens += s.get("tokens_total", 0)
        total_duration += s.get("duration_s", 0)

        print(f"  {s.get('phase',''):<12} {s.get('concurrency',''):>5} {s.get('requests',0):>6} "
              f"{s.get('errors',0):>5} {s.get('throughput_rps',0):>7} {s.get('tokens_per_sec',0):>8} "
              f"{s.get('latency_avg_s',''):>7} {s.get('latency_p50_s',''):>7} "
              f"{s.get('latency_p90_s',''):>7} {s.get('latency_p99_s',''):>7} "
              f"{s.get('latency_max_s',''):>7}")

    print("  " + "-" * 95)
    print(f"  {'TOTAL':<12} {'':>5} {total_requests:>6} {total_errors:>5} "
          f"{total_requests/max(total_duration,1):>7.2f} {total_tokens/max(total_duration,1):>8.1f}")
    print()

    # Final cluster state
    print("  Final cluster status:")
    print(get_cluster_status())
    print()
    print("=" * 70)
    print("  LOAD TEST COMPLETE")
    print("=" * 70)
    print()


if __name__ == "__main__":
    main()
