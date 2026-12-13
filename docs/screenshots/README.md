# Screenshots

| File | What it shows |
|---|---|
| `rf-reinstall-command.png` | `rf.py reinstall node02`: boot override set, power cycle accepted |
| `pxe-network-boot.png` | node02 network boot: reserved IP, loading the installer kernel |
| `installer-dhcp-lease.png` | The installer getting 192.168.50.12 from pxe-server |
| `iso-download.png` | The 2.8 GB ISO downloading over the network |
| `grafana-node02-down.png` | Grafana during the reinstall: node02 DOWN, node01 UP |
| `pxe-e51-then-success.png` | PXE-E51 with pxe-server off, then a successful boot |
| `rf-power-control.png` | Power actions on node01, including a rejected "On" (409) |
| `rf-pxe-once.png` | Setting PXE once on node01, and the override used up after the restart |
| `pxe-once-boot-menu.png` | node01 in the PXE menu after the override |
| `rf-shutdown-on-restart.png` | GracefulShutdown, list, On, ForceRestart on node01 |
| `grafana-node01-down.png` | Grafana with node01 DOWN after the shutdown |
| `grafana-node01-up.png` | Grafana with node01 UP again, uptime 36 seconds |
| `grafana-node02-up.png` | node02 back UP after the remote reinstall, uptime 3 minutes |
