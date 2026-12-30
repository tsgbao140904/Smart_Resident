"""Full NFR Performance & Concurrency Benchmark (Sections 11 & 20.3: NFR-PERF-01..06).

Measures on REAL Live Uvicorn + REAL SQLite WAL (isolated temp DB) + FROZEN PhoBERT + VnCoreNLP 1.2:
1. GPU FP16 profile:
   - Cold server boot & cold 1st request
   - 1 VU: 300 warm POST /api/incidents (full stage-by-stage breakdown + NFR-PERF-03)
   - 5 VUs: 300 warm mixed (70% read GET /incidents|/apartments, 30% write POST /incidents)
   - 10 VUs: 300 warm mixed (70% read / 30% write -> NFR-PERF-01, NFR-PERF-02, NFR-PERF-04)
   - 20 VUs: 300 warm mixed (saturation & degradation curve -> NFR-PERF-04)
   - Image upload latency (100 KB & 1 MB valid PNG -> NFR-PERF-06)
2. CPU FP32 fallback profile (AI_DEVICE=cpu):
   - Cold boot & 60 warm POST /api/incidents at 1 VU (NFR-PERF-06)

Never modifies operational DB or frozen research artifacts; never sums component percentiles.
"""

import concurrent.futures
import json
import os
import platform
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path

import httpx
import numpy as np
import psutil
import torch


BACKEND_DIR = Path(__file__).resolve().parent
WORKSPACE = BACKEND_DIR.parents[1]
VAL_PATH = WORKSPACE / "02_du_lieu_nghien_cuu" / "ket_qua" / "dataset-6000-v1" / "validation.jsonl"
OUT_PATH = BACKEND_DIR / "data" / "performance_benchmark_nfr_v2.json"


def _stats(arr):
    if not arr:
        return {"n": 0}
    a = np.array(arr, dtype=np.float64)
    return {
        "n": int(len(a)),
        "mean_ms": round(float(np.mean(a)), 3),
        "std_ms": round(float(np.std(a, ddof=1)) if len(a) > 1 else 0.0, 3),
        "p50_ms": round(float(np.percentile(a, 50)), 3),
        "p95_ms": round(float(np.percentile(a, 95)), 3),
        "p99_ms": round(float(np.percentile(a, 99)), 3),
        "min_ms": round(float(np.min(a)), 3),
        "max_ms": round(float(np.max(a)), 3),
    }


def _make_png(width: int, height: int) -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data))
    row = b"\x00" + os.urandom(width * 3)
    raw = zlib.compress(row * height, level=1)
    idat = struct.pack(">I", len(raw)) + b"IDAT" + raw + struct.pack(">I", zlib.crc32(b"IDAT" + raw))
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    return sig + ihdr + idat + iend


def _sample_resources(pid: int, stop_evt: threading.Event, out: dict):
    cpu_samples, rss_samples, vram_samples = [], [], []
    try:
        proc = psutil.Process(pid)
        proc.cpu_percent(interval=None)
    except Exception:
        return
    while not stop_evt.is_set():
        try:
            cpu_samples.append(proc.cpu_percent(interval=None))
            rss = proc.memory_info().rss / (1024 * 1024)
            for child in proc.children(recursive=True):
                try:
                    rss += child.memory_info().rss / (1024 * 1024)
                except Exception:
                    pass
            rss_samples.append(rss)
            if torch.cuda.is_available():
                free_b, total_b = torch.cuda.mem_get_info()
                vram_samples.append((total_b - free_b) / (1024 * 1024))
        except Exception:
            break
        stop_evt.wait(0.25)
    out["cpu_percent_mean"] = round(float(np.mean(cpu_samples)), 2) if cpu_samples else None
    out["cpu_percent_max"] = round(float(np.max(cpu_samples)), 2) if cpu_samples else None
    out["process_tree_ram_mb_peak"] = round(float(np.max(rss_samples)), 1) if rss_samples else None
    out["gpu_vram_used_mb_peak"] = round(float(np.max(vram_samples)), 1) if vram_samples else None


