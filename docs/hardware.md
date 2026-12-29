# Hardware

| | `minipc` | `gpu-server` |
|---|---|---|
| Device | Fujitsu Futro S9010 (thin client) | Self-built, details pending |
| CPU | Intel Pentium Silver J5040, 4 cores, x86-64, **no AVX/AVX2** | pending |
| RAM | 16 GB DDR4 (vendor spec: max. 8 GB, verify with memtest) | pending |
| Storage | 256 GB SATA SSD | pending |
| GPU | – | NVIDIA RTX 4070 Ti, 12 GB VRAM |
| Power | ~5–9 W idle, runs 24/7 | on demand, preferably on PV surplus |
| Network | 1 × GbE, wired | wired, Wake-on-LAN required |

| | `nas` (at a second place) |
|---|---|
| Device | Synology, model and DSM version pending ([open question 17](open-questions.md)) |
| Storage | Two mirrored disks, age and health pending |
| Power | On from 09:00 to 11:30 only |

## Container image compatibility (minipc, amd64 without AVX)

Many modern images assume AVX (e.g. MongoDB ≥ 5.0, some ONNX/ML runtimes).
Every image deployed on the mini PC must be verified **on the real hardware**: the
laptop and the test VM are arm64 and cannot show this.

| Image | Version | Runs without AVX? | Basis |
|---|---|---|---|
| `postgres` | 17.12-alpine | expected yes | PostgreSQL has no AVX requirement; **verify on the Futro** |
| MongoDB | ≥ 5.0 | **no** | Documented upstream requirement; use PostgreSQL instead |
| Piper TTS / onnxruntime | – | unknown | Test on the Futro before adopting |
| `solar-job-runner` | – | expected yes | Native modules load on an emulated CPU without AVX; **verify on the Futro** |
| Paperless-ngx | 3.6.3 | probably, one part open | Text recognition, search index and calculation libraries work on an emulated CPU without AVX. The web server (granian) crashes in the emulator on every CPU type, so only the Futro can tell. Needs about 700 MB of memory |
| `valkey/valkey` | 9.2.2-alpine | expected yes | No documented AVX requirement; **verify on the Futro** |
| Pocket ID | 3.5.0 | expected yes | Starts, creates its database and reports healthy on an emulated CPU without AVX; **verify on the Futro** |
| `caddy` | 2.11.9-alpine | expected yes | Written in Go like Pocket ID, no documented AVX requirement; **verify on the Futro** |
| `restic/rest-server` | 0.15.0 | not needed there | Runs on the NAS. Images exist for amd64, arm64, armv7, armv6, 386 and ppc64le |
| `timeblocking` | – | unknown | Placeholder; check once the image exists |

Quick check on the Futro: `grep -c avx /proc/cpuinfo` prints `0`, and
`docker run --rm <image>` starts without `Illegal instruction`. For Paperless-ngx this prints `ok`:

```bash
docker run --rm --entrypoint python3 ghcr.io/paperless-ngx/paperless-ngx:3.6.3 -c "import granian; print('ok')"
```

## GPU server software notes (verified 2026-11-21)

| Item | Finding |
|---|---|
| NVIDIA driver | Debian 13 ships `nvidia-driver` 550.163.01 in `non-free`; supports the RTX 4070 Ti (Ada). `trixie-backports` has the same upstream branch. |
| Container GPU access | NVIDIA Container Toolkit from `nvidia.github.io/libnvidia-container/stable/deb` |
| LLM server images | `ollama/ollama` and `ghcr.io/ggml-org/llama.cpp:server-cuda` both exist |
| VRAM budget | 12 GB: quantised models up to roughly the 13-14B class |
| Wake-on-LAN | Board support from S5 unknown (open question 1); OS side handled by the `wol_enable` role |
