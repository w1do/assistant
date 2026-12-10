"""Guard ответа модели: не обещать запись, удержание окна и подтверждение человеком.

Модель без подтверждённого удержания иногда пишет «окно подержим за вами»,
«окончательно закрепится после предоплаты», «реквизиты пришлю следом» или «передам
заявку Дарье — она свяжется и всё уточнит». Источник истины — состояние записи в
модуле, а не текст промпта, поэтому такие предложения вырезаются независимо от
инструкций владельца. Обещание удержания допустимо только тогда, когда инструмент
подтвердил реальную запись (`LLM_TOOL_COMMITTED_KEY` в его результате): свободные
окна — ещё не удержанное время. Если после вырезания смысла не осталось, клиент
получает честный текст: фразу из ответа инструмента либо просьбу повторить. Вопросы
(«передать заявку администратору?») и предложения («могу уточнить у администратора»)
не трогаются — как в `lead_guard`.
"""

import re
from dataclasses import dataclass

from app.modules.chat.lead_guard import SAFE_PREFIXES, SENTENCE_BREAK, has_substance

# Причины срабатывания: совпадают с записями журнала `guard_events`.
BOOKING_PROMISE = "booking_promise"
HUMAN_CONFIRMATION = "human_confirmation"
TOOL_UNAVAILABLE = "tool_unavailable"

# Честные ответы, когда вырезать пришлось всё: без обещаний и без ссылки на человека.
HONEST_SLOTS_REPLY = "Давайте выберем время из свободных окон — какое вам удобнее?"
HONEST_RETRY_REPLY = (
    "Не получилось проверить свободное время — попробуйте, пожалуйста, ещё раз через минуту."
)

# Зачины-предложения из `SAFE_PREFIXES` не спасают обещание: «Давайте подержим окно за
# вами» и «Если внесёте предоплату, окно закрепится за вами» — те же обещания. Исключение —
# предложение собственного действия клиенту («могу уточнить у администратора»): там человек
# не исполнитель записи, а собеседник для вопроса.
OFFER_PREFIXES = (
    "могу",
    "можем",
    "можно",
    "хотите",
    "хотел",
    "хотела",
    "хочу",
    "уточните",
    "пожалуйста",
)

# Обещание брони и удержания окна: без подтверждённого удержания это выдумка модели,
# а после реального удержания «время удержано за вами» — правда модуля, её резать нельзя.
HOLD_PROMISE_PATTERNS = (
    # «окно подержим за вами», «время придержим для вас», «слот удержим».
    re.compile(r"\b(?:окн|врем|слот|мест|час)\w*\s+(?:\w+\s+){0,3}?(?:под|при|у|с)?держ\w*"),
    # «окончательно закрепится после предоплаты», «зафиксируем после оплаты».
    re.compile(
        r"\b(?:закреп|зафиксир)\w*\s+(?:\w+\s+){0,3}?(?:после|при)\s+(?:\w+\s+){0,2}?"
        r"(?:предоплат|оплат)\w*"
    ),
    # «окно закреплено за вами», «время забронировано за вами».
    re.compile(r"\b(?:окн|врем|слот|мест|брон|запис)\w*\s+(?:\w+\s+){0,3}?за\s+вами\b"),
    # «Предоплата 1 000 ₽ — и время ваше», «Место ваше, ждём чек».
    re.compile(
        r"\b(?:окн|врем|слот|мест|брон|запис)\w*\s+(?:\w+\s+){0,3}?(?:ваш|ваше|ваша|ваши)\b"
    ),
    # «Бронь оформим сразу после предоплаты», «время закрепим после оплаты».
    re.compile(
        r"\b(?:окн|врем|слот|мест|брон|запис)\w*\s+(?:\w+\s+){0,4}?"
        r"(?:оформ|закреп|зафиксир|забронир|зарезервир|созда|подтверд)\w*\s+"
        r"(?:\w+\s+){0,3}?после\s+(?:\w+\s+){0,2}?(?:предоплат|оплат)"
    ),
    # «Сразу после предоплаты оформим бронь», «после оплаты время закреплено».
    re.compile(
        r"\bпосле\s+(?:\w+\s+){0,2}?(?:предоплат|оплат)\w*\s+(?:\w+\s+){0,4}?"
        r"(?:оформ|закреп|зафиксир|забронир|зарезервир|подтверд)\w*"
    ),
)

