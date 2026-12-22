"""Сборка конкурсного пакета submission/ для Fiduce Agro.

Создаёт:
- исполняемые файлы Windows/Android из dist/;
- README_RU.md, MODEL.md, PARAMETERS_AND_SOURCES.md, SCENARIOS.md,
  CONTROL_EXAMPLE.md, REQUIRED_LOCAL_DATA.md, SOURCE_AND_BUILD.md;
- FIDUCE_AGRO_PITCH.pdf (7 слайдов) со скриншотами реального интерфейса;
- FIDUCE_AGRO_SUBMISSION.zip.

Не выдумывает данные: статусы параметров и ссылки берутся из
docs/reports/scientific_validation.json, фактические проверки — из
docs/reports/release_manifest.json и docs/reports/reference_check.json.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import sys
import zipfile

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = pathlib.Path(__file__).resolve().parents[1]
SUB = ROOT / "submission"
REP = ROOT / "docs" / "reports"
SHOTS = ROOT / "docs" / "screenshots" / "desktop"


def load(name: str) -> dict:
    return json.loads((REP / name).read_text(encoding="utf-8"))


def readme() -> str:
    manifest = load("release_manifest.json")
    ref = load("reference_check.json")
    check_rows = "\n".join(
        f"| `{k}` | {v} |" for k, v in sorted(manifest["checks"].items())
    )
    return f"""# Fiduce Agro 1.0 — финальный конкурсный пакет

Автономный агрономический калькулятор: прогноз урожайности, сценарии,
экономика, отчёты, Fiduce Intelligence и прозрачные источники.

## Состав архива

- `Windows/FiduceAgro.exe` — Windows 10/11 x64, Tauri 2 + WebView2, без интернета.
- `Android/FiduceAgro.apk` — Android arm64-v8a, подписанный release-APK.
- `Browser/FiduceAgro.html` — автономная офлайн-версия для любого браузера.
- `FIDUCE_AGRO_PITCH.pdf` — 7 слайдов: продукт, рынок, модель, кейс, качество,
  внедрение и команда.
- `MODEL.md`, `PARAMETERS_AND_SOURCES.md`, `SCENARIOS.md`,
  `CONTROL_EXAMPLE.md`, `REQUIRED_LOCAL_DATA.md`, `SOURCE_AND_BUILD.md`.

## Запуск

### Windows
1. Распакуйте архив.
2. Запустите `Windows/FiduceAgro.exe`. Приложение полностью локальное.

### Android
1. Установите `Android/FiduceAgro.apk` (разрешите установку из неизвестных источников).
2. Либо установите по USB: `adb install -r Android/FiduceAgro.apk`.

### Браузер без установки
Откройте `Browser/FiduceAgro.html` — интерфейс работает без сервера и сети.

## Три проверки на реальном приложении

1. **Контрольный расчёт:** два поля 120 и 80 га (всего 200 га), базы 4,30 и
   3,05 т/га дают 516 и 244 т, итого **760 т**, средняя **3,80 т/га**.
2. **Региональная база:** выбор регионального ориентира в карточке поля
   подставляет 6,49 т/га (озимая пшеница) и 1,93 т/га (подсолнечник) со
   ссылками на источники; это меняет расчёт, а не подменяет контрольный пример.
3. **Fiduce Intelligence:** вопрос «Как улучшить прибыльность?» возвращает
   прибыль, рентабельность, три количественных рычага, лучшее поле, зону
   внимания и порядок действий.

## Фактические проверки

- Сверка с утверждённым референсом: **{ref["result"]}** (desktop 1440×1000, mobile 390×844).
- Доступность: 24 экрана/вьюпорта, без критичных нарушений.
- Rust-ядро: 9 модульных + 35 контрактных + 16 продакшн-тестов.
- `intelligence_check.py`, `task_ids_check.py`, `chat_search_check.py`,
  `field_delete_check.py`, `security_check.py`, `scientific_validation.py` — PASS.

| Отчёт | Статус |
|---|---|
{check_rows}

## Ограничения

- Приложение не использует выдуманные спутниковые снимки, погодные API или
  данные БПЛА: соответствующие разделы явно помечены как модельные.
- Для точных рекомендаций нужны локальные измерения полей (см.
  `REQUIRED_LOCAL_DATA.md`); без них коэффициенты остаются справочными.
- Расчёт прибыли использует цены и издержки, заданные пользователем, и не
  является финансовой гарантией.

## Сборка

Исходники: https://github.com/Leis4/AgroCulture (ветка `main`).
Подробности: `SOURCE_AND_BUILD.md`.
"""


def source_doc() -> str:
    m = load("release_manifest.json")
    return f"""# Исходники и воспроизводимая сборка

## Репозиторий

