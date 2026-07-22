# Behavior Spec: http-ingress

This file is the persistent, versioned source of truth for how an
http-ingress block should BEHAVE -- not just what config keys it needs
(that's in schema_contract.json). Edit this file directly when your
understanding of the requirement changes; every future generation call
for this block_type picks up the latest version automatically.

## Purpose
Receives inbound HTTP requests on a configured host/port/path, wraps
the body into an Envelope, runs it through the flow's pipeline, and
writes the final result back as the HTTP response.

## Behavioral description
- Owns its own HTTP server/listener -- see SKILLS.md connectivity model.
- Synchronous request/response: the HTTP response is not sent until
  the full pipeline (mapper -> egress -> regulator -> ...) returns.
- One block instance = one path. Multiple interfaces sharing a port
  are handled by a Router in front of multiple http-ingress instances,
  not by one http-ingress instance handling multiple paths itself.
- Pipeline TRIGGER, not a pure transform: `handle(envelope)` is a
  trivial passthrough (`return envelope`), present only for Block
  interface compliance -- this block's real work (HTTP<->Envelope
  translation) happens in the request handler, outside `handle()`. The
  request handler calls `run_pipeline(envelope)` directly (set via
  `set_pipeline_runner()`, assigned once by flow_runtime.py's loader)
  to drive the envelope through every block in the flow, and writes
  ITS return value as the HTTP response. This block never references
  another block directly -- see mapper.md's revision history for why.

### Wire format -- wire_format / content_type (optional, default "json")
- Real interfaces vary: some exchange JSON, some exchange XML (e.g. an
  ISO 20022 pacs.028/pacs.002 external hop) or another raw text format
  entirely -- this differs per interface, not per this block's design.
- `wire_format: "json"` (default) -- unchanged original behavior:
  inbound body is parsed with json.loads (400 on malformed JSON),
  response is written with json.dumps and Content-Type: application/json.
- `wire_format: "raw"` -- inbound body is passed through untouched as a
  string (decoded UTF-8) into envelope.payload, no JSON parsing/
  rejection at all; the final chain result is written verbatim as the
  response body with the configured `content_type` (default
  "application/json" -- set it explicitly, e.g. "application/xml", for
  non-JSON wire formats). This is what lets mapper's `input_format:
  "xml"` actually receive a raw XML string downstream of this block --
  previously wire_format was hardcoded to JSON, so a raw XML POST body
  was rejected with HTTP 400 before ever reaching the chain.

## Assumptions (explicit -- revise if wrong)
- Requests are JSON body, POST only, for the hackathon scope, UNLESS
  wire_format is set to "raw" (see above). GET/other methods return
  404, not 405 (kept simple deliberately), regardless of wire_format.
- No inbound authentication in hackathon scope unless creds_ref is set
  in config -- if creds_ref is absent, skip auth entirely, don't fail closed.
- tls_mode defaults to "none" unless explicitly set to "terminate" --
  do not assume "terminate" is the safe default.

## Edge cases this block MUST handle
- Malformed/non-JSON body when wire_format is "json" -> HTTP 400, do
  not crash the listener. Not applicable when wire_format is "raw" --
  any body (including empty) is accepted as-is; structural validation
  of a raw body is schema-validator's job downstream, not this block's.
- The pipeline raising an exception -> HTTP 500 with error detail,
  listener must keep serving subsequent requests (no crash-on-first-error)
- Missing Content-Length header -> treat as empty body, do not hang

## Non-goals (explicitly out of scope for this block)
- Rate limiting, request throttling -- not this block's job
- Multi-path routing -- that's the router block's job, not http-ingress's

## Revision history
- v1 (2026-07-21): initial spec, hackathon scope, single-path synchronous only
- v2 (2026-07-22): added optional wire_format/content_type so this
  block can carry a raw (e.g. XML) external wire format, not just JSON
  -- closes a certification gap the Interface Developer Agent raised
  while drafting an XML-external/JSON-internal interface
- v3 (2026-07-22): migrated from Chain of Responsibility (this block
  held next_block and forwarded to it directly) to Pipeline: handle()
  is now a trivial passthrough; the request handler calls
  run_pipeline() (set via set_pipeline_runner()) instead. Root cause:
  sequencing concerns (next_block, terminal flags) kept leaking into
  individual blocks' own config/logic -- see mapper.md's v5 note for
  the full rationale.
