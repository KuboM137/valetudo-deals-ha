# 0.2.1

- Reject accessory-only listings in both text and photo matching, including filters, replacement parts and accessory bundles; retain complete robots sold with extras or for repair.
- Prefer the actual listing heading over surrounding description text.
- Remove old accessory offers from the persistent notification queue.
- Allow documented Hugging Face model storage hosts while keeping HTTPS, checksum and size validation.
- Report safe download diagnostics and keep OCR active if the CLIP encoder is unavailable.

# 0.2.0

- Experimental optional local image matching against 50 Valetudo model photo strips.
- Local OCR, configurable similarity/margin, bounded image work, and persistent derived caches.
- Authorized extra reference image/gallery URLs, including unsupported-model counterexamples.
- Default text mode and existing Signal notifier preserved; no raw seller photos stored.

# 0.1.0

- Initial experimental HAOS app, locally built for amd64 and aarch64.
- 50 model entries, price thresholds, generic robot offers and price-drop alerts.
- Dedicated legacy Home Assistant notification action, persistent state and dry-run mode.
