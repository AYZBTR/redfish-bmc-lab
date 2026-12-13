# Redfish BMC Lab

A Redfish BMC emulator for VMware Workstation VMs. It lets you power
servers on and off and make them boot from the network through the same
API that real server management controllers (Dell iDRAC, HPE iLO,
Supermicro BMC) use.

Combined with the [PXE provisioning lab](https://github.com/AYZBTR/pxe-provisioning)
and the [monitoring lab](https://github.com/AYZBTR/dc-monitoring), one
command rebuilds a server from scratch:

```
python rf.py reinstall node02
```

The server boots from the network, reinstalls Ubuntu unattended and
reappears in Grafana. Nobody touches it.

> The BMC is emulated and the servers are VMs. The API follows the DMTF
> Redfish standard, so the requests are the ones you would send to real
> hardware.

## Why a BMC

Every data center server has a **BMC** (Baseboard Management Controller):
a small separate computer on the motherboard with its own network port.
It stays on when the server is off, so an engineer can, from anywhere:

- power the server on, off, or force it off when it has frozen
- set the next boot device, for example "network, once" for a reinstall
- read hardware health

**Redfish** is the modern standard API for BMCs: JSON over HTTPS,
replacing the older IPMI protocol.

## How it works

```
 rf.py / curl
     │  Redfish API (HTTP, Basic auth)
     ▼
 bmc.py  (Flask, on the Windows host)
     │  vmrun start / stop, edits bios.bootOrder in the .vmx
     ▼
 VMware Workstation: node01, node02
     │  PXE boot
     ▼
 pxe-server ──► unattended install ──► Prometheus / Grafana
```

| Redfish request | What the BMC does |
|---|---|
| `GET /redfish/v1/` | Service root, readable without login |
| `GET /redfish/v1/Systems` | Lists the servers |
| `GET /redfish/v1/Systems/<id>` | Power state, boot override, allowed actions (`vmrun list`) |
| `PATCH /redfish/v1/Systems/<id>` | Sets the boot override, e.g. PXE once |
| `POST .../Actions/ComputerSystem.Reset` | `On`, `ForceOff`, `GracefulShutdown`, `ForceRestart`, `GracefulRestart` |

Errors use the Redfish error format and real HTTP status codes: 401
without a login, 400 for an invalid value, 404 for an unknown server,
409 for "already on" or "already off".

Power control on node01: graceful shutdown, power on, a rejected second
"On", force restart, force off and on again:

![Power control through the BMC](docs/screenshots/rf-power-control.png)

The same actions seen from monitoring. After `GracefulShutdown`, Grafana
shows node01 DOWN (node02 is DOWN too, because it is being reinstalled):

![Commands: shutdown, power on, restart](docs/screenshots/rf-shutdown-on-restart.png)

![Grafana: node01 DOWN after the graceful shutdown](docs/screenshots/grafana-node01-down.png)

After `On` and `ForceRestart`, node01 is UP again with an uptime of
36 seconds, which proves it really restarted:

![Grafana: node01 UP after the restart](docs/screenshots/grafana-node01-up.png)

### Emulating "boot from PXE once"

On real hardware the BMC sets a one-time flag in the firmware. VMware
has no such flag, so the BMC sets the boot order in the VM's `.vmx` file
before every power-on:

| Power-on | `bios.bootOrder` |
|---|---|
| Normal | `hdd,ethernet0`: disk first, network only if the disk is empty |
| PXE once | `ethernet0,hdd`, then back to `hdd,ethernet0` a few seconds after start |

Every restart is a full power off and on, because VMware reads the `.vmx`
only at power-on. The order is always written explicitly, never just
removed: VMware's BIOS remembers the last order it used in the VM's
`.nvram` file, and without the line it keeps using it (see
[troubleshooting](docs/troubleshooting.md#5-node02-kept-reinstalling-after-finished-installs)).

A backup of each `.vmx` is kept as `<name>.vmx.bmc-backup` the first time
it is edited.

Tested safely on node01, which has no per-MAC install file: the override
shows `Pxe (Once)`, node01 boots from the network into the PXE menu, and
afterwards the override is back to `none`.

![Setting PXE once](docs/screenshots/rf-pxe-once.png)

![node01 in the PXE menu after the override](docs/screenshots/pxe-once-boot-menu.png)

## Remote reinstall

```mermaid
sequenceDiagram
    participant E as Engineer (rf.py)
    participant B as BMC (bmc.py)
    participant V as VMware
    participant N as node02
    participant P as pxe-server

    E->>B: PATCH Boot = Pxe, Once
    E->>B: POST Reset ForceRestart
    B->>V: vmrun stop hard
    B->>V: write bios.bootOrder = ethernet0, vmrun start
    N->>P: DHCP + TFTP (per-MAC boot file)
    N->>P: HTTP: ISO + autoinstall
    Note over N: Unattended install, then power off
    E->>B: POST Reset On
    B->>V: remove bios.bootOrder, vmrun start
    Note over N: Boots from the new disk, back in Grafana
```

![rf.py reinstall](docs/screenshots/rf-reinstall-command.png)

node02 boots from the network with its reserved IP and loads the
installer kernel:

![Network boot](docs/screenshots/pxe-network-boot.png)

While it rebuilds, Grafana shows it DOWN and node01 stays UP:

![Grafana during the reinstall](docs/screenshots/grafana-node02-down.png)

After the install, node02 switches itself off. `rf.py power node02 On`
boots it from the new disk, and it is back in Grafana:

![Grafana after the reinstall](docs/screenshots/grafana-node02-up.png)

## Usage

```
python rf.py list                              servers, power state, boot override
python rf.py show node02                       full Redfish resource as JSON
python rf.py power node02 GracefulShutdown     or On, ForceOff, ForceRestart, GracefulRestart
python rf.py boot node02 pxe once              boot override only, no restart
python rf.py reinstall node02                  PXE once + power cycle
```

The same with curl (in PowerShell use `curl.exe`, since `curl` is an
alias for `Invoke-WebRequest` there):

```
curl.exe http://127.0.0.1:8000/redfish/v1/
curl.exe -u admin:PASSWORD http://127.0.0.1:8000/redfish/v1/Systems/node02
```

## Setup

Requirements: Windows, VMware Workstation (for `vmrun`), Python 3.

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy config.example.json config.json
notepad config.json          # password, vmrun path, .vmx path and MAC of each VM
.venv\Scripts\python bmc.py  # leave running
```

Then, in a second window: `.venv\Scripts\python rf.py list`

`config.json` and `state.json` (the stored boot overrides) are
gitignored, because the config holds the BMC password.

For the reinstall to work, the PXE lab's autoinstall template must end
with `shutdown: poweroff`. See
[troubleshooting](docs/troubleshooting.md#1-reinstall-loop-after-the-installers-own-reboot).

## Limitations

- **A subset of Redfish.** Systems, power actions and boot override only.
  No `Managers`, `Chassis`, sensors, sessions or event subscriptions.
- **HTTP with Basic auth, bound to 127.0.0.1.** Real BMCs use HTTPS and
  sit on a separate management network. Do not expose this one.
- **One-time boot is emulated** through the `.vmx` file, so it only
  takes effect on a full power-on (see above). Power nodes on through the
  BMC, not VMware's own button, so the BMC stays in charge of the boot
  order.
- **pxe-server is not managed by the BMC.** It is infrastructure that
  everything else depends on, so it runs all the time.

## Troubleshooting

Every problem hit while building this, with cause and fix:
[docs/troubleshooting.md](docs/troubleshooting.md).
