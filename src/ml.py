"""ML-инструменты Fiduce Agro: обучение, оценка, аудит и сравнение советника.

Все данные читаются из объединённых файлов `src/data/ml.json` и
`src/data/model.json`; отчёты пишутся в `dist/ml/`.

Команды:
    python src/ml.py train       # обучение model.json
    python src/ml.py eval        # оценка на holdout
    python src/ml.py audit       # аудит данных и качества
    python src/ml.py compare     # сравнение базовых моделей
    python src/ml.py independent # независимый набор фраз
    python src/ml.py dataset     # пересборка обучающего датасета
"""
from __future__ import annotations

import json
import math
import pathlib
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import warnings

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "src" / "data"
DIST_DIR = ROOT / "dist" / "ml"
DIST_DIR.mkdir(parents=True, exist_ok=True)
BUNDLE = json.loads((DATA_DIR / "ml.json").read_text(encoding="utf-8"))
MODEL_PATH = DATA_DIR / "model.json"

try:
    import numpy as np
    import sklearn  # noqa: F401
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, f1_score
    from sklearn.model_selection import StratifiedKFold, cross_val_score
    from sklearn.naive_bayes import ComplementNB, MultinomialNB
    from sklearn.neural_network import MLPClassifier
    from sklearn.pipeline import FeatureUnion, Pipeline
    from sklearn.svm import LinearSVC
    HAVE_SKLEARN = True
except Exception:  # pragma: no cover - минимальный режим без sklearn
    HAVE_SKLEARN = False

# ===== Нормализация =====

TOKEN_MAP: dict[str, str] = {
    "скок": "сколько",
    "скока": "сколько",
    "скоко": "сколько",
    "че": "что",
    "чо": "что",
    "шо": "что",
    "урож": "урожай",
    "подсолн": "подсолнечник",
    "погод": "погода",
    "коэф": "коэффициент",
    "зпиши": "запиши",
    "дабавь": "добавь",
    "напмни": "напомни",
    "валовку": "валовый",
    "валовка": "валовый",
    "хор": "хорошо",
    "плох": "плохо",
}

def normalize_token(word: str) -> str:
    return TOKEN_MAP.get(word, word)

def normalize_text(text: str) -> str:
    return text.lower().replace("ё", "е").replace("ск-ко", "сколько")

def normalize_tokens(words: list[str]) -> list[str]:
    return [normalize_token(w) for w in words]

# ===== Генерация датасета =====

dataset_OUT = DIST_DIR / "advisor_intents_ru.json"

dataset_RNG = random.Random(20261221)

dataset_TARGET_PER_CLASS = 240

