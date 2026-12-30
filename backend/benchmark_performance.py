"""Full-Stack Real HTTP + AI Performance Benchmark (Section 26).

Starts a REAL live Uvicorn FastAPI server against an isolated benchmark SQLite WAL DB,
probes via real TCP HTTP (`httpx`), and reports Cold Start vs Warm P50/P95/P99/Mean,
separating Preprocessing, Tokenization, Model Inference, Calibration, Routing, DB,
Time-to-Receipt, Time-to-Routing, Server HTTP and Client End-to-End HTTP latency.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import numpy as np
import torch


BACKEND_DIR = Path(__file__).resolve().parent
WORKSPACE = BACKEND_DIR.parents[1]
VAL_PATH = WORKSPACE / "02_du_lieu_nghien_cuu" / "ket_qua" / "dataset-6000-v1" / "validation.jsonl"
OUT_PATH = BACKEND_DIR / "data" / "performance_benchmark.json"


def _stats(arr):
    a = np.array(arr, dtype=np.float64)
    return {
        "n": int(len(a)),
        "mean_ms": round(float(np.mean(a)), 3),
        "p50_ms": round(float(np.percentile(a, 50)), 3),
        "p95_ms": round(float(np.percentile(a, 95)), 3),
        "p99_ms": round(float(np.percentile(a, 99)), 3),
        "min_ms": round(float(np.min(a)), 3),
        "max_ms": round(float(np.max(a)), 3),
    }


def main():
    val_rows = [json.loads(l) for l in VAL_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    texts = [r["text"] for r in val_rows[:50]]

    tmp_dir = Path(tempfile.mkdtemp(prefix="rms_bench_"))
    bench_db = tmp_dir / "bench.db"
    port = 8019
    base_url = f"http://127.0.0.1:{port}/api/v1"

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{bench_db.as_posix()}"
    env["RATE_LIMIT_ENABLED"] = "false"
    env["PYTHONPATH"] = str(BACKEND_DIR)

    t_boot = time.perf_counter()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    try:
        client = httpx.Client(timeout=30.0)
        health_info = None
        for _ in range(120):
            try:
                r = client.get(f"{base_url}/health")
                if r.status_code == 200:
                    health_info = r.json()
                    break
            except Exception:
                pass
            time.sleep(0.25)
        assert health_info is not None and health_info["ai_engine"]["ready"], "Server failed to boot with AI ready"
        cold_boot_ms = round((time.perf_counter() - t_boot) * 1000.0, 2)

        # Login resident
        tok = client.post(f"{base_url}/auth/login", json={"username": "resident_a1", "password": "Resident@123"}).json()["access_token"]
        hdrs = {"Authorization": f"Bearer {tok}"}

        # 1) Cold first request (after server ready)
        t_c0 = time.perf_counter()
        r_cold = client.post(
            f"{base_url}/incidents",
            json={"description": texts[0]},
            headers={**hdrs, "Idempotency-Key": "bench-cold-0"},
        )
        cold_client_ms = round((time.perf_counter() - t_c0) * 1000.0, 3)
        assert r_cold.status_code == 201
        cold_timing = r_cold.json()["timing_ms"]

        # 2) Warm benchmark: 40 live HTTP POST /api/v1/incidents requests
        n_warm = 40
        client_e2e_list = []
        server_http_list = []
        receipt_list = []
        routing_list = []
        preproc_list = []
        tok_list = []
        model_list = []
        cal_list = []
        route_logic_list = []
        db_app_list = []
        errors = 0

        t_wall0 = time.perf_counter()
        for i in range(1, n_warm + 1):
            t0 = time.perf_counter()
            resp = client.post(
                f"{base_url}/incidents",
                json={"description": texts[i % len(texts)]},
                headers={**hdrs, "Idempotency-Key": f"bench-warm-{i}"},
            )
            dt = (time.perf_counter() - t0) * 1000.0
            if resp.status_code != 201:
                errors += 1
                continue
            tm = resp.json()["timing_ms"]
            client_e2e_list.append(dt)
            server_http_list.append(tm["server_http_ms"])
            receipt_list.append(tm["time_to_receipt_ms"])
            routing_list.append(tm["time_to_routing_ms"])
            preproc_list.append(tm["preprocessing_ms"])
            tok_list.append(tm["tokenization_ms"])
            model_list.append(tm["model_inference_ms"])
            cal_list.append(tm["calibration_ms"])
            route_logic_list.append(tm["routing_ms"])
            db_app_list.append(tm["database_and_app_ms"])
        wall_sec = time.perf_counter() - t_wall0

        # 3) Also benchmark GET /api/v1/incidents & /api/v1/analytics/dashboard
        mgr_tok = client.post(f"{base_url}/auth/login", json={"username": "manager_a", "password": "Manager@123"}).json()["access_token"]
        dash_ms = []
        for _ in range(20):
            t0 = time.perf_counter()
            rd = client.get(f"{base_url}/analytics/dashboard", headers={"Authorization": f"Bearer {mgr_tok}"})
            assert rd.status_code == 200
            dash_ms.append((time.perf_counter() - t0) * 1000.0)

        payload = {
            "hardware": {
                "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU",
                "device_used": health_info["ai_engine"]["device"],
                "database": "SQLite WAL (isolated benchmark DB)",
            },
            "cold_start": {
                "server_boot_with_model_and_vncorenlp_ms": cold_boot_ms,
                "first_http_client_e2e_ms": cold_client_ms,
                "first_request_breakdown_ms": cold_timing,
            },
            "warm_post_incidents": {
                "n_requests": n_warm,
                "error_count": errors,
                "error_rate": round(errors / n_warm, 5),
                "throughput_req_per_sec": round((n_warm - errors) / max(wall_sec, 1e-6), 2),
                "client_e2e_http_ms": _stats(client_e2e_list),
                "server_http_ms": _stats(server_http_list),
                "time_to_receipt_ms": _stats(receipt_list),
                "time_to_routing_ms": _stats(routing_list),
                "preprocessing_vncorenlp_ms": _stats(preproc_list),
                "tokenization_bpe_ms": _stats(tok_list),
                "model_inference_ms": _stats(model_list),
                "calibration_ms": _stats(cal_list),
                "routing_policy_ms": _stats(route_logic_list),
                "database_and_app_ms": _stats(db_app_list),
            },
            "warm_get_dashboard_ms": _stats(dash_ms),
        }
        OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            f"PERF BENCHMARK OK | boot={cold_boot_ms}ms | cold_e2e={cold_client_ms}ms | "
            f"warm_client_e2e p50={payload['warm_post_incidents']['client_e2e_http_ms']['p50_ms']}ms "
            f"p95={payload['warm_post_incidents']['client_e2e_http_ms']['p95_ms']}ms | "
            f"model p50={payload['warm_post_incidents']['model_inference_ms']['p50_ms']}ms | "
            f"vncorenlp p50={payload['warm_post_incidents']['preprocessing_vncorenlp_ms']['p50_ms']}ms | "
            f"db p50={payload['warm_post_incidents']['database_and_app_ms']['p50_ms']}ms | "
            f"tput={payload['warm_post_incidents']['throughput_req_per_sec']} req/s"
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
