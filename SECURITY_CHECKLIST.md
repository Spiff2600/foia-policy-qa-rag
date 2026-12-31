# Adoption checklist: security and compliance

This is a checklist for the person who wants to run this code on real documents.
It is not a list of unfinished work in this repo. The repo is a reference, and
these items are outside what a reference can do for you. Work through them with
your security and records staff before any real data goes in.

Start with [docs/threat-model.md](docs/threat-model.md). Its last column is the
longer version of this list.

## What the repo already does

For context, so you know what you are building on. Each of these has tests.

- Access labels on every passage, and no indexing without a label.
- Search trimmed to the caller's groups on all three backends.
- One audit line per question, and no answer when the log cannot be written.
- Flags on passages that read like instructions, and those passages kept from
  the model.

## What you must do

Identity and access

- [ ] Replace `identity.resolve_caller` with validation of a signed token from
      your identity provider. The shipped version trusts a header.
- [ ] Decide where group membership comes from (token claims or a directory
      lookup) and how fast a removal takes effect.
- [ ] Feed `access.json` from the system that owns the documents' permissions,
      and re-run ingest when they change.
- [ ] Role-based access for the people who run this (PIM, least privilege).
- [ ] Restrict who can edit the labels, the index and the audit log.

Environment and data

- [ ] Environment: GCC / GCC High / DoD IL5/IL6 as applicable.
- [ ] Data egress controls and private networking.
- [ ] Confirm the model and embedding services are approved for the most
      sensitive document a caller could be shown.
- [ ] Secret management (Key Vault) and key rotation.
- [ ] Protect `index/` at rest. It holds every passage in plain text.

Logging

- [ ] Audit logs and retention (Sentinel/KQL queries). Ship `logs/audit.jsonl`
      to a store the API account cannot rewrite.
- [ ] Decide whether to log question text (`AUDIT_LOG_QUESTIONS`). Read record 7
      in [docs/decisions.md](docs/decisions.md) first.

Model behavior

- [ ] Model usage policies (prompt filtering, red-team tests). Run hostile
      documents against the model you will use. This repo does not.
- [ ] Content safety and guardrails.
- [ ] Keep a person in every release or withholding decision.

Evaluation and approval

- [ ] Write a golden set from your own documents and questions. See
      [EVAL_PLAN.md](EVAL_PLAN.md).
- [ ] ATO impact assessment and documentation.