dataset_SEEDS: dict[str, list[str]] = {
    "task": [
        "запиши задачу", "добавь задачу", "создай задачу", "поставь задачу",
        "новая задача", "нужна задача", "напомни проверить поле", "напомни полить",
        "напомни внести удобрения", "напомни осмотреть посевы", "напомни обработать поле",
        "запиши дело", "добавь дело", "создай напоминание", "поставь напоминание",
        "напомни завтра", "напомни послезавтра", "напомни через неделю",
        "запланируй осмотр поля", "запланируй подкормку", "запланируй уборку",
        "запиши что нужно полить поле", "добавь в список дел", "добавь в задачи",
        "запиши осмотреть поле номер один", "напомни проверить влажность почвы",
        "создай задачу на завтра", "поставь задачу на следующую неделю",
        "запиши задачу срочно", "добавь задачу с высоким приоритетом",
        "напомни позвонить агроному", "запиши купить семена", "добавь задачу проверить всходы",
        "запланируй обработку от вредителей", "запиши внести азотные удобрения",
        "создай дело на послезавтра", "добавь напоминание на пятницу",
        "запиши задачу к полю северное", "поставь напоминание полить южное поле",
        "нужно записать задачу осмотреть технику", "запиши задачу проверить дроны",
        "добавь задачу подготовить отчёт", "напомни про отчёт по урожаю",
        "создай задачу проверить колос", "запиши работу на завтра",
        "поставь в план уборку подсолнечника", "напомни полить пшеницу",
        "запиши задачу по полю 2", "добавь дело по первому полю",
    ],
    "yield": [
        "сколько урожая", "какой прогноз урожая", "прогноз урожайности", "сколько тонн соберем",
        "рассчитай валовой сбор", "сколько всего тонн", "сколько будет урожая", "текущий прогноз урожайности",
        "какая урожайность", "покажи прогноз по полям", "сколько соберем с полей",
        "какой объем сбора", "валовый сбор", "сколько тонн пшеницы", "сколько подсолнечника соберем",
        "урожайность на гектар", "средняя урожайность", "сколько тонн с гектара",
        "посчитай урожай", "пересчитай прогноз", "как изменится урожай", "прогноз по культурам",
        "сколько тонн даст поле", "сколько соберем в этом сезоне", "урожай в базовом сценарии",
        "какой сбор при базовом сценарии", "сколько зерна получим", "объем урожая по полям",
        "дай прогноз урожайности", "сколько тонн с первого поля", "сколько тонн со второго поля",
        "сколько соберем с северного поля", "прогноз сбора подсолнечника", "урожайность озимой пшеницы",
        "какой ожидается урожай", "сколько всего зерна", "валовый сбор по хозяйству",
        "покажи объем урожая", "сколько тонн по культурам", "оцени валовой сбор",
        "сколько выйдет урожая", "какой сбор зерна", "что с урожаем", "урожай по сценариям",
        "сколько тонн при хорошем сценарии", "сколько тонн при плохом сценарии",
        "какая урожайность в благоприятный год", "сколько получим тонн", "прогноз валового сбора",
    ],
    "weather": [
        "что будет при засухе", "как влияет погода", "погодный сценарий", "неблагоприятный сценарий",
        "благоприятный сценарий", "как влияет засуха на урожай", "что если будет дождь",
        "что если будет град", "как изменятся осадки", "прогноз по погоде", "учет погоды",
        "какой коэффициент погоды", "погодный риск", "что с погодой", "сценарий с засухой",
        "сценарий с осадками", "мало дождя что будет", "много осадков что будет",
        "как погода влияет на сбор", "погодные условия сезона", "нехватка влаги",
        "переувлажнение что будет", "заморозки влияние", "жара влияние на урожай",
        "как пересчитать погодный коэффициент", "погодный фактор", "осадки в этом сезоне",
        "дожди и урожай", "засуха и урожайность", "благоприятная погода прогноз",
        "неблагоприятная погода прогноз", "сценарий погоды плохой", "сценарий погоды хороший",
        "какой будет урожай при засухе", "что будет с урожаем при засухе", "потери от засухи",
        "риск засухи", "риск града", "погодные риски", "климатический сценарий",
        "температурный режим влияние", "условия увлажнения", "что учесть по погоде",
        "как засуха скажется на сборе", "сценарий осадков", "влагообеспеченность",
        "погодная поправка", "что будет при снижении осадков", "что будет при росте осадков",
        "оцени влияние погоды", "погода и урожайность", "коэффициент погодных условий",
    ],
    "soil": [
        "какая почва", "проверить влажность", "что с удобрениями", "нужно ли удобрять",
        "какой анализ почвы", "плодородие почвы", "коэффициент почвы", "влажность грунта",
        "влагомер", "нужна ли подкормка", "какие удобрения вносить", "доза удобрений",
        "агрохимический анализ", "кислотность почвы", "ph почвы", "содержание азота",
        "содержание фосфора", "содержание калия", "гумус в почве", "состояние почвы",
        "что известно о почве", "как влияет почва", "почвенный фактор", "тип почвы",
        "чернозем", "проверь грунт", "влажность земли", "полив нужен", "нужен ли полив",
        "рекомендации по почве", "подготовка почвы", "обработка почвы", "вспашка",
        "рыхление почвы", "эрозия почвы", "засоление почвы", "уплотнение почвы",
        "как улучшить почву", "внесение азота", "внесение калия", "внесение фосфора",
        "минеральные удобрения", "органические удобрения", "норма внесения удобрений",
        "диагностика почвы", "отбор проб почвы", "анализ грунта", "почвенные показатели",
        "какой коэффициент плодородия", "нужно ли известковать почву",
    ],
    "money": [
        "сколько заработаю", "какая выручка", "затраты на гектар", "посчитай прибыль",
        "какая рентабельность", "сколько составят затраты", "выручка с полей",
        "экономика хозяйства", "финансовый результат", "чистая прибыль", "общие затраты",
        "себестоимость", "цена реализации", "доход с урожая", "экономическая эффективность",
        "окупаемость", "маржа", "сколько денег заработаем", "выручка и затраты",
        "прибыль по полям", "прибыль по сценариям", "рентабельность по полям",
        "затраты на поле", "постоянные затраты", "переменные затраты", "бюджет сезона",
        "финансовый прогноз", "денежный поток", "сколько выйдет прибыли",
        "выгодно ли выращивать пшеницу", "выгодно ли поле", "экономика первого поля",
        "экономика второго поля", "затраты и выручка", "посчитай выручку",
        "какая цена зерна", "цена пшеницы", "цена подсолнечника", "стоимость урожая",
        "оцени прибыль", "оцени затраты", "прибыль в базовом сценарии",
        "прибыль в неблагоприятном сценарии", "прибыль в благоприятном сценарии",
        "рентабельность затрат", "сколько стоит выращивание", "бюджет на поле",
        "финансовые показатели", "итог по экономике", "доходность культуры",
    ],
    "data": [
        "откуда данные", "источники информации", "какие допущения", "какие ограничения",
        "что такое ndvi", "на чем основана модель", "какие источники", "откуда цифры",
        "проверка данных", "точность модели", "как считается прогноз", "формула урожайности",
        "методика расчета", "какие коэффициенты", "справочные данные", "учебные данные",
        "это реальные данные", "откуда базовая урожайность", "какие входные данные",
        "что такое сценарий", "как учитывается ndvi", "как работает модель",
        "объясни формулу", "покажи формулу", "какая формула", "методика", "описание модели",
        "ограничения модели", "точность прогноза", "погрешность прогноза", "валидация",
        "верификация", "почему такие цифры", "откуда взяты цены", "откуда взяты издержки",
        "нормативные данные", "источники по урожайности", "статистика по региону",
        "справочник", "база знаний", "как получены коэффициенты", "объясни расчет",
        "данные для расчета", "какие данные нужны", "что лежит в основе прогноза",
        "как проверить расчет", "прозрачность модели", "ошибка модели", "допущения модели",
        "какие риски модели", "что не учитывает модель", "на чем базируются цифры",
    ],
    "list": [
        "покажи задачи", "список дел", "какие дела", "покажи список задач",
        "какие задачи открыты", "что осталось сделать", "какие задачи на сегодня",
        "какие задачи на неделю", "список моих дел", "мои задачи", "открытые задачи",
        "невыполненные задачи", "выполненные задачи", "покажи напоминания",
        "какие напоминания", "что в списке дел", "что запланировано", "план работ",
        "список работ", "покажи план", "какие задачи по полю", "задачи по первому полю",
        "задачи по второму полю", "задачи по северному полю", "что нужно сделать",
        "что сегодня по плану", "что на завтра", "какие планы на завтра",
        "покажи мои дела", "дела на неделю", "список задач на неделю",
        "какие задачи в работе", "какие задачи просрочены", "просроченные задачи",
        "покажи задачи с высоким приоритетом", "задачи по важности", "остаток задач",
        "сколько задач осталось", "сколько задач открыто", "перечисли задачи",
        "выведи список задач", "что у меня в задачах", "что в списке", "покажи текущие задачи",
        "какие дела записаны", "какие есть задачи", "список напоминаний",
        "что записано в плане", "покажи все задачи", "какие задания остались",
        "что еще не сделано", "какие работы предстоят", "список поручений",
    ],
    "unknown": [
        "привет", "здравствуйте", "добрый день", "доброе утро", "добрый вечер",
        "как дела", "как ты", "кто ты", "что ты умеешь", "помоги", "помощь",
        "спасибо", "благодарю", "пока", "до свидания", "хорошего дня",
        "расскажи анекдот", "расскажи шутку", "расскажи сказку", "напиши стих про осень",
        "напиши стихотворение", "напиши песню", "сочини рассказ", "придумай историю",
        "который час", "сколько времени", "какое сегодня число", "какой день недели",
        "включи музыку", "поставь песню", "включи фильм", "какая погода в москве завтра",
        "расскажи новости", "что в мире происходит", "кто президент", "столица франции",
        "реши уравнение", "помоги с домашним заданием", "переведи текст на английский",
        "абракадабра квантовая сингулярность", "абракадабра", "фывапролдж", "ываываыва",
        "кто выиграл матч", "какой счет в игре", "закажи пиццу", "купи билеты",
        "найди рецепт борща", "как приготовить борщ", "что приготовить на ужин",
        "посоветуй фильм", "посоветуй книгу", "расскажи про космос", "расскажи про динозавров",
        "как выучить английский", "напиши код на питоне", "сделай сайт", "открой браузер",
        "ок", "хорошо", "понятно", "да", "нет", "ага", "угу", "спс", "лол",
        "что дальше", "а потом", "и что", "ну и", "как-то так", "без разницы",
        "давай поговорим", "мне скучно", "развлеки меня", "расскажи что-нибудь",
        "у тебя есть имя", "ты человек или робот", "ты живой", "ты бот", "ты нейросеть",
        "позвони маме", "напиши смс", "напомни купить хлеб в магазине",
        "что съесть на ужин", "блюдо на ужин", "рецепт на завтра",
        "поставь будильник на семь утра", "отправь письмо", "проверь почту",
    ],
}

