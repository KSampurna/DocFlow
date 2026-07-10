# ADR-0001: Local single-host MVP over Kubernetes/Terraform from day one

## Status
Accepted

## Context
The reference architecture (Hyperscience/ABBYY Vantage-class systems) runs on
Kubernetes with Terraform-provisioned cloud infrastructure. Standing that up before
any service exists means weeks of infra work before Milestone 1 (ingest + classify)
produces a single correctly-classified document.

## Decision
Build and run the MVP as a Docker Compose stack on a single host. Every service is
still built as an independently deployable container with its own Dockerfile — Compose
just orchestrates them locally instead of a cluster. No infra code is thrown away when
moving to Kubernetes later: a Compose service definition maps close to 1:1 onto a K8s
Deployment + Service.

## Consequences
- Fast iteration: `docker compose up` gives the full pipeline locally.
- No HA, no autoscaling, no multi-region — availability/throughput NFRs are tracked as
  design targets, not measured targets, until a real deployment happens (see
  [nfr.md](../architecture/nfr.md)).
- Terraform/K8s manifests are deferred, not designed against yet — a real cloud
  migration will need to validate assumptions this ADR didn't have to (network
  policies, secrets management, managed DB failover).

## Alternatives considered
- **Full cloud from day one** — rejected; front-loads infra cost before there's a
  pipeline worth deploying.
- **Bare local processes, no containers** — rejected; would make the eventual
  Kubernetes move a bigger rewrite than Compose→K8s is.
