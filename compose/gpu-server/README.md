# Compose stack: gpu-server

On-demand compute services (local LLM server, job worker). **Placeholder**: prepared in
phase 3 and untested until the hardware, NVIDIA driver and container toolkit exist.

- `llm`: Ollama placeholder with an NVIDIA device reservation; backend still undecided.
- `worker` (profile `worker`): image from the `solar-job-runner` repository.

Real configuration lives in a gitignored `.env`; `.env.example` lists every variable
with a placeholder. Publish ports only on `127.0.0.1` or the Tailscale address.