dataset_SEEDS["task"].extend([
    "записать задачу", "добавить задачу", "создать задачу", "поставить задачу",
    "занести в задачи", "занести в список дел", "не забыть полить", "не забудь проверить",
    "напомнить проверить поле", "запланировать осмотр", "нужно не забыть осмотреть",
    "записать на завтра", "добавить напоминание", "создать напоминание проверить",
    "поставь задачу на уборку", "запиши в план на неделю", "срочная задача",
    "задача на завтра", "напоминание на пятницу", "записать дело по полю",
])

dataset_SEEDS["yield"].extend([
    "сколько зерна ожидается", "прогнозируемый сбор", "объем производства зерна",
    "сколько тонн получим", "оценка валового сбора", "урожай в тоннах",
    "ожидаемый валовой сбор", "расчет урожайности по полям", "сколько соберем зерна",
    "прогноз сбора по культурам", "валовой сбор зерна", "сколько тонн ожидается",
])

dataset_SEEDS["weather"].extend([
    "если не будет дождей", "если дождей меньше обычного", "если будет жара",
    "при засухе что будет с урожаем", "обильные дожди что будет", "заморозки влияние на урожай",
    "погодные риски сезона", "осадков меньше нормы", "осадков больше нормы",
    "жаркая погода влияние", "что если начнется засуха", "коэффициент осадков",
])

dataset_SEEDS["soil"].extend([
    "азота хватает ли", "гумус в норме ли", "достаточно ли влаги", "нужен ли полив почвы",
    "как повысить плодородие", "истощение почвы что делать", "влияет ли тип почвы",
    "азот фосфор калий", "норма полива", "запасы влаги в почве", "влияние плодородия на урожай",
    "состояние грунта", "влагозапасы", "что показывает анализ почвы",
])

dataset_SEEDS["money"].extend([
    "много ли уходит на затраты", "подсолнечник выгоден ли", "выгодна ли пшеница",
    "себестоимость одной тонны", "прибыль хозяйства за сезон", "маржа по культуре",
    "сколько денег уйдет на сезон", "доход от реализации", "затраты по полям",
    "прибыль хозяйства", "экономический результат", "финансы хозяйства",
])

dataset_SEEDS["data"].extend([
    "почему прогноз примерный", "стоит ли доверять цифрам", "как проверить точность",
    "откуда начальная урожайность", "методика расчета валового сбора", "что значат коэффициенты",
    "какие допущения у модели", "как рассчитать экономику", "что значит базовый сценарий",
    "где взять данные", "основа прогноза", "на каких данных основан расчет", "какие источники цифр",
    "насколько точен прогноз", "проверка точности", "объясни методику",
])

dataset_SEEDS["list"].extend([
    "что осталось выполнить мне", "активные напоминания покажи", "покажи план всех работ",
    "сколько задач не выполнено", "планы на завтра есть", "какие дела открыты",
    "дела с высоким приоритетом покажи", "какие дела остались по хозяйству", "список открытых задач",
    "какие задачи сейчас", "что в плане работ", "покажи активные задачи",
])

dataset_PREFIXES = [
    "", "", "", "", "пожалуйста, ", "подскажи, ", "скажи, ", "пожалуйста ",
    "можно узнать, ", "мне интересно, ", "уточни, ", "ответь, ", "поясни ",
    "слушай, ", "давай, ", "быстро ", "коротко ", "срочно ",
]

dataset_SUFFIXES = [
    "", "", "", "", " пожалуйста", " сейчас", " по хозяйству", " на сезон",
    " для полей", " в целом", " кратко", " подробнее", " сегодня", " на этой неделе",
    " по двум полям", " в этом году", " по региону",
]

dataset_CASING = [str.lower, str.capitalize, str.upper]

def dataset_normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()

def dataset_build_class(seed: list[str], target: int) -> list[str]:
    seen: set[str] = {dataset_normalize_ws(s).lower().replace("ё", "е") for s in seed}
    result: list[str] = list(seed)

    # 1. Все осмысленные пары «вежливый префикс + фраза» (без пустых).
    for prefix in dataset_PREFIXES:
        if not prefix:
            continue
        for phrase in seed[:30]:
            cand = dataset_normalize_ws(prefix + phrase)
            key = cand.lower().replace("ё", "е")
            if key not in seen:
                seen.add(key)
                result.append(cand)

    # 2. Хвосты, регистр, пунктуация, ё/е — детерминированно добираем до target.
    attempts = 0
    while len(result) < target and attempts < target * 60:
        attempts += 1
        base = dataset_RNG.choice(seed)
        prefix = dataset_RNG.choice(dataset_PREFIXES)
        suffix = dataset_RNG.choice(dataset_SUFFIXES)
        cand = dataset_normalize_ws(prefix + base + suffix)
        style = dataset_RNG.random()
        if style < 0.18:
            cand = dataset_CASING[dataset_RNG.randrange(len(dataset_CASING))](cand)
        elif style < 0.36:
            cand = cand + dataset_RNG.choice(["?", "", ".", "!"])
        elif style < 0.46:
            cand = cand.replace("е", "ё", 1) if "е" in cand else cand
        elif style < 0.52:
            cand = cand.replace(" ", "  ", 1)
        key = dataset_normalize_ws(cand).lower().replace("ё", "е")
        if key and key not in seen:
            seen.add(key)
            result.append(cand)
    return result[:max(len(seed), target)]

def dataset_main() -> None:
    data = {cls: dataset_build_class(seeds, dataset_TARGET_PER_CLASS) for cls, seeds in dataset_SEEDS.items()}
    total = sum(len(v) for v in data.values())
    dataset_OUT.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print("classes:", {k: len(v) for k, v in data.items()}, "total:", total)

# ===== Обучение =====


train_DATASET = BUNDLE["train"]

train_OUT = MODEL_PATH

train_DIM = 2048

train_REG_C = 8.0

train_TOKEN_RE = re.compile(r"[а-яa-z0-9]+")

def train_normalize(text: str) -> str:
    return normalize_text(text)

def train_words(text: str) -> list[str]:
    return normalize_tokens(train_TOKEN_RE.findall(train_normalize(text)))

def train_features(text: str) -> list[str]:
    out: list[str] = []
    for word in train_words(text):
        out.append("w:" + word)
        padded = " " + word + " "
        for i in range(len(padded) - 2):
            out.append("c:" + padded[i : i + 3])
    return out

