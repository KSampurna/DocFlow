# ADR-0004: Redis Streams for MVP, Kafka/SQS+SNS as the production path

## Status
Accepted

## Context
The spec calls for Kafka or SQS+SNS as the event backbone. Both are correct at
enterprise scale but heavy to run for local development: Kafka needs a multi-broker
mental model (and ZooKeeper or KRaft) even for a single-node dev setup; SQS+SNS
requires either real AWS or a fidelity-limited local emulator (LocalStack).

## Decision
Use Redis Streams for the MVP message bus. Consumer groups give the same
at-least-once, multiple-consumer semantics services will rely on with Kafka/SQS, in one
lightweight container. The publish/consume/ack interface used by services
(`publish(topic, event)`, `consume(topic, group)`, `ack(message_id)`) is written as a
thin abstraction so swapping the implementation to Kafka or SQS+SNS later doesn't touch
service code.

**Scope of the bus (important):** the bus does **not** drive the core pipeline sequence.
Temporal owns "what runs next" and calls services as activities
([ADR-0005](0005-workflow-orchestration.md)). The bus carries only (a) ingestion intake
events (`document.received`, which starts a workflow) and (b) fan-out of state-transition
events to observability/audit. This avoids two competing sources of truth for sequencing
— see [high-level-architecture.md](../architecture/high-level-architecture.md),
"Control flow."

## Consequences
- One extra container (Redis) instead of a Kafka cluster or AWS dependency for local
  dev.
- Redis Streams lacks Kafka's log compaction and long-retention replay guarantees —
  acceptable for MVP since nothing yet depends on replaying weeks-old events, but a
  real constraint to revisit if the Feedback Loop ever needs to reprocess historical
  extraction events at volume.
- Throughput ceiling is far below Kafka's — matches the MVP-measured NFR target (300–500
  docs/hour), not the enterprise design target (10k docs/hour), which is exactly the
  gap this ADR is explicit about not closing yet.

## Alternatives considered
- **Kafka locally (single-broker KRaft mode)** — rejected; still heavier to run/debug
  than Redis for the value it adds before there's a multi-service consumer fan-out
  problem to solve.
- **RabbitMQ** — comparable weight to Redis Streams; Redis preferred since it's already
  needed for confidence/rate-limit caching elsewhere, avoiding a second stateful
  service.
- **Postgres-as-queue (SKIP LOCKED polling table)** — rejected as the primary bus;
  simpler still, but doesn't exercise the pub/sub-with-consumer-groups pattern the
  production Kafka/SQS design depends on, so it would hide integration issues that
  should surface now.
