# External LLM Provider Data Policies

Status: **TEMPLATE — not yet filled.** FD4 requires each provider's retention, training-use and processing terms to
be documented **from the provider's current published policy, with a link and the date checked**. Nothing here is
filled from memory. External processing stays disabled (`EXTERNAL_LLM_ENABLED=false`) until the provider used is
documented here and the consent flow exists.

| Field | Anthropic | OpenAI | Google (Gemini API) | OpenAI-compatible host (e.g. OpenRouter / self-hosted vLLM) |
|---|---|---|---|---|
| Policy URL(s) | | | | |
| Date checked | | | | |
| Default retention of API inputs/outputs | | | | |
| Zero-data-retention option? (how to get it) | | | | |
| Used for model training by default? | | | | |
| Processing regions / data residency | | | | |
| Sub-processors | | | | |
| DPA available? | | | | |
| Abuse-monitoring access to content | | | | |
| Decision (allowed for which data classes) | | | | |

Rules:
- `confidential` papers are never sent to any external provider (DB constraint `confidential_never_external`).
- A self-hosted model on institutional GPUs is **not** an option for user data or commercial workloads without
  written institutional permission (FD5). It is allowed for research and evaluation on public benchmark papers only.
- Re-check every provider before launch and whenever a provider updates its terms. Bump `policy_version` in the
  consent text if anything changes.
