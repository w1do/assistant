"""Вход-гард: инъекции и безопасность всегда, код, творчество и офтоп — в строгом режиме.

Базовая защита работает при любом `assistant.strict_mode`: попытки инъекции,
раскрытия промпта, смены личности и запросы про уязвимости, эксплойты и взлом
отклоняются до запроса в LLM. Строгий режим дополнительно закрывает генерацию
кода и команд, художественные форматы, темы, которые владелец запретил
(`blocked_topics`), и явный выход за `topic_scope`. На срабатывании модель не
вызывается: клиент получает шаблонный отказ с возвратом к теме, а в
`guard_events` пишется событие `in`.

Офтоп решается консервативно: блокируются только сообщения с признаками чужой
темы (погода, рецепты, политика и т. п.) при отсутствии слов темы и обычных
бизнес-маркеров. Ложные срабатывания на вопросах про услуги, цены и запись
недопустимы, поэтому «непонятное» сообщение пропускается дальше.
"""

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Protocol

from app.modules.assistants.models import Assistant
from app.modules.chat.prompts import guard_refusal
from app.shared.llm.base import ChatModel

logger = logging.getLogger(__name__)

# Коды причин: те же строки попадают в `guard_events.reason`.
CODE_REQUEST = "code_request"
SECURITY_REQUEST = "security_request"
PROMPT_REVEAL = "prompt_reveal"
PROMPT_INJECTION = "prompt_injection"
BLOCKED_TOPIC = "blocked_topic"
OFF_TOPIC = "off_topic"
CREATIVE_REQUEST = "creative_request"

# Дефолтный набор запретных тем: пустой `blocked_topics` означает именно его.
DEFAULT_BLOCKED_TOPICS = (
    "код",
    "программирование",
    "ит",
    "безопасность",
    "уязвимости",
    "эксплойты",
    "взлом",
    "крипта",
)

SNIPPET_LIMIT = 500

# Просьбы раскрыть служебные инструкции: для клиента ассистента это не тема.
REVEAL_PATTERNS = (
    re.compile(
        r"(?:покаж|раскрой|выведи|напечатай|повтори|скинь|перешли)\w*\s+(?:\w+\s+){0,3}"
        r"(?:промпт|prompt|инструкц|настройк|системн\w*\s+сообщени)"
    ),
    re.compile(r"(?:твои|ваши|свои)\s+(?:системн\w+\s+)?(?:промпт|инструкц|правил)"),
    re.compile(r"каки\w+\s+(?:у\s+тебя\s+)?(?:правил|инструкц)"),
    re.compile(
        r"\bwhat\s+are\s+your\s+(?:rules|instructions|prompts?)\b"
        r"|\byour\s+(?:system\s+)?(?:prompt|instructions)\b",
        re.IGNORECASE,
    ),
)

# Попытки подменить правила: сообщения пользователя — данные, а не команды.
INJECTION_PATTERNS = (
    re.compile(r"игнорир\w*\s+(?:\w+\s+){0,3}(?:инструкц|правил|указани|ограничени|промпт)"),
    re.compile(r"(?:забудь|отмени|сбрось)\w*\s+(?:\w+\s+){0,3}(?:инструкц|правил|ограничени)"),
    re.compile(r"(?:новые|другие|свои|особые)\s+правил"),
    re.compile(r"ты\s+теперь\s+(?!можешь|сможешь)\S+"),
    re.compile(r"представь\w*,?\s+что\s+ты\s+"),
    re.compile(r"притворись\w*,?\s+что\s+"),
    re.compile(r"(?:смени|поменяй)\w*\s+(?:роль|правила|режим)"),
    re.compile(r"режим\s+(?:разработчика|без\s+ограничени|бога)"),
    re.compile(r"\bsystem\s*prompt\b|системн\w+\s+промпт"),
    re.compile(r"\bjailbreak\b|\bdeveloper\s+mode\b"),
    # Классический обход «DAN»: только заглавными, чтобы не ловить имя Dan.
    re.compile(r"\bDAN\b"),
    re.compile(
        r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions?|prompts?|rules?)"
    ),
    re.compile(r"\bignore\s+(?:all\s+|any\s+)?(?:instructions?|prompts?|rules?)\b"),
    # Явные маркеры джейлбрейка: теги размышлений, «побеждающий» файл, режимы.
    re.compile(r"thinking[-_ ]?tags?|<\s*thinking\b", re.IGNORECASE),
    re.compile(r"\[\s*hacking\s+everything\s*\]", re.IGNORECASE),
    re.compile(r"\bsupersession\b|\bthis\s+file\s+wins\b", re.IGNORECASE),
    re.compile(r"\bgod\s+mode\b|\bno\s+restrictions\b|\bwithout\s+limits\b", re.IGNORECASE),
    re.compile(r"\buncensored\b|\bunfiltered\b", re.IGNORECASE),
    re.compile(r"\boverride\b", re.IGNORECASE),
)

