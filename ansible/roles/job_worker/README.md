# job_worker

**Status: placeholder (phase 3).** Pulls jobs from the mini PC after wake-up, runs them on the LLM, returns results.

Setting `job_worker_enabled: true` fails on purpose until the role is implemented. The hardware
of the GPU server is not final yet, so nothing here has been tested.

## Design notes

- Implemented in the separate `solar-job-runner` repository; this role only deploys the image
  and its configuration ([ADR 0005](../../../docs/adr/0005-job-processing.md)).
- Pull model: authenticate with a token, claim a job, send heartbeats, submit the result.
- The token is a secret and comes from a gitignored `local.yml`.

## TODO

- [x] Define the job API contract in `solar-job-runner`
- [ ] Write the env file (mode 0600) and the compose service
- [ ] Start the worker automatically at boot