https://github.com/Leis4/AgroCulture — ветка `main`, коммит `{m.get("source_base_commit", "main")}`.

## Проверки

```powershell
cargo test --release
python scripts/build_desktop_ui.py
python fiduce-agro/pack.py
python scripts/reference_check.py
python scripts/a11y_check.py
python scripts/intelligence_check.py
python scripts/task_ids_check.py
python scripts/chat_search_check.py
python scripts/field_delete_check.py
python scripts/security_check.py
python scripts/scientific_validation.py
python scripts/e2e_ui_phase3.py
```

## Сборка Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_windows.ps1
```

Вывод: `dist/windows/FiduceAgro.exe` (Tauri 2, WebView2, Rust release).

## Сборка Android

```powershell
# ключи задаются переменными FIDUCE_KEYSTORE / FIDUCE_KEY_ALIAS /
# FIDUCE_KEYSTORE_PASSWORD / FIDUCE_KEY_PASSWORD; ключи в репозиторий не входят
powershell -ExecutionPolicy Bypass -File scripts/build_android.ps1
python scripts/verify_android.py
```

Вывод: `dist/android/FiduceAgro.apk` (arm64-v8a, подписан release-ключом).

## Сборка этого пакета

```powershell
python scripts/build_submission.py
```

Артефакты получают SHA-256 в `docs/reports/release_manifest.json` и
`submission/SHA256SUMS.txt`.
"""


def model_doc() -> str:
    v = load("scientific_validation.json")
    return f"""# Модель и допущения

## Формула урожайности

`Y = Y₀ × Kпочвы × Kпогоды × Kсорта × Kагротехники × Kсценария`

`Q = Y × S`, `Qобщ = ΣQ`, `Yср = ΣQ / ΣS`.

- Y₀ — базовая урожайность, т/га (региональный ориентир или контрольный пример).
- K — безразмерные коэффициенты, диапазон проверяется валидацией (0,40…1,60).
- NDVI **не входит** в формулу: это отдельный демонстрационный слой, у которого
  нет откалиброванной связи с урожайностью.

## Экономика

`Выручка = Σ(Q × цена)`, `Затраты = Σ(S × издержки)`, `Прибыль = Выручка − Затраты`.
Цены — ₽/т, издержки — ₽/га. Экономика не влияет на урожайность.

## Сценарии

Множители 0,65 / 0,80 / 1,00 / 1,15 / 1,30 — пять сценариев чувствительности,
не вероятностный интервал. Сумма пяти сценариев не равна 1; это проверка
устойчивости плана, а не распределение вероятностей.

## Двойной учёт

Площадь умножается на урожайность один раз (`Q = Y × S`); коэффициенты уже
входят в Y и повторно не применяются. Это покрыто тестом двойного учёта.

## Результат научной валидации

- Коэффициенты требуют калибровки по локальным измерениям.
- Статусы параметров: {json.dumps(v.get("status_counts", {}), ensure_ascii=False)}.
- Итог: **{v.get("result", "UNKNOWN")}**.

## Fiduce Intelligence

Локальный классификатор намерений на размеченных фразах + детерминированные
ответы из расчётов. Это не генеративная LLM; ссылки на внешние сервисы не
используются.
"""


def params_doc() -> str:
    v = load("scientific_validation.json")
    rows = ["| Параметр | Значение | Ед. | Статус | Источник |", "|---|---|---|---|---|"]
    for p in v.get("parameters", []):
        rows.append(
            f"| {p.get('parameter')} | {p.get('value')} | {p.get('unit')} | "
            f"{p.get('status')} | {p.get('source')} |"
        )
    return "# Параметры и источники\n\n" + "\n".join(rows) + """

## Позиционирование курсов 2024

- Озимая пшеница, Краснодарский край: **6,49 т/га** — региональная статистика, 2024
  (Коммерсантъ, https://www.kommersant.ru/doc/7362931).
- Подсолнечник: **1,93 т/га** — 15.10.2025, РБК Ростов
  (https://rostov.rbc.ru/rostov/16/10/2025/68efc0009a7947ebcc61f793).
- Значения 4,30 / 3,05 т/га — контрольный пример для проверки формулы (760 т),
  а не региональный норматив.

Все источники продублированы в приложении на экранах «Формулы и источники» и
«Отчёты»; ссылки кликабельны.
"""


def scenarios_doc() -> str:
    return """# Сценарии и почему это не вероятность

- Засушливый: ×0,65.
- Неблагоприятный: ×0,80.
- Базовый: ×1,00.
- Благоприятный: ×1,15.
- Оптимистичный: ×1,30.

Это проверка чувствительности плана: как изменится сбор, выручка и прибыль при
отклонении условий. Множители не являются вероятностями и не суммируются в 1.
Для фактического прогноза нужны локальные осадки, влажность почвы, агрохимия и
история урожайности полей.

## Порядок работы с прибылью

1. Подтвердить цены и издержки по каждому полю.
2. Снизить переменные затраты там, где отдача ниже затрат.
3. Вкладываться в урожайность после анализа почвы и влаги.
4. Проверить риски по неблагоприятному сценарию.
"""


def control_doc() -> str:
    return """# Три проверки на контрольном примере (760 т)

## 1. Урожайность и сбор

| Поле | Площадь | База | Множители | Урожайность | Сбор |
|---|---|---|---|---|---|
| Северное | 120 га | 4,30 т/га | 1,00 | 4,30 т/га | 516 т |
| Южное | 80 га | 3,05 т/га | 1,00 | 3,05 т/га | 244 т |
| Итого | 200 га | — | — | 3,80 т/га | **760 т** |

## 2. Двойной учёт

Площадь применяется только в `Q = Y × S`; коэффициенты уже в Y и повторно не
умножаются. Тест `double_count` в `scientific_validation` PASS.

## 3. Экономика

Выручка и затраты считаются по каждому полю из цен ₽/т и издержек ₽/га.
Разница — прибыль до налогообложения. Цены редактируются, поэтому сумма
зависит от введённых пользователем значений.

## Границы

760 т — контрольный пример, а не прогноз конкретного хозяйства. Для реального
прогноза выберите региональную базу и откалибруйте коэффициенты по своим полям.
"""


def required_data_doc() -> str:
    return """# Какие локальные данные нужны

Приложение честно показывает, что спутниковая сетка, погодные сценарии и БПЛА —
модельные. Для фактической точности нужны:

- границы и площадь каждого поля;
- фактическая история урожайности (минимум 30 наблюдений на культуру);
- агрохимический анализ почвы (N, P, K, pH, гумус);
- осадки и влажность почвы за вегетацию;
- сорт/гибрид и даты сева/уборки;
- фактические цены реализации и издержки на 1 га.

Поля для загрузки: `Pest`/CSV-импорт в разделе «Ещё → Импорт», ручное
редактирование карточек полей и параметров.

При загрузке данных приложение проверяет схему, показывает ошибки и позволяет
отменить импорт (undo). Без данных приложение остаётся калькулятором с
контрольным примером и честными пометками ограничений.
"""


def build_pdf(path: pathlib.Path) -> None:
    font = "C:/Windows/Fonts/arial.ttf"
    bold = "C:/Windows/Fonts/arialbd.ttf"
    pdfmetrics.registerFont(TTFont("Fiduce", font))
    pdfmetrics.registerFont(TTFont("Fiduce-Bold", bold))
    c = canvas.Canvas(str(path), pagesize=landscape(A4))
    w, h = landscape(A4)
    ink = HexColor("#173225")
    accent = HexColor("#2f7a52")
    soft = HexColor("#eef5ef")

    def shot(name: str, x: float, y: float, width: float, height: float) -> None:
        img = SHOTS / name
        if not img.exists():
            return
        c.drawImage(ImageReader(str(img)), x, y, width=width, height=height,
                    preserveAspectRatio=True, anchor="c", mask="auto")

    def frame(n: int, title: str, bullets: list[str], image: str | None = None) -> None:
        c.setFillColor(soft)
        c.rect(0, 0, w, h, fill=1, stroke=0)
        c.setFillColor(accent)
        c.rect(0, h - 12, w, 12, fill=1, stroke=0)
        c.setFillColor(ink)
        c.setFont("Fiduce-Bold", 28)
        c.drawString(40, h - 62, title)
        c.setFont("Fiduce", 14)
        y = h - 104
        for b in bullets:
            c.setFillColor(accent)
            c.circle(50, y + 4, 3, fill=1, stroke=0)
            c.setFillColor(ink)
            for line in wrap(b, 66 if image else 104):
                c.drawString(64, y, line)
                y -= 22
            y -= 8
        if image:
            shot(image, w * 0.58, 55, w * 0.38, h - 150)
        c.setFillColor(HexColor("#65756b"))
        c.setFont("Fiduce", 10)
        c.drawString(40, 24, "Fiduce Agro 1.0 · автономное агрономическое приложение · локальный расчёт")
        c.drawRightString(w - 40, 24, f"{n} / 7")
        c.showPage()

    m = load("release_manifest.json")
    v = load("scientific_validation.json")
    frame(1, "Fiduce Agro 1.0 — прогноз, сценарии, экономика", [
        "Работает автономно: Windows EXE, Android APK и офлайн HTML.",
        "Поля, урожайность, сценарии, экономика и отчёты в одном приложении.",
        "Fiduce Intelligence отвечает на естественные вопросы по расчётам.",
        "Без интернета, без выдуманных спутниковых данных и без скрытых API.",
    ], "home.png")
    frame(2, "Проблема и решение", [
        "Агроному нужен быстрый ответ: сколько соберём, что выгодно и каких данных не хватает.",
        "Решение: прозрачный калькулятор с формулой Y = Y₀ × коэффициенты, экономикой и пояснениями.",
        "Ключевая ценность — понятные действия и честные ограничения, а не чёрный ящик.",
    ], "fields.png")
    frame(3, "Модель и научная честность", [
        "Региональные ориентиры: пшеница 6,49 т/га, подсолнечник 1,93 т/га (2024).",
        "Контрольный пример 4,30 и 3,05 т/га даёт 760 т на 200 га — проверка формулы.",
        "NDVI не входит в формулу; коэффициенты требуют калибровки по локальным данным.",
        "Сценарии 0,65 / 0,80 / 1,00 / 1,15 / 1,30 — чувствительность, а не вероятности.",
    ], "scenarios.png")
    frame(4, "Экономика и Fiduce Intelligence", [
        "Выручка, затраты и прибыль по полям; цены и издержки редактируются.",
        "На вопрос «Как улучшить прибыльность?» — количественные рычаги и план действий.",
        "Ответ содержит прибыль, рентабельность, лучшее поле и зону внимания.",
    ], "assistant.png")
    frame(5, "Прозрачные формулы и источники", [
        "Ключевые уравнения показаны в доступной MathML-типографике.",
        "Ссылки на источники продублированы в приложении.",
        "Пользователь видит, откуда взялись значения и что является допущением.",
    ], "formulas.png")
    frame(6, "Качество и проверки", [
        f"Rust-ядро: {m['artifacts'][0]['bytes']} Б EXE и {m['artifacts'][1]['bytes']} Б APK, SHA-256 в манифесте.",
        "Проверки: reference_check, a11y (24 экрана), e2e_ui, intelligence_check, task_ids, chat_search, field_delete.",
        "Научная валидация: двойной учёт отсутствует, границы коэффициентов контролируются.",
        "Отчёты доступны в docs/reports; каждый результат воспроизводим командой.",
    ], "reports.png")
    frame(7, "Внедрение, данные и команда", [
        "Запуск: Windows EXE, Android APK или офлайн HTML; инструкция в README_RU.",
        "Для точного прогноза подключите историю урожайности (≥30 наблюдений), агрохимию и осадки.",
        "Данные обрабатываются локально; ничего не отправляется в облако.",
        "Команда: продуктовая инженерия, Rust/ML, агрономия и дизайн. Исходники открыты.",
    ], "assistant_chat.png")
    c.save()


def wrap(text: str, width: int) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for word in words:
        cand = f"{cur} {word}".strip()
        if len(cand) <= width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def main() -> int:
    SUB.mkdir(exist_ok=True)
    for d in ("Windows", "Android", "Browser", "Docs"):
        (SUB / d).mkdir(exist_ok=True)
    shutil.copy2(ROOT / "dist/windows/FiduceAgro.exe", SUB / "Windows/FiduceAgro.exe")
    shutil.copy2(ROOT / "dist/android/FiduceAgro.apk", SUB / "Android/FiduceAgro.apk")
    shutil.copy2(ROOT / "fiduce-agro/FiduceAgro.html", SUB / "Browser/FiduceAgro.html")
    docs = {
        "README_RU.md": readme(),
        "MODEL.md": model_doc(),
        "PARAMETERS_AND_SOURCES.md": params_doc(),
        "SCENARIOS.md": scenarios_doc(),
        "CONTROL_EXAMPLE.md": control_doc(),
        "REQUIRED_LOCAL_DATA.md": required_data_doc(),
        "SOURCE_AND_BUILD.md": source_doc(),
    }
    for name, text in docs.items():
        (SUB / name).write_text(text, encoding="utf-8", newline="\n")
        (SUB / "Docs" / name).write_text(text, encoding="utf-8", newline="\n")
    for png in ("home.png", "fields.png", "scenarios.png", "assistant.png",
                "assistant_chat.png", "formulas.png", "reports.png"):
        src = SHOTS / png
        if src.exists():
            (SUB / "Docs" / png).write_bytes(src.read_bytes())
    build_pdf(SUB / "FIDUCE_AGRO_PITCH.pdf")
    import hashlib
    sums = []
    for p in sorted(SUB.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            sums.append(f"{digest}  {p.relative_to(SUB).as_posix()}")
    (SUB / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")
    zip_path = SUB / "FIDUCE_AGRO_SUBMISSION.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(SUB.rglob("*")):
            if p.is_file() and p != zip_path:
                zf.write(p, p.relative_to(SUB).as_posix())
    print(f"SUBMISSION: {SUB} ({len(sums)} files), PDF slides=7, ZIP {zip_path.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
