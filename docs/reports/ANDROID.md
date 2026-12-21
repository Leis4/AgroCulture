# Android Optimization

## Сборка

- `python scripts/prepare_android.py` + `scripts/build_android.ps1` collects
  Tauri arm64-v8a release APK, signed APK Signature Scheme v2.
- APK: 6 259 671 Б (было 6 232 743 Б до overnight), `versionCode=9000`,
  `versionName=0.9.0-rc.1`, minSdk 24, targetSdk 36.
- Разрешения: только `ru.rgau.fiduceagro.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`;
  `android.permission.INTERNET` отсутствует (проверено `aapt2 dump badging`).
- Native code: только `arm64-v8a` (`libfiduce_agro_lib.so`, 4 635 784 Б);
  x86_64 debug APK остаётся только в gen/ и не входит в поставку.

## Что улучшено для Android-класса устройств

- Нижняя навигация: touch-цели ≥44×44 px на всех ширинах 320–480 px
  (`responsive_qa.json`, `small_tap=0`).
- Проверены 12 экранов на 320/360/390/412/480 px: горизонтальное переполнение
  документа 0, элементов за пределами viewport 0, обрезанных текстов 0;
  широкие таблицы прокручиваются внутри `.tablewrap`, не растягивая страницу.
- Сценарий экранной клавиатуры: 360×420 px, фокус в поле ввода —
  `overflow_px=0`.
- Motion отключается при `prefers-reduced-motion`, `saveData` и разряде
  батареи ≤20% без зарядки; `visibilitychange` останавливает rAF и hero-слой.
- Liquid glass имеет непрозрачный fallback (`@supports not backdrop-filter` и
  `prefers-reduced-transparency`), что важно для бюджетных WebView-устройств.
- JS-нагрузка: `perf_ui.json` — total скриптов <0,05 мс на экран, chart <0,5 мс;
  SVG-график без Canvas/WebGL; память WebView стабильна (+64 КБ heap после
  1000 переключений и 300 модалок, `memory_stress.json`).
- Шрифты/изображения локальные, без сетевых запросов; размер модели 130,9 КБ.

## Ограничения

- Запуск на реальном Android-устройстве/эмуляторе не выполнялся в среде
  (нет adb-устройства). Инструкция ручной проверки — `docs/ANDROID_TEST_PLAN.md`:
  установка, запуск без сети, поворот/клавиатура, native ask, UNDO/redo,
  импорт/экспорт, проверка отсутствия INTERNET.
- APK подписан новым демонстрационным ключом `CN=Fiduce Agro Demo` (SHA-256
  `d77377b0097077803159f3f32b3af68fb1622228954537768e9ef99f4468d33a`): для
  обновления поверх предыдущей установки требуется переустановка.
- Производительность в реальном Android WebView (не Chromium desktop
  emulation) не измерялась; ожидается сопоставимый порядок, но нужен замер на
  устройстве.
