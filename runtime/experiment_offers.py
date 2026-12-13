"""A foreground controller offers one specific pair to the local library. No credential storage."""
from dataclasses import dataclass
import re
import time

from experiment_judge import version
from experiment_plan import require
from experiment_responses import ENDPOINT, inspect_packets
from experiment_store import controller_present, database
from worker import digest, encoded

PAIR = [
    "3c08fc4e7c884d38d9c543ba96fe68396a1d9960c313d1448c4b5159c95f02a0",
    "f7788d4a404345c30fbca86e9e3355591fdeff0861e67d03ce9cc8e0c9680cbc",
]
KEY_REF = "OPENAI_API_KEY"
LIMIT_USD = "0.10"
PER_REQUEST_NANO = 50_000_000
ARMED = "armed"
CHANGED = "Reservation changed. Review the OpenAI pair again."


@dataclass(frozen=True)
class Route:
    backend: str
    provenance: str
    reservation: int
    limit: str
    calls: int


ROUTES = {
    "live": Route("openai-responses", "OpenAI · Luna High", PER_REQUEST_NANO, LIMIT_USD, 2),
    "intercepted": Route("intercepted", "Intercepted · No API", 0, "0.00", 0),
}


def route(mode):
    require(mode in ROUTES, CHANGED)
    return ROUTES[mode]


def reviewed_packets(manifest, cases):
    packets = inspect_packets(manifest, cases)
    require([p["body_sha256"] for p in packets] == PAIR and manifest["case_ids"] == ["2024-06-12"]
            and all(p["method"] == "POST" and p["url"] == ENDPOINT for p in packets)
            and manifest["spec"]["compute"]["max_parallel"] == 1 and manifest["spec"]["limits"]["max_jobs"] == 2
            and manifest["inference"]["max_openai_usd"] == LIMIT_USD
            and manifest["inference"]["bound_nano_usd"] <= PER_REQUEST_NANO,
            "Only the reviewed June pair and its exact limit can be armed")
    return packets


def arm(db, home, run, reservation, manifest, mode, expires):
    require(re.fullmatch("[a-f0-9]{32}", reservation), "Use a unique reservation ID")
    route(mode)
    token = digest(reservation.encode())
    with db:
        db.execute("BEGIN IMMEDIATE")
        require(not db.execute("SELECT 1 FROM experiment_offers WHERE reservation=?", (token,)).fetchone(),
                "Reservation already used")
        # The owner locks its unique ID before inserting the offer. A killed process
        # leaves that file unlocked. Never transfer approval or recycle its reservation.
        prior = db.execute("SELECT id,expires FROM experiment_offers WHERE plan=? AND phase=?",
                           (manifest["digest"], ARMED)).fetchall()
        for row in prior:
            old = row["id"]
            require(re.fullmatch("[a-f0-9]{32}", old), CHANGED)
            lock = home / f"experiment-{old}.lock"
            if lock.is_file() and not lock.is_symlink():
                require(not controller_present(home, old), "An active controller is waiting")
            else:
                require(row["expires"] <= time.time(), "Cannot verify the previous controller. Wait for expiry.")
                continue  # An expired offer cannot be claimed. Leave its ambiguous record untouched.
            db.execute("UPDATE experiment_offers SET phase='abandoned' WHERE id=? AND phase=?", (old, ARMED))
        db.execute("INSERT INTO experiment_offers(id,reservation,plan,mode,expires,phase) VALUES(?,?,?,?,?,?)",
                   (run, token, manifest["digest"], mode, expires, ARMED))


def lookup(db, plan_digest, offer=None):
    if not db or not db.execute("SELECT 1 FROM sqlite_master WHERE name='experiment_offers'").fetchone():
        return None
    if offer is not None:
        return db.execute("SELECT * FROM experiment_offers WHERE id=? AND plan=?", (offer, plan_digest)).fetchone()
    return db.execute("SELECT * FROM experiment_offers WHERE plan=? AND phase=? AND expires>?",
                      (plan_digest, ARMED, time.time())).fetchone()


def availability(home, manifest):
    with database(home) as db:
        offer = lookup(db, manifest["digest"])
        if offer and offer["mode"] in ROUTES and controller_present(home, offer["id"]):
            return {"ready": True, "mode": offer["mode"], "approval": offer["id"], "expires": offer["expires"],
                    "reference": KEY_REF, "endpoint": ENDPOINT}
    return {"ready": False, "reason": "No active controller for this exact pair."}


def disarm(home, offer, plan_digest):
    with database(home, create=True) as db, db:
        result = db.execute("UPDATE experiment_offers SET phase='declined' WHERE id=? AND plan=? AND phase=?",
                            (offer, plan_digest, ARMED))
        require(result.rowcount == 1, CHANGED)
    return {"closed": True}


def authorized_plan(home, original, cases, offer_id):
    with database(home) as db:
        row = lookup(db, original["digest"], offer_id)
        require(row is not None, CHANGED)
    reviewed_packets(original, cases)
    target = route(row["mode"])
    selected = {k: v for k, v in original.items() if k not in ("digest", "inference")}
    selected["hashes"] = {**original["hashes"], "grader": version()}
    selected["hosted"] = {"run": offer_id, "plan": original["digest"], "mode": row["mode"], "requests": PAIR,
                          "endpoint": ENDPOINT, "limit_usd": LIMIT_USD, "per_request_nano_usd": PER_REQUEST_NANO}
    selected.update(provenance=target.provenance, cost_usd=target.limit, model_calls=target.calls)
    return {**selected, "digest": digest(encoded(selected))}


def claim(db, home, manifest):
    """Atomic with creating the immutable run. Repeated delivery is handled by the confirmation ID."""
    profile = manifest["hosted"]
    run = profile["run"]
    require(controller_present(home, run), CHANGED)
    result = db.execute("""UPDATE experiment_offers SET phase='confirmed' WHERE id=? AND plan=? AND mode=?
                        AND phase=? AND expires>?""", (run, profile["plan"], profile["mode"], ARMED, time.time()))
    require(result.rowcount == 1, CHANGED)
    return run
