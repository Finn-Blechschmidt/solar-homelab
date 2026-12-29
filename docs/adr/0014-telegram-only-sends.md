# 0014: Telegram only sends

- **Status:** accepted (tested in a VM, to be verified on the mini PC)
- **Date:** 2026-12-29
- **Supersedes:** the Telegram parts of [0005](0005-job-processing.md) and
  [0012](0012-login-read-confirmation-and-lock.md)

## Context and problem statement

One bot answered questions and reported failures, another one confirmed browsers and locked the server. So a program
on the server followed instructions that came in from outside, and a Telegram account was part of the access control.
The owner wants to keep Telegram for two things only: the morning briefing and a message when somebody signs in.

## Decision drivers

- Nothing that arrives through Telegram may have an effect on the server
- A stolen Telegram account or bot token must not open anything
- Messages have to reach a phone without another app

## Considered options

1. **Two bots that only send**, everything else on pages behind the passkey
2. One bot that sends both and still accepts a few commands
3. No Telegram, only pages and e-mail

## Decision

Chosen option: **1**.

| Bot | Belongs to | Sends |
|---|---|---|
| Briefing | `job-scheduler` | The morning briefing, to one person |
| Sign-ins | `homelab-guard` | Sign-in to an application or over SSH, new browser waiting or confirmed, unknown device, changed sign-in methods |

Both programs know only the method `sendMessage` or its counterpart for audio. They never ask Telegram for messages,
register no address where Telegram could deliver any, and send no buttons. Each token is known only to the program that
uses it.

What the bots did before moves:

| Before | Now |
|---|---|
| Tap a number to confirm a browser | Type the number on the server page, from a browser that is already confirmed. The very first one: `homelab-guard approve <number>` on the host |
| Lock button and `/lock` | Lock on the server page, with a second step |
| Messages about failures, restarts and locks | Server page, and one line in the briefing ([ADR 0017](0017-monitoring.md)) |
| Questions to the language model | Private page of the job system |

Everybody with a `chat_id` gets the messages about the own account, administrators all of them. A person without one
still sees the own sign-ins on the server page. Messages that could not be delivered for 24 hours are dropped; the
record on the server keeps them.

## Consequences

- Good: whoever takes over the Telegram account sees old messages, nothing more. There is no way in through it.
- Good: the guard needs no Telegram to work. Without a token it only sends nothing.
- Bad: locking needs a device in the tailnet with a confirmed browser. Without one, only SSH or pulling the plug is
  left. Everybody should therefore put the server page on the home screen of the phone.
- Bad: the message comes after the sign-in, and only a person can decide whether it was wrong.
- Bad: Telegram can read what is sent. Messages about sign-ins contain person, application, device and time. The
  briefing contains what it is about; the job system leaves out the titles of appointments unless told otherwise.
- Bad: whoever steals a token can write in the name of the bot. Revoke it with BotFather. No message ever asks for a
  password, a number or a tap; one that does is forged.

## Pros and cons of the other options

### 2. A few commands

- Good: locking from any phone. Bad: the server keeps following a third party, and every new command is a new risk.

### 3. No Telegram

- Good: one party less. Bad: e-mail needs a server or an account with a password, and is seen later.