# Реквизиты «следом» — неправда в любом состоянии: их выдаёт инструмент удержания, а не
# следующее сообщение. Между словом и «следом» модель успевает вставить полстроки:
# «Реквизиты для предоплаты 1 000 ₽ пришлю следом, в этом же диалоге».
LATE_REQUISITES_PATTERNS = (
    # «реквизиты пришлю следом», «реквизиты придут потом», «реквизиты позже».
    re.compile(
        r"\bреквизит\w*\s+(?:\S+\s+){0,8}?"
        r"(?:следом|позже|потом|позднее|в\s+ближайшее\s+время)"
    ),
    # «реквизиты пришлю после оплаты», «реквизиты придут после проверки».
    re.compile(
        r"\bреквизит\w*\s+(?:\S+\s+){0,8}?(?:пришл|вышл|отправ|скин|придут|появятся)\w*"
        r"\s+(?:\S+\s+){0,3}?после\b"
    ),
    # «пришлю реквизиты следом», «отправлю реквизиты позже».
    re.compile(r"\b(?:пришл|вышл|отправ|скин)\w*\s+(?:\S+\s+){0,2}?реквизит\w*"),
)

# Обещание брони, которое допускается только при подтверждённом удержании:
# запись могла быть удержана, и тогда «запись создана» — правда модуля, а не модели.
UNCONFIRMED_PROMISE_PATTERNS = (
    # «записал вас на завтра», «вы записаны».
    re.compile(r"\bзаписа(?:л|ла|ли)\s+вас\b"),
    re.compile(r"\bвы\s+(?:уже\s+)?записан\w*"),
    # «бронь забронирована», «время зарезервировано».
    re.compile(
        r"\b(?:окн|врем|слот|мест|запис|брон)\w*\s+(?:\w+\s+){0,2}?"
        r"(?:забронирован|зарезервирован|закреплен)\w*"
    ),
    # «запись создана», «запись подтверждена», «запись оформлена».
    re.compile(r"\bзапис\w*\s+(?:\w+\s+){0,2}?(?:создан|оформлен|подтвержден|готова)\w*"),
)

# Подтверждение человеком: администратор, владелец или названный по имени сотрудник.
HUMAN_ACTORS = (
    r"администратор|администратору|администратора|администратором"
    r"|менеджер|менеджеру|менеджера|менеджером"
    r"|оператор|оператору|оператора|оператором"
    r"|мастер|мастеру|мастера|мастером"
    r"|специалист|специалисту|специалиста|специалистом"
    r"|руководител|руководителю|руководителя"
    r"|владел|владельцу|владельца|владельцем"
    r"|дарь|дарье|дарья|дарьи|дарью"
    r"|наталь|натали|натал|елен|ольг"
)

# Что человек делает с записью клиента: подтверждает, согласует, оформляет, пишет первым.
PERSON_ACTIONS = (
    r"подтверд|согласу|провер|уточн|свяж|напиш|позвон|сообщ|оформ|запиш|забронир"
    r"|расскаж|подскаж|внес|верн"
)

HUMAN_CONFIRMATION_PATTERNS = (
    # «она подтвердит окно», «администратор подтвердит время», «согласует запись».
    re.compile(
        r"\b(?:подтверд(?:ит|ят|ил|ила|или)|согласу(?:ет|ют)|проверит)\s+"
        r"(?:\w+\s+){0,2}?(?:окн|врем|запис|слот|детал|брон)\w*"
    ),
    # «администратор подтвердит», «Дарья согласует», «владелец проверит».
    re.compile(rf"\b(?:{HUMAN_ACTORS})\w*\s+(?:\w+\s+){{0,3}}?(?:{PERSON_ACTIONS})\w*"),
    # «запись согласует мастер», «время подтвердит Дарья».
    re.compile(
        rf"\b(?:подтверд|согласу|провер|оформ|запиш|забронир)\w*\s+(?:\w+\s+){{0,2}}?"
        rf"(?:{HUMAN_ACTORS})\w*"
    ),
    # «после согласования с администратором», «после проверки Дарьей».
    re.compile(
        rf"\b(?:согласован|проверк|подтвержден)\w*\s+(?:\w+\s+){{0,3}}?"
        rf"(?:с\s+)?(?:{HUMAN_ACTORS})\w*"
    ),
    # «ждём подтверждения администратора», «ожидаем согласования Дарьи».
    re.compile(
        rf"\b(?:ждём|ждем|ожидаем|ждёт|ждет|ожидает)\s+(?:\w+\s+){{0,2}}?"
        rf"(?:подтвержд|согласован)\w*\s+(?:\w+\s+){{0,2}}?(?:{HUMAN_ACTORS})\w*"
    ),
    # «уточню у администратора», «согласую с Дарьей», «спрошу у владельца».
    re.compile(
        rf"\b(?:уточн|согласу|провер|спрош)\w*\s+(?:\w+\s+){{0,3}}?(?:у|с)\s+(?:{HUMAN_ACTORS})\w*"
    ),
)

