# Changelog

本檔由 [release-please](https://github.com/googleapis/release-please) 依 Conventional Commits 自動產生，請勿手動編輯。

## [1.5.1](https://github.com/mlb72938/Project/compare/v1.5.0...v1.5.1) (2026-12-08)


### 文件

* add developer log and PR template ([#49](https://github.com/mlb72938/Project/issues/49)) ([59851a9](https://github.com/mlb72938/Project/commit/59851a976e97720cc13fb9f5f3148584be151256))

## [1.5.0](https://github.com/mlb72938/Project/compare/v1.4.0...v1.5.0) (2026-12-07)


### 新功能

* **https:** trusted Let's Encrypt certificates via DuckDNS DNS-01 for LAN deployments ([#45](https://github.com/mlb72938/Project/issues/45)) ([bc08d79](https://github.com/mlb72938/Project/commit/bc08d7976b28b36c354cf11f6e9e971bc0730d28))
* **ui:** split long pages into tabs and page long lists ([#48](https://github.com/mlb72938/Project/issues/48)) ([7c65413](https://github.com/mlb72938/Project/commit/7c6541333179c292814e78e54155e15b15b87507))


### 錯誤修正

* **ui:** layout and wording pass across pages; count calibration weeks by calendar week ([#46](https://github.com/mlb72938/Project/issues/46)) ([9d7601e](https://github.com/mlb72938/Project/commit/9d7601e7495d280814e09c1b859f312d49d0fa8f))

## [1.4.0](https://github.com/mlb72938/Project/compare/v1.3.0...v1.4.0) (2026-12-07)


### 新功能

* portfolio currency conversion, DB backups, TW chips and dividend calendar, active ETF moves, rating calibration ([#42](https://github.com/mlb72938/Project/issues/42)) ([342de90](https://github.com/mlb72938/Project/commit/342de902dd275e9567ed6ba412037ad57c5003a5))


### 錯誤修正

* **deploy:** mount monitoring and Caddy configs as directories and reload them after deploy ([#44](https://github.com/mlb72938/Project/issues/44)) ([76fe1dc](https://github.com/mlb72938/Project/commit/76fe1dc4c559fca825478bb299aff8132a5b7f0d))

## [1.3.0](https://github.com/mlb72938/Project/compare/v1.2.0...v1.3.0) (2026-12-06)


### 新功能

* ETF holdings in lots, daily creation/redemption, sector-aware rating, data validation and load test ([41d7da4](https://github.com/mlb72938/Project/commit/41d7da46e1aa09ebd120ff32c9865abc4c593f36))
* **etf:** fetch full holdings on demand and compare every constituent ([#39](https://github.com/mlb72938/Project/issues/39)) ([fe40b44](https://github.com/mlb72938/Project/commit/fe40b442a73654062c3ae4bc0c0ffce89c4dc33f))


### 錯誤修正

* **cd:** isolate runner Docker credentials, skip stale queued deploys, lock deploys ([fb1e9ad](https://github.com/mlb72938/Project/commit/fb1e9adc389794489c4d990bd59379cefbfa0ab7))
* **cd:** set DOCKER_CONFIG in a step so the deploy workflow is valid again ([#40](https://github.com/mlb72938/Project/issues/40)) ([d44cbc0](https://github.com/mlb72938/Project/commit/d44cbc0c62e4759238b2aea94f2b5cd5567cb4e7))


### 建置

* **deps-dev:** Bump ruff from 0.17.5 to 0.17.6 in /backend ([9e7520c](https://github.com/mlb72938/Project/commit/9e7520c947259f11e9e89c49774c994383719da8))
* **deps-dev:** Bump vite from 8.3.8 to 8.4.0 in /frontend ([18ef019](https://github.com/mlb72938/Project/commit/18ef019f159c527072f569c5e85d3c6d799f6992))
* **deps:** Bump actions/checkout from 4 to 7 ([ae239ea](https://github.com/mlb72938/Project/commit/ae239ea9947860cdc4147ed5a68a85f9d223f1e5))
* **deps:** Bump docker/build-push-action from 6 to 7 ([5e1965c](https://github.com/mlb72938/Project/commit/5e1965c5be71fd8fffaffd7d99aa77d94b0f3151))
* **deps:** Bump googleapis/release-please-action from 4 to 5 ([e45732f](https://github.com/mlb72938/Project/commit/e45732f5ed3172aae084625f8149a86f881507a6))
* **deps:** Bump httpx from 0.28.1 to 0.29.0 in /backend ([83e0730](https://github.com/mlb72938/Project/commit/83e0730c42bd91b4d2c8ff326ff7e60c143f7f47))
* **deps:** Bump pandas from 3.1.1 to 3.1.2 in /backend ([a4da6f2](https://github.com/mlb72938/Project/commit/a4da6f2909ffbb9fc83153a397a0e2b0efbbd02c))
* **deps:** Bump react and @types/react in /frontend ([bdcc998](https://github.com/mlb72938/Project/commit/bdcc998f24270c24c7a332c2049c71e6e6585cad))
* **deps:** Bump react-dom and @types/react-dom in /frontend ([504f6ab](https://github.com/mlb72938/Project/commit/504f6ab970e1e5976c4d03b26fb5bb63c5ab00aa))
* **deps:** Bump react-router-dom from 7.18.6 to 7.18.7 in /frontend ([9ac7e90](https://github.com/mlb72938/Project/commit/9ac7e909bbbd3e3e0f67c4aa05087b5f71569ce6))
* **deps:** Bump recharts from 3.11.0 to 3.11.3 in /frontend ([d22fd96](https://github.com/mlb72938/Project/commit/d22fd968a8244d89069f9e3113b1e1386ec2c3dd))

## [1.2.0](https://github.com/mlb72938/Project/compare/v1.1.1...v1.2.0) (2026-11-24)


### 新功能

* official TWSE/TPEx data for Taiwan ETFs ([0a7d9b8](https://github.com/mlb72938/Project/commit/0a7d9b86d7a8c17c90cfaf7bcbb1f1f6941cd7cc))


### 錯誤修正

* detect asset types automatically and stop creating fake demo assets ([64fb2e7](https://github.com/mlb72938/Project/commit/64fb2e7a0d01674ddcfefab42d21f8de4abcf373))
* **scripts:** install the latest Actions runner and upgrade stale installs ([c5cfc18](https://github.com/mlb72938/Project/commit/c5cfc18d5caa2da2de15f8a9b5fe2681b02b2ec8))

## [1.1.1](https://github.com/mlb72938/Project/compare/v1.1.0...v1.1.1) (2026-11-23)


### 建置

* **deps-dev:** Bump typescript from 5.6.3 to 7.0.2 in /frontend ([fd89fd2](https://github.com/mlb72938/Project/commit/fd89fd23fe036bcec63bffd5ff483c67b3b6f3ef))
* **deps:** Bump docker/setup-buildx-action from 3 to 4 ([e910b60](https://github.com/mlb72938/Project/commit/e910b60dcbebad00d5ff5f9ea1921dda58a006db))
* **deps:** Bump react-router-dom from 6.28.0 to 7.18.6 in /frontend ([7a0de3b](https://github.com/mlb72938/Project/commit/7a0de3b37dbdf7d84d232548b01b7df64bdd52f0))
* **deps:** Bump recharts from 2.13.3 to 3.11.0 in /frontend ([85eaaea](https://github.com/mlb72938/Project/commit/85eaaea37fcab02924d0b780b5a9f7eb4b01815f))

## [1.1.0](https://github.com/mlb72938/Project/compare/v1.0.0...v1.1.0) (2026-11-23)


### 新功能

* HTTPS, monitoring, auto deploy, ETF compare, themes, release automation ([fbc8b43](https://github.com/mlb72938/Project/commit/fbc8b437c683f9b2aeefa54a2b3225b65896495c))


### 錯誤修正

* **ci:** URL-encode PromQL in Prometheus scrape check ([15bfa23](https://github.com/mlb72938/Project/commit/15bfa23d427f7585247dcd2a69791faa22cf3b9f))
* deploy.sh no longer reports success when image pull fails ([dddb51f](https://github.com/mlb72938/Project/commit/dddb51f7a0f32e41f801b581ab49b9b67887c170))
* make VM deployment come up healthy over HTTPS ([15c443a](https://github.com/mlb72938/Project/commit/15c443abfe3398ba7b49001f43247c725c5ee5c7))


### 建置

* **deps:** Bump docker/login-action from 3 to 4 ([a820834](https://github.com/mlb72938/Project/commit/a820834c3c3b9c34a9f0399f725df03471974553))

## 1.0.0

初始版本：觀察清單、技術分析、風險與綜合評價、效率前緣、新聞爬蟲、帳號與稽核紀錄、Docker Compose 與 CI/CD。
