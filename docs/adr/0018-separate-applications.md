# 0018: Separate networks, addresses and tokens for every application

- **Status:** accepted (tested in containers and a VM, to be verified on the mini PC)
- **Date:** 2026-12-29
- **Supersedes:** the shared networks and the shared address of [0012](0012-login-read-confirmation-and-lock.md)

## Context and problem statement

All containers shared two networks. An application with a security hole could talk to every other one, to the work queue
of the document archive without a password, and to the ports of the host. The job scheduler even used the network of
the host. Own applications shared one address, so for a browser they were the same website.

## Considered options

1. **One network and one port per application**, shared services join each of them
2. A flat network with a password on every service
3. One virtual machine per application

## Decision

Chosen option: **1**.

```mermaid
flowchart LR
    subgraph front[front: way in]
        caddy[Caddy]
        login[Pocket ID]
    end
    guard[homelab-guard<br/>on the host] --- front
    caddy --- documents[Archive<br/>8444]
    caddy --- jobs[Job system<br/>8446, API 8080]
    caddy --- app1[Own application 1<br/>8447]
    caddy --- app2[Own application 2<br/>8448]
    documents --- broker[Work queue]
    jobs -- "scheduler only" --- internet((Internet))
```

| Network | Members | Internet |
|---|---|---|
| `front` | Caddy, Pocket ID; `homelab-guard` on the host | no, closed by the host firewall |
| `login` | Pocket ID, PostgreSQL | no |
| `documents`, `jobs`, `app1`, `app2` | the application; PostgreSQL, Caddy, Pocket ID | no |
| `documents-broker` | archive and its work queue, with a password | no |
| `jobs-internet` | `job-scheduler`: calendar, weather, watched pages, briefing | **yes, the only one** |
| `jobs-documents` | scheduler and private page of the job system, archive: suggestions for documents | no |
| `link-documents`, `link-jobs` | archive or job API and **one** own application that needs it | no |

- **Applications never share a network.** An exception is an own `link-` network with exactly two sides.
- **One port each** on the same host name. For a browser these are different origins, so scripts of one application
  cannot read another one. Cookies ignore ports; the proxy therefore passes on only the cookies of the application.
- **One token per application** for the job API. It sees only its own jobs and may start only the kinds it needs. The two
  sides of the guard have different keys, too.
- **Only Caddy publishes ports**, on 127.0.0.1. It accepts connections from there only: a container that calls the
  proxy directly is refused, so none can pretend to be a known device.
- PostgreSQL has no port on the host any more. Each application has its own role ([ADR 0010](0010-shared-postgresql-instance.md)).
- Nothing uses the network of the host. For Wake-on-LAN the scheduler creates a file, and a unit on the host sends the
  packet.
- The firewall opens ports of the host for the network card of the local network and for `front` by name. Containers
  reach nothing else on the host, and none of them can use it as a way into the tailnet.

## Consequences

- Good: a hacked application reaches the database with its own role, the proxy, which refuses it, and the login page. It
  does not reach the other applications, the host or the internet.
- Bad: **PostgreSQL, Caddy and Pocket ID are in almost every network.** Whoever takes over one of them gets much further. They
  need updates first.
- Bad: separation by containers is weaker than by machines. A hole in the kernel or in Docker breaks it.
- Bad: the scheduler reads foreign websites and has access to the internet and to the job database. It is the most
  exposed part. It could also talk to other devices in the guest network, such as the router.
- Bad: an application that needs the internet or another application needs a change here. That is intended.

## Pros and cons of the other options

### 2. Flat network with passwords

- Bad: protects only services that have a password, and nothing against holes in the applications.

### 3. Virtual machines

- Good: strongest separation. Bad: too much memory and maintenance for a thin client with 16 GB.
