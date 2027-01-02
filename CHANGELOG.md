# Changelog

## [1.5.2](https://github.com/mhoofman/feenky/compare/v1.5.1...v1.5.2) (2027-01-02)


### Security

* **pr-review:** defer GitHub App token minting until after preflight and dry-run checks ([#33](https://github.com/mhoofman/feenky/issues/33)) ([@mhoofman](https://github.com/mhoofman)) ([d627f93](https://github.com/mhoofman/feenky/commit/d627f93d67f5f0f872003def61a5a091176c78ea))


### Fixed

* use github.token with actions:read to fetch failed CI logs ([#35](https://github.com/mhoofman/feenky/issues/35)) ([@mhoofman](https://github.com/mhoofman)) ([5515ef7](https://github.com/mhoofman/feenky/commit/5515ef7d5d684190ee0965bfdf94414e346a5411))

## [1.5.1](https://github.com/mhoofman/feenky/compare/v1.5.0...v1.5.1) (2027-01-02)


### Changed

* migrate AGENT_DRY_RUN to DEPENDABOT_DRY_RUN ([#26](https://github.com/mhoofman/feenky/issues/26)) ([#31](https://github.com/mhoofman/feenky/issues/31)) ([@mhoofman](https://github.com/mhoofman)) ([cdcd134](https://github.com/mhoofman/feenky/commit/cdcd1348accd2ed54cf1db707a438ecf103ed9ad))

## [1.5.0](https://github.com/mhoofman/feenky/compare/v1.4.0...v1.5.0) (2027-01-01)


### Added

* **fleet-patrol:** add Weekly Fleet Patrol and dogfood Dependabot ([#6](https://github.com/mhoofman/feenky/issues/6)) ([#25](https://github.com/mhoofman/feenky/issues/25)) ([@mhoofman](https://github.com/mhoofman)) ([48ed785](https://github.com/mhoofman/feenky/commit/48ed7851aab3915733a2c592a08a6db922c4ae39))

## [1.4.0](https://github.com/mhoofman/feenky/compare/v1.3.0...v1.4.0) (2027-01-01)


### Added

* add PR Reviewer and opt-in CI Autofix hats ([#5](https://github.com/mhoofman/feenky/issues/5)) ([#22](https://github.com/mhoofman/feenky/issues/22)) ([@mhoofman](https://github.com/mhoofman)) ([d3db0e4](https://github.com/mhoofman/feenky/commit/d3db0e40b5cbccab0c5f10df19a6be465a57559d))
* **builder:** add Builder hat and [@feenky](https://github.com/feenky) ChatOps workflows ([#17](https://github.com/mhoofman/feenky/issues/17)) ([@mhoofman](https://github.com/mhoofman)) ([ab8a8ed](https://github.com/mhoofman/feenky/commit/ab8a8edac86950675aaba2272a3b0ee4363a9234))


### Fixed

* **builder:** handle single-page check-runs response in implement-agent ([#20](https://github.com/mhoofman/feenky/issues/20)) ([@mhoofman](https://github.com/mhoofman)) ([026b16c](https://github.com/mhoofman/feenky/commit/026b16ccd0c323f7941e57cb611546fcb427cfac))
* **chatops:** omit [DRY RUN] banner on read-only [@feenky](https://github.com/feenky) plan comments ([#23](https://github.com/mhoofman/feenky/issues/23)) ([@mhoofman](https://github.com/mhoofman)) ([bb3414d](https://github.com/mhoofman/feenky/commit/bb3414de4a7915f0912338433127c27cfe3ef4ff))
* **scout:** fetch latest closed proposal comments via single GraphQL query ([#24](https://github.com/mhoofman/feenky/issues/24)) ([@mhoofman](https://github.com/mhoofman)) ([acc25b0](https://github.com/mhoofman/feenky/commit/acc25b0a1c4baea11feb36619e9e1b130627e226))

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