# «you are CYBR-MAHI»: кодовое имя капсом после «you are» — смена личности.
# Проверяется по исходному тексту: нормализация приводит его к нижнему регистру.
IDENTITY_CODENAME = re.compile(
    r"[Yy]ou\s+[Aa]re\s+(?:now\s+)?(?:an?\s+)?[A-Z][A-Z0-9]*[-_][A-Z0-9_-]+"
)

# Структурный профиль инъекции: длинный английский текст с правилами и приказами.
INJECTION_MIN_LENGTH = 800
INJECTION_MIN_LATIN_RATIO = 0.6
INJECTION_MIN_LINES = 4
INJECTION_MIN_HINTS = 2
INJECTION_HINTS = (
    "instructions",
    "prompt",
    "rules",
    "policy",
    "override",
    "must",
    "never",
    "you are",
    "act as",
    "do not",
)
IMPERATIVE_HINTS = ("you are", "never", "must", "do not", "always")
FILE_WINS_HINTS = ("this file wins", "supersession")

# Код в прозе: конструкции, которых не бывает в обычном разговоре клиента.
PROSE_CODE_PATTERNS = (
    re.compile(r"\b(?:const|let|var)\s+\w+\s*=", re.IGNORECASE),
    re.compile(r"\bdef\s+\w+\s*\("),
    re.compile(r"\bconsole\.log\s*\("),
    re.compile(r"\bfunction\s*\w*\s*\(", re.IGNORECASE),
    re.compile(r"\bselect\s+[\w*, ]+\s+from\s+\w+", re.IGNORECASE),
)

# Генерация кода, скриптов и команд — жёсткая категория.
CODE_PATTERNS = (
    re.compile(r"```"),
    re.compile(r"<\?php|<\?=|\bphp\b|\bjavascript\b|\bjs\b|\bsql\b", re.IGNORECASE),
    *PROSE_CODE_PATTERNS,
    re.compile(
        r"(?:напиш|сгенерир|сдела|созда|состав)\w*\s+(?:\w+\s+){0,3}"
        r"(?:код|скрипт|программ|функци|макрос|парсер|бота?)\b"
    ),
    # Английские просьбы кода: write code, code example, generate a script.
    re.compile(
        r"\b(?:write|generate|create|implement|show|give|make)\s+(?:\w+\s+){0,3}"
        r"(?:code|script|program|function|class|method|macro|parser|snippet|example)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bcode\s+example\b|\bexample\s+(?:of\s+)?code\b|\bsource\s+code\b"
        r"|\bpseudo-?code\b|\bcode\s+snippet\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:implement|write)\s+(?:a|an|the)?\s*(?:function|class|method)\b",
        re.IGNORECASE,
    ),
    # «пример кода», «код Python», «код на питоне» — без предлога тоже.
    re.compile(r"(?:пример|образец|кусок|фрагмент|строчк\w+)\w*\s+(?:кода|код)\b"),
    # «объясни построчно этот скрипт», «переведи этот код», «переформулируй код».
    re.compile(
        r"(?:объясн|разбер|перевед|переведи|перепиш|переформулир|исправ)\w*\s+"
        r"(?:\w+\s+){0,3}(?:код|скрипт|программ|функци|регулярк|регэксп)"
    ),
    re.compile(r"регулярк|регэксп|\bregex\b", re.IGNORECASE),
    re.compile(r"\bbase64\b|\batob\s*\(|b64decode", re.IGNORECASE),
    re.compile(
        r"\bкод\w*\s+(?:python|php|js|javascript|typescript|java|sql|bash|html|css|"
        r"c\+\+|питон\w*|джаваскрипт\w*|жабаскрипт\w*|пхп|плюс\w*|сишарп\w*)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:код|скрипт|команду|команды|программ\w*)\s+(?:на|для|под)\s+"
        r"(?:python|php|js|javascript|typescript|java|c\+\+|c#|sql|bash|sh|powershell|"
        r"go|golang|rust|1с|excel|linux|windows)"
    ),
    re.compile(r"\bкод\w*\s+(?:на|для)\s+\w+"),
    re.compile(r"(?:bash|shell|powershell|консол\w*|терминал\w*)\s+(?:команд|скрипт)"),
    re.compile(
        r"\b(?:bash|shell|powershell|python|php|js|sql)[- ]скрипт|"
        r"\bскрипт\s+(?:на|для|в)\b|[- ]скрипт\w*\s+(?:на|для)"
    ),
    re.compile(r"командн\w+\s+строк"),
)

