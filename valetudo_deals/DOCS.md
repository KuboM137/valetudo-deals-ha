# Dashboard

After installing or updating to 0.3.0, start the app and enable **Show in sidebar** on its Info page, or click **Open Web UI**.

The **Model prices** tab shows all supported model names, maximum prices in euros, enabled switches and exceptional-only settings. Edit one or more entries and click **Save changes**. Changes apply to the next scan without a restart; the dashboard settings take precedence over YAML price overrides for edited models. **Restore YAML prices** clears dashboard overrides and returns to the current add-on configuration. Disable a model to exclude it from text and image results (including free offers). The exceptional-only switch requires a known price within the selected limit.

The **Word filter** tab shows the allowed catalog brand families and automatically blocked brands and lets you add up to 100 additional words or phrases, one per line (up to 80 characters each). Custom filters are case- and accent-insensitive substring matches of the normalized title and description. Built-in brands also check the URL slug and common spellings. Saving applies without a restart; queued alerts are rechecked before delivery. A broad word may hide legitimate listings, for example if a seller mentions it while comparing two robots.

The **Recent deals** tab shows matches recorded after installing 0.3.0, including dry runs and notification submissions. **Needs review** shows cheap generic candidates without a supported-model identification; these do not trigger Signal by default. A submitted alert indicates that Home Assistant accepted its service call, not that Signal received it. Up to 200 entries are stored locally. **Scan now** requests a scan; it does not bypass backoff or start concurrent scans.

The dashboard is admin-only through Home Assistant ingress; no host port is opened. Notification target, scan interval, image recognition and dry-run mode remain in the native app Configuration tab. Price edits and history persist in /data.

# Configuration

1. Configure any existing legacy Home Assistant notification action (e.g. Signal).
2. In app Configuration, enter its exact service name as notify_action (default notify.signal_valetudo). Start the app.
3. Inspect the logs for listing matches and parse/network errors. Dry run is on initially: it never sends alerts, and its temporary deduplication history is separate from live mode.
4. Set dry_run to false, save, and restart when you are ready for alerts. Disable any previous watcher automation to avoid duplicates.

Signal users can create a dedicated group in their phone app, add HA's separate Signal identity, obtain the full group ID via the REST API `GET /v1/groups/{HA sender number}`, then add a separate notifier to the existing HA notify list. Reuse the existing Signal REST URL and sender secrets; store the group ID locally in secrets.yaml. Example:

```yaml
notify:
  - name: signal_valetudo
    platform: signal_messenger
    url: !secret signal_api_url
    number: !secret signal_sender_number
    recipients:
      - !secret signal_valetudo_group_id
```

