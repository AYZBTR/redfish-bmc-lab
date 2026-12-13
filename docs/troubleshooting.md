# Troubleshooting

Problems hit while building this lab, with cause and fix.

## 1. Reinstall loop after the installer's own reboot

**Risk:** After a PXE reinstall, the installer reboots the VM. On real
hardware the firmware has already cleared "PXE once", so the reboot goes
to the disk. In VMware, `bios.bootOrder` is read only at power-on, and a
reboot started by the guest keeps "network first". The node would PXE
boot again, find its per-MAC boot file, and reinstall itself forever.

**Fix:** The autoinstall template in the PXE lab ends with
`shutdown: poweroff` instead of `reboot`. The VM switches off after the
install, and the next power-on through the BMC reads the cleaned `.vmx`
and boots from the disk.

**Lesson:** an emulator has to copy the behaviour of the real thing, not
only its API. "Once" means the firmware forgets the setting, and VMware
does not.

## 2. PXE-E51: No DHCP or proxyDHCP offers were received

![PXE-E51, then a successful boot](screenshots/pxe-e51-then-success.png)

**Symptom:** The node's network card prints `PXE-E51`, gives up, tries
the disk, and shows `Operating System not found`. Another node, booting
from its disk, hangs at `systemd-networkd-wait-online`.

**Cause:** pxe-server was not running, so nobody answered DHCP on pxenet.

**Fix:** Start pxe-server first. The second attempt in the screenshot
gets `CLIENT IP: 192.168.50.12` and loads the kernel.

**Lesson:** provisioning and DHCP servers are infrastructure. They start
first, stop last, and in production run all the time.

## 3. The BMC showed every server as Off after the VMs were moved

**Symptom:** `rf.py list` showed node01 and node02 as Off while they were
running. Power commands would fail.

**Cause:** The VMs were moved from `X:\VMs` to `C:\PROJECTS\VMs` to free
disk space. `config.json` still held the old `.vmx` paths, and the BMC
compares them with what `vmrun list` reports.

**Fix:** Update the paths in `config.json` and restart `bmc.py`. To find
the real paths, start the VMs and run `vmrun -T ws list`.

**Check the MAC addresses after moving a VM.** If VMware asks whether the
VM was moved or copied, "I Copied It" gives it a new MAC address. The PXE
server would no longer recognise it: no reserved IP and no per-MAC boot
file. node02's MAC is set as static in its `.vmx`
(`ethernet0.addressType = "static"`), so it can never change.

## 4. An install interrupted halfway

**Symptom:** After the move, node02 would not boot.

**Cause:** The VMs had to be shut down to move them, which cut node02's
install off halfway. The disk held half an operating system.

**Fix:** `python rf.py reinstall node02`. A broken server that only needs
a fresh install is exactly what remote reinstall is for.

## 5. node02 kept reinstalling after finished installs

**Symptom:** After a remote reinstall, node02 installed, switched itself
off, and on the next power-on booted from the network and installed
again. Three installs in a row.

**Diagnosis, step by step:**

1. *Did the installs finish?* VMware's log for each run
   (`vmware.log`, `vmware-1.log`, ... next to the `.vmx`) shows how it
   ended. A line from the guest's CPU thread means Ubuntu switched itself
   off, so the install finished:
   ```
   [threadName="vcpu-0"] ConfigDB: Setting softPowerOff = "TRUE"
   ```
   A power-off requested from outside shows `VMAutomation_InitiatePowerOff`
   instead. Every install had finished. (A first reading of the logs got
   this wrong, because both kinds of power-off also print
   `VMAutomationPowerOff`. Checking the guest line settled it.)
2. *Why network first?* The first guess was a leftover
   `bios.bootOrder = "ethernet0"` line in the `.vmx`. Removing it was not
   enough: the next boot with no line at all still went to the network.
3. *What else stores a boot order?* The VM's `.nvram` file, the BIOS's
   own memory. node02's was last written at 20:23, exactly when the BMC
   first made it boot from the network. The BIOS had saved "network
   first" and kept using it.

**Cause:** VMware's BIOS stores the boot order it uses in `.nvram`. With
no `bios.bootOrder` in the `.vmx`, it falls back to that stored order, so
one PXE boot made "network first" permanent. With a per-MAC install file
on pxe-server, network first means reinstall.

**Fix:**
- node02, powered off: renamed its `.nvram` to `.nvram.old` (VMware
  creates a fresh one with defaults) and set `bios.bootOrder =
  "hdd,ethernet0"`. It booted straight from its disk.
- The BMC now always writes an explicit order: `hdd,ethernet0` for a
  normal power-on, `ethernet0,hdd` for PXE once, and back to
  `hdd,ethernet0` right after that boot.
- Restart `bmc.py` after changing its code. Python loads the code at
  start, and one failed test here was the old code still running.

**Lessons:**
- Read the logs before acting, and check a conclusion against a second
  piece of evidence.
- An install that looks stuck usually isn't. In the installer log, new
  `finish:` lines mean progress.
- Firmware has its own memory. Removing a setting is not the same as
  setting the value you want.

## 6. Small Windows traps

| Problem | Cause | Fix |
|---|---|---|
| `curl` gives strange PowerShell errors | In Windows PowerShell, `curl` is an alias for `Invoke-WebRequest` | Use `curl.exe` |
| `Activate.ps1` cannot be loaded | Script execution is disabled by default | `Set-ExecutionPolicy -Scope Process RemoteSigned`, or skip activation and run `.venv\Scripts\python` directly |
| `Error 409: node01 is already on` | Not a bug: the BMC rejects requests that make no sense in the current state | Check with `rf.py list` first |