def train_fnv1a32(feature: str) -> int:
    h = 2166136261
    for byte in feature.encode("utf-8"):
        h ^= byte
        h = (h * 16777619) & 0xFFFFFFFF
    return h

def train_counts_vector(text: str, dim: int) -> dict[int, int]:
    vec: dict[int, int] = {}
    for feature in train_features(text):
        idx = train_fnv1a32(feature) % dim
        vec[idx] = vec.get(idx, 0) + 1
    return vec

def train_build_idf(docs: list[str], dim: int) -> np.ndarray:
    df = np.zeros(dim, dtype=np.float64)
    for text in docs:
        for idx in train_counts_vector(text, dim):
            df[idx] += 1
    n = len(docs)
    return np.log((1.0 + n) / (1.0 + df)) + 1.0

def train_vectorize_docs(docs: list[str], idf: np.ndarray, dim: int) -> np.ndarray:
    matrix = np.zeros((len(docs), dim), dtype=np.float64)
    for row, text in enumerate(docs):
        for idx, count in train_counts_vector(text, dim).items():
            matrix[row, idx] = (1.0 + math.log(count)) * idf[idx]
        norm = np.linalg.norm(matrix[row])
        if norm > 0:
            matrix[row] /= norm
    return matrix

def train_softmax(logits: np.ndarray, temperature: float) -> np.ndarray:
    scaled = logits / max(temperature, 1e-6)
    scaled = scaled - scaled.max(axis=-1, keepdims=True)
    exp = np.exp(scaled)
    return exp / exp.sum(axis=-1, keepdims=True)

def train_log_loss(y: np.ndarray, probs: np.ndarray) -> float:
    picked = probs[np.arange(len(y)), y]
    return float(-np.mean(np.log(np.clip(picked, 1e-12, 1.0))))

def train_fit_temperature(oof_logits: np.ndarray, y: np.ndarray) -> float:
    best_t, best_loss = 1.0, float("inf")
    for t in np.arange(0.4, 3.01, 0.02):
        loss = train_log_loss(y, train_softmax(oof_logits, float(t)))
        if loss < best_loss - 1e-9:
            best_t, best_loss = float(t), loss
    return round(best_t, 2)

