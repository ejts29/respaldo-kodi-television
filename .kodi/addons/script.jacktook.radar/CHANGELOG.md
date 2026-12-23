# Changelog

All notable changes to Jacktook Radar are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - Unreleased

Jacktook Radar replaces Jacktook Burst. The add-on has a new ID, name and
artwork, and its internals were reworked around a public API for Kodi add-ons.

### Breaking changes

- The add-on ID is now `script.jacktook.radar`. Kodi treats it as a different
  add-on, so Burst users get a fresh install. Settings, catalog headers,
  overrides path default and the torrentapi app ID all use the new ID.
- The legacy Jacktook `RunScript` provider adapter was removed. Jacktook now
  calls `jacktook_radar.api` directly, so older Jacktook versions that find
  providers through `RunScript` no longer receive Radar results.
- The deprecated stub add-on for the old Burst ID was removed. Jacktook no
  longer contacts other `script.jacktook.*` add-ons.

### Added

- One-time migration on first run. Radar copies the Burst configuration
  (settings, providers, overrides and cookies) from the Burst add-on's data
  folder. It never overwrites existing Radar data,
  and a marker ensures it runs once.
- Public search API for Kodi add-ons in `jacktook_radar.api`
  (`API_VERSION = "1"`, `search_movie` and related functions). Add-ons declare
  `script.jacktook.radar` as a dependency.
- The add-on exposes `resources/lib` as a Python module.

### Changed

- New name "Jacktook Radar" with a cyan accent, replacing the orange Burst
  branding. The Elementum icon and fanart were replaced with original artwork.
- "Burst" wording was replaced with "Radar" in the UI, SOCKS help text (all
  languages), translation template, log lines, docstrings and README. The
  "Switching from Jacktook Burst" section was removed.
- Progress and error dialog titles read the add-on name from `addon.xml`.
- Upstream attribution to Elementum Burst is kept.

### Fixed

- Launching Radar from Program add-ons opens its settings. Previously it did
  nothing.
- The Russian proxy hint refers to Jacktook instead of Elementum.
- The source URL and README links point to the renamed repository,
  `Sam-Max/script.jacktook.radar`.

## [0.0.101]

Last release under the Jacktook Burst name.

### Changed

- Require Kodi 20+ with `xbmc.python` 3.0.1.

### Fixed

- Enforce a real wall-clock timeout so stalled trackers no longer hang a
  provider thread.
- Torrentio uses the singular movie stream endpoint.

### Added

- Log the payload generator traceback in the provider.
