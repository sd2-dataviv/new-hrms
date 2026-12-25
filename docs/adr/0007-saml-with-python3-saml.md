# 0007. SAML 2.0 sign-in with python3-saml

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (§66 phase 6 decision 5)

## Context
OIDC sign-in exists (Phase 17 B). The client's architecture asks for SAML or OIDC; some identity providers (ADFS,
older set-ups) give SAML only. A SAML answer is a signed XML document: checking it by hand risks the classic
mistakes (signature wrapping, external entities, a missing audience or InResponseTo check).

## Options considered
1. **signxml and our own checks** — pure Python on lxml, but every SAML rule written and reviewed here.
2. **python3-saml (OneLogin)** — the checks in one maintained library; needs `xmlsec` (wheels for Linux and Windows)
   and a matching `lxml`.

## Decision
Option 2, pinned with its dependencies (`python3-saml 1.16.0`, `xmlsec 1.3.18`, `lxml 6.2.1`, `isodate`), strict
mode, SP-initiated only, signature required on the response or the assertion, replay table for assertion ids. The
checked answer is handed to the browser that started the sign-in through the existing `/sso/callback` (cookie bound).

## Consequences
- Positive: well-tested checks; the sign-in page and callback are the same as for OIDC.
- Negative / trade-offs accepted: a native dependency (`xmlsec` and `lxml` must bundle the same libxml2: upgrade
  them together and run the SAML tests); no single logout or IdP-initiated sign-in.
- Follow-up actions: none.

## References
- `backend/app/services/saml.py`, `backend/tests/test_platform_hardening_66_6.py`
