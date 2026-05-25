"""
Ollama Models on EKS — Production Chat Interface
Multi-node inference with real-time streaming, cluster dashboard, and performance metrics.
Run: streamlit run chat_app.py
"""

import streamlit as st
import requests
import json
import time
import concurrent.futures

# ---- Page Config ----
st.set_page_config(
    page_title="Ollama Models on EKS",
    page_icon="https://upload.wikimedia.org/wikipedia/commons/thumb/2/2f/Google_2015_logo.svg/1200px-Google_2015_logo.svg.png",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---- Custom CSS ----
st.markdown("""
<style>
    /* Dark professional theme */
    .stApp {
        background-color: #0a0a0f;
    }

    /* Header bar */
    .header-bar {
        background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
        border-radius: 12px;
        padding: 20px 28px;
        margin-bottom: 24px;
        border: 1px solid #1e3a5f;
    }
    .header-bar h1 {
        color: #e8eaed;
        font-size: 28px;
        margin: 0;
        font-weight: 700;
    }
    .header-bar p {
        color: #8ab4f8;
        font-size: 14px;
        margin: 4px 0 0 0;
    }

    /* Cluster status badges */
    .cluster-badge {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: #1a2332;
        border: 1px solid #2d4a6f;
        border-radius: 20px;
        padding: 6px 14px;
        margin: 4px 4px;
        font-size: 13px;
        color: #b8d4f0;
    }
    .cluster-badge .dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: #34d399;
        display: inline-block;
    }
    .cluster-badge .dot-yellow {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: #fbbf24;
        display: inline-block;
    }

    /* Architecture card */
    .arch-card {
        background: #111827;
        border: 1px solid #1f2937;
        border-radius: 10px;
        padding: 16px;
        font-family: 'SF Mono', 'Fira Code', monospace;
        font-size: 12px;
        line-height: 1.6;
        color: #9ca3af;
        white-space: pre;
        overflow-x: auto;
    }

    /* Metric cards */
    .metric-row {
        display: flex;
        gap: 12px;
        margin: 12px 0;
    }
    .metric-card {
        background: #111827;
        border: 1px solid #1f2937;
        border-radius: 10px;
        padding: 16px 20px;
        flex: 1;
        text-align: center;
    }
    .metric-card .value {
        font-size: 28px;
        font-weight: 700;
        color: #60a5fa;
    }
    .metric-card .label {
        font-size: 12px;
        color: #6b7280;
        margin-top: 4px;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }

    /* Chat messages */
    .stChatMessage {
        background: #111827 !important;
        border: 1px solid #1f2937 !important;
        border-radius: 12px !important;
    }

    /* Demo question pills */
    .demo-pill {
        display: inline-block;
        background: #1e293b;
        border: 1px solid #334155;
        border-radius: 20px;
        padding: 8px 16px;
        margin: 4px;
        color: #94a3b8;
        font-size: 13px;
        cursor: pointer;
        transition: all 0.2s;
    }
    .demo-pill:hover {
        background: #334155;
        color: #e2e8f0;
    }

    /* Sidebar styling */
    section[data-testid="stSidebar"] {
        background: #0d1117;
        border-right: 1px solid #1f2937;
    }
    section[data-testid="stSidebar"] .stMarkdown h1,
    section[data-testid="stSidebar"] .stMarkdown h2,
    section[data-testid="stSidebar"] .stMarkdown h3 {
        color: #e8eaed;
    }

    /* Tab styling */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
    }
    .stTabs [data-baseweb="tab"] {
        background: #111827;
        border: 1px solid #1f2937;
        border-radius: 8px;
        color: #9ca3af;
        padding: 8px 20px;
    }
    .stTabs [aria-selected="true"] {
        background: #1e3a5f !important;
        color: #60a5fa !important;
        border-color: #3b82f6 !important;
    }

    /* Performance bar */
    .perf-bar {
        background: #111827;
        border: 1px solid #1f2937;
        border-radius: 8px;
        padding: 12px 16px;
        margin-top: 8px;
        display: flex;
        gap: 24px;
        font-size: 13px;
        color: #6b7280;
    }
    .perf-bar span {
        color: #60a5fa;
        font-weight: 600;
    }

    /* Hide streamlit branding */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
</style>
""", unsafe_allow_html=True)


# ---- Session State Init ----
if "messages" not in st.session_state:
    st.session_state.messages = []
if "total_tokens" not in st.session_state:
    st.session_state.total_tokens = 0
if "total_requests" not in st.session_state:
    st.session_state.total_requests = 0
if "avg_speed" not in st.session_state:
    st.session_state.avg_speed = 0.0
if "endpoint_url" not in st.session_state:
    st.session_state.endpoint_url = ""


# ---- Helper: Get LB URL from kubectl ----
def detect_endpoint():
    """Try to auto-detect the LoadBalancer URL from kubectl."""
    import subprocess
    try:
        result = subprocess.run(
            ["kubectl", "get", "svc", "ollama", "-n", "ollama",
             "-o", "jsonpath={.status.loadBalancer.ingress[0].hostname}"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0 and result.stdout.strip():
            return f"http://{result.stdout.strip()}"
    except Exception:
        pass
    return ""


# ---- Sidebar ----
with st.sidebar:
    st.markdown("### Ollama Models on EKS")
    st.caption("Multi-node Kubernetes inference cluster")

    st.divider()

    # Endpoint config
    st.markdown("##### Endpoint")
    auto_url = detect_endpoint()
    if auto_url and not st.session_state.endpoint_url:
        st.session_state.endpoint_url = auto_url

    ollama_url = st.text_input(
        "Ollama URL",
        value=st.session_state.endpoint_url or auto_url or "http://localhost:11434",
        label_visibility="collapsed",
    )
    st.session_state.endpoint_url = ollama_url

    if st.button("Auto-Detect from kubectl", use_container_width=True):
        detected = detect_endpoint()
        if detected:
            st.session_state.endpoint_url = detected
            st.success(f"Found: `{detected}`")
            st.rerun()
        else:
            st.warning("No LB found. Is the cluster running?")

    st.divider()

    # Model settings
    st.markdown("##### Model")
    model_name = st.selectbox(
        "Model", ["gpt-oss", "gemma4", "gemma4:e2b", "gemma4:e4b", "gemma4:26b"],
        label_visibility="collapsed",
    )

    system_prompt = st.text_area(
        "System Prompt",
        value="You are a helpful AI assistant running on a 3-node Kubernetes cluster on AWS EKS.",
        height=80,
    )

    col1, col2 = st.columns(2)
    with col1:
        temperature = st.slider("Temp", 0.0, 2.0, 0.7, 0.1)
    with col2:
        max_tokens = st.slider("Tokens", 128, 4096, 1024, 128)

    st.divider()

    # Session stats
    st.markdown("##### Session Stats")
    st.markdown(f"""
    <div style="font-size:13px; color:#6b7280; line-height:2;">
        Requests: <span style="color:#60a5fa; font-weight:600;">{st.session_state.total_requests}</span><br>
        Tokens: <span style="color:#60a5fa; font-weight:600;">{st.session_state.total_tokens}</span><br>
        Avg Speed: <span style="color:#60a5fa; font-weight:600;">{st.session_state.avg_speed:.1f} tok/s</span>
    </div>
    """, unsafe_allow_html=True)

    st.divider()
    if st.button("Clear Chat", use_container_width=True):
        st.session_state.messages = []
        st.session_state.total_tokens = 0
        st.session_state.total_requests = 0
        st.session_state.avg_speed = 0.0
        st.rerun()


# ---- Main Area ----
tab_chat, tab_dashboard, tab_test = st.tabs(["Chat", "Cluster Dashboard", "Run Tests"])

# ======== TAB 1: CHAT ========
with tab_chat:
    # Header
    st.markdown("""
    <div class="header-bar">
        <h1>Ollama Models Chat</h1>
        <p>Run multiple Ollama models on your 3-node EKS cluster &mdash; load-balanced across 3 Availability Zones</p>
        <div style="margin-top: 12px;">
            <span class="cluster-badge"><span class="dot"></span> 3 Nodes (m5.2xlarge)</span>
            <span class="cluster-badge"><span class="dot"></span> 3 AZs (us-east-1)</span>
            <span class="cluster-badge"><span class="dot"></span> Auto-scaling (HPA)</span>
            <span class="cluster-badge"><span class="dot"></span> Load Balanced</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Demo questions (when chat is empty)
    if not st.session_state.messages:
        st.markdown("**Try one of these:**")
        demo_cols = st.columns(3)
        demo_questions = [
            "Explain Kubernetes to a 5-year-old",
            "Write a Python function to check if a number is prime",
            "What are the benefits of running LLMs on Kubernetes?",
            "Compare Docker and Kubernetes in a table",
            "Write a haiku about cloud computing",
            "Explain the CAP theorem simply",
        ]
        for i, q in enumerate(demo_questions):
            with demo_cols[i % 3]:
                if st.button(q, key=f"demo_{i}", use_container_width=True):
                    st.session_state.messages.append({"role": "user", "content": q})
                    st.rerun()

    # Chat history
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if "metadata" in msg:
                st.caption(msg["metadata"])

    # Chat input
    if prompt := st.chat_input("Ask your selected model anything..."):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

    # Generate response if last message is from user
    if st.session_state.messages and st.session_state.messages[-1]["role"] == "user":
        last_msg = st.session_state.messages[-1]
        # Only generate if there's no assistant response after this user message
        if len(st.session_state.messages) < 2 or st.session_state.messages[-2].get("role") != "assistant" or len(st.session_state.messages) == 1:
            api_messages = [{"role": "system", "content": system_prompt}]
            for msg in st.session_state.messages:
                api_messages.append({"role": msg["role"], "content": msg["content"]})

            with st.chat_message("assistant"):
                placeholder = st.empty()
                meta_placeholder = st.empty()
                full_response = ""
                start_time = time.time()

                try:
                    resp = requests.post(
                        f"{ollama_url}/api/chat",
                        json={
                            "model": model_name,
                            "messages": api_messages,
                            "stream": True,
                            "options": {
                                "temperature": temperature,
                                "num_predict": max_tokens,
                            },
                        },
                        stream=True,
                        timeout=300,
                    )
                    resp.raise_for_status()

                    token_count = 0
                    last_chunk = {}
                    for line in resp.iter_lines():
                        if line:
                            chunk = json.loads(line)
                            last_chunk = chunk
                            token = chunk.get("message", {}).get("content", "")
                            full_response += token
                            token_count += 1
                            placeholder.markdown(full_response + " |")

                            if chunk.get("done"):
                                break

                    elapsed = time.time() - start_time
                    eval_duration = last_chunk.get("eval_duration", 0)
                    eval_count = last_chunk.get("eval_count", token_count)
                    speed = eval_count / (eval_duration / 1e9) if eval_duration > 0 else token_count / elapsed

                    placeholder.markdown(full_response)

                    meta_text = f"Time: {elapsed:.1f}s | {eval_count} tokens | {speed:.1f} tok/s | Model: {model_name}"
                    meta_placeholder.caption(meta_text)

                    # Update session stats
                    st.session_state.total_tokens += eval_count
                    st.session_state.total_requests += 1
                    speeds = [st.session_state.avg_speed * (st.session_state.total_requests - 1), speed]
                    st.session_state.avg_speed = sum(speeds) / st.session_state.total_requests

                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": full_response,
                        "metadata": meta_text,
                    })

                except requests.exceptions.ConnectionError:
                    placeholder.error("Cannot connect to Ollama endpoint. Is the cluster running? Check the URL in the sidebar.")
                except requests.exceptions.Timeout:
                    placeholder.error("Request timed out (300s). The model may be loading or the cluster is under heavy load.")
                except Exception as e:
                    placeholder.error(f"Error: {e}")


# ======== TAB 2: CLUSTER DASHBOARD ========
with tab_dashboard:
    st.markdown("""
    <div class="header-bar">
        <h1>Cluster Dashboard</h1>
        <p>Real-time status of your Ollama inference cluster on AWS EKS</p>
    </div>
    """, unsafe_allow_html=True)

    # Architecture diagram
    st.markdown("##### Architecture")
    st.markdown("""
    <div class="arch-card">
                        +----- us-east-1 EKS Cluster -----+
                        |                                   |
                        |   +----------+ Node 1 (1a)       |
                   +--->|   | ollama-0 | m5.2xlarge         |
                   |    |   | (Gemma4) | 8 vCPU, 32GB      |
+--------+   +----+    |   +----------+ 50GB EBS           |
| Client |-->| NLB +--->|                                   |
|  /App  |   +----+    |   +----------+ Node 2 (1b)       |
+--------+         |   |   | ollama-1 | m5.2xlarge         |
                   +--->|   | (Gemma4) | 8 vCPU, 32GB      |
                   |    |   +----------+ 50GB EBS           |
                   |    |                                   |
                   +--->|   +----------+ Node 3 (1c)       |
                        |   | ollama-2 | m5.2xlarge         |
                        |   | (Gemma4) | 8 vCPU, 32GB      |
                        |   +----------+ 50GB EBS           |
                        |                                   |
                        |   +-----+ HPA: 3-9 pods on CPU   |
                        +-----------------------------------+
    </div>
    """, unsafe_allow_html=True)

    st.markdown("")

    # Live cluster data
    col_refresh, _ = st.columns([1, 3])
    with col_refresh:
        refresh = st.button("Refresh Cluster Status", use_container_width=True)

    if refresh:
        with st.spinner("Querying cluster..."):
            # Health check
            try:
                health_resp = requests.get(f"{ollama_url}/api/tags", timeout=10)
                models = health_resp.json().get("models", [])
                st.success(f"Cluster is healthy. {len(models)} model(s) loaded.")

                for m in models:
                    size_gb = m.get("size", 0) / 1e9
                    quant = m.get("details", {}).get("quantization_level", "unknown")
                    family = m.get("details", {}).get("family", "unknown")
                    st.markdown(f"""
                    <div class="metric-row">
                        <div class="metric-card">
                            <div class="value">{m['name']}</div>
                            <div class="label">Model</div>
                        </div>
                        <div class="metric-card">
                            <div class="value">{size_gb:.1f} GB</div>
                            <div class="label">Size</div>
                        </div>
                        <div class="metric-card">
                            <div class="value">{quant}</div>
                            <div class="label">Quantization</div>
                        </div>
                        <div class="metric-card">
                            <div class="value">{family}</div>
                            <div class="label">Family</div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
            except Exception as e:
                st.error(f"Cannot reach cluster: {e}")

        # kubectl info
        import subprocess
        st.markdown("##### Node Status")
        try:
            nodes = subprocess.run(
                ["kubectl", "get", "nodes", "-o", "wide"],
                capture_output=True, text=True, timeout=10
            )
            if nodes.returncode == 0:
                st.code(nodes.stdout, language="text")
            else:
                st.warning("kubectl not connected to cluster")
        except Exception:
            st.warning("kubectl not available")

        st.markdown("##### Pod Status")
        try:
            pods = subprocess.run(
                ["kubectl", "get", "pods", "-n", "ollama", "-o", "wide"],
                capture_output=True, text=True, timeout=10
            )
            if pods.returncode == 0:
                st.code(pods.stdout, language="text")
        except Exception:
            pass

        st.markdown("##### HPA Status")
        try:
            hpa = subprocess.run(
                ["kubectl", "get", "hpa", "-n", "ollama"],
                capture_output=True, text=True, timeout=10
            )
            if hpa.returncode == 0:
                st.code(hpa.stdout, language="text")
        except Exception:
            pass

        st.markdown("##### Storage (PVCs)")
        try:
            pvc = subprocess.run(
                ["kubectl", "get", "pvc", "-n", "ollama"],
                capture_output=True, text=True, timeout=10
            )
            if pvc.returncode == 0:
                st.code(pvc.stdout, language="text")
        except Exception:
            pass

    # Cost info
    st.markdown("##### Cost")
    st.markdown("""
    <div class="metric-row">
        <div class="metric-card">
            <div class="value">$1.37</div>
            <div class="label">Per Hour (3 nodes)</div>
        </div>
        <div class="metric-card">
            <div class="value">$32.94</div>
            <div class="label">Per Day (24h)</div>
        </div>
        <div class="metric-card">
            <div class="value">~$1,010</div>
            <div class="label">Per Month (24/7)</div>
        </div>
        <div class="metric-card">
            <div class="value">$0</div>
            <div class="label">When Destroyed</div>
        </div>
    </div>
    """, unsafe_allow_html=True)


# ======== TAB 3: RUN TESTS ========
with tab_test:
    st.markdown("""
    <div class="header-bar">
        <h1>Inference Tests</h1>
        <p>Run automated tests against the cluster &mdash; health, generation, streaming, concurrency</p>
    </div>
    """, unsafe_allow_html=True)

    test_col1, test_col2 = st.columns(2)

    with test_col1:
        if st.button("Run All Tests", type="primary", use_container_width=True):
            results_container = st.container()

            with results_container:
                # Test 1: Health
                st.markdown("##### Test 1: Health Check")
                try:
                    resp = requests.get(f"{ollama_url}/api/tags", timeout=10)
                    models = resp.json().get("models", [])
                    for m in models:
                        st.success(f"Model **{m['name']}** loaded ({m['size']/1e9:.1f} GB)")
                except Exception as e:
                    st.error(f"Health check failed: {e}")

                # Test 2: Text Generation
                st.markdown("##### Test 2: Text Generation")
                try:
                    start = time.time()
                    resp = requests.post(f"{ollama_url}/api/generate", json={
                        "model": model_name,
                        "prompt": "Explain Docker in exactly 3 sentences.",
                        "stream": False,
                    }, timeout=120)
                    data = resp.json()
                    elapsed = time.time() - start
                    eval_count = data.get("eval_count", 0)
                    eval_dur = data.get("eval_duration", 1)
                    speed = eval_count / (eval_dur / 1e9) if eval_dur > 0 else 0

                    st.success(f"Generated {eval_count} tokens in {elapsed:.1f}s ({speed:.1f} tok/s)")
                    with st.expander("Response"):
                        st.write(data.get("response", ""))
                except Exception as e:
                    st.error(f"Generation failed: {e}")

                # Test 3: Chat API
                st.markdown("##### Test 3: Chat API")
                try:
                    start = time.time()
                    resp = requests.post(f"{ollama_url}/api/chat", json={
                        "model": model_name,
                        "messages": [
                            {"role": "system", "content": "Be concise."},
                            {"role": "user", "content": "What is Kubernetes?"},
                        ],
                        "stream": False,
                    }, timeout=120)
                    data = resp.json()
                    elapsed = time.time() - start
                    st.success(f"Chat response in {elapsed:.1f}s")
                    with st.expander("Response"):
                        st.write(data.get("message", {}).get("content", ""))
                except Exception as e:
                    st.error(f"Chat failed: {e}")

                # Test 4: Streaming
                st.markdown("##### Test 4: Streaming")
                try:
                    stream_placeholder = st.empty()
                    start = time.time()
                    resp = requests.post(f"{ollama_url}/api/generate", json={
                        "model": model_name,
                        "prompt": "Count from 1 to 10. Just the numbers.",
                        "stream": True,
                    }, stream=True, timeout=60)
                    text = ""
                    tokens = 0
                    for line in resp.iter_lines():
                        if line:
                            chunk = json.loads(line)
                            text += chunk.get("response", "")
                            tokens += 1
                            stream_placeholder.code(text)
                            if chunk.get("done"):
                                break
                    elapsed = time.time() - start
                    st.success(f"Streamed {tokens} tokens in {elapsed:.1f}s")
                except Exception as e:
                    st.error(f"Streaming failed: {e}")

                # Test 5: Concurrent requests
                st.markdown("##### Test 5: Concurrent Requests (5 parallel)")
                try:
                    def single_req(i):
                        s = time.time()
                        r = requests.post(f"{ollama_url}/api/generate", json={
                            "model": model_name,
                            "prompt": f"What is {i * 7}? Just the number, nothing else.",
                            "stream": False,
                        }, timeout=120)
                        return i, time.time() - s, r.json().get("response", "?").strip()[:30]

                    start = time.time()
                    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                        futures = [pool.submit(single_req, i) for i in range(1, 6)]
                        res = [f.result() for f in concurrent.futures.as_completed(futures)]
                    total = time.time() - start
                    res.sort(key=lambda x: x[0])

                    for i, elapsed, answer in res:
                        st.text(f"  Request {i}: {elapsed:.1f}s | Answer: {answer}")
                    st.success(f"5 parallel requests completed in {total:.1f}s ({5/total:.2f} req/s)")
                except Exception as e:
                    st.error(f"Concurrency test failed: {e}")

    with test_col2:
        st.markdown("##### Quick Single Test")
        test_prompt = st.text_area("Prompt", value="What is the capital of France?", height=80)
        if st.button("Send", use_container_width=True):
            try:
                start = time.time()
                resp = requests.post(f"{ollama_url}/api/generate", json={
                    "model": model_name,
                    "prompt": test_prompt,
                    "stream": False,
                }, timeout=120)
                data = resp.json()
                elapsed = time.time() - start
                eval_count = data.get("eval_count", 0)
                eval_dur = data.get("eval_duration", 1)
                speed = eval_count / (eval_dur / 1e9) if eval_dur > 0 else 0

                st.markdown(f"""
                <div class="perf-bar">
                    Time: <span>{elapsed:.1f}s</span> |
                    Tokens: <span>{eval_count}</span> |
                    Speed: <span>{speed:.1f} tok/s</span>
                </div>
                """, unsafe_allow_html=True)
                st.markdown("")
                st.write(data.get("response", "No response"))
            except Exception as e:
                st.error(f"Error: {e}")
