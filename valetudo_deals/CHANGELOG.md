# 0.4.0

- Strict supported-brand/robot-vacuum gate, expanded automatic unsupported-brand filtering, and conservative rejection of unfamiliar named brands in generic headings.
- Prioritize vague robot listings for image analysis; index Valetudo reference photos independently of OCR success.
- Reject unsupported brands found by OCR and avoid cross-brand visual guesses on named-brand listings.
- Cap image-match metadata at 2,000 records, expiring positive results after seven days and empty results after one day; photos remain RAM-only.
- Image recognition enabled by default for new installs, 12 photo-reviewed listings per scan by default.
- Inconclusive cheap candidates go to the dashboard's Needs review history instead of Signal by default. Toggle alert_unidentified in HA to restore text-only generic alerts.

# 0.3.1

- Always block Roomba, iRobot, Ecovacs and Deebot in listing titles, descriptions and brand-bearing URL slugs.
- Add a persistent, editable word and phrase filter in the sidebar. Matching ignores capitalization and accents, supports partial words and never runs user regex.
- Recheck pending and queued listings before notifications, including changes made during a scan.

# 0.3.0

- Supervisor ingress dashboard and Home Assistant sidebar entry.
- Editable price ceilings, exceptional-only and enabled switches for every model, with search, live save and reset to YAML settings.
- Recent deal history, scanner status and manual scan requests (one per minute, respecting network backoff).
- Persist dashboard edits and history locally across restarts.
- Apply current model settings to queued notifications and image matches; reject explicit Roomba and Ecovacs ads.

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
