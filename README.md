# Valetudo Deals for Home Assistant

Experimental third-party HAOS app for finding robot vacuum listings on Bazoš.sk that may be compatible with Valetudo. This is not an official Valetudo, Bazoš or Home Assistant project.

## Install from a published repository

[Add repository to Home Assistant](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FKuboM137%2Fvaletudo-deals-ha)

Or in Home Assistant: Settings → Apps (Add-ons) → Install app/Add-on Store → menu → Repositories. Add:

```
https://github.com/KuboM137/valetudo-deals-ha
```

Install **Valetudo Deal Watcher**, configure a notification action and start it. The Supervisor builds the small Python image on your device; no GHCR account required. The initial setting is dry-run, so inspect its logs before setting dry_run to false.

Read [configuration and setup](valetudo_deals/DOCS.md) for Signal, adjustable price ceilings, examples and limitations.

## Development

```sh
python3 -m unittest discover -s valetudo_deals -v
docker build valetudo_deals
```

The Python tests use synthetic listings and mock notification responses. Live Bazoš and actual HAOS installation must be verified before depending on alerts.

Version 0.2 adds optional on-device visual matching and OCR. No cloud AI API needed.
