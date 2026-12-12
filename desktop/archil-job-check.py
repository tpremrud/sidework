"""Read one Disk through the job controller's Python environment."""
import os
from pathlib import Path
import stat


def check():
    from archil import Archil, ExecMountSpec

    region = os.environ["ARCHIL_REGION"]
    disk_id = os.environ["SIDEWORK_ARCHIL_DISK_ID"]
    key = os.getenv("ARCHIL_API_KEY")
    if not key:
        path = Path.home() / ".config/sidework/archil-api-key"
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as file:
            info = os.fstat(file.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size > 4096):
                return "Check key"
            key = file.read().strip()
    if not key or any(c.isspace() for c in key):
        return "Check key"
    mount = ExecMountSpec(disk_id, read_only=True)
    with Archil(api_key=key, region=region, timeout=15, max_throttle_wait=0) as client:
        disk = client.disks.get(mount.disk)
        provider = disk.provider.lower() + "-"
        if (disk.id != disk_id or not region.startswith(provider)
                or region not in (disk.region, provider + disk.region)):
            return "Wrong Disk"
        return "Visible" if disk.status == "available" else "Unavailable"


if __name__ == "__main__":
    try:
        print(check())
    except ImportError:
        print("Missing SDK")
    except Exception as error:
        status = getattr(error, "status", None)
        if status in (401, 403):
            print("Access denied")
        elif (isinstance(error, TimeoutError) or status in (408, 504)
              or type(error).__name__ in {"ConnectTimeout", "ReadTimeout", "WriteTimeout", "PoolTimeout"}):
            print("Timed out")
        else:
            print("Check failed")
