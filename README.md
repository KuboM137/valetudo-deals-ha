# Valetudo Deals for Home Assistant

Experimental third-party HAOS add-on for finding robot vacuum listings on Bazoš.sk that may be compatible with Valetudo. This is not an official Valetudo, Bazoš or Home Assistant project.

## Installation

[Add repository to Home Assistant](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FKuboM137%2Fvaletudo-deals-ha)

Or in Home Assistant: Settings → Apps (Add-ons) → Install app/Add-on Store → menu → Repositories. Add:

```
https://github.com/KuboM137/valetudo-deals-ha
```

Install **Valetudo Deal Watcher**, configure a notification action and start it. The initial setting is dry-run, so inspect its logs before setting dry_run to false.

Read [configuration and setup](valetudo_deals/DOCS.md) for Signal, adjustable price ceilings, examples and limitations.

Version 0.2 adds optional on-device visual matching and OCR. No cloud AI API needed. Identification is experimental; always verify the exact model and rooting compatibility before buying.

## Credits and acknowledgements

- **[Valetudo](https://valetudo.cloud/)** — Sören Beye (Hypfer) and the Valetudo contributors, for making cloud-free robot vacuums possible and maintaining the [supported robot list](https://valetudo.cloud/pages/general/supported-robots/) and reference documentation. The optional visual matcher references images from the Valetudo website.
- **[Dennis Giese](https://github.com/dgiese)** — for his foundational robot vacuum security research, rooting work and [hardware documentation and teardowns](https://dontvacuum.me/).
- **[Home Assistant](https://www.home-assistant.io/)** — for the platform on which this add-on runs.

This independent project is not affiliated with or endorsed by the above projects or authors. Reference images remain the property of their respective rights holders; they are not bundled in this repository.
