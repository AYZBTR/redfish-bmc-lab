"""
Small Redfish client for the lab BMC.

    python rf.py list                          all systems, power state, boot override
    python rf.py show <system>                 full Redfish resource as JSON
    python rf.py power <system> <ResetType>    On, ForceOff, GracefulShutdown,
                                               ForceRestart, GracefulRestart
    python rf.py boot <system> pxe|hdd|none [once|continuous]
    python rf.py reinstall <system>            PXE once + power cycle

It uses only the Python standard library, and reads the address and
login from config.json.
"""
import base64
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

CFG = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8"))
BASE_URL = f"http://127.0.0.1:{CFG.get('port', 8000)}"
AUTH = "Basic " + base64.b64encode(f"{CFG['username']}:{CFG['password']}".encode()).decode()


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE_URL + path, data=data, method=method,
                                 headers={"Authorization": AUTH, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw.decode(errors="replace")
    except urllib.error.URLError as e:
        sys.exit(f"Cannot reach the BMC at {BASE_URL}: {e.reason}. Is bmc.py running?")


def check(status, body, ok_message=None):
    if status >= 400:
        message = body["error"]["message"] if isinstance(body, dict) and "error" in body else body
        sys.exit(f"Error {status}: {message}")
    if ok_message:
        print(ok_message)


def system(name):
    status, body = call("GET", f"/redfish/v1/Systems/{name}")
    check(status, body)
    return body


def cmd_list():
    status, body = call("GET", "/redfish/v1/Systems")
    check(status, body)
    print(f"{'SYSTEM':<10} {'POWER':<6} BOOT OVERRIDE")
    for member in body["Members"]:
        s = system(member["@odata.id"].rsplit("/", 1)[-1])
        b = s["Boot"]
        override = "none" if b["BootSourceOverrideEnabled"] == "Disabled" else \
            f"{b['BootSourceOverrideTarget']} ({b['BootSourceOverrideEnabled']})"
        print(f"{s['Id']:<10} {s['PowerState']:<6} {override}")


def cmd_power(name, reset_type):
    status, body = call("POST", f"/redfish/v1/Systems/{name}/Actions/ComputerSystem.Reset",
                        {"ResetType": reset_type})
    check(status, body, f"{name}: {reset_type} accepted")


def cmd_boot(name, target, enabled="once"):
    target = {"pxe": "Pxe", "hdd": "Hdd", "none": "None"}.get(target.lower(), target)
    status, body = call("PATCH", f"/redfish/v1/Systems/{name}",
                        {"Boot": {"BootSourceOverrideTarget": target,
                                  "BootSourceOverrideEnabled": enabled.capitalize()}})
    check(status, body)
    b = body["Boot"]
    print(f"{name}: boot override {b['BootSourceOverrideTarget']} ({b['BootSourceOverrideEnabled']})")


def cmd_reinstall(name):
    cmd_boot(name, "pxe", "once")
    power = system(name)["PowerState"]
    cmd_power(name, "ForceRestart" if power == "On" else "On")
    print(f"{name} is booting from the network. PXE takes it from here.")


COMMANDS = {
    "list": (cmd_list, 0),
    "show": (lambda n: print(json.dumps(system(n), indent=2)), 1),
    "power": (cmd_power, 2),
    "boot": (cmd_boot, 2),
    "reinstall": (cmd_reinstall, 1),
}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    func, min_args = COMMANDS[sys.argv[1]]
    args = sys.argv[2:]
    if len(args) < min_args:
        sys.exit(__doc__)
    func(*args)
