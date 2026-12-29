# ADR-001 · Start with a managed WooCommerce agency pilot

Proposed · 2026-12-21 · Owner: founder

## Context

An agency maintaining several stores needs repeatable evidence after releases.
We can check three public signals today. Will agencies pay for review and a
follow-up check when they can run tools themselves? Demand is unproven.

## Decision and alternatives

Offer one authorized staging host, a reviewed English report and one retest
within seven days for a proposed €149 one-time fee. Validate pricing before
quoting. A free CLI alone costs less but cannot test willingness to pay.
A four-module subscription adds identity, billing and sensitive data before
we know if audits recur. Defer that investment and keep the repositories separate.

## Delivery sequence and stop conditions

1. Founder records the agency, authorized store representative, exact host,
   approved paths, expiry, retest window and agreed recipient outside Git.
   Verify the agency can authorize the store. Stop if scope is unclear.
2. Operator follows the README in an isolated shell per store. Dry-run first.
   Use separate private output locations per run. Do not collect credentials,
   order data or documents. Exit 2 stops delivery. Review exit 1 manually.
3. Review Store API discovery, UCP version shape and one product. Confirm
   whether UCP is expected. Treat timeouts as unknown. Report limitations,
   one prioritized action and a named owner. Never certify checkout or security.
4. Deliver privately to the agreed recipient. Repeat with valid authorization
   after the change. Compare all three outcomes and record analyst minutes,
   direct cost, payment and repeat demand. Agree on retention before collection.
   Stop new runs on withdrawal and follow the agreed retention policy.

## Consequences and release gates

AgentReady owns checks and evidence. Cloud owns outbound policy and later
workspace access, scheduling and history. CommerceFlow and KnowledgeCore stay
optional and disconnected from pilot scans. No shared production database.

Before hosted access, enforce network egress controls, verify staging routes,
bound concurrency and test tenant isolation across store, run and report.
Verify code and asset rights, terms and retention before commercial distribution.
Rollback by disabling intake and scheduled work, retaining the operator workflow.

After 10 qualified conversations in 30 days, require two paid pilots before
building a dashboard. Target at most 90 minutes total analyst time per pilot.
Test recurring monitoring only if at least one buyer requests a further paid
check. Otherwise revisit the offer. Open questions include budget owner,
existing QA cost and whether the report changes a release decision.
