# Behavior Spec: mq-ingress

## Purpose
Receives messages from an IBM MQ queue, wraps each into an Envelope,
and runs it through the flow's pipeline, matching the "read" side of
the org's MQ-based interfaces.

## Behavioral description
- Owns its own queue connection and listening mechanism -- see
  SKILLS.md connectivity model. In production this is the
  trigger-monitor pattern (MQ-native, event-driven). For hackathon
  scope, a blocking GET with MQGMO_WAIT is an approved stand-in --
  this substitution must be clearly commented in the generated code,
  not silently presented as the production pattern.
- mode is always "read" for this block_type (mq-egress handles
  write/lookup) -- config's mode key should be validated at init,
  fail fast if mode != "read".
- One message in, one Envelope out, one call to the flow's
  run_pipeline() per message -- no batching in hackathon scope.
- Pipeline TRIGGER, not a pure transform, same shape as http-ingress:
  handle(envelope) is a trivial passthrough; the message-receiving loop
  calls run_pipeline() directly (set via set_pipeline_runner()) and
  acts on its return value. Never references another block directly.

## Assumptions (explicit -- revise if wrong)
- Uses pymqi, which binds to native IBM MQ Client libraries -- this is
  NOT a pure-Python implementation. OS-level native client install is
  a real prerequisite, not something this block can work around.
- queue_manager and queue_name are both required; creds_ref points to
  a vault-style credential reference, never a raw username/password in config.
- Message body is assumed to be text/JSON-convertible. Binary/MQRFH2-
  wrapped messages are a known gap for hackathon scope.

## Edge cases this block MUST handle
- Queue unreachable / MQ connection failure at init -> fail block init
  with a clear error, do not silently retry forever
- Empty queue / wait timeout -> this is normal, not an error; loop and
  wait again, don't crash
- Malformed message body -> log via audit_log and skip/dead-letter
  rather than crashing the listener loop entirely
- The pipeline raising an exception mid-message -> catch, audit_log the
  failure, continue listening for the next message (one bad message
  should not kill the listener)

## Non-goals (explicitly out of scope for this block)
- True trigger-monitor integration -- documented as a known
  hackathon-scope simplification, not implemented here
- Solace connectivity -- entirely separate block_type (solace-ingress)

## Revision history
- v1 (2026-07-21): initial spec, hackathon scope, MQGMO_WAIT stand-in for trigger-monitor
- v2 (2026-07-22): updated to the Pipeline execution model (this
  block_type was never actually generated, so this is a spec
  correction, not a code migration) -- see block_behavior_specs/
  mapper.md's v5 entry for why every block_type moved off
  Chain-of-Responsibility next_block wiring
