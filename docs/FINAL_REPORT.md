# Fiduce Agro — Final Report (entry point)

Актуальный итог: [`reports/OVERNIGHT_LAB_REPORT.md`](reports/OVERNIGHT_LAB_REPORT.md)
(22.12.2026, `0.9.0-rc.1`, ветка `overnight/ultimate-lab`).
История Phase 2/3: [`reports/FINAL_REPORT.md`](reports/FINAL_REPORT.md),
[`reports/PHASE3_REPORT.md`](reports/PHASE3_REPORT.md),
[`CHANGELOG.md`](CHANGELOG.md).

Статус RC:
- Windows EXE: `dist/windows/FiduceAgro.exe` (3 309 568 Б, SHA-256 `9F246752…4AC083A6`).
- Android APK: `dist/android/FiduceAgro.apk` (6 286 263 Б, v2 signed, SHA-256 `99B65B44…D0644A13`).
- Browser offline: `dist/desktop/index.html` (281 444 Б).
- Checksums/инфо: `dist/checksums.sha256`, `dist/BUILD_INFO.json`, `dist/README_RU.md`.
- Проверки: `ui_e2e` 20/20, contract 39, production 16, unit 9, reference 0 px,
  security PASS, motion/banner/responsive/memory/frame PASS, Android verify PASS,
  Native E2E OK.
- Ограничения: см. `reports/OVERNIGHT_LAB_REPORT.md` §2 и
  `release_manifest.json.known_limitations` (Android device run, подписи,
  историческая калибровка, доступность исходного референса).
