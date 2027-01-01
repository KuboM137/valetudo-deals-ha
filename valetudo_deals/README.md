# Valetudo Deal Watcher

Checks Bazoš.sk for robot vacuum bargains with names matching Valetudo-supported models; sends deal alerts through an existing Home Assistant notification action (including Signal). All Slovakia, no description/condition requirement. Includes unknown-model bargains and configurable model price ceilings. No official affiliation with Valetudo or Bazoš.

Starts in dry-run mode so you can inspect its logs before enabling actual alerts. See Documentation for configuration and caveats.

Optional image recognition uses local OCR and a quantized CLIP image encoder to compare listing photos against Valetudo model reference photos. See Documentation for setup, source permissions and limitations.

Open the Web UI or enable Show in sidebar for the model price editor, scanner status and recent deal history.