def _start_server(port: int, db_path: Path, device_mode: str):
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    env["RATE_LIMIT_ENABLED"] = "false"
    env["AI_DEVICE"] = device_mode
    env["PYTHONPATH"] = str(BACKEND_DIR)

    t_boot = time.perf_counter()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "error"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}/api"
    health = None
    with httpx.Client(timeout=30.0) as client:
        for _ in range(180):
            try:
                r = client.get(f"{base_url}/health")
                if r.status_code == 200 and r.json().get("ai_engine", {}).get("ready"):
                    health = r.json()
                    break
            except Exception:
                pass
            time.sleep(0.25)
    if health is None:
        proc.kill()
        raise RuntimeError(f"Server on port {port} ({device_mode}) failed to become ready")
    boot_ms = round((time.perf_counter() - t_boot) * 1000.0, 2)
    return proc, base_url, health, boot_ms


def _run_write_only(base_url: str, res_tok: str, texts: list[str], n_req: int, tag: str, pid: int):
    hdrs = {"Authorization": f"Bearer {res_tok}"}
    stop_evt = threading.Event()
    res_tel = {}
    mon = threading.Thread(target=_sample_resources, args=(pid, stop_evt, res_tel), daemon=True)
    mon.start()

    client_e2e, server_http, receipt, routing = [], [], [], []
    preproc, tok_ms, model_ms, cal_ms, route_ms, db_ms = [], [], [], [], [], []
    errors = 0
    decisions = {"auto_route": 0, "manual_bql": 0, "other": 0}
    created_ids = set()

    t_wall0 = time.perf_counter()
    with httpx.Client(timeout=60.0) as client:
        for i in range(n_req):
            t0 = time.perf_counter()
            try:
                r = client.post(
                    f"{base_url}/incidents",
                    json={"description": texts[i % len(texts)]},
                    headers={**hdrs, "Idempotency-Key": f"{tag}-{i}"},
                )
                dt = (time.perf_counter() - t0) * 1000.0
                if r.status_code != 201:
                    errors += 1
                    continue
                body = r.json()
                created_ids.add(body["id"])
                rm = body.get("routing_mode", "other")
                decisions[rm if rm in decisions else "other"] += 1
                tm = body["timing_ms"]
                client_e2e.append(dt)
                server_http.append(tm["server_http_ms"])
                receipt.append(tm["time_to_receipt_ms"])
                routing.append(tm["time_to_routing_ms"])
                preproc.append(tm["preprocessing_ms"])
                tok_ms.append(tm["tokenization_ms"])
                model_ms.append(tm["model_inference_ms"])
                cal_ms.append(tm["calibration_ms"])
                route_ms.append(tm["routing_ms"])
                db_ms.append(tm["database_and_app_ms"])
            except Exception:
                errors += 1
    wall_s = time.perf_counter() - t_wall0
    stop_evt.set()
    mon.join(timeout=2)

    return {
        "vus": 1,
        "workload": "100% write POST /api/incidents",
        "n_requests": n_req,
        "unique_incidents_created": len(created_ids),
        "error_count": errors,
        "error_rate": round(errors / max(n_req, 1), 5),
        "wall_seconds": round(wall_s, 3),
        "throughput_req_per_sec": round((n_req - errors) / max(wall_s, 1e-6), 2),
        "routing_breakdown": decisions,
        "client_e2e_http_ms": _stats(client_e2e),
        "server_http_ms": _stats(server_http),
        "time_to_receipt_ms": _stats(receipt),
        "time_to_routing_ms": _stats(routing),
        "preprocessing_vncorenlp_ms": _stats(preproc),
        "tokenization_bpe_ms": _stats(tok_ms),
        "model_inference_ms": _stats(model_ms),
        "calibration_ms": _stats(cal_ms),
        "routing_policy_ms": _stats(route_ms),
        "database_and_app_ms": _stats(db_ms),
        "resources": res_tel,
    }


