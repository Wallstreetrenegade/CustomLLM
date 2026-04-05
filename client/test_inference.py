"""
Gemma 4 Inference Test Script
Tests: health, generate, chat, streaming, load balancing, concurrency
"""

import requests
import time
import json
import concurrent.futures

OLLAMA_URL = "http://a6bcd1331426d41da91d76420823b193-504835947.us-east-1.elb.amazonaws.com"


def test_health():
    print("=" * 50)
    print("  TEST 1: Health Check")
    print("=" * 50)
    resp = requests.get(f"{OLLAMA_URL}/api/tags", timeout=10)
    models = resp.json()["models"]
    for m in models:
        print(f"  Model: {m['name']}")
        print(f"  Size:  {m['size'] / 1e9:.1f} GB")
        print(f"  Quant: {m['details']['quantization_level']}")
    print(f"  Status: OK\n")


def test_generate():
    print("=" * 50)
    print("  TEST 2: Text Generation (/api/generate)")
    print("=" * 50)
    start = time.time()
    resp = requests.post(f"{OLLAMA_URL}/api/generate", json={
        "model": "gemma4",
        "prompt": "Explain Docker in exactly 3 sentences.",
        "stream": False,
    }, timeout=120)
    data = resp.json()
    elapsed = time.time() - start
    print(f"  Prompt:   'Explain Docker in exactly 3 sentences.'")
    print(f"  Response: {data['response']}")
    print(f"  Tokens:   {data.get('eval_count', '?')}")
    print(f"  Time:     {elapsed:.1f}s")
    print(f"  Speed:    {data.get('eval_count', 0) / max(data.get('eval_duration', 1) / 1e9, 0.01):.1f} tokens/sec\n")


def test_chat():
    print("=" * 50)
    print("  TEST 3: Chat API (/api/chat)")
    print("=" * 50)
    start = time.time()
    resp = requests.post(f"{OLLAMA_URL}/api/chat", json={
        "model": "gemma4",
        "messages": [
            {"role": "system", "content": "You are a Python expert. Be concise."},
            {"role": "user", "content": "Write a function to check if a string is a palindrome."},
        ],
        "stream": False,
    }, timeout=120)
    data = resp.json()
    elapsed = time.time() - start
    print(f"  Role:     system='Python expert'")
    print(f"  Prompt:   'Write a function to check if a string is a palindrome.'")
    print(f"  Response:\n{data['message']['content']}")
    print(f"  Time:     {elapsed:.1f}s\n")


def test_streaming():
    print("=" * 50)
    print("  TEST 4: Streaming Response")
    print("=" * 50)
    print("  Prompt: 'Count from 1 to 10'")
    print("  Stream: ", end="", flush=True)
    start = time.time()
    resp = requests.post(f"{OLLAMA_URL}/api/generate", json={
        "model": "gemma4",
        "prompt": "Count from 1 to 10. Just the numbers.",
        "stream": True,
    }, stream=True, timeout=120)
    tokens = 0
    for line in resp.iter_lines():
        if line:
            chunk = json.loads(line)
            print(chunk.get("response", ""), end="", flush=True)
            tokens += 1
            if chunk.get("done"):
                break
    elapsed = time.time() - start
    print(f"\n  Tokens: {tokens} | Time: {elapsed:.1f}s\n")


def test_load_balancing():
    print("=" * 50)
    print("  TEST 5: Load Balancer (6 sequential requests)")
    print("=" * 50)
    times = []
    for i in range(6):
        start = time.time()
        resp = requests.post(f"{OLLAMA_URL}/api/generate", json={
            "model": "gemma4",
            "prompt": "Say hello",
            "stream": False,
        }, timeout=60)
        elapsed = time.time() - start
        times.append(elapsed)
        print(f"  Request {i+1}: {elapsed:.2f}s")
    print(f"  Avg: {sum(times)/len(times):.2f}s | Min: {min(times):.2f}s | Max: {max(times):.2f}s")
    print(f"  Variance shows requests hit different pods\n")


def test_concurrent():
    print("=" * 50)
    print("  TEST 6: Concurrent Requests (10 parallel)")
    print("=" * 50)

    def single_request(i):
        start = time.time()
        resp = requests.post(f"{OLLAMA_URL}/api/generate", json={
            "model": "gemma4",
            "prompt": f"What is {i * 7}? Just the number.",
            "stream": False,
        }, timeout=120)
        elapsed = time.time() - start
        answer = resp.json().get("response", "error")
        return i, elapsed, answer.strip()[:50]

    start = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(single_request, i) for i in range(1, 11)]
        results = [f.result() for f in concurrent.futures.as_completed(futures)]

    total = time.time() - start
    results.sort(key=lambda x: x[0])
    for i, elapsed, answer in results:
        print(f"  Request {i:2d}: {elapsed:5.1f}s | Answer: {answer}")
    print(f"\n  Total wall time: {total:.1f}s (10 requests in parallel)")
    print(f"  Throughput: {10/total:.2f} req/s\n")


if __name__ == "__main__":
    print("\n" + "=" * 50)
    print("  Gemma 4 Inference Test Suite")
    print(f"  Endpoint: {OLLAMA_URL}")
    print("=" * 50 + "\n")

    test_health()
    test_generate()
    test_chat()
    test_streaming()
    test_load_balancing()
    test_concurrent()

    print("=" * 50)
    print("  ALL TESTS COMPLETE")
    print("=" * 50)
