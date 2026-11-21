# nvidia_container_toolkit

**Status: placeholder (phase 3).** Lets Docker containers use the GPU (`--gpus` / Compose device reservations).

Setting `nvidia_container_toolkit_enabled: true` fails on purpose until the role is implemented. The hardware
of the GPU server is not final yet, so nothing here has been tested.

## Design notes (verified 2026-11-21)

- Apt repository: `https://nvidia.github.io/libnvidia-container/stable/deb/` with the key from
  `https://nvidia.github.io/libnvidia-container/gpgkey`.
- After installing the `nvidia-container-toolkit` package run
  `nvidia-ctk runtime configure --runtime=docker` and restart Docker.
- Verify with `docker run --rm --gpus all <cuda-image> nvidia-smi`.
- Requires the `nvidia_driver` and `docker` roles first.

## TODO

- [ ] Add the repository with `deb822_repository`
- [ ] Install the toolkit and configure the Docker runtime idempotently
- [ ] Smoke test with a CUDA base image
