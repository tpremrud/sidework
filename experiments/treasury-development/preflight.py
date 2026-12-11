"""Read only the shared billing totals and regional resource counts."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from urllib.request import Request, build_opener, HTTPRedirectHandler


class SameEndpoint(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def snapshot():
    token = (Path.home() / ".config/sidework/archil-api-key").read_text().strip()
    client = build_opener(SameEndpoint())
    base = "https://control.green.us-east-1.aws.prod.archil.com/api/"

    def fetch(route):
        req = Request(
            base + route,
            headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
        )
        with client.open(req, timeout=15) as response:
            data = json.load(response)
            return data.get("data", data)

    summary = fetch("billing/summary")
    usage = fetch("billing/usage?start=2026-12-01&timezone=UTC")["window"]
    resources = fetch("sandboxes")
    disks = fetch("disks")
    return {
        "utc": datetime.now(timezone.utc).isoformat(),
        "gross": usage["cost"],
        "billed": summary["billedCost"],
        "credits": sum(
            x["remaining"] for x in summary["credits"] if x["unit"] == "USD"
        ),
        "account_serverless_units": usage["features"]["serverless_tool_calls"][
            "quantity"
        ],
        "sandbox_states": dict(
            Counter(
                x.get("state", x.get("status"))
                for x in (
                    resources if isinstance(resources, list) else resources["sandboxes"]
                )
            )
        ),
        "sidework_disk_exists": any(
            d.get("name") == "sidework-d0"
            for d in (disks if isinstance(disks, list) else disks["disks"])
        ),
    }


if __name__ == "__main__":
    current = snapshot()
    Path(sys.argv[1]).write_text(json.dumps(current, indent=2) + "\n")
    print(current)
