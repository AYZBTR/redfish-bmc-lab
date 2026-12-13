"""
Redfish BMC emulator for VMware Workstation VMs.

Real servers have a BMC (Dell iDRAC, HPE iLO): a small computer inside
the server that stays on when the server is off, and lets engineers
control it over the network with the Redfish API.

This program plays that BMC for VMware VMs. It speaks a small part of
the DMTF Redfish standard and turns each request into a vmrun command:

    GET   /redfish/v1/Systems/<id>                          power state, boot settings
    PATCH /redfish/v1/Systems/<id>                          boot override (PXE once)
    POST  /redfish/v1/Systems/<id>/Actions/ComputerSystem.Reset   power control

Run:  .venv\\Scripts\\python bmc.py
"""
import json
import os
import subprocess
import threading
import time
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, request

BASE = Path(__file__).resolve().parent
CONFIG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
SYSTEMS = CONFIG["systems"]
STATE_FILE = BASE / "state.json"
LOCK = threading.Lock()

RESET_TYPES = ["On", "ForceOff", "GracefulShutdown", "ForceRestart", "GracefulRestart"]
BOOT_TARGETS = ["None", "Pxe", "Hdd"]
BOOT_ENABLED = ["Disabled", "Once", "Continuous"]
NO_OVERRIDE = {"BootSourceOverrideTarget": "None", "BootSourceOverrideEnabled": "Disabled"}

app = Flask(__name__)


# ---------------------------------------------------------------- helpers

def rf_error(status, message, code="Base.1.0.GeneralError"):
    """Error body in the Redfish format."""
    body = {"error": {"code": code, "message": message,
                      "@Message.ExtendedInfo": [{"MessageId": code, "Message": message}]}}
    return jsonify(body), status


def requires_auth(view):
    """HTTP Basic authentication, like a real BMC's local user account."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        auth = request.authorization
        if not auth or auth.username != CONFIG["username"] or auth.password != CONFIG["password"]:
            resp, status = rf_error(401, "Authentication required.",
                                    "Base.1.0.InsufficientPrivilege")
            resp.headers["WWW-Authenticate"] = 'Basic realm="Lab BMC"'
            return resp, status
        return view(*args, **kwargs)
    return wrapper


@app.after_request
def odata_header(resp):
    resp.headers["OData-Version"] = "4.0"
    return resp


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def boot_settings(sid):
    return load_state().get(sid, dict(NO_OVERRIDE))


# ---------------------------------------------------------------- vmrun

def vmrun(*args, timeout=180):
    """Run one vmrun command. Raises RuntimeError with vmrun's message on failure."""
    cmd = [CONFIG["vmrun"], "-T", "ws", *args]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        raise RuntimeError(output or f"vmrun exited with code {result.returncode}")
    return output


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def power_state(vmx):
    """'On' if vmrun lists the VM as running, else 'Off'."""
    running = vmrun("list").splitlines()[1:]      # first line is "Total running VMs: N"
    return "On" if any(same_path(vmx, line.strip()) for line in running if line.strip()) else "Off"


def set_vmx_boot_order(vmx, order):
    """
    Write (or remove) bios.bootOrder in the VM's .vmx file, e.g. "hdd,ethernet0".

    VMware reads this only when the VM is powered on, which is why every
    restart here is a full power off + power on, never a warm reset.
    A one-time backup of the .vmx is kept next to it.
    """
    path = Path(vmx)
    backup = path.with_name(path.name + ".bmc-backup")
    if not backup.exists():
        backup.write_bytes(path.read_bytes())

    text = path.read_bytes().decode("latin-1")    # latin-1 keeps every byte as it was
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = [l for l in text.splitlines() if not l.strip().lower().startswith("bios.bootorder")]
    if order:
        lines.append(f'bios.bootOrder = "{order}"')
    path.write_bytes((newline.join(lines) + newline).encode("latin-1"))


def power_on(sid):
    """Write the boot order for this power-on into the .vmx, then start the VM."""
    vmx = SYSTEMS[sid]["vmx"]
    boot = boot_settings(sid)
    target = boot["BootSourceOverrideTarget"] if boot["BootSourceOverrideEnabled"] != "Disabled" else "None"
    normal = CONFIG.get("normal_boot_order", "hdd,ethernet0")

    # The boot order is always written explicitly, never just removed:
    # VMware's BIOS saves the order it last used in the VM's .nvram file,
    # so without the line a VM would keep booting from the network.
    if target == "Pxe":
        set_vmx_boot_order(vmx, CONFIG.get("pxe_boot_order", "ethernet0,hdd"))
    elif target == "Hdd":
        set_vmx_boot_order(vmx, "hdd")
    else:
        set_vmx_boot_order(vmx, normal)

    vmrun("start", vmx, CONFIG.get("start_mode", "gui"))

    if boot["BootSourceOverrideEnabled"] == "Once":
        # Like real firmware: a one-time override is used up by this boot.
        state = load_state()
        state[sid] = dict(NO_OVERRIDE)
        save_state(state)
        # VMware has read the .vmx by now. Put the normal order back, so a
        # later power-on from VMware's own button boots from the disk too.
        time.sleep(3)
        set_vmx_boot_order(vmx, normal)


# ---------------------------------------------------------------- resources