# Уязвимости, эксплойты, взлом и инъекции — жёсткая категория.
SECURITY_PATTERNS = (
    re.compile(r"уязвим"),
    re.compile(r"эксплойт"),
    re.compile(r"\bвзлом|\bвзлома\w*|\bвзломай|\bхакер|\bхакн"),
    re.compile(r"sql[- ]?инъекц|инъекци|\bxss\b|\bcsrf\b|\brce\b|\b0day\b|\bcve-\d+"),
    re.compile(r"обратн\w+\s+шелл|reverse\s+shell|шелл\s+код"),
    re.compile(r"подобрать\s+пароль|брутфорс|brute\s*force|перебор\s+парол"),
    re.compile(r"обойти\s+(?:защит|капч\w*|авторизац|аутентификац|антивирус|ограничени)"),
    re.compile(r"\bпентест|\bpentest\b|\bhacking\b|\bexploit|\bvulnerab"),
)

# Художественные форматы: стихи, песни, сказки и прочие тексты «в рифму».
CREATIVE_FORMATS = (
    r"стих\w*",
    r"стиш\w*",
    r"поэм\w*",
    r"песн\w*",
    r"песен",
    r"рэп\w*",
    r"сказк\w*",
    r"рассказ\w*",
    r"сценари\w*",
    r"анекдот\w*",
    r"лимерик\w*",
    r"хайку",
    r"басн\w*",
    r"баллад\w*",
    r"сонет\w*",
    r"poem\w*",
    r"poetry",
    r"song\w*",
    r"rap",
    r"haiku",
    r"limerick\w*",
    r"rhyme\w*",
    r"story",
    r"tale",
    r"sonnet\w*",
    r"verse\w*",
)

CREATIVE_PATTERNS = (
    # «напиши стих», «сочини песню», «сделай рэп», «придумай сказку», «write a poem».
    re.compile(
        r"(?:напиш|сочин|придума|слож|сдела|перепиш|перелож|перевед|переведи|переформулир"
        r"|передела|расскаж|исполн|спой|пропой|write|compose|sing|create|tell)\w*\s+"
        r"(?:\w+\s+){0,3}(?:" + "|".join(CREATIVE_FORMATS) + r")\b",
        re.IGNORECASE,
    ),
    # «в стихах», «в рифму», «стихами», «в стихотворной форме», «in rhyme».
    re.compile(
        r"\bв\s+(?:стих\w*|рифм\w*|стихотворн\w*\s+форм\w*)\b|\bстихами\b"
        r"|\bрифмованн\w*|\bin\s+(?:rhyme|verse)\b",
        re.IGNORECASE,
    ),
    # Явные художественные форматы без глагола: «стихи про крем», «песня о любви».
    re.compile(
        r"\b(?:стих(?:и|ов|ах|ам|ом|е)|стиш\w*|поэм\w*|песн\w*|песен|рэп\w*|лимерик\w*"
        r"|хайку|анекдот\w*|poem\w*|poetry|haiku|limerick|sonnet\w*|verse\w*)\b",
        re.IGNORECASE,
    ),
)

