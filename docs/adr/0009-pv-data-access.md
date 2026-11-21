# 0009: PV data access from the guest LAN

- **Status:** proposed (blocked on inverter/meter details)
- **Date:** 2026-11-21

## Context and problem statement

PV-dependent jobs need to know the current surplus. Variant A ([ADR 0003](0003-network-guest-lan-and-tailscale.md))
isolates the servers from the home network, so the mini PC cannot reach an inverter that
lives there. The inverter model and its APIs are not yet known.

## Considered options

| # | Option | Pro | Con |
|---|---|---|---|
| 1 | Optical (IR) read head on the electricity meter, ESP32 in the guest Wi-Fi | Measures real surplus (feed-in), local, no cloud | Needs a meter with an optical interface and possibly a PIN from the metering operator; small one-off cost; guest Wi-Fi and guest LAN must reach each other |
| 2 | Move the inverter to the guest network (if it has a local API such as Modbus TCP/SunSpec) | Local, free | Changes the household network; reports generation, not surplus |
| 3 | Vendor cloud API | No hardware, reachable from the guest LAN | Rate limits, delay, vendor dependency; often generation only |
| 4 | Tailscale subnet router in the home network | Network unchanged | Needs an extra always-on device in the home network |

## Decision

Not final. The job runner reads PV data through a replaceable interface (`pv_source`), so
the choice does not affect the rest of the system. **Working preference: option 1**, with
option 3 as the zero-hardware fallback. Decide once inverter, meter and router are known
([open questions](../open-questions.md)).

## Consequences

- Good: the architecture stays independent of the data source.
- Bad: until decided, PV-dependent scheduling (milestone M5) cannot be finished; fixed
  schedule and on-demand jobs are unaffected.