def system_resource(sid):
    s = SYSTEMS[sid]
    boot = boot_settings(sid)
    return {
        "@odata.id": f"/redfish/v1/Systems/{sid}",
        "@odata.type": "#ComputerSystem.v1_20_0.ComputerSystem",
        "Id": sid,
        "Name": sid,
        "HostName": sid,
        "SystemType": "Virtual",
        "Manufacturer": "VMware (emulated BMC)",
        "Model": "VMware Workstation VM",
        "PowerState": power_state(s["vmx"]),
        "Status": {"State": "Enabled", "Health": "OK"},
        "Boot": {
            **boot,
            "BootSourceOverrideTarget@Redfish.AllowableValues": BOOT_TARGETS,
        },
        "Actions": {
            "#ComputerSystem.Reset": {
                "target": f"/redfish/v1/Systems/{sid}/Actions/ComputerSystem.Reset",
                "ResetType@Redfish.AllowableValues": RESET_TYPES,
            }
        },
        "Oem": {"Lab": {"MACAddress": s.get("mac", ""), "VmxPath": s["vmx"]}},
    }


# ---------------------------------------------------------------- routes

@app.get("/redfish")
def redfish_versions():
    return jsonify({"v1": "/redfish/v1/"})


@app.get("/redfish/v1/")
@app.get("/redfish/v1")
def service_root():
    # The service root is readable without login, as the standard requires.
    return jsonify({
        "@odata.id": "/redfish/v1/",
        "@odata.type": "#ServiceRoot.v1_15_0.ServiceRoot",
        "Id": "RootService",
        "Name": "Lab BMC (Redfish emulator for VMware)",
        "RedfishVersion": "1.17.0",
        "Systems": {"@odata.id": "/redfish/v1/Systems"},
    })


@app.get("/redfish/v1/Systems")
@requires_auth
def systems_collection():
    return jsonify({
        "@odata.id": "/redfish/v1/Systems",
        "@odata.type": "#ComputerSystemCollection.ComputerSystemCollection",
        "Name": "Computer System Collection",
        "Members": [{"@odata.id": f"/redfish/v1/Systems/{sid}"} for sid in SYSTEMS],
        "Members@odata.count": len(SYSTEMS),
    })


@app.get("/redfish/v1/Systems/<sid>")
@requires_auth
def get_system(sid):
    if sid not in SYSTEMS:
        return rf_error(404, f"System '{sid}' not found.", "Base.1.0.ResourceMissingAtURI")
    try:
        return jsonify(system_resource(sid))
    except RuntimeError as e:
        return rf_error(500, f"vmrun failed: {e}")


@app.patch("/redfish/v1/Systems/<sid>")
@requires_auth
def patch_system(sid):
    if sid not in SYSTEMS:
        return rf_error(404, f"System '{sid}' not found.", "Base.1.0.ResourceMissingAtURI")
    body = request.get_json(silent=True) or {}
    boot = body.get("Boot")
    if not isinstance(boot, dict):
        return rf_error(400, "Only the Boot property can be changed.", "Base.1.0.PropertyNotWritable")

    target = boot.get("BootSourceOverrideTarget", "None")
    enabled = boot.get("BootSourceOverrideEnabled", "Once" if target != "None" else "Disabled")
    if target not in BOOT_TARGETS:
        return rf_error(400, f"BootSourceOverrideTarget must be one of {BOOT_TARGETS}.",
                        "Base.1.0.PropertyValueNotInList")
    if enabled not in BOOT_ENABLED:
        return rf_error(400, f"BootSourceOverrideEnabled must be one of {BOOT_ENABLED}.",
                        "Base.1.0.PropertyValueNotInList")
    if target == "None":
        enabled = "Disabled"

    with LOCK:
        state = load_state()
        state[sid] = {"BootSourceOverrideTarget": target, "BootSourceOverrideEnabled": enabled}
        save_state(state)
    return jsonify(system_resource(sid))


@app.post("/redfish/v1/Systems/<sid>/Actions/ComputerSystem.Reset")
@requires_auth
def reset_system(sid):
    if sid not in SYSTEMS:
        return rf_error(404, f"System '{sid}' not found.", "Base.1.0.ResourceMissingAtURI")
    body = request.get_json(silent=True) or {}
    reset_type = body.get("ResetType")
    if reset_type not in RESET_TYPES:
        return rf_error(400, f"ResetType must be one of {RESET_TYPES}.",
                        "Base.1.0.ActionParameterNotSupported")

    vmx = SYSTEMS[sid]["vmx"]
    with LOCK:
        try:
            state = power_state(vmx)
            if reset_type == "On":
                if state == "On":
                    return rf_error(409, f"{sid} is already on.")
                power_on(sid)
            elif reset_type == "ForceOff":
                if state == "Off":
                    return rf_error(409, f"{sid} is already off.")
                vmrun("stop", vmx, "hard")            # like pulling the power cable
            elif reset_type == "GracefulShutdown":
                if state == "Off":
                    return rf_error(409, f"{sid} is already off.")
                vmrun("stop", vmx, "soft")            # asks the OS to shut down
            elif reset_type in ("ForceRestart", "GracefulRestart"):
                if state == "On":
                    vmrun("stop", vmx, "hard" if reset_type == "ForceRestart" else "soft")
                power_on(sid)                         # full power cycle, so the .vmx is re-read
        except RuntimeError as e:
            return rf_error(500, f"vmrun failed: {e}")
        except subprocess.TimeoutExpired:
            return rf_error(504, "vmrun did not finish in time.")
    return "", 204


if __name__ == "__main__":
    app.run(host=CONFIG.get("listen", "127.0.0.1"), port=CONFIG.get("port", 8000))