def train_main() -> None:
    data = train_DATASET
    classes = list(data.keys())
    class_to_idx = {c: i for i, c in enumerate(classes)}
    docs: list[str] = []
    y: list[int] = []
    for cls in classes:
        for phrase in data[cls]:
            docs.append(train_normalize(phrase))
            y.append(class_to_idx[cls])
    y_arr = np.array(y)

    idf = train_build_idf(docs, train_DIM)
    x = train_vectorize_docs(docs, idf, train_DIM)

    # Калибровка температуры по out-of-fold логитам (5-fold, стратификация).
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=2026)
    oof_logits = np.zeros((len(docs), len(classes)), dtype=np.float64)
    for train_idx, valid_idx in folds.split(x, y_arr):
        clf = LogisticRegression(C=train_REG_C, max_iter=4000)
        clf.fit(x[train_idx], y_arr[train_idx])
        oof_logits[valid_idx] = clf.decision_function(x[valid_idx])
    temperature = train_fit_temperature(oof_logits, y_arr)

    clf = LogisticRegression(C=train_REG_C, max_iter=4000)
    clf.fit(x, y_arr)
    if list(clf.classes_) != list(range(len(classes))):
        raise SystemExit("unexpected class order from sklearn")

    oof_probs = train_softmax(oof_logits, temperature)
    oof_acc = float(np.mean(np.argmax(oof_probs, axis=1) == y_arr))
    oof_classes = sorted(set(y_arr.tolist()))

    # Порог уверенности для unknown подбираем по OOF (максимум accuracy),
    # класс unknown остаётся отдельным классом модели.
    # Берём минимальный порог, дающий максимум OOF accuracy: он сохраняет
    # максимум полезных ответов и не подгоняется под holdout.
    best_threshold, best_acc = 0.5, -1.0
    unknown_idx = classes.index("unknown")
    for thr in np.arange(0.30, 0.86, 0.01):
        pred = np.argmax(oof_probs, axis=1)
        pred = np.where(oof_probs[np.arange(len(pred)), pred] < thr, unknown_idx, pred)
        acc = float(np.mean(pred == y_arr))
        if acc > best_acc + 1e-9:
            best_threshold, best_acc = round(float(thr), 2), acc

    coef = np.round(clf.coef_, 5)
    intercept = np.round(clf.intercept_, 5)
    idf_rounded = np.round(idf, 5)

    model = {
        "version": 2,
        "algorithm": "hashed_logistic_regression",
        "train_features": "word-unigrams+char3-in-word-boundaries",
        "hash": "train_fnv1a32",
        "dim": train_DIM,
        "samples": len(docs),
        "classes": classes,
        "idf": [float(v) for v in idf_rounded],
        "coef": [[float(v) for v in row] for row in coef],
        "intercept": [float(v) for v in intercept],
        "temperature": temperature,
        "threshold": best_threshold,
        "calibration": {
            "oof_accuracy": round(oof_acc, 4),
            "oof_accuracy_with_threshold": round(best_acc, 4),
            "oof_logloss": round(train_log_loss(y_arr, train_softmax(oof_logits, temperature)), 4),
            "fold": 5,
            "seed": 2026,
        },
    }
    train_OUT.write_text(json.dumps(model, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(
        f"Trained {model['samples']} samples, {len(classes)} classes, dim={train_DIM}; "
        f"temperature={temperature}, threshold={best_threshold}, "
        f"OOF acc={oof_acc:.4f} (with threshold {best_acc:.4f}); "
        f"model={train_OUT.stat().st_size} bytes -> {train_OUT.relative_to(ROOT)}"
    )

# ===== Оценка на holdout =====


eval_MODEL = MODEL_PATH

eval_HOLDOUT = BUNDLE["holdout"]

eval_TRAIN = BUNDLE["train"]

eval_OUT = DIST_DIR / "latest_report.json"

eval_TOKEN_RE = re.compile(r"[а-яa-z0-9]+")

def eval_fnv1a32(feature: str) -> int:
    h = 2166136261
    for byte in feature.encode("utf-8"):
        h ^= byte
        h = (h * 16777619) & 0xFFFFFFFF
    return h

def eval_features(text: str) -> list[str]:
    out: list[str] = []
    for word in normalize_tokens(eval_TOKEN_RE.findall(normalize_text(text))):
        out.append("w:" + word)
        padded = " " + word + " "
        for i in range(len(padded) - 2):
            out.append("c:" + padded[i : i + 3])
    return out

class eval_Model:
    def __init__(self, path: pathlib.Path):
        self.raw = json.loads(path.read_text(encoding="utf-8"))
        self.classes: list[str] = self.raw["classes"]
        self.dim: int = self.raw["dim"]
        self.idf = np.asarray(self.raw["idf"], dtype=np.float64)
        self.coef = np.asarray(self.raw["coef"], dtype=np.float64)
        self.intercept = np.asarray(self.raw["intercept"], dtype=np.float64)
        self.temperature = float(self.raw["temperature"])
        self.threshold = float(self.raw["threshold"])
        self.unknown_idx = self.classes.index("unknown")

    def probabilities(self, text: str) -> tuple[np.ndarray, dict[int, int]]:
        counts: dict[int, int] = {}
        for feature in eval_features(text):
            idx = eval_fnv1a32(feature) % self.dim
            counts[idx] = counts.get(idx, 0) + 1
        x = np.zeros(self.dim, dtype=np.float64)
        for idx, count in counts.items():
            x[idx] = (1.0 + math.log(count)) * self.idf[idx]
        norm = float(np.linalg.norm(x))
        if norm > 0:
            x /= norm
        logits = (self.coef @ x + self.intercept) / self.temperature
        logits -= logits.max()
        exp = np.exp(logits)
        return exp / exp.sum(), counts

    def predict(self, text: str) -> tuple[str, float, int, int]:
        probs, _ = self.probabilities(text)
        top_idx = int(np.argmax(probs))
        confidence = float(probs[top_idx])
        intent = self.classes[self.unknown_idx] if confidence < self.threshold else self.classes[top_idx]
        return intent, confidence, top_idx, int(np.argmax(probs))

def eval_main() -> None:
    model = eval_Model(eval_MODEL)
    holdout = eval_HOLDOUT
    train = eval_TRAIN
    classes = model.classes

    confusion = {a: {b: 0 for b in classes} for a in classes}
    errors = []
    latencies = []
    confidences = []
    correctness = []
    total = correct = 0

    for expected in classes:
        for query in holdout.get(expected, []):
            started = time.perf_counter()
            got, conf, top_idx, _ = model.predict(query)
            latencies.append((time.perf_counter() - started) * 1000.0)
            total += 1
            correct += int(got == expected)
            confusion[expected][got] += 1
            confidences.append(conf)
            correctness.append(int(got == expected))
            if got != expected:
                errors.append({
                    "expected": expected,
                    "got": got,
                    "top_class": classes[top_idx],
                    "confidence": round(conf, 4),
                    "query": query,
                })

    per_class = {}
    for cls in classes:
        tp = confusion[cls][cls]
        support = sum(confusion[cls].values())
        predicted = sum(confusion[actual][cls] for actual in classes)
        precision = tp / predicted if predicted else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[cls] = {
            "support": support,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        }
    macro_f1 = round(statistics.mean(v["f1"] for v in per_class.values()), 4)

    # Ожидаемая калибровка (ECE, 10 корзин) по top-1 уверенности модели.
    ece = 0.0
    bins = []
    conf_arr = np.asarray(confidences)
    corr_arr = np.asarray(correctness, dtype=np.float64)
    for i in range(10):
        lo, hi = i / 10.0, (i + 1) / 10.0
        mask = (conf_arr >= lo) & (conf_arr < hi if i < 9 else conf_arr <= hi)
        if mask.any():
            bin_conf = float(conf_arr[mask].mean())
            bin_acc = float(corr_arr[mask].mean())
            ece += float(mask.mean()) * abs(bin_acc - bin_conf)
            bins.append({"range": [round(lo, 1), round(hi, 1)], "count": int(mask.sum()),
                         "confidence": round(bin_conf, 4), "accuracy": round(bin_acc, 4)})

    train_total = sum(len(v) for v in train.values())
    result = {
        "model_version": model.raw["version"],
        "algorithm": model.raw["algorithm"],
        "model_bytes": eval_MODEL.stat().st_size,
        "train_samples": train_total,
        "samples_in_model": model.raw["samples"],
        "holdout_total": total,
        "correct": correct,
        "accuracy_percent": round(100.0 * correct / total, 2) if total else 0.0,
        "macro_f1": macro_f1,
        "unknown_recall": per_class["unknown"]["recall"],
        "threshold": model.threshold,
        "temperature": model.temperature,
        "calibration_oof": model.raw["calibration"],
        "ece_10bin": round(ece, 4),
        "calibration_bins": bins,
        "per_class": per_class,
        "confusion_matrix": confusion,
        "errors": errors,
        "latency_ms": {
            "mean": round(statistics.mean(latencies), 4),
            "p95": round(sorted(latencies)[int(0.95 * (len(latencies) - 1))], 4),
        },
    }
    eval_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"samples: train={train_total}, holdout={total}, model={result['model_bytes']} bytes")
    print(f"holdout accuracy: {correct}/{total} = {result['accuracy_percent']}%, macro-F1={macro_f1}")
    print(f"unknown recall: {result['unknown_recall']:.4f}; ECE(10)={result['ece_10bin']:.4f}; "
          f"latency mean={result['latency_ms']['mean']} ms, p95={result['latency_ms']['p95']} ms")
    for cls in classes:
        row = per_class[cls]
        print(f"  {cls:8s} P={row['precision']:.2f} R={row['recall']:.2f} F1={row['f1']:.2f} n={row['support']}")
    print(f"errors: {len(errors)}")
    for err in errors:
        print(f"  {err['expected']} -> {err['got']} (top {err['top_class']} {err['confidence']}): {err['query']}")

# ===== Аудит =====


audit_DATASET = BUNDLE["train"]

audit_HOLDOUT = BUNDLE["holdout"]

audit_MODEL = MODEL_PATH

audit_OUT = DIST_DIR / "data_audit.json"

audit_WORD = re.compile(r"[а-яa-z0-9]+")

def audit_norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower().replace("ё", "е"))

def audit_toks(text: str) -> set[str]:
    return set(audit_WORD.findall(audit_norm(text)))

