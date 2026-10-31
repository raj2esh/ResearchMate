# Consent Text Draft: External AI Processing (policy_version `2026-10-draft-1`)

Status: **draft, not legal advice.** Have it reviewed before public launch. Recorded in `user_consents` with
`consent_type = 'external_llm_processing'` and this `policy_version`.

---

**Allow AI processing of your papers?**

ResearchMate can answer questions and extract experiment settings using AI models from external providers
(currently: _[provider list from docs/provider_policies.md]_).

If you turn this on:
- Relevant passages of papers you upload (not necessarily the whole file) are sent to these providers to generate
  answers and extractions.
- Providers process this text under their own terms: _[retention summary per provider]_. We have selected settings
  that _[do not allow / limit]_ use of your data for training.
- We store the results (extracted values, citations, answers) in your private account.

Do **not** enable this for confidential, unpublished, embargoed or otherwise restricted documents unless you are
authorized to share them with third-party processors. When you upload a paper, mark it **Confidential** to keep
it out of external AI processing entirely. Confidential papers still get parsing, search and rule-based extraction.

You can turn this off at any time in Settings. Turning it off stops all future external processing immediately.
It cannot recall text already processed by a provider.

[ ] I understand and allow external AI processing for papers I mark as public/published.

---

Implementation notes:
- Default off; the upload form asks for the classification (`public` | `confidential`) every time.
- Revoking consent sets `revoked_at` and immediately blocks queued external calls for that user.
- The settings page shows the current provider list and links to `provider_policies.md` content.
