"""Control routes of the desktop app (clodia-platform#749, ADR 0001 §3).

The Tauri app supervises this process. Before an intentional restart it waits
for the turns in flight to finish, and after the machine sleeps it asks for
the wake-up work. Only the app knows `CLODIA_APP_SECRET`: it generates 32
random bytes at every launch and hands them to this process alone. Without
the header, or with a wrong one, these routes answer 404, as if they did not
exist. They are listed in `caller_auth.PUBLIC` because the secret is their
authentication.
"""
from __future__ import annotations

import hmac
import logging
import os

from fastapi import APIRouter, HTTPException, Request

from ..core.models import ClodiaStatus

LOG = logging.getLogger("clodia.app_control")
router = APIRouter()

HEADER = "X-Clodia-App-Secret"
_BUSY = (ClodiaStatus.THINKING, ClodiaStatus.CANCELLING)


def _check(request: Request) -> None:
    expected = os.environ.get("CLODIA_APP_SECRET", "")
    given = request.headers.get(HEADER, "")
    # No secret configured (container, tests) = the routes do not exist.
    if not expected or not hmac.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(status_code=404, detail="Not Found")


def turns_in_flight() -> int:
    from ..sdk_runtime.session import manager
    return sum(1 for s in manager.list() if getattr(s, "status", None) in _BUSY)


@router.get("/app/inflight")
async def inflight(request: Request) -> dict:
    _check(request)
    return {"turns_in_flight": turns_in_flight()}


@router.post("/app/wake")
async def wake(request: Request) -> dict:
    """The machine woke up: renew the spawns' leases (#771) and enter the
    scheduler's catch-up mode (#711) at once, without waiting for the next
    tick to notice the clock jump."""
    _check(request)
    done = []
    from ..sdk_runtime.session import manager
    renew = getattr(manager, "renew_all_spawn_leases", None)   # #771
    if renew is not None:
        try:
            await renew()
            done.append("leases")
        except Exception as e:  # noqa: BLE001 — a failed renewal must not hide the catch-up
            LOG.error("wake: lease renewal failed: %s", e)
    try:
        from ..scheduler import scheduler as sched
        sched._wake_detector().enter()
        done.append("catch_up")
    except Exception as e:  # noqa: BLE001
        LOG.error("wake: scheduler catch-up not started: %s", e)
    LOG.info("wake from the app: %s", ", ".join(done) or "nothing to do")
    return {"ok": True, "done": done}