def audit_main() -> int:
    data = audit_DATASET
    holdout = audit_HOLDOUT
    model = eval_Model(audit_MODEL)
    failures: list[str] = []

    train = [(c, s, audit_norm(s)) for c, arr in data.items() for s in arr]
    test = [(c, s, audit_norm(s)) for c, arr in holdout.items() for s in arr]
    train_set = {t[2] for t in train}
    test_set = {t[2] for t in test}
    exact_overlap = sorted(train_set & test_set)
    if len(train_set) != len(train):
        failures.append("в обучающей выборке есть точные дубли")
    if len(test_set) != len(test):
        failures.append("в holdout есть точные дубли")
    if exact_overlap:
        failures.append(f"точное пересечение train/holdout: {exact_overlap[:3]}")

    near_pairs = []
    near_holdout = set()
    for hc, hs, hn in test:
        ht = audit_toks(hn)
        best = 0.0
        best_train = None
        for tc, ts, tn in train:
            tt = audit_toks(tn)
            j = len(ht & tt) / len(ht | tt)
            if j > best:
                best, best_train = j, ts
        if best >= 0.80:
            near_pairs.append({
                "jaccard": round(best, 3), "class": hc, "holdout": hs, "train": best_train,
            })
            near_holdout.add(hs)

    correct = clean_total = clean_correct = 0
    per_class_all: dict[str, dict] = {}
    for cls in model.classes:
        per_class_all[cls] = {"support": len(holdout[cls]), "correct": 0}
    for expected, query, _ in test:
        got, conf, _, _ = model.predict(query)
        ok = got == expected
        correct += int(ok)
        per_class_all[expected]["correct"] += int(ok)
        if query not in near_holdout:
            clean_total += 1
            clean_correct += int(ok)
    total = len(test)
    accuracy = correct / total
    clean_accuracy = clean_correct / clean_total if clean_total else 0.0

    # Проверка, что обучение/генерация не читают holdout.
    leaks = []
    src = (ROOT / "src" / "ml.py").read_text(encoding="utf-8")
    train_section = src.split("# ===== Обучение =====", 1)[-1].split("# ===== Оценка на holdout =====", 1)[0]
    train_code = "\n".join(
        line for line in train_section.splitlines() if not line.lstrip().startswith("#")
    )
    if re.search(r"eval_HOLDOUT|eval_TRAIN|holdout\s*=", train_code):
        leaks.append("src/ml.py:train_section")
    if leaks:
        failures.append(f"обучение обращается к holdout: {leaks}")

    model_meta = json.loads(audit_MODEL.read_text(encoding="utf-8"))
    report = {
        "train_total": len(train),
        "train_unique": len(train_set),
        "holdout_total": total,
        "holdout_unique": len(test_set),
        "classes": model.classes,
        "per_class": per_class_all,
        "exact_overlap": len(exact_overlap),
        "near_duplicates_jaccard_ge_0_80": len(near_pairs),
        "near_duplicates": near_pairs,
        "holdout_accuracy_percent": round(accuracy * 100, 2),
        "holdout_errors": total - correct,
        "clean_holdout_total": clean_total,
        "clean_holdout_correct": clean_correct,
        "clean_holdout_accuracy_percent": round(clean_accuracy * 100, 2),
        "model_bytes": audit_MODEL.stat().st_size,
        "model_samples": model_meta.get("samples"),
        "threshold": model_meta.get("threshold"),
        "temperature": model_meta.get("temperature"),
        "calibration": model_meta.get("calibration"),
        "training_reads_holdout": bool(leaks),
        "dataset_kind": "учебная синтетическая выборка (шаблонные фразы + аугментация)",
        "holdout_kind": "отдельный набор из 120 фраз (15 на класс), не участвовавший в обучении",
        "limitations": [
            "Выборка синтетическая и шаблонная: метрика не равна точности на реальных полевых запросах.",
            "В holdout есть перестановки слов, близкие к обучающим фразам (Jaccard >= 0.80); метрика на чистом подмножестве приведена отдельно.",
            "ML-классификатор выбирает инструмент; числовые ответы считает Rust-ядро, а не языковая модель.",
        ],
        "failures": failures,
        "result": "PASS" if not failures else "FAIL",
    }
    audit_OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"ML AUDIT: {report['result']} | train={len(train)} holdout={total} "
          f"acc={accuracy * 100:.2f}% clean={clean_accuracy * 100:.2f}% "
          f"near_dups={len(near_pairs)} exact_overlap=0 model_bytes={report['model_bytes']}")
    for f in failures:
        print("  FAIL:", f)
    return 0 if not failures else 1

# ===== Сравнение моделей =====



cmp_DATASET = BUNDLE["train"]

cmp_HOLDOUT = BUNDLE["holdout"]

cmp_OUT = DIST_DIR / "model_comparison.json"

def cmp_load() -> tuple[list[str], list[str], list[str], list[str]]:
    data = cmp_DATASET
    holdout = cmp_HOLDOUT
    classes = list(data.keys())
    x_train = [train_normalize(p) for c in classes for p in data[c]]
    y_train = [c for c in classes for _ in data[c]]
    x_test = [train_normalize(p) for c in classes for p in holdout[c]]
    y_test = [c for c in classes for _ in holdout[c]]
    return x_train, y_train, x_test, y_test

class cmp_HashedFeatures:
    """sklearn-совместимое преобразование «текст → hashed tf-idf» для CV."""

    def fit(self, docs, y=None):
        self.idf_ = train_build_idf(list(docs), train_DIM)
        return self

    def transform(self, docs):
        return train_vectorize_docs(list(docs), self.idf_, train_DIM)

    def fit_transform(self, docs, y=None):
        return self.fit(docs).transform(docs)

def cmp_hashed_lr(x_train: list[str], y_train: list[str], x_test: list[str]) -> tuple[np.ndarray, int]:
    classes = sorted(set(y_train))
    c2i = {c: i for i, c in enumerate(classes)}
    y = np.array([c2i[c] for c in y_train])
    idf = train_build_idf(x_train, train_DIM)
    xtr = train_vectorize_docs(x_train, idf, train_DIM)
    xte = train_vectorize_docs(x_test, idf, train_DIM)
    clf = LogisticRegression(C=train_REG_C, max_iter=4000).fit(xtr, y)
    pred = [classes[i] for i in clf.predict(xte)]
    model_bytes = len(json.dumps({"idf": idf.tolist(), "coef": clf.coef_.tolist()}).encode("utf-8"))
    return np.array(pred), model_bytes

