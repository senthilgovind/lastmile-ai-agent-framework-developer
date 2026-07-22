# Behavior Spec: solace-egress

## Purpose
Publishes the envelope's payload as a message to a configured Solace
PubSub+ topic -- the Solace-broker counterpart to mq-egress.

## Behavioral description
- Owns its own broker session and publish mechanism -- see SKILLS.md
  connectivity model.
- Synchronous-style confirm: waits for the broker to acknowledge
  publish (per the library's ack mechanism) before returning, rather
  than fire-and-forget, matching the correctness-over-latency stance
  used for http-egress/mq-egress.
- After a successful publish, returns the envelope unchanged (payload
  as sent) -- pub/sub has no inline "response" the way HTTP request/
  response does.

## Assumptions (explicit -- revise if wrong)
- Uses the Solace PubSub+ Python API (solace-pubsubplus package).
- broker_url, vpn_name, topic, creds_ref all required in config.
- Message persistence/QoS uses the library's default publish mode
  unless block_description for a specific call says otherwise --
  document the default explicitly in code comments.

## Edge cases this block MUST handle
- Broker unreachable at publish time -> raise a clear error, do not
  silently drop the message
- Publish rejected/nacked by broker -> raise, do not treat as success
- Empty/None payload -> reject at handle() with a clear error rather
  than publishing an empty message silently

## Non-goals (explicitly out of scope for this block)
- Retry/backoff -- same reasoning as the other egress blocks, belongs
  in orchestration/policy layer, not hardcoded here
- Request/reply correlation over Solace

## Revision history
- v1 (2026-07-21): initial spec, hackathon scope, single publish, ack-confirmed
