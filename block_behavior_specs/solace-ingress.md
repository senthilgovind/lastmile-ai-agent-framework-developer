# Behavior Spec: solace-ingress

## Purpose
Subscribes to a Solace PubSub+ topic, wraps each received message into
an Envelope, and runs it through the flow's pipeline -- the
Solace-broker counterpart to mq-ingress for interfaces that use the
org's second messaging backend instead of IBM MQ.

## Behavioral description
- Owns its own broker session and topic subscription -- see SKILLS.md
  connectivity model.
- Event-driven by nature (Solace's client libraries are typically
  callback/event based, unlike MQ's poll-based MQGMO_WAIT stand-in) --
  the generated block should use the library's native event/callback
  mechanism rather than a manual polling loop, since Solace doesn't
  have the same "trigger-monitor vs blocking GET" tradeoff MQ has.
- One message in, one Envelope out, one call to the flow's
  run_pipeline() per message -- no batching in hackathon scope.
- Pipeline TRIGGER, not a pure transform, same shape as http-ingress:
  handle(envelope) is a trivial passthrough; the subscription
  callback calls run_pipeline() directly (set via
  set_pipeline_runner()) and acts on its return value. Never
  references another block directly.

## Assumptions (explicit -- revise if wrong)
- Uses the Solace PubSub+ Python API (solace-pubsubplus package).
- broker_url, vpn_name, topic, creds_ref are all required in config.
- Message body is assumed text/JSON-convertible, same caveat as
  mq-ingress regarding binary payloads being a known gap.
- Exactly one topic subscription per block instance in hackathon scope
  -- multi-topic fan-in is out of scope unless block_description says
  otherwise for a specific call.

## Edge cases this block MUST handle
- Broker unreachable / VPN auth failure at init -> fail block init
  clearly, do not retry silently forever
- Malformed message body -> audit_log and skip rather than crashing
  the subscription callback
- The pipeline raising mid-message -> catch, audit_log the failure,
  keep the subscription alive for subsequent messages
- Broker connection drop after successful init -> document the
  reconnection behavior explicitly in code comments (auto-reconnect
  vs fail-and-require-restart) rather than leaving it implicit

## Non-goals (explicitly out of scope for this block)
- Guaranteed/persistent messaging QoS configuration nuances -- use the
  library's sensible defaults and document them, don't hand-tune
  hackathon scope
- Multi-topic wildcard subscriptions

## Revision history
- v1 (2026-07-21): initial spec, hackathon scope, single-topic, event-driven
- v2 (2026-07-22): updated to the Pipeline execution model (this
  block_type was never actually generated, so this is a spec
  correction, not a code migration) -- see block_behavior_specs/
  mapper.md's v5 entry for why every block_type moved off
  Chain-of-Responsibility next_block wiring