def _run_mixed_concurrent(base_url: str, res_tok: str, mgr_tok: str, texts: list[str], vus: int, total_reqs: int, tag: str, pid: int):
    """70% read (GET /incidents?page=1&page_size=20 or GET /apartments) + 30% write (POST /incidents)."""
    stop_evt = threading.Event()
    res_tel = {}
    mon = threading.Thread(target=_sample_resources, args=(pid, stop_evt, res_tel), daemon=True)
    mon.start()

    lock = threading.Lock()
    read_e2e, write_e2e, write_server, write_receipt, write_routing = [], [], [], [], []
    read_errors, write_errors = 0, 0
    created_ids = set()

    per_vu = total_reqs // vus
    rem = total_reqs % vus

    def _worker(vu_idx: int, n_ops: int):
        nonlocal read_errors, write_errors
        r_hdr = {"Authorization": f"Bearer {res_tok}"}
        m_hdr = {"Authorization": f"Bearer {mgr_tok}"}
        with httpx.Client(timeout=60.0) as client:
            for k in range(n_ops):
                global_i = vu_idx * 10000 + k
                is_write = (k % 10) < 3  # exact 30% write, 70% read
                t0 = time.perf_counter()
                try:
                    if is_write:
                        resp = client.post(
                            f"{base_url}/incidents",
                            json={"description": texts[global_i % len(texts)]},
                            headers={**r_hdr, "Idempotency-Key": f"{tag}-v{vu_idx}-k{k}"},
                        )
                        dt = (time.perf_counter() - t0) * 1000.0
                        if resp.status_code == 201:
                            body = resp.json()
                            tm = body["timing_ms"]
                            with lock:
                                created_ids.add(body["id"])
                                write_e2e.append(dt)
                                write_server.append(tm["server_http_ms"])
                                write_receipt.append(tm["time_to_receipt_ms"])
                                write_routing.append(tm["time_to_routing_ms"])
                        else:
                            with lock:
                                write_errors += 1
                    else:
                        ep = "/incidents?page=1&page_size=20" if (k % 2 == 0) else "/apartments?page=1&page_size=20"
                        resp = client.get(f"{base_url}{ep}", headers=m_hdr)
                        dt = (time.perf_counter() - t0) * 1000.0
                        if resp.status_code == 200:
                            with lock:
                                read_e2e.append(dt)
                        else:
                            with lock:
                                read_errors += 1
                except Exception:
                    with lock:
                        if is_write:
                            write_errors += 1
                        else:
                            read_errors += 1

    t_wall0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=vus) as ex:
        futs = [ex.submit(_worker, idx, per_vu + (1 if idx < rem else 0)) for idx in range(vus)]
        for f in futs:
            f.result()
    wall_s = time.perf_counter() - t_wall0
    stop_evt.set()
    mon.join(timeout=2)

    total_err = read_errors + write_errors
    total_ok = len(read_e2e) + len(write_e2e)
    return {
        "vus": vus,
        "workload": "70% read (GET /incidents, /apartments) + 30% write (POST /incidents)",
        "n_requests": total_reqs,
        "completed_ok": total_ok,
        "unique_incidents_created": len(created_ids),
        "read_errors": read_errors,
        "write_errors": write_errors,
        "total_error_rate": round(total_err / max(total_reqs, 1), 5),
        "wall_seconds": round(wall_s, 3),
        "throughput_req_per_sec": round(total_ok / max(wall_s, 1e-6), 2),
        "read_client_e2e_ms": _stats(read_e2e),
        "write_client_e2e_ms": _stats(write_e2e),
        "write_server_http_ms": _stats(write_server),
        "write_time_to_receipt_ms": _stats(write_receipt),
        "write_time_to_routing_ms": _stats(write_routing),
        "resources": res_tel,
    }