# Человек как исполнитель записи — без глаголов подтверждения: имя или роль действуют в
# сторону клиента («Дарья свяжется с вами», «запись у Дарьи»). Роль в таких фразах может и
# не называться («она вам напишет»), поэтому ловим само действие.
PERSON_CONTACT_PATTERNS = (
    # «Дарья свяжется с вами и всё уточнит», «она вам напишет», «мастер вам позвонит».
    re.compile(rf"\b(?:{PERSON_ACTIONS})\w*\s+(?:\w+\s+){{0,2}}?(?:с\s+вами|вам|вас)\b"),
    # «Ждите сообщения от Дарьи», «ожидайте звонка администратора».
    re.compile(
        r"\b(?:ждём|ждем|жду|жди|ждите|ожидаем|ожидайте)\s+"
        r"(?:\w+\s+){0,3}?(?:сообщени|звонк|ответ|связ)\w*"
    ),
    # «Запись у Дарьи», «бронь у мастера» — человек распоряжается записью клиента.
    re.compile(
        r"\b(?:запис|брон|окн|врем|слот)\w*\s+(?:уже\s+)?у\s+"
        r"(?!(?:вас|нас|меня|него|не[её]|себя)\b)\w+"
    ),
)

# Заявка — это обращение, а не бронь: обещание связи по ней проверяет `lead_guard`,
# иначе безобидное «администратор увидит заявку в панели и свяжется с вами» резалось бы
# здесь. Запись, окно и чек в предложении возвращают его гарду записи.
LEAD_ONLY = re.compile(r"заявк|обращени")
BOOKING_TOPIC = re.compile(r"запис|окн|врем|слот|мест|брон|чек")

# Ссылка на недоступность инструмента вместо вызова: для клиента это не ответ.
TOOL_UNAVAILABLE_PATTERNS = (
    # «инструмент записи недоступен», «инструмент календаря не работает».
    re.compile(r"\bинструмент\w*\s+(?:\w+\s+){0,3}?(?:недоступ|не\s+работа|не\s+отвеча)\w*"),
    # «запись сейчас недоступна», «функция записи временно не работает».
    re.compile(
        r"\b(?:запис|брон)\w*\s+(?:\w+\s+){0,3}?(?:сейчас\s+|временно\s+)?"
        r"(?:недоступ|не\s+работа|не\s+доступн|сбоит)\w*"
    ),
    # «календарь не отвечает», «расписание не работает», «график недоступен».
    re.compile(
        r"\b(?:календар|расписани|график)\w*\s+(?:\w+\s+){0,3}?"
        r"(?:недоступ|не\s+отвеча|не\s+работа|не\s+груз|не\s+доступн|сбоит)\w*"
    ),
    # «не могу записать вас», «не получается забронировать время».
    re.compile(r"\bне\s+(?:могу|получается)\s+(?:\w+\s+){0,3}?(?:записать|забронировать)\w*"),
)


@dataclass(frozen=True)
class BookingFacts:
    """Что реально сделали инструменты записи в этом ходе.

    `tool_used` — хотя бы один инструмент ответил без ошибки (например, свободные окна);
    `committed` — инструмент подтвердил реальное удержание или запись
    (`LLM_TOOL_COMMITTED_KEY` в его результате), и только тогда текст модели об удержании
    перестаёт быть выдумкой; `client_reply` — готовая фраза клиенту о фактическом
    состоянии из ответа инструмента.
    """

    tool_used: bool = False
    committed: bool = False
    client_reply: str | None = ""


@dataclass(frozen=True)
class BookingGuardVerdict:
    """Результат проверки: текст для клиента, причины и вырезанные предложения."""

    text: str
    reasons: tuple[str, ...] = ()
    removed: tuple[tuple[str, str], ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.removed)