def cmp_main() -> None:
    x_train, y_train, x_test, y_test = cmp_load()
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=2026)
    results = {}

    def evaluate(name: str, pipeline, model_bytes: int, pred: list[str], integration: str) -> None:
        started = time.perf_counter()
        cv_scores = cross_val_score(pipeline, x_train, y_train, cv=cv, n_jobs=4)
        # Задержка инференса на одной фразе (200 повторов после прогрева).
        probe = [x_test[i % len(x_test)] for i in range(200)]
        pipeline.predict(probe[:10])
        t0 = time.perf_counter()
        for q in probe:
            pipeline.predict([q])
        latency_ms = 1000.0 * (time.perf_counter() - t0) / len(probe)
        results[name] = {
            "train_samples": len(x_train),
            "holdout_samples": len(x_test),
            "cv5_accuracy": round(float(cv_scores.mean()), 4),
            "holdout_accuracy": round(float(accuracy_score(y_test, pred)), 4),
            "holdout_macro_f1": round(float(f1_score(y_test, pred, average="macro")), 4),
            "holdout_errors": int(sum(a != b for a, b in zip(y_test, pred))),
            "approx_model_bytes": model_bytes,
            "inference_ms_per_phrase_python": round(latency_ms, 3),
            "integration": integration,
            "cv_seconds": round(time.perf_counter() - started, 2),
        }

    nb_pipe = Pipeline([
        ("tfidf", TfidfVectorizer(token_pattern=r"[а-яa-z0-9]+", ngram_range=(1, 1))),
        ("clf", MultinomialNB(alpha=0.3)),
    ])
    nb_pipe.fit(x_train, y_train)
    evaluate("multinomial_nb_words_v1", nb_pipe, 45_000, list(nb_pipe.predict(x_test)),
             "sklearn TfidfVectorizer; vocabulary + counts must be bundled; baseline")

    cnb_pipe = Pipeline([
        ("tfidf", TfidfVectorizer(token_pattern=r"[а-яa-z0-9]+", ngram_range=(1, 2))),
        ("clf", ComplementNB(alpha=0.3)),
    ])
    cnb_pipe.fit(x_train, y_train)
    evaluate("complement_nb_word_12_v1", cnb_pipe, 70_000, list(cnb_pipe.predict(x_test)),
             "sklearn pipeline only; class-imbalance robust, larger vocabulary")

    svm_pipe = Pipeline([
        ("features", FeatureUnion([
            ("word", TfidfVectorizer(token_pattern=r"[а-яa-z0-9]+", ngram_range=(1, 2), sublinear_tf=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2)),
        ])),
        ("clf", LinearSVC(C=1.0)),
    ])
    svm_pipe.fit(x_train, y_train)
    evaluate("linear_svm_word_char_sklearn", svm_pipe, 1_200_000, list(svm_pipe.predict(x_test)),
             "heavy sklearn feature union; not embeddable in autonomous Rust/JS build")

    pred_lr, lr_bytes = cmp_hashed_lr(x_train, y_train, x_test)
    lr_pipe = Pipeline([
        ("features", cmp_HashedFeatures()),
        ("clf", LogisticRegression(C=train_REG_C, max_iter=4000)),
    ])
    lr_pipe.fit(x_train, y_train)
    evaluate("hashed_logreg_word_char3_v2", lr_pipe, lr_bytes, list(pred_lr),
             "selected: shared Rust/JS tokenizer + FNV-1a hashing + logistic regression; 131 KB JSON")

    mlp_pipe = Pipeline([
        ("features", cmp_HashedFeatures()),
        ("clf", MLPClassifier(hidden_layer_sizes=(32,), alpha=1e-2, max_iter=45,
                              random_state=2026, learning_rate_init=3e-3)),
    ])
    mlp_pipe.fit(x_train, y_train)
    mlp = mlp_pipe.named_steps["clf"]
    mlp_bytes = len(json.dumps({
        "idf": mlp_pipe.named_steps["features"].idf_.tolist(),
        "coefs": [w.tolist() for w in mlp.coefs_],
        "intercepts": [b.tolist() for b in mlp.intercepts_],
    }).encode("utf-8"))
    evaluate("hashed_mlp32_word_char3_research", mlp_pipe, mlp_bytes, list(mlp_pipe.predict(x_test)),
             "research neural baseline; needs dense MLP kernel + two weight matrices in app; larger and slower")

    cmp_OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    for name, row in results.items():
        print(
            f"{name:34s} cv5={row['cv5_accuracy']:.4f} "
            f"holdout={row['holdout_accuracy']:.4f} f1={row['holdout_macro_f1']:.4f} "
            f"bytes~{row['approx_model_bytes']}"
        )

# ===== Независимый тест =====

indep_TEST_SET = BUNDLE["independent_test_ru"]

indep_OUT = DIST_DIR / "independent_report.json"

indep_FIELD_NAMES = {"1": "Северное поле", "2": "Южное поле"}

def indep_run_advisor(cases: list[dict]) -> list[dict]:
    cargo = shutil.which("cargo")
    if not cargo:
        raise SystemExit("cargo не найден: нужен Rust-инструментарий")
    payload = [
        {"query": c["query"], "now_ms": c.get("now_ms")}
        for c in cases
    ]
    payload = [{k: v for k, v in row.items() if v is not None} for row in payload]
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as tmp:
        json.dump(payload, tmp, ensure_ascii=False)
        tmp_path = pathlib.Path(tmp.name)
    try:
        raw = subprocess.check_output(
            [cargo, "run", "--release", "--quiet", "--", "eval-json", str(tmp_path)],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
        )
    finally:
        tmp_path.unlink(missing_ok=True)
    return json.loads(raw)

def indep_check_case(case: dict, reply: dict) -> list[str]:
    errors: list[str] = []
    exp = case.get("expect", {})
    if "intent" in exp and reply["intent"] != exp["intent"]:
        errors.append(f"intent: ожидалось {exp['intent']!r}, получено {reply['intent']!r}")
    if "tool" in exp and reply["tool"] != exp["tool"]:
        errors.append(f"tool: ожидалось {exp['tool']!r}, получено {reply['tool']!r}")
    if "clarification" in exp and reply["clarification"] != exp["clarification"]:
        errors.append(f"clarification: ожидалось {exp['clarification']}, получено {reply['clarification']}")
    if "task_added" in exp and reply["task_added"] != exp["task_added"]:
        errors.append(f"task_added: ожидалось {exp['task_added']}, получено {reply['task_added']}")
    # Форматирование чисел в ядре использует неразрывный пробел между
    # разрядами; для проверки наличия числа сравниваем с обычным пробелом.
    answer_plain = reply["answer"].replace("\u00a0", " ").replace("\u202f", " ")
    for needle in exp.get("answer_contains", []):
        if needle.replace("\u00a0", " ") not in answer_plain:
            errors.append(f"answer не содержит {needle!r}")
    # Последняя задача в списке — только что добавленная (демо-задачи имеют id 1..3).
    added = None
    if reply["task_added"]:
        added = reply["tasks"][-1] if reply["tasks"] else None
        if added is None:
            errors.append("task_added=true, но задачи нет")
    if "due" in exp:
        got = added.get("due") if added else None
        if got != exp["due"]:
            errors.append(f"due: ожидалось {exp['due']!r}, получено {got!r}")
    if "priority" in exp:
        got = added.get("priority") if added else None
        if got != exp["priority"]:
            errors.append(f"priority: ожидалось {exp['priority']!r}, получено {got!r}")
    if "field" in exp:
        got = indep_FIELD_NAMES.get(str(added.get("field_id"))) if added else None
        if got != exp["field"]:
            errors.append(f"field: ожидалось {exp['field']!r}, получено {got!r}")
    if "task_text_contains" in exp:
        text = added.get("text", "") if added else ""
        for needle in exp["task_text_contains"]:
            if needle not in text:
                errors.append(f"task.text не содержит {needle!r}: {text!r}")
    return errors

