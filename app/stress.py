"""Stress test from the console's Try it tab: N lookups at once, through the
same path as an app's call (the cache, the quota, Apple), with the results.

Two kinds:

  * same trip: every call asks for the same route. The first goes to Apple,
    the rest come from the cache: this measures the service itself and costs
    one Apple call.
  * a different trip each call: the destination moves about 220 m per call, so
    no two share a cache entry and every call asks Apple. This measures Apple
    and the network, and costs one Apple call each (within the daily limit;
    the minute limit can be set aside for the test).

One test runs at a time, in the background; the console polls its progress.
Every call goes into the request log (endpoint "stress-test"), so the day's
Apple count stays right.
"""
from __future__ import annotations

import asyncio
import secrets
import time

from . import service

MAX_CALLS = 500
MAX_AT_ONCE = 50
SPREAD_DEG = 0.002  # ~220 m between destinations: past the cache's ~100 m rounding

_job: dict | None = None
_task: asyncio.Task | None = None


class Busy(Exception):
    pass


def _pct(values: list[int], p: float) -> int | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))]


def _trip(base: dict, i: int, vary: bool) -> dict:
    if not vary or i == 0:
        return base
    lat, lng = base["to"]["lat"], base["to"]["lng"]
    lat = max(-89.9, min(89.9, lat + SPREAD_DEG * i))
    text, point = service._point(f"{lat:.6f},{lng}")
    return dict(base, to=point, to_text=text)


def summary(job: dict) -> dict:
    res = job["results"]
    ok_ms = [r["ms"] for r in res if r["status"] == 200]
    all_ms = [r["ms"] for r in res]
    by_status: dict[str, int] = {}
    by_source: dict[str, int] = {}
    errors: dict[str, int] = {}
    for r in res:
        by_status[str(r["status"])] = by_status.get(str(r["status"]), 0) + 1
        by_source[r["source"] or "not answered"] = by_source.get(r["source"] or "not answered", 0) + 1
        if r["error"]:
            errors[r["error"][:160]] = errors.get(r["error"][:160], 0) + 1
    took = (job["finished"] or time.monotonic()) - job["started"]
    return {
        "id": job["id"], "state": job["state"], "kind": job["kind"], "calls": job["calls"],
        "at_once": job["at_once"], "done": len(res), "ok": by_status.get("200", 0),
        "failed": len(res) - by_status.get("200", 0), "by_status": by_status, "by_source": by_source,
        "apple_calls": sum(r["apple"] for r in res),
        "ms": {"min": min(all_ms) if all_ms else None, "p50": _pct(ok_ms, .5), "p90": _pct(ok_ms, .9),
               "p99": _pct(ok_ms, .99), "max": max(all_ms) if all_ms else None},
        "seconds": round(took, 2), "per_second": round(len(res) / took, 2) if took > 0 else None,
        "errors": [{"error": e, "count": n} for e, n in sorted(errors.items(), key=lambda x: -x[1])][:10],
        "by": job["by"], "from": job["from"], "to": job["to"], "skip_minute_limit": job["skip_minute_limit"],
    }


async def _run(job: dict, base: dict) -> None:
    from .routers.api import _log
    gate = asyncio.Semaphore(job["at_once"])
    vary = job["kind"] == "vary"

    async def one(i: int) -> None:
        async with gate:
            if job["state"] == "stopping":
                return
            trip = _trip(base, i, vary)
            started = time.monotonic()
            out = await service.search(trip, skip_minute_limit=job["skip_minute_limit"])
            ms = int((time.monotonic() - started) * 1000)
            job["results"].append({"status": out.status, "source": out.source, "apple": out.apple_calls, "ms": ms,
                                   "error": out.error if out.status != 200 else None})
            _log(None, "stress-test", out.status, started, out.source, out.apple_calls, out.error)

    try:
        await asyncio.gather(*(one(i) for i in range(job["calls"])))
        job["state"] = "stopped" if job["state"] == "stopping" else "done"
    except Exception as e:  # noqa: BLE001
        job["state"], job["error"] = "failed", str(e)[:300]
    finally:
        job["finished"] = time.monotonic()


def start(base: dict, calls: int, at_once: int, kind: str, skip_minute_limit: bool, by: str) -> dict:
    global _job, _task
    if _job and _job["state"] in ("running", "stopping"):
        raise Busy("a stress test is already running")
    if kind == "vary" and base["to"]["lat"] is None:
        raise ValueError("'A different trip each call' needs To as lat,lng (it moves the destination each call)")
    if kind == "same":
        service._cache.pop(service.cache_key(base), None)  # the first call asks Apple, as a new trip would
    _job = {"id": "st_" + secrets.token_hex(4), "state": "running", "kind": kind,
            "calls": max(1, min(MAX_CALLS, int(calls))), "at_once": max(1, min(MAX_AT_ONCE, int(at_once))),
            "skip_minute_limit": bool(skip_minute_limit), "results": [], "started": time.monotonic(),
            "finished": None, "by": by, "from": base["from_text"], "to": base["to_text"]}
    _task = asyncio.get_running_loop().create_task(_run(_job, base))
    return summary(_job)


def current() -> dict | None:
    return summary(_job) if _job else None


def stop() -> dict | None:
    if _job and _job["state"] == "running":
        _job["state"] = "stopping"
    return current()