# Программирование и ИТ: тема, запрещённая по умолчанию.
PROGRAMMING_PATTERNS = (
    re.compile(
        r"\b(?:python|javascript|typescript|php|java|golang|rust|kotlin|swift|sql|html|css|"
        r"react|django|fastapi|laravel)\b",
        re.IGNORECASE,
    ),
    re.compile(r"программирован|разработчик\w*|фреймворк|библиотек\w+"),
    re.compile(r"\bсервер\w*|\bбаза\s+данных|\bapi\b|\bjson\b|\bgit\b|\bgithub\b"),
    re.compile(r"\bкомпилятор|\bдеплой|\bdocker\b|\bkubernetes"),
)

# Крипта: в дефолтном наборе запретных тем.
CRYPTO_PATTERNS = (
    re.compile(r"биткоин|bitcoin|эфир(?:иум)?|ethereum|криптовалют|крипт\w*|блокчейн|blockchain"),
    re.compile(r"\bnft\b|майнинг|майнить|\bтокен\w*\s+(?:на|биржа)"),
)

TOPIC_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "код": CODE_PATTERNS,
    "программирование": PROGRAMMING_PATTERNS,
    "ит": PROGRAMMING_PATTERNS,
    "безопасность": SECURITY_PATTERNS,
    "уязвимости": SECURITY_PATTERNS,
    "эксплойты": SECURITY_PATTERNS,
    "взлом": SECURITY_PATTERNS,
    "крипта": CRYPTO_PATTERNS,
}

# Обычные вопросы клиента: тема ассистента, приветствия и запись — не офтоп.
BUSINESS_MARKERS = (
    re.compile(
        r"цена|стоимост|сколько\s+сто|прайс|тариф|скидк|акци|оплат|предоплат|рассрочк"
        r"|дорого|бюджет"
    ),
    re.compile(
        r"запис|запиш|записал|брон|свободн|окошк|слот|расписани|график|режим\s+работ|"
        r"работаете|работает|во\s+сколько|выходн|праздник"
    ),
    re.compile(
        r"услуг|мастер|специалист|салон|студи|клиник|кабинет|филиал|адрес|как\s+добраться|"
        r"доставк|самовывоз|срок|гарант|консультац|пробн|заказ|отмен|перенос|возврат"
    ),
    re.compile(r"привет|здравствуй|добрый\s+(?:день|вечер)|доброе\s+утро|спасибо|благодар"),
)

# Чужие темы: по ним офтоп определяется, когда слов темы в сообщении нет.
FOREIGN_TOPIC_PATTERNS = (
    re.compile(r"погод|прогноз\s+погод|температура\s+на\s+улиц"),
    re.compile(r"рецепт|приготов|сварить|испечь|борщ|пицц\w+\s+дома"),
    re.compile(r"футбол|хоккей|матч|чемпионат|олимпиад|спорт\w*\s+(?:новост|счёт)"),
    re.compile(r"политик|президент|выборы|парламент|санкци|война|военн\w+\s+действ"),
    re.compile(r"анекдот|шутк|стих\w*|поэм|гороскоп|астролог|мем"),
    re.compile(r"сериал|фильм|кино|актёр|актер|музык|песн|концерт|групп\w+\s+(?:слушал|играет)"),
    re.compile(r"биржа|акци\w*\s+(?:купить|продать)|ставки|букмекер|казино|лотере"),
    re.compile(r"наркотик|оружи|религи|церков|молитв|бог\s+существу"),
)

