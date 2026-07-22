# Behavior Spec: router

## Purpose
Generic dispatch-by-key block: given a routing key (e.g. an HTTP path,
or a message header/property for non-HTTP transports), looks up which
flow/chain the request belongs to and dispatches to it. Already
implemented and tested for the HTTP case in the working prototype
(http_blocks.py's Router class) -- this spec generalizes that pattern
and documents it for future regeneration/regression.

## Behavioral description
- ONE router instance, MANY registered routes -- adding flow #N is one
  more registration, not a new router instance. This is what lets
  multiple interfaces share one inbound entry point (e.g. one HTTP
  port, dispatched by path to N independent flows with N independent
  downstream targets).
- register(key, flow_id, next_block) adds a route; dispatch looks up
  the incoming request's key, builds an Envelope tagged with that
  flow_id, and calls next_block.handle(envelope), returning its result.
- Unmatched key -> a clear "no flow registered" error/response, not a
  silent fallthrough to some default flow.
- Audits entry/exit at the router level in addition to whatever the
  matched chain's own blocks audit -- this gives a router-level trace
  even before flow-specific dispatch happens.

## Assumptions (explicit -- revise if wrong)
- The routing key's SOURCE depends on the underlying ingress transport
  (HTTP path for an http-ingress-fronted router; a message property or
  header for MQ/Solace-fronted routers) -- this block itself is
  transport-agnostic; whatever ingress block sits in front of it is
  responsible for extracting the key and building the initial request
  context the router reads from.
- Registration happens at startup/config-load time in hackathon scope
  -- no dynamic route registration at runtime while serving live traffic.

## Edge cases this block MUST handle
- Duplicate registration for the same key -> fail clearly at register()
  time (last-write-wins silently is not acceptable for a clearing path)
- Zero routes registered -> block should still start without crashing,
  but every dispatch will correctly report "no flow registered"
- next_block for a matched route raising an exception -> catch, audit
  the failure, return a clear error rather than crashing the whole router

## Non-goals (explicitly out of scope for this block)
- Owning the actual listener/socket -- that's the ingress block in
  front of it (e.g. http-ingress). Router only dispatches once a
  request has already arrived.
- Load balancing or traffic shaping across multiple instances of the
  same flow -- one route maps to exactly one chain in hackathon scope

## Revision history
- v1 (2026-07-21): generalizes the already-working http_blocks.py Router class