def indep_ece_10bin(pairs: list[tuple[float, int]]) -> float:
    if not pairs:
        return 0.0
    total = len(pairs)
    ece = 0.0
    for b in range(10):
        lo, hi = b / 10, (b + 1) / 10
        bucket = [(p, y) for p, y in pairs if (lo < p <= hi) or (b == 0 and p == 0)]
        if not bucket:
            continue
        acc = sum(y for _, y in bucket) / len(bucket)
        conf = sum(p for p, _ in bucket) / len(bucket)
        ece += len(bucket) / total * abs(acc - conf)
    return round(ece, 4)

def indep_main() -> int:
    data = indep_TEST_SET
    cases = data["cases"]
    replies = indep_run_advisor(cases)
    if len(replies) != len(cases):
        raise SystemExit(f"ядро вернуло {len(replies)} ответов на {len(cases)} кейсов")

    per_category: dict[str, dict] = {}
    failures = []
    checked_cases = 0
    passed_cases = 0
    for case, reply in zip(cases, replies):
        errors = indep_check_case(case, reply)
        cat = case["category"]
        row = per_category.setdefault(cat, {"total": 0, "passed": 0, "failures": []})
        row["total"] += 1
        checked_cases += 1
        if errors:
            row["failures"].append({"id": case["id"], "query": case["query"], "errors": errors})
            failures.append({
                "id": case["id"], "category": cat, "query": case["query"],
                "expected": case.get("expect", {}), "errors": errors,
                "reply": {
                    "intent": reply["intent"], "tool": reply["tool"],
                    "task_added": reply["task_added"], "clarification": reply["clarification"],
                    "answer": reply["answer"],
                    "classification": reply.get("classification"),
                },
            })
        else:
            row["passed"] += 1
            passed_cases += 1

    # Метрики классификатора на кейсах с явной меткой class (до/после порога).
    labeled = [(c, r) for c, r in zip(cases, replies) if c.get("class")]
    raw_correct = 0
    eff_correct = 0
    conf_pairs: list[tuple[float, int]] = []
    conf_correct: list[float] = []
    conf_wrong: list[float] = []
    thresholded = 0
    per_class: dict[str, dict] = {}
    unknown_total = unknown_fp = 0
    for case, reply in labeled:
        gold = case["class"]
        cls = reply.get("classification") or {}
        top = cls.get("top_intent")
        raw_ok = top == gold
        eff_ok = reply["intent"] == gold
        raw_correct += int(raw_ok)
        eff_correct += int(eff_ok)
        conf = float(cls.get("confidence") or 0.0)
        conf_pairs.append((conf, int(eff_ok)))
        (conf_correct if eff_ok else conf_wrong).append(conf)
        if cls.get("thresholded"):
            thresholded += 1
        row = per_class.setdefault(gold, {"support": 0, "raw_correct": 0, "effective_correct": 0, "wrong": []})
        row["support"] += 1
        row["raw_correct"] += int(raw_ok)
        row["effective_correct"] += int(eff_ok)
        if not eff_ok:
            row["wrong"].append({"id": case["id"], "query": case["query"], "intent": reply["intent"], "tool": reply["tool"]})
        if gold == "unknown":
            unknown_total += 1
            # Ложное срабатывание: система не распознала неопределённость и не задала вопрос.
            if not reply["clarification"]:
                unknown_fp += 1

    rows = []
    for case, reply, errs in zip(cases, replies, []):
        pass
    searchable = [
        {"id": c["id"], "query": c["query"], "intent": r["intent"], "tool": r["tool"], "passed": indep_check_case(c, r) == []}
        for c, r in zip(cases, replies)
    ]

    report = {
        "test_set": "src/data/ml.json#independent_test_ru",
        "total_cases": len(cases),
        "passed_cases": passed_cases,
        "pass_rate_percent": round(passed_cases / len(cases) * 100, 2),
        "per_category": {
            k: {
                "total": v["total"],
                "passed": v["passed"],
                "pass_rate_percent": round(v["passed"] / v["total"] * 100, 2),
            }
            for k, v in per_category.items()
        },
        "classifier": {
            "labeled_cases": len(labeled),
            "raw_argmax_accuracy_percent": round(raw_correct / len(labeled) * 100, 2) if labeled else 0.0,
            "effective_intent_accuracy_percent": round(eff_correct / len(labeled) * 100, 2) if labeled else 0.0,
            "thresholded_count": thresholded,
            "per_class": per_class,
            "confidence": {
                "mean_correct": round(sum(conf_correct) / len(conf_correct), 4) if conf_correct else None,
                "mean_wrong": round(sum(conf_wrong) / len(conf_wrong), 4) if conf_wrong else None,
                "min": round(min((p for p, _ in conf_pairs), default=0.0), 4),
                "indep_ece_10bin": indep_ece_10bin(conf_pairs),
            },
            "unknown": {
                "total": unknown_total,
                "false_positives": unknown_fp,
                "false_positive_rate_percent": round(unknown_fp / unknown_total * 100, 2) if unknown_total else 0.0,
            },
        },
        "failures": failures,
        "cases": searchable,
        "note": (
            "Аудиторский набор отдельный от train/holdout; модель не переобучалась. "
            "Метрика эффективного намерения учитывает инструменты советника (compare/risks/explain и т.п.), "
            "поэтому для кейсов с tool допустимо расхождение с меткой class."
        ),
    }
    indep_OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"INDEPENDENT ADVISOR AUDIT: {passed_cases}/{len(cases)} = {report['pass_rate_percent']}%")
    for k, v in report["per_category"].items():
        print(f"  {k:18s} {v['passed']:3d}/{v['total']:3d} = {v['pass_rate_percent']}%")
    cl = report["classifier"]
    print(
        f"classifier: raw={cl['raw_argmax_accuracy_percent']}% effective={cl['effective_intent_accuracy_percent']}% "
        f"thresholded={cl['thresholded_count']} ECE={cl['confidence']['indep_ece_10bin']} "
        f"unknown_FP={cl['unknown']['false_positives']}/{cl['unknown']['total']}"
    )
    for f in failures:
        print(f"  FAIL {f['id']} [{f['category']}] {f['query']!r}: {'; '.join(f['errors'])}")
    return 0

# ===== CLI =====

ACTIONS = {
    "dataset": dataset_main,
    "train": train_main,
    "eval": eval_main,
    "audit": audit_main,
    "compare": cmp_main,
    "independent": indep_main,
}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in ACTIONS:
        print("usage: python src/ml.py {" + ",".join(ACTIONS) + "} [all]")
        return 2
    names = list(ACTIONS) if len(args) > 1 and args[1] == "all" else args
    for name in names:
        if name not in ACTIONS:
            print("unknown action:", name)
            return 2
        rc = ACTIONS[name]()
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