def check_booking_reply(text: str, *, facts: BookingFacts | None = None) -> BookingGuardVerdict:
    """Проверяет ответ и возвращает безопасный текст вместо обещаний записи."""
    facts = facts or BookingFacts()
    removed = _violations(text, facts=facts)
    if not removed:
        return BookingGuardVerdict(text=text)
    reasons = tuple(dict.fromkeys(reason for reason, _sentence in removed))
    # «Инструмент недоступен» — не ответ: такой текст заменяется целиком.
    if TOOL_UNAVAILABLE in reasons:
        return BookingGuardVerdict(honest_reply(facts), reasons, removed)
    stripped = strip_booking_claims(text, facts=facts)
    if not has_substance(stripped):
        return BookingGuardVerdict(honest_reply(facts), reasons, removed)
    return BookingGuardVerdict(stripped, reasons, removed)


def claims_booking(text: str, *, facts: BookingFacts | None = None) -> bool:
    """В ответе есть обещание записи, удержания окна или подтверждения человеком."""
    return bool(_violations(text, facts=facts or BookingFacts()))


def strip_booking_claims(text: str, *, facts: BookingFacts | None = None) -> str:
    """Убирает предложения с обещаниями; остальные строки остаются как были."""
    facts = facts or BookingFacts()
    kept_lines: list[str] = []
    for line in text.splitlines():
        sentences = [part for part in _sentences(line) if not _reasons(part, facts)]
        stripped = " ".join(sentence.strip() for sentence in sentences).strip()
        if stripped:
            kept_lines.append(stripped)
    return "\n".join(kept_lines).strip()


def honest_reply(facts: BookingFacts) -> str:
    """Честный ответ по фактическому состоянию: фраза инструмента либо просьба повторить."""
    reply = (facts.client_reply or "").strip()
    if reply:
        return reply
    return HONEST_SLOTS_REPLY if facts.tool_used else HONEST_RETRY_REPLY


def _violations(text: str, *, facts: BookingFacts) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for line in text.splitlines():
        for sentence in _sentences(line):
            for reason in _reasons(sentence, facts):
                pairs.append((reason, sentence.strip()))
    return tuple(pairs)


def _reasons(sentence: str, facts: BookingFacts) -> tuple[str, ...]:
    """Причины срабатывания для предложения; вопросы и предложения не трогаются."""
    text = sentence.strip()
    if not text or "?" in text:
        return ()
    lowered = text.lower()
    found: list[str] = []
    if any(pattern.search(lowered) for pattern in TOOL_UNAVAILABLE_PATTERNS):
        found.append(TOOL_UNAVAILABLE)
    if _promises_person(lowered):
        found.append(HUMAN_CONFIRMATION)
    if _promises_hold(lowered, facts):
        found.append(BOOKING_PROMISE)
    if not found:
        return ()
    reasons = tuple(found)
    if _prefix_exempts(lowered, reasons):
        return ()
    return reasons


def _promises_person(lowered: str) -> bool:
    """Человек назван исполнителем записи: подтвердит, согласует, свяжется, напишет."""
    if LEAD_ONLY.search(lowered) and not BOOKING_TOPIC.search(lowered):
        return False
    return any(pattern.search(lowered) for pattern in HUMAN_CONFIRMATION_PATTERNS) or any(
        pattern.search(lowered) for pattern in PERSON_CONTACT_PATTERNS
    )


def _promises_hold(lowered: str, facts: BookingFacts) -> bool:
    """Обещание удержания окна или брони без подтверждённого инструментом удержания."""
    if any(pattern.search(lowered) for pattern in LATE_REQUISITES_PATTERNS):
        # Реквизиты «следом» — неправда в любом состоянии, даже после удержания.
        return True
    if facts.committed:
        return False
    return any(pattern.search(lowered) for pattern in HOLD_PROMISE_PATTERNS) or any(
        pattern.search(lowered) for pattern in UNCONFIRMED_PROMISE_PATTERNS
    )


def _prefix_exempts(lowered: str, reasons: tuple[str, ...]) -> bool:
    """Зачин-предложение снимает срабатывание, только если это не обещание.

    «Могу уточнить у администратора» — предложение собственного действия клиенту, там
    человек не исполнитель записи. «Давайте подержим окно за вами» и «Если внесёте
    предоплату, окно закрепится за вами» — обещания, и зачин их не спасает.
    """
    if not any(lowered.startswith(prefix) for prefix in SAFE_PREFIXES):
        return False
    return reasons == (HUMAN_CONFIRMATION,) and lowered.startswith(OFFER_PREFIXES)


def _sentences(line: str) -> list[str]:
    return [part for part in SENTENCE_BREAK.split(line) if part.strip()]
