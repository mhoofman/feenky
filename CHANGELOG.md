# Changelog

## [1.3.0](https://github.com/mhoofman/feenky/compare/v1.2.0...v1.3.0) (2026-12-31)


### Added

* **scout:** harden Free Tier runs with live retry logs, file tree, and read budget ([@mhoofman](https://github.com/mhoofman)) ([b3a35a6](https://github.com/mhoofman/feenky/commit/b3a35a6f03dcb087074f36eec4c945667001df30))

## [1.2.0](https://github.com/mhoofman/feenky/compare/v1.1.0...v1.2.0) (2026-12-31)


### Added

* **dependabot-agent:** require squash merges and gate on allow_squash_merge ([#13](https://github.com/mhoofman/feenky/issues/13)) ([@mhoofman](https://github.com/mhoofman)) ([402ad06](https://github.com/mhoofman/feenky/commit/402ad0663667567bc627e234b4300d69da4b9232))
* **run-agy:** stream live progress logs via stream-json ([@mhoofman](https://github.com/mhoofman)) ([d62df18](https://github.com/mhoofman/feenky/commit/d62df188d75c172e19167b51c1ec43d6baaff5bf))


### Fixed

* **run-agy:** retry without --effort when model rejects it ([@mhoofman](https://github.com/mhoofman)) ([8969d26](https://github.com/mhoofman/feenky/commit/8969d26fb002992c9fdbe40fbbc2482853af843b))
* **scout:** make effort and timeout configurable (default medium / 10m) ([@mhoofman](https://github.com/mhoofman)) ([3cdaa8b](https://github.com/mhoofman/feenky/commit/3cdaa8b45763bc70382383d6b4651ba164e261d2))

## [1.1.0](https://github.com/mhoofman/feenky/compare/v1.0.0...v1.1.0) (2026-12-27)


### Added

* **gates:** add shared actor authorization gate ([@mhoofman](https://github.com/mhoofman)) ([d7ff18c](https://github.com/mhoofman/feenky/commit/d7ff18c8f4acee844521ffb9f1f4fce3c7d984af))
* **gates:** add shared WIP-cap gate ([@mhoofman](https://github.com/mhoofman)) ([213c53a](https://github.com/mhoofman/feenky/commit/213c53a17e7ac2fc15506d6f45ba46616a4c3e4f))
* **scout:** add reusable read-only Scout agent workflow ([@mhoofman](https://github.com/mhoofman)) ([64eba7d](https://github.com/mhoofman/feenky/commit/64eba7ddd1abdcc148c4bceb3bc6712780e52354))
* **scout:** add scout proposal schema and helper script ([@mhoofman](https://github.com/mhoofman)) ([80f04e0](https://github.com/mhoofman/feenky/commit/80f04e0d6072cef3bb2d586441cd7a54124b59db))

## [1.0.0](https://github.com/mhoofman/feenky/releases/tag/v1.0.0) (2026-12-27)

### Added

* Initial release: reusable Dependabot agent workflow and standalone `run-agy` composite action.