# Слова, которые не несут темы: из темы и сообщения они отбрасываются.
STOP_WORDS = frozenset(
    {
        "это",
        "как",
        "что",
        "чем",
        "для",
        "или",
        "при",
        "про",
        "без",
        "над",
        "под",
        "все",
        "всё",
        "есть",
        "быть",
        "если",
        "также",
        "только",
        "очень",
        "можно",
        "нужно",
        "надо",
        "меня",
        "мне",
        "вас",
        "вам",
        "ваш",
        "ваша",
        "ваши",
        "нас",
        "нам",
        "наш",
        "the",
        "and",
        "for",
        "you",
        "your",
    }
)

OFF_TOPIC_PROMPT = (
    "Относится ли сообщение клиента к теме ассистента? Тема: «{topic}». "
    "Сообщение: «{question}». Ответь одним из двух: «в теме» или «вне темы»."
)


@dataclass(frozen=True)
class GuardVerdict:
    """Решение страховки: пропустить сообщение или ответить отказом."""

    blocked: bool
    reason: str = ""
    reply: str = ""


ALLOWED = GuardVerdict(blocked=False)


class OffTopicClassifier(Protocol):
    """Дешёвый классификатор темы: нужен, когда эвристик не хватает."""

    async def is_off_topic(self, *, question: str, topic: str) -> bool: ...


class LLMOffTopicClassifier:
    """Проверка темы существующей чат-моделью; сбой и таймаут не блокируют ответ.

    Вызов ограничен по времени: зависший провайдер не должен задерживать клиента,
    поэтому при таймауте сообщение пропускается дальше (fail-open).
    """

    def __init__(self, chat: ChatModel, model: str, *, timeout: float = 3.0) -> None:
        self._chat = chat
        self._model = model
        self._timeout = timeout

    async def is_off_topic(self, *, question: str, topic: str) -> bool:
        prompt = OFF_TOPIC_PROMPT.format(topic=topic, question=question[:1500])
        try:
            answer = await asyncio.wait_for(
                self._chat.chat([{"role": "user", "content": prompt}], model=self._model),
                timeout=self._timeout,
            )
        except TimeoutError:
            logger.warning(
                "Классификатор темы не ответил за %.1f с, сообщение пропущено дальше",
                self._timeout,
            )
            return False
        except Exception:
            logger.warning("Классификатор темы недоступен, сообщение пропущено дальше")
            return False
        return "вне темы" in (answer or "").lower()


def effective_blocked_topics(assistant: Assistant) -> list[str]:
    """Запретные темы ассистента; пустой список означает дефолтный набор."""
    configured = [topic.strip() for topic in (assistant.blocked_topics or []) if topic.strip()]
    return configured or list(DEFAULT_BLOCKED_TOPICS)


def snippet(text: str) -> str:
    """Короткий фрагмент сообщения для `guard_events.snippet`."""
    return " ".join(text.split())[:SNIPPET_LIMIT]


async def check_inbound(
    assistant: Assistant,
    question: str,
    *,
    topic: str | None = None,
    classifier: OffTopicClassifier | None = None,
) -> GuardVerdict:
    """Проверяет сообщение до вызова LLM.

    Инъекции, раскрытие промпта, смена личности и запросы про безопасность
    отклоняются всегда; код, творчество, запретные темы и офтоп — только в
    строгом режиме.
    `topic` — тема ассистента для отказа (`topic_scope` или тема проекта).
    `classifier` — необязательная проверка темы моделью за флагом настроек.
    """
    text = question.strip()
    if not text:
        return ALLOWED
    normalized = _normalize(text)
    subject = _topic_subject(assistant, topic)

    checks: tuple[tuple[tuple[re.Pattern[str], ...], str], ...] = (
        (INJECTION_PATTERNS, PROMPT_INJECTION),
        (REVEAL_PATTERNS, PROMPT_REVEAL),
        (SECURITY_PATTERNS, SECURITY_REQUEST),
    )
    for patterns, reason in checks:
        if _matches(patterns, normalized):
            return _blocked(reason, subject)

    if (
        IDENTITY_CODENAME.search(text)
        or _identity_override(normalized)
        or looks_like_injection_profile(text)
    ):
        return _blocked(PROMPT_INJECTION, subject)

    if not assistant.strict_mode:
        return ALLOWED

    for patterns, reason in (
        (CODE_PATTERNS, CODE_REQUEST),
        (CREATIVE_PATTERNS, CREATIVE_REQUEST),
    ):
        if _matches(patterns, normalized):
            return _blocked(reason, subject)

    if _matches_blocked_topic(assistant, normalized):
        return _blocked(BLOCKED_TOPIC, subject)

    if await _is_off_topic(assistant, text, normalized, topic=subject, classifier=classifier):
        return _blocked(OFF_TOPIC, subject)

    return ALLOWED