More details: [official Signal integration](https://www.home-assistant.io/integrations/signal_messenger/) and [Signal REST API group instructions](https://github.com/bbernhard/signal-cli-rest-api/blob/master/doc/HOMEASSISTANT.md).

## Brand and image-first filtering (0.4)

Only advertised supported-brand/model names or genuinely generic robot-vacuum descriptions (such as "robotický vysávač") are eligible. A catalog brand is not a guarantee of model compatibility. The automatic blocklist includes common unsupported brands and the scanner rejects unfamiliar brand-like words in generic headings. An explicitly declared unknown brand, e.g. "značka Acme", also rules out a listing. Ambiguous wording may be missed; a completely unlabeled robot cannot be reliably classified as unsupported from text alone.

The scanner prioritizes vague candidates for bounded image analysis and uses OCR to reject recognized unsupported brands. CLIP comparisons are still heuristic, not proof of compatibility. Cheap generic listings without a model match are saved in Needs review, but are not notified unless **alert_unidentified** is enabled. Exact recognized supported model names still alert in text mode when within configured prices.

Image recognition is on by default for new installations. Existing users retain their selected options; set `image_recognition: true`, `vision_listings_per_scan: 12`, and `alert_unidentified: false` for the image-first policy.

## Options

| Option | Default | Description |
|---|---|---|
| dry_run | true | Preview matches in logs without sending. |
| scan_interval_minutes | 5 | Time to wait between scans, minimum 5 minutes. |
| notify_action | notify.signal_valetudo | Legacy notify service name; use a notifier with its recipient already configured. |
| recent_pages | 2 | How many recent category pages to inspect per scan. |
| history_pages | 47 | Highest historical page index, rotated over time. Zero is first page. |
| unknown_model_limit | 35 | EUR maximum for generic, unidentified robot listings. |
| alert_unidentified | false | Also send generic, unidentified listings to Signal instead of only keeping them for manual review. |
| include_negotiable_known | true | Also report supported-model listings with unknown or negotiable prices, except exceptional-only models. |
| max_messages_per_scan | 8 | Maximum offers in a single notification batch. |
| price_overrides | [] | Model-specific prices and strict numeric-price-only alerts; see example. |

The full initial price table is in [models.json](models.json). These are editable alert estimates, not market valuations. All 50 models from the official supported list as of 2026-12-30 are represented by name/aliases. Match does not guarantee rootability—check the serial, revision and board. Review [Valetudo supported robots](https://valetudo.cloud/pages/general/supported-robots/) before buying.

Example configuration for owners who have already rooted six models:

```yaml
price_overrides:
  - model: Roborock S5
    max_price: 15
    exceptional_only: true
  - model: Roborock S6
    max_price: 20
    exceptional_only: true
  - model: Roborock S7
    max_price: 35
    exceptional_only: true
  - model: Xiaomi Vacuum-Mop P
    max_price: 10
    exceptional_only: true
  - model: Dreame L10 Pro
    max_price: 20
    exceptional_only: true
  - model: Xiaomi Vacuum-Mop 2 Ultra
    max_price: 25
    exceptional_only: true
```

## Privacy and permissions

The add-on only reads public listing pages and calls the configured Home Assistant notify action. It never contacts sellers, buys items, or collects seller phone numbers. No extra host mounts, ports, Docker access, or privileged mode. Core API access is required to send the notification; Supervisor's token grants broad HA administrator access, so only install code you trust. The token stays in the app environment and is never sent to Bazoš. Group IDs and phone numbers are never needed in the public repository.

## Limitations

This release scans the Vysávače category nationwide, not all other Bazoš categories. It uses public listing cards because live RSS field coverage could not be verified. Prices and model titles can be ambiguous, and Bazoš may change its layout or block requests. The scanner backs off when pages fail; it should not be used to circumvent access restrictions. A price decrease is found when the page containing the listing is next scanned. Existing listing IDs are deduplicated and stored in HA's persistent /data. A new ad ID is considered a new listing. Notification submissions are retried if the HA service call fails; if delivery is uncertain, retries could cause duplicates. A successful HA API response does not itself guarantee Signal delivery.

Live website access and Supervisor installation are not yet tested. The release is experimental. Use dry run first.

## Optional local image recognition (0.2.0)

Enable in Configuration, initially with dry_run enabled:

```yaml
image_recognition: true
recognize_unknown_models: true
ocr_model_labels: true
verify_named_models: true
vision_scan_generic: true
vision_price_limit: 300
vision_listings_per_scan: 12
vision_photos_per_listing: 3
vision_similarity_percent: 78
vision_margin_percent: 3
vision_cpu_threads: 2
extra_references: []
```

- Eligible advertisements with supported brand names or generic robot-vacuum descriptions with numeric prices at or below vision_price_limit can be examined independently of the ordinary EUR 35 generic alert limit. A possible model is still subject to its own price/exceptional-only ceiling. Unknown-price review is subject to the known-model negotiable-price setting. Explicit unsupported model names are not automatically relabelled.
- Fetches only public Bazoš listing photos matching the listing ID. Tries up to the configured photo count. If the photo layout changes or a request fails, text matching continues.
- OCR uses local Tesseract to extract matching names or model codes already present in models.json. It does NOT prove a supported hardware revision or retain raw OCR text.
- A pinned quantized CLIP image encoder ([Xenova/clip-vit-base-patch32](https://huggingface.co/Xenova/clip-vit-base-patch32), MIT license, approximately 89 MB) downloads once on demand and is checksum-verified. No cloud inference service. ONNX Runtime uses CPU.
- The [Valetudo supported robots page](https://valetudo.cloud/pages/general/supported-robots/) supplies 50 model-specific photo-strip URLs in references.json. Images are downloaded on demand, split into view crops, converted to embeddings and discarded. No third-party photos are bundled in GitHub. Reference indexing is incremental, up to 8 new URLs per scan; visual guesses begin only once at least 40 supported model references are indexed. OCR can operate earlier.
- A match needs a minimum cosine similarity and separation from the second-best distinct model. Scores are heuristic similarities, NOT calibrated probabilities. Named ads retain their existing title/model evidence: images add a note, never override it. A guessed model is explicitly labelled "Possible match". Check the underside label, SoC/revision and rooting instructions independently. Uncertain generic ads under the existing generic price cap go to Needs review unless alert_unidentified is enabled. A specific guessed model over its ceiling is rejected.
- Reference vectors, model weights and derived listing results are cached under /data/vision. Raw seller photos are not stored or uploaded. Results expire after seven days; no-image results after one day, with a hard cap of 2,000 listing-result records. Listing and reference photos are processed in RAM only; no photo archive is created. Image analysis increases CPU, memory, bandwidth and container size; image recognition is enabled by default for new installations. Initial model/index download can take several scans.
- The image recognizer uses supported-model photos by default. To improve rejection, add authorized reference pictures of visually similar unsupported models under their *distinct unsupported model names*. These become negative candidates. A winning unsupported reference does not create a matched-model alert.

### Teardown galleries and permission

Dennis Giese's [Robotinfo](https://robotinfo.dev/) asks people to contact him before using his photos. No Robotinfo or dontvacuum.me images are downloaded automatically. After obtaining permission you may add direct HTTPS image URLs or a gallery page, associating each with its exact model name. The allowed sources are valetudo.cloud, robotinfo.dev and dontvacuum.me. This example deliberately uses a placeholder, not a real gallery URL:

```yaml
extra_references:
  - model: Dreame L10 Pro
    url: https://dontvacuum.me/REPLACE_WITH_AUTHORIZED_IMAGE_OR_GALLERY
    gallery: true
    strip: false
```

For galleries, only up to eight same-host image links are examined. Use direct photo URLs for precisely labelled views; excessive close-up PCB/component images may degrade recognition of complete robots. The implementation is intended for visual triage, not a guarantee of compatibility.

### Test status

The photo URL extractor, ranking, thresholds, reference manifest coverage and integration with scanning are tested with synthetic fixtures. Live Bazoš photos, model download/inference and HAOS container build have not been verified in the development environment. Check logs in dry-run before relying on live alerts.
