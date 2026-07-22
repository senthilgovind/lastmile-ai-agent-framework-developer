# Behavior Spec: http-egress

## Purpose
Sends the envelope's payload as an outbound HTTP request to a
configured target (e.g. a regulator endpoint), waits for the response,
and returns it as the envelope's new payload.

## Behavioral description
- Owns its own outbound connection/session handling -- see SKILLS.md
  connectivity model. Does not rely on any shared/pooled connection
  managed elsewhere.
- Synchronous call: blocks until the target responds or times out.
  Does not fire-and-forget.
- POST only for hackathon scope. JSON body in and JSON body out by
  default (wire_format: "json"); see wire_format below for raw formats.
- On success, replaces envelope.payload with the target's response
  body (this is how the regulator's ack gets back to the original caller).
- Pipeline block: `handle()` always just returns the envelope -- it
  never references or calls another block. A reply that needs
  reshaping (e.g. via a second mapper) is simply the next entry in the
  flow spec's block list; flow_runtime.py's orchestrator runs it next,
  no forwarding logic needed in this block at all.

### Wire format -- wire_format / content_type (optional, default "json")
Symmetric to http-ingress's option, for the same reason: some
interfaces have an external hop that isn't JSON (e.g. this block
sending JSON to an internal app, or a different instance of this block
sending/receiving XML to an external one within the same interface).
- `wire_format: "json"` (default) -- unchanged original behavior:
  outbound body is json.dumps'd, inbound response is json.loads'd (with
  the existing non-JSON-response fallback to raw text below).
- `wire_format: "raw"` -- outbound body is envelope.payload sent as a
  raw string (UTF-8) with the configured `content_type` (default
  "application/json" -- set it explicitly for non-JSON, e.g.
  "application/xml"), and the response is NOT json.loads'd -- it's
  decoded straight into envelope.payload as a string.

## Assumptions (explicit -- revise if wrong)
- Target is reachable via plain HTTP or HTTPS per tls_mode -- no mTLS
  client cert handling in hackathon scope even if tls_mode says
  "terminate" upstream; that's a known gap, not silently ignored.
- timeout_ms is always provided in config; if absent, do NOT invent a
  default silently -- fail block init instead.
- creds_ref is optional -- if absent, send the request unauthenticated.

## Edge cases this block MUST handle
- Target unreachable (connection refused/DNS failure) -> raise a clear
  error that the router/ingress can turn into HTTP 500, do not hang
- Timeout exceeded -> same as above, distinct error message
- Target returns non-2xx status -> still pass the body through as
  payload (the regulator's rejection reason IS useful data, don't
  swallow it), but flag it in audit_log as a non-2xx response. EVERY
  response outcome is recorded to audit_log, not just non-2xx ones --
  event 'response_received' for 2xx, 'non_2xx_response' otherwise,
  both carrying status_code -- so a downstream logger block's
  from_audit_log field mode can derive a real success/failed status
  rather than only ever seeing failure signals.
- Target returns non-JSON body when wire_format is "json" -> pass
  through as raw text rather than crashing on json.loads. Not
  applicable when wire_format is "raw" -- the response is always
  decoded as text, never parsed.

## Non-goals (explicitly out of scope for this block)
- Retry/backoff logic -- if this is needed, it belongs in the
  orchestration layer or a wrapping policy, not hardcoded into every
  egress block
- Connection pooling/keep-alive optimization -- correctness over
  latency for a clearing path, per the earlier Kong-vs-Apigee framing

## Revision history
- v1 (2026-07-21): initial spec, hackathon scope, single-target synchronous POST only
- v2 (2026-07-22): added optional wire_format/content_type (raw wire
  formats, e.g. XML) and optional next_block chaining (a block can now
  run on the reply before it returns up the chain) -- closes a
  certification gap the Interface Developer Agent raised while
  drafting an XML-external/JSON-internal interface
- v3 (2026-07-22): audit_log now records EVERY response outcome
  (success or failure), not just non-2xx ones -- a prerequisite for
  logger's from_audit_log field mode to derive a real status, since it
  previously had no way to distinguish "succeeded" from "no egress call
  observed yet"
- v4 (2026-07-22): migrated from Chain of Responsibility (optional
  next_block/set_next_block this block called directly) to Pipeline:
  handle() now always just returns the envelope. flow_runtime.py's
  orchestrator owns what runs after this block -- see mapper.md's v5
  note for the full rationale.
