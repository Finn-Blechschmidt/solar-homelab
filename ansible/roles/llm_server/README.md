# llm_server

**Status: placeholder (phase 3).** Runs the local LLM that the job worker uses (served from the GPU compose stack).

Setting `llm_server_enabled: true` fails on purpose until the role is implemented. The hardware
of the GPU server is not final yet, so nothing here has been tested.

## Design notes

Candidates (decision pending, see [open questions](../../../docs/open-questions.md)):

| | Ollama | llama.cpp server |
|---|---|---|
| Image | `ollama/ollama` | `ghcr.io/ggml-org/llama.cpp:server-cuda` |
| Model handling | built-in pull/registry | bring your own GGUF files |
| API | native + OpenAI-compatible | OpenAI-compatible |
| Tuning | simple defaults | full control of flags (context, offload, batch) |

Either runs as a container in `compose/gpu-server/compose.yml`, bound to loopback only.
The 12 GB VRAM of the RTX 4070 Ti limits model size (quantised models up to roughly the
13-14B class); the model for the English morning briefing (about 1,300-1,500 words) is an
open question.

## TODO

- [ ] Choose backend and model, then record it in an ADR
- [ ] Deploy the compose stack and pre-pull the model while the host is on
- [ ] Health endpoint for the worker and a warm-up call after boot
