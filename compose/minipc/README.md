# Compose stack: minipc

Control-plane services (PostgreSQL, job API/scheduler, app containers, monitoring).
The stack is added in phase 2. Every image must run on amd64 **without AVX**;
results are tracked in [`docs/hardware.md`](../../docs/hardware.md).

Real configuration lives in a gitignored `.env`; a committed `.env.example`
lists every variable with a placeholder.
