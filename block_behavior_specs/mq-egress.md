# Behavior Spec: mq-egress

## Purpose
Writes the envelope's payload as a message onto a configured IBM MQ
queue -- the "write" side of MQ-based interfaces (e.g. forwarding a
transformed message onward to a downstream system via MQ instead of HTTP).

## Behavioral description
- Owns its own queue connection and PUT mechanism -- see SKILLS.md
  connectivity model.
- mode is always "write" for this block_type. Config's mode key should
  be validated at init; fail fast if mode != "write".
- Synchronous PUT: confirms the message was accepted by the queue
  manager before returning. Does not fire-and-forget.
- Unlike http-egress, MQ PUT typically has no inline "response" --
  after a successful PUT, this block returns the envelope unchanged
  (payload as sent) rather than replacing it with a reply, unless a
  request/reply queue pair is explicitly configured (out of scope for
  hackathon unless noted otherwise in block_description).

## Assumptions (explicit -- revise if wrong)
- Uses pymqi (native MQ Client dependency, same caveat as mq-ingress).
- queue_manager, queue_name, creds_ref all required in config.
- Message persistence (persistent vs non-persistent MQ message) is not
  separately configurable in hackathon scope -- defaults to whatever
  pymqi's default MQPMO behavior is; document this default explicitly
  in code comments rather than leaving it implicit.

## Edge cases this block MUST handle
- Queue full / PUT rejected by queue manager -> raise a clear error,
  do not silently drop the message
- Connection lost mid-PUT -> raise, let the caller/orchestrator decide
  on retry policy (this block does not retry itself)
- Empty/None payload -> reject at handle() with a clear error rather
  than PUTting an empty message silently

## Non-goals (explicitly out of scope for this block)
- Request/reply correlation over MQ -- treat as a future enhancement,
  not built in the hackathon-scope version unless explicitly requested
- Retry/backoff -- same reasoning as http-egress, belongs elsewhere

## Revision history
- v1 (2026-07-21): initial spec, hackathon scope, single PUT, no request/reply