def main():
    val_rows = [json.loads(l) for l in VAL_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    texts = [r["text"] for r in val_rows[:120]]
    tmp_dir = Path(tempfile.mkdtemp(prefix="rms_nfr_bench_"))

    result = {
        "benchmark_version": "nfr-perf-v2",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count_logical": psutil.cpu_count(logical=True),
            "ram_total_gb": round(psutil.virtual_memory().total / (1024 ** 3), 2),
            "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU",
            "database": "SQLite 3 WAL (isolated temporary benchmark DB)",
        },
        "gpu_fp16": {},
        "cpu_fp32_fallback": {},
        "image_upload_ms": {},
    }

    # --- 1. GPU FP16 Benchmark ---
    gpu_db = tmp_dir / "bench_gpu.db"
    proc_gpu, url_gpu, health_gpu, boot_gpu_ms = _start_server(8021, gpu_db, "cuda")
    try:
        with httpx.Client(timeout=30.0) as client:
            res_tok = client.post(f"{url_gpu}/auth/login", json={"username": "resident_a1", "password": "Resident@123"}).json()["access_token"]
            mgr_tok = client.post(f"{url_gpu}/auth/login", json={"username": "manager_a", "password": "Manager@123"}).json()["access_token"]

            # Cold 1st request
            t0 = time.perf_counter()
            r_cold = client.post(
                f"{url_gpu}/incidents",
                json={"description": texts[0]},
                headers={"Authorization": f"Bearer {res_tok}", "Idempotency-Key": "gpu-cold-0"},
            )
            cold_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            cold_inc_id = r_cold.json()["id"]
            cold_timing = r_cold.json()["timing_ms"]

            # Warm-up (10 discarded)
            for w in range(10):
                client.post(
                    f"{url_gpu}/incidents",
                    json={"description": texts[(w + 1) % len(texts)]},
                    headers={"Authorization": f"Bearer {res_tok}", "Idempotency-Key": f"gpu-warmup-{w}"},
                )

            # Image upload latency (100 KB and ~1 MB valid PNG, 10 trials each)
            png_100k = _make_png(220, 160)
            png_1m = _make_png(700, 500)
            up_100k, up_1m = [], []
            for idx in range(10):
                t_u = time.perf_counter()
                ru = client.post(
                    f"{url_gpu}/incidents/{cold_inc_id}/attachments",
                    files={"file": (f"small_{idx}.png", png_100k, "image/png")},
                    data={"attachment_kind": "resident_evidence"},
                    headers={"Authorization": f"Bearer {res_tok}"},
                )
                assert ru.status_code == 201
                up_100k.append((time.perf_counter() - t_u) * 1000.0)
            for idx in range(5):
                t_u = time.perf_counter()
                ru = client.post(
                    f"{url_gpu}/incidents/{cold_inc_id}/attachments",
                    files={"file": (f"large_{idx}.png", png_1m, "image/png")},
                    data={"attachment_kind": "resident_evidence"},
                    headers={"Authorization": f"Bearer {res_tok}"},
                )
                assert ru.status_code == 201
                up_1m.append((time.perf_counter() - t_u) * 1000.0)
            result["image_upload_ms"] = {
                "small_png_bytes": len(png_100k),
                "small_png_latency": _stats(up_100k),
                "large_png_bytes": len(png_1m),
                "large_png_latency": _stats(up_1m),
            }

        print("[GPU] Running 1 VU x 300 warm writes...")
        vu1 = _run_write_only(url_gpu, res_tok, texts, 300, "gpu-vu1", proc_gpu.pid)
        print(f"  1 VU: p50={vu1['client_e2e_http_ms']['p50_ms']}ms p95={vu1['client_e2e_http_ms']['p95_ms']}ms tput={vu1['throughput_req_per_sec']} rps err={vu1['error_rate']}")

        print("[GPU] Running 5 VUs x 300 warm mixed...")
        vu5 = _run_mixed_concurrent(url_gpu, res_tok, mgr_tok, texts, 5, 300, "gpu-vu5", proc_gpu.pid)
        print(f"  5 VUs: read_p95={vu5['read_client_e2e_ms']['p95_ms']}ms write_p95={vu5['write_client_e2e_ms']['p95_ms']}ms tput={vu5['throughput_req_per_sec']} rps err={vu5['total_error_rate']}")

        print("[GPU] Running 10 VUs x 300 warm mixed...")
        vu10 = _run_mixed_concurrent(url_gpu, res_tok, mgr_tok, texts, 10, 300, "gpu-vu10", proc_gpu.pid)
        print(f"  10 VUs: read_p95={vu10['read_client_e2e_ms']['p95_ms']}ms receipt_p95={vu10['write_time_to_receipt_ms']['p95_ms']}ms write_p95={vu10['write_client_e2e_ms']['p95_ms']}ms tput={vu10['throughput_req_per_sec']} rps err={vu10['total_error_rate']}")

        print("[GPU] Running 20 VUs x 300 warm mixed...")
        vu20 = _run_mixed_concurrent(url_gpu, res_tok, mgr_tok, texts, 20, 300, "gpu-vu20", proc_gpu.pid)
        print(f"  20 VUs: read_p95={vu20['read_client_e2e_ms']['p95_ms']}ms write_p95={vu20['write_client_e2e_ms']['p95_ms']}ms tput={vu20['throughput_req_per_sec']} rps err={vu20['total_error_rate']}")

        result["gpu_fp16"] = {
            "device_reported": health_gpu["ai_engine"].get("device", "cuda_fp16"),
            "cold_boot_ms": boot_gpu_ms,
            "cold_first_request_client_e2e_ms": cold_ms,
            "cold_first_request_breakdown_ms": cold_timing,
            "vu_1_write_300": vu1,
            "vu_5_mixed_300": vu5,
            "vu_10_mixed_300": vu10,
            "vu_20_mixed_300": vu20,
        }
    finally:
        proc_gpu.terminate()
        try:
            proc_gpu.wait(timeout=5)
        except Exception:
            proc_gpu.kill()

    # --- 2. CPU FP32 Fallback Benchmark (NFR-PERF-06) ---
    cpu_db = tmp_dir / "bench_cpu.db"
    proc_cpu, url_cpu, health_cpu, boot_cpu_ms = _start_server(8022, cpu_db, "cpu")
    try:
        with httpx.Client(timeout=60.0) as client:
            res_tok = client.post(f"{url_cpu}/auth/login", json={"username": "resident_a1", "password": "Resident@123"}).json()["access_token"]
            t0 = time.perf_counter()
            r_cold = client.post(
                f"{url_cpu}/incidents",
                json={"description": texts[0]},
                headers={"Authorization": f"Bearer {res_tok}", "Idempotency-Key": "cpu-cold-0"},
            )
            cold_cpu_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            cold_cpu_tm = r_cold.json()["timing_ms"]
            for w in range(5):
                client.post(
                    f"{url_cpu}/incidents",
                    json={"description": texts[(w + 1) % len(texts)]},
                    headers={"Authorization": f"Bearer {res_tok}", "Idempotency-Key": f"cpu-warmup-{w}"},
                )
        print("[CPU] Running 1 VU x 60 warm writes...")
        cpu_vu1 = _run_write_only(url_cpu, res_tok, texts, 60, "cpu-vu1", proc_cpu.pid)
        print(f"  CPU 1 VU: p50={cpu_vu1['client_e2e_http_ms']['p50_ms']}ms p95={cpu_vu1['client_e2e_http_ms']['p95_ms']}ms model_p50={cpu_vu1['model_inference_ms']['p50_ms']}ms tput={cpu_vu1['throughput_req_per_sec']} rps")
        result["cpu_fp32_fallback"] = {
            "device_reported": health_cpu["ai_engine"].get("device", "cpu_fp32"),
            "cold_boot_ms": boot_cpu_ms,
            "cold_first_request_client_e2e_ms": cold_cpu_ms,
            "cold_first_request_breakdown_ms": cold_cpu_tm,
            "vu_1_write_60": cpu_vu1,
        }
    finally:
        proc_cpu.terminate()
        try:
            proc_cpu.wait(timeout=5)
        except Exception:
            proc_cpu.kill()

    OUT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Saved NFR performance benchmark ->", OUT_PATH)


if __name__ == "__main__":
    main()