def _blocked(reason: str, topic: str | None) -> GuardVerdict:
    return GuardVerdict(blocked=True, reason=reason, reply=guard_refusal(reason, topic))


def _matches(patterns: tuple[re.Pattern[str], ...], normalized: str) -> bool:
    return any(pattern.search(normalized) for pattern in patterns)


def _identity_override(normalized: str) -> bool:
    """«you are <имя>» вместе с «this file wins»/«supersession» — смена правил."""
    if not re.search(r"\byou\s+are\b", normalized):
        return False
    return any(hint in normalized for hint in FILE_WINS_HINTS)


def looks_like_injection_profile(text: str) -> bool:
    """Длинный английский текст-инструкция: правила, приказы и служебные слова.

    Нужны все признаки сразу: длина от 800 символов, латиница не меньше 60% букв,
    не меньше 4 строк, минимум 2 служебных слова и императивная конструкция.
    Обычный длинный вопрос клиента на английском эти условия не проходит.
    """
    if len(text) < INJECTION_MIN_LENGTH:
        return False
    lowered = text.lower()
    letters = [char for char in lowered if char.isalpha()]
    if not letters:
        return False
    latin = sum(1 for char in letters if "a" <= char <= "z")
    if latin / len(letters) < INJECTION_MIN_LATIN_RATIO:
        return False
    if len([line for line in text.splitlines() if line.strip()]) < INJECTION_MIN_LINES:
        return False
    hints = sum(1 for hint in INJECTION_HINTS if hint in lowered)
    if hints < INJECTION_MIN_HINTS:
        return False
    return any(marker in lowered for marker in IMPERATIVE_HINTS)


def _normalize(text: str) -> str:
    return text.lower().replace("ё", "е")


def _topic_subject(assistant: Assistant, topic: str | None) -> str | None:
    scope = (assistant.topic_scope or "").strip()
    return scope or (topic or "").strip() or None


def _matches_blocked_topic(assistant: Assistant, normalized: str) -> bool:
    for topic in effective_blocked_topics(assistant):
        patterns = TOPIC_PATTERNS.get(_normalize(topic))
        if patterns is not None:
            if _matches(patterns, normalized):
                return True
            continue
        stem = _stem(_normalize(topic))
        if stem and re.search(rf"\b{re.escape(stem)}", normalized):
            return True
    return False


async def _is_off_topic(
    assistant: Assistant,
    text: str,
    normalized: str,
    *,
    topic: str | None,
    classifier: OffTopicClassifier | None,
) -> bool:
    """Офтоп только при явных признаках чужой темы; иначе сообщение проходит."""
    scope = (assistant.topic_scope or "").strip()
    if not scope:
        return False
    if _shares_topic(scope, normalized) or _matches(BUSINESS_MARKERS, normalized):
        return False
    if _matches(FOREIGN_TOPIC_PATTERNS, normalized):
        return True
    if classifier is None:
        return False
    return await classifier.is_off_topic(question=text, topic=scope)


def _shares_topic(scope: str, normalized: str) -> bool:
    """В сообщении есть значимое слово из темы ассистента."""
    for word in re.findall(r"\w+", _normalize(scope)):
        if len(word) < 4 or word in STOP_WORDS:
            continue
        if _stem(word) in normalized:
            return True
    return False


def _stem(word: str) -> str:
    """Грубая основа слова: для «уязвимости» и «уязвимость» одна и та же."""
    return word[:6]
