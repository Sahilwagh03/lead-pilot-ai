"""Load-test script to simulate 1,000–10,000 signed WhatsApp webhook bursts.

Usage:
    python scripts/load_test_webhooks.py --url http://localhost:8000/webhooks/whatsapp --count 1000 --concurrency 50
"""

import argparse
import asyncio
import hashlib
import hmac
import json
import statistics
import time
import uuid

import httpx


def _build_signed_payload(idx: int, app_secret: str) -> tuple[bytes, str]:
    phone = f"9198{idx % 100000000:08d}"
    body_dict = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "mock_waba_id",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15550000000",
                                "phone_number_id": "mock_phone_number_id",
                            },
                            "contacts": [{"profile": {"name": f"Load Lead {idx}"}, "wa_id": phone}],
                            "messages": [
                                {
                                    "from": phone,
                                    "id": f"wamid.load.{uuid.uuid4().hex}",
                                    "timestamp": str(int(time.time())),
                                    "text": {"body": "Hi, I want pricing details please"},
                                    "type": "text",
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    raw = json.dumps(body_dict).encode("utf-8")
    digest = hmac.new(app_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return raw, f"sha256={digest}"


async def run_load_test(url: str, count: int, concurrency: int, app_secret: str) -> None:
    sem = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    errors = 0

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(15.0),
        limits=httpx.Limits(max_connections=concurrency + 10, max_keepalive_connections=concurrency),
    ) as client:

        async def _send_one(idx: int) -> None:
            nonlocal errors
            raw, sig = _build_signed_payload(idx, app_secret)
            async with sem:
                t0 = time.perf_counter()
                try:
                    res = await client.post(
                        url,
                        content=raw,
                        headers={
                            "Content-Type": "application/json",
                            "X-Hub-Signature-256": sig,
                        },
                    )
                    if res.status_code != 200:
                        errors += 1
                except Exception:
                    errors += 1
                finally:
                    latencies.append((time.perf_counter() - t0) * 1000.0)

        started = time.perf_counter()
        await asyncio.gather(*(_send_one(i) for i in range(count)))
        total_sec = time.perf_counter() - started

    latencies.sort()
    p50 = statistics.median(latencies) if latencies else 0.0
    p95 = latencies[int(len(latencies) * 0.95)] if latencies else 0.0
    p99 = latencies[int(len(latencies) * 0.99)] if latencies else 0.0

    print(f"Sent {count} webhooks (concurrency={concurrency}) in {total_sec:.2f}s")
    print(f"Throughput: {count / max(total_sec, 0.001):.1f} req/s | Errors: {errors}")
    print(f"Latency ms -> p50: {p50:.1f} | p95: {p95:.1f} | p99: {p99:.1f} | max: {max(latencies, default=0.0):.1f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Webhook burst load tester")
    parser.add_argument("--url", default="http://localhost:8000/webhooks/whatsapp")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=50)
    parser.add_argument("--app-secret", default="mock_meta_app_secret")
    args = parser.parse_args()
    asyncio.run(run_load_test(args.url, args.count, args.concurrency, args.app_secret))


if __name__ == "__main__":
    main()
