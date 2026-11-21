# Hardware

| | `minipc` | `gpu-server` |
|---|---|---|
| Device | Fujitsu Futro S9010 (thin client) | Self-built, details pending |
| CPU | Intel Pentium Silver J5040, 4 cores, x86-64, **no AVX/AVX2** | pending |
| RAM | 16 GB DDR4 (2 × 8 GB; vendor spec: max. 8 GB – verify with memtest) | pending |
| Storage | 256 GB SATA SSD | pending |
| GPU | – | NVIDIA RTX 4070 Ti, 12 GB VRAM |
| Power | ~5–9 W idle, runs 24/7 | on demand, preferably on PV surplus |
| Network | 1 × GbE, wired | wired, Wake-on-LAN required |

## Container image compatibility (minipc, amd64 without AVX)

Many modern images assume AVX (e.g. MongoDB ≥ 5.0, some ONNX/ML runtimes).
Every image deployed on the mini PC is verified on the real hardware.

| Image | Version | Runs without AVX? | Notes |
|---|---|---|---|
| *filled in phase 2* | | | |
