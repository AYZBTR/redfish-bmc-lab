# Troubleshooting

Problems hit while building this lab, with cause and fix.

## 1. The reinstall loop that was avoided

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

## 5. Small Windows traps

| Problem | Cause | Fix |
|---|---|---|
| `curl` gives strange PowerShell errors | In Windows PowerShell, `curl` is an alias for `Invoke-WebRequest` | Use `curl.exe` |
| `Activate.ps1` cannot be loaded | Script execution is disabled by default | `Set-ExecutionPolicy -Scope Process RemoteSigned`, or skip activation and run `.venv\Scripts\python` directly |
| `Error 409: node01 is already on` | Not a bug: the BMC rejects requests that make no sense in the current state | Check with `rf.py list` first |
