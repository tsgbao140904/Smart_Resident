"""30-Minute Live HTTP Soak Test & Stability Verification (NFR-PERF-05).

Boots a real live Uvicorn TCP server on an isolated temporary SQLite WAL database
with frozen PhoBERT GPU FP16 + VnCoreNLP 1.2, runs a continuous mixed read/write
workload (70% read / 30% write) for 1,800 seconds (30 minutes), and collects
real CPU% (interval=1.0s), RSS RAM, GPU VRAM (via nvidia-smi), latency percentiles
(P50/P95/P99/Mean/Std/Min/Max), throughput, error rate, and 5-minute window drift.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import httpx
import psutil

BACKEND_DIR = Path(__file__).resolve().parent
DATA_OUT = BACKEND_DIR / "data" / "soak_test_30min_report.json"

SAMPLE_COMPLAINTS = [
    "Đèn hành lang tầng 5 tòa A bị hỏng hoàn toàn từ tối qua, tối rất nguy hiểm.",
    "Ống nước dưới bồn rửa phòng bếp căn hộ A-0501 bị rò rỉ nước chảy ra sàn.",
    "Thang máy số 2 tòa A phát ra tiếng kêu lạ và hay bị kẹt cửa ở tầng 8.",
    "Hành lang tầng 5 có mùi rác hôi nồng nặc, túi rác bị rách chảy nước ra sàn.",
    "Căn hộ vừa bị mất điện ổ cắm phòng khách vừa bị tắc thoát sàn nhà tắm.",
    "Khẩn cấp! Tủ điện hành lang tầng 5 có mùi khét và bốc khói nhẹ!",
    "Nhờ ban quản lý kiểm tra giúp khu vực nhà mình sớm với ạ.",
]


def _pct(vals: List[float], p: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(s[int(k)], 2)
    return round(s[f] + (s[c] - s[f]) * (k - f), 2)


def _stats(vals: List[float]) -> Dict[str, Any]:
    if not vals:
        return {"n": 0, "p50": None, "p95": None, "p99": None, "mean": None, "std": None, "min": None, "max": None}
    return {
        "n": len(vals),
        "p50": _pct(vals, 50),
        "p95": _pct(vals, 95),
        "p99": _pct(vals, 99),
        "mean": round(statistics.mean(vals), 2),
        "std": round(statistics.stdev(vals), 2) if len(vals) > 1 else 0.0,
        "min": round(min(vals), 2),
        "max": round(max(vals), 2),
    }


def _query_gpu_vram_mb(target_pids: set[int] | None = None) -> float | None:
    try:
        if target_pids:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                text=True,
                timeout=5,
            ).strip()
            total = 0.0
            found = False
            for line in out.splitlines():
                parts = [p.strip() for p in line.split(",")]
                if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) in target_pids:
                    total += float(parts[1])
                    found = True
            if found:
                return round(total, 2)
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
            timeout=5,
        ).strip()
        first = out.splitlines()[0].strip()
        return float(first)
    except Exception:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 30-minute Live HTTP Soak Test (NFR-PERF-05).")
    parser.add_argument("--duration-sec", type=int, default=1800, help="Total soak duration in seconds (default: 1800 = 30 min)")
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--interval-sec", type=float, default=0.35, help="Target spacing between requests (~2.8 req/s)")
    parser.add_argument("--out", type=Path, default=DATA_OUT)
    args = parser.parse_args()

    tmp_dir = Path(tempfile.mkdtemp(prefix="rms_soak_30m_"))
    db_file = tmp_dir / "soak_30m.db"
    upload_dir = tmp_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    env["UPLOAD_DIR"] = str(upload_dir)
    env["RATE_LIMIT_ENABLED"] = "false"
    env["AI_DEVICE"] = "auto"

    base_url = f"http://127.0.0.1:{args.port}"
    server_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(args.port),
        "--log-level",
        "warning",
    ]
    proc = subprocess.Popen(server_cmd, cwd=str(BACKEND_DIR), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    stop_event = threading.Event()
    telemetry: List[Dict[str, Any]] = []
    start_ts = time.perf_counter()

    try:
        # Wait for server startup
        ready = False
        boot_t0 = time.perf_counter()
        with httpx.Client(timeout=15.0) as client:
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError(f"Uvicorn exited early with code {proc.returncode}")
                try:
                    r = client.get(f"{base_url}/api/health")
                    if r.status_code == 200 and r.json().get("ai_engine", {}).get("ready"):
                        ready = True
                        break
                except Exception:
                    pass
                time.sleep(0.5)
        if not ready:
            raise RuntimeError("Server did not become ready within 60s.")
        boot_ms = round((time.perf_counter() - boot_t0) * 1000.0, 2)

        ps_proc = psutil.Process(proc.pid)
        n_cpus = max(1, psutil.cpu_count(logical=True) or 1)

        def _monitor_loop():
            while not stop_event.is_set():
                try:
                    tree = [ps_proc] + [c for c in ps_proc.children(recursive=True) if c.is_running()]
                    t0_wall = time.perf_counter()
                    ct0 = {}
                    for p_item in tree:
                        try:
                            ct = p_item.cpu_times()
                            ct0[p_item.pid] = ct.user + ct.system
                        except Exception:
                            pass
                    time.sleep(1.0)
                    dt_wall = max(0.1, time.perf_counter() - t0_wall)
                    tree_now = [ps_proc] + [c for c in ps_proc.children(recursive=True) if c.is_running()]
                    cpu_delta = 0.0
                    rss_bytes = 0
                    pids = set()
                    for p_item in tree_now:
                        try:
                            pids.add(p_item.pid)
                            rss_bytes += p_item.memory_info().rss
                            if p_item.pid in ct0:
                                ct = p_item.cpu_times()
                                cpu_delta += max(0.0, (ct.user + ct.system) - ct0[p_item.pid])
                        except Exception:
                            pass
                    server_cpu_pct = (cpu_delta / (dt_wall * n_cpus)) * 100.0
                    sys_cpu = psutil.cpu_percent(interval=None)
                    vram = _query_gpu_vram_mb(pids)
                    telemetry.append(
                        {
                            "elapsed_sec": round(time.perf_counter() - start_ts, 1),
                            "server_cpu_pct": round(server_cpu_pct, 2),
                            "system_cpu_pct": round(sys_cpu, 2),
                            "server_rss_mb": round(rss_bytes / (1024 * 1024), 2),
                            "gpu_vram_used_mb": vram,
                        }
                    )
                except Exception:
                    break
                # Wait remaining ~14s (15s cadence)
                for _ in range(14):
                    if stop_event.is_set():
                        break
                    time.sleep(1.0)

        with httpx.Client(timeout=30.0) as client:
            res_auth = client.post(f"{base_url}/api/auth/login", json={"username": "resident_a1", "password": "Resident@123"}).json()
            mgr_auth = client.post(f"{base_url}/api/auth/login", json={"username": "manager_a", "password": "Manager@123"}).json()
            adm_tok = client.post(f"{base_url}/api/auth/login", json={"username": "admin", "password": "Admin@123"}).json()["access_token"]
            res_tok, res_ref = res_auth["access_token"], res_auth["refresh_token"]
            mgr_tok, mgr_ref = mgr_auth["access_token"], mgr_auth["refresh_token"]
            last_refresh_ts = time.perf_counter()
            refresh_rotations = 0
            diag = client.get(f"{base_url}/api/diagnostics/ai", headers={"Authorization": f"Bearer {adm_tok}"}).json()

            # Warmup 5 requests
            for idx in range(5):
                client.post(
                    f"{base_url}/api/incidents",
                    headers={"Authorization": f"Bearer {res_tok}"},
                    json={"description": SAMPLE_COMPLAINTS[idx % len(SAMPLE_COMPLAINTS)]},
                )

            start_ts = time.perf_counter()
            started_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            mon_thread = threading.Thread(target=_monitor_loop, daemon=True)
            mon_thread.start()

            read_lat: List[float] = []
            write_lat: List[float] = []
            receipt_lat: List[float] = []
            errors: List[Dict[str, Any]] = []
            windows: Dict[int, Dict[str, Any]] = {}

            req_idx = 0
            while (time.perf_counter() - start_ts) < args.duration_sec:
                if proc.poll() is not None:
                    errors.append({"req_idx": req_idx, "error": f"Server crashed with code {proc.returncode}"})
                    break
                # Rotate JWT refresh tokens every 20 minutes (before 30-min access token expiry!)
                if (time.perf_counter() - last_refresh_ts) >= 1200.0:
                    r_ref1 = client.post(f"{base_url}/api/auth/refresh", json={"refresh_token": res_ref})
                    r_ref2 = client.post(f"{base_url}/api/auth/refresh", json={"refresh_token": mgr_ref})
                    if r_ref1.status_code == 200 and r_ref2.status_code == 200:
                        d1, d2 = r_ref1.json(), r_ref2.json()
                        res_tok, res_ref = d1["access_token"], d1["refresh_token"]
                        mgr_tok, mgr_ref = d2["access_token"], d2["refresh_token"]
                        refresh_rotations += 1
                    last_refresh_ts = time.perf_counter()
                elapsed = time.perf_counter() - start_ts
                win_idx = min(int(elapsed // 300), max(0, (args.duration_sec - 1) // 300))
                w_bucket = windows.setdefault(win_idx, {"read_ms": [], "write_ms": [], "errors": 0, "total": 0})

                # 70% Read / 30% Write pattern (3 writes out of every 10 requests)
                is_write = (req_idx % 10) in (2, 6, 9)
                t0 = time.perf_counter()
                try:
                    if is_write:
                        txt = SAMPLE_COMPLAINTS[req_idx % len(SAMPLE_COMPLAINTS)]
                        resp = client.post(
                            f"{base_url}/api/incidents",
                            headers={"Authorization": f"Bearer {res_tok}", "Idempotency-Key": f"soak-{req_idx}"},
                            json={"description": f"{txt} (mã kiểm tra ổn định #{req_idx})"},
                        )
                        dt_ms = (time.perf_counter() - t0) * 1000.0
                        if resp.status_code != 201:
                            w_bucket["errors"] += 1
                            errors.append({"req_idx": req_idx, "type": "write", "status": resp.status_code, "body": resp.text[:200]})
                        else:
                            write_lat.append(dt_ms)
                            w_bucket["write_ms"].append(dt_ms)
                            rcpt = (resp.json().get("timing_ms") or {}).get("time_to_receipt_ms")
                            if isinstance(rcpt, (int, float)):
                                receipt_lat.append(float(rcpt))
                    else:
                        ep = [
                            ("/api/incidents?page=1&page_size=20", mgr_tok),
                            ("/api/apartments?page=1&page_size=20", mgr_tok),
                            ("/api/analytics/dashboard", mgr_tok),
                            ("/api/health", None),
                        ][req_idx % 4]
                        hdrs = {"Authorization": f"Bearer {ep[1]}"} if ep[1] else {}
                        resp = client.get(f"{base_url}{ep[0]}", headers=hdrs)
                        dt_ms = (time.perf_counter() - t0) * 1000.0
                        if resp.status_code != 200:
                            w_bucket["errors"] += 1
                            errors.append({"req_idx": req_idx, "type": "read", "status": resp.status_code, "endpoint": ep[0]})
                        else:
                            read_lat.append(dt_ms)
                            w_bucket["read_ms"].append(dt_ms)
                except Exception as exc:
                    w_bucket["errors"] += 1
                    errors.append({"req_idx": req_idx, "type": "write" if is_write else "read", "error": str(exc)})

                w_bucket["total"] += 1
                req_idx += 1

                # Maintain steady pace
                next_due = req_idx * args.interval_sec
                sleep_s = next_due - (time.perf_counter() - start_ts)
                if sleep_s > 0.01:
                    time.sleep(min(sleep_s, 1.0))

            total_elapsed = round(time.perf_counter() - start_ts, 2)
            stop_event.set()
            mon_thread.join(timeout=5.0)

            # Final health & DB count verification (fresh login so never hits token expiry)
            final_health = client.get(f"{base_url}/api/health").json()
            final_mgr = client.post(f"{base_url}/api/auth/login", json={"username": "manager_a", "password": "Manager@123"}).json().get("access_token", mgr_tok)
            final_dash_resp = client.get(f"{base_url}/api/analytics/dashboard", headers={"Authorization": f"Bearer {final_mgr}"})
            final_dash = final_dash_resp.json() if final_dash_resp.status_code == 200 else {}

        rss_vals = [t["server_rss_mb"] for t in telemetry if t.get("server_rss_mb") is not None]
        cpu_vals = [t["server_cpu_pct"] for t in telemetry if t.get("server_cpu_pct") is not None]
        vram_vals = [t["gpu_vram_used_mb"] for t in telemetry if t.get("gpu_vram_used_mb") is not None]

        window_summaries = []
        for w_idx in sorted(windows.keys()):
            wb = windows[w_idx]
            window_summaries.append(
                {
                    "window_index": w_idx + 1,
                    "minute_range": f"{w_idx * 5}-{(w_idx + 1) * 5} min",
                    "total_requests": wb["total"],
                    "errors": wb["errors"],
                    "read_p95_ms": _pct(wb["read_ms"], 95),
                    "write_p95_ms": _pct(wb["write_ms"], 95),
                }
            )

        report = {
            "timestamp_started_utc": started_utc,
            "timestamp_finished_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "target_duration_sec": args.duration_sec,
            "actual_duration_sec": total_elapsed,
            "boot_ms": boot_ms,
            "ai_diagnostics": diag.get("ai_engine"),
            "workload": {
                "mix": "70% read / 30% write",
                "total_requests": req_idx,
                "read_requests": len(read_lat),
                "write_requests": len(write_lat),
                "jwt_refresh_rotations": refresh_rotations,
                "error_count": len(errors),
                "error_rate": round(len(errors) / max(1, req_idx), 6),
                "avg_throughput_req_s": round(req_idx / max(0.1, total_elapsed), 2),
                "oom_or_crash": proc.poll() is not None,
            },
            "latency_ms": {
                "read_e2e": _stats(read_lat),
                "write_ai_e2e": _stats(write_lat),
                "time_to_receipt": _stats(receipt_lat),
            },
            "resources": {
                "n_telemetry_samples": len(telemetry),
                "server_cpu_pct": _stats(cpu_vals),
                "server_rss_mb": {
                    **_stats(rss_vals),
                    "start_mb": rss_vals[0] if rss_vals else None,
                    "end_mb": rss_vals[-1] if rss_vals else None,
                    "drift_mb": round(rss_vals[-1] - rss_vals[0], 2) if len(rss_vals) >= 2 else 0.0,
                },
                "gpu_vram_used_mb": {
                    **_stats(vram_vals),
                    "start_mb": vram_vals[0] if vram_vals else None,
                    "end_mb": vram_vals[-1] if vram_vals else None,
                    "drift_mb": round(vram_vals[-1] - vram_vals[0], 2) if len(vram_vals) >= 2 else 0.0,
                },
            },
            "five_minute_windows": window_summaries,
            "final_health": final_health,
            "final_db_total_incidents": (final_dash.get("kpi") or {}).get("total_incidents"),
            "errors_sample": errors[:10],
        }

        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            json.dumps(
                {
                    "status": "SOAK_COMPLETE",
                    "duration_sec": total_elapsed,
                    "total_requests": req_idx,
                    "errors": len(errors),
                    "read_p95_ms": report["latency_ms"]["read_e2e"]["p95"],
                    "write_p95_ms": report["latency_ms"]["write_ai_e2e"]["p95"],
                    "cpu_mean_pct": report["resources"]["server_cpu_pct"]["mean"],
                    "rss_drift_mb": report["resources"]["server_rss_mb"]["drift_mb"],
                    "vram_drift_mb": report["resources"]["gpu_vram_used_mb"]["drift_mb"],
                },
                ensure_ascii=False,
            )
        )
    finally:
        stop_event.set()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
        try:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception:
            pass


if __name__ == "__main__":
    main()
