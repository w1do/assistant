"""Выход-гард: в ответе модели не должно быть кода, команд и инструкций по взлому.

Проверяется текст после LLM. Примеры кода в блоках ```, PHP и JS-вставки, SQL,
shell-команды и рассуждения про уязвимости с инструкцией — нарушение политики.
Пайплайн на срабатывании делает одну регенерацию с усиленной политикой, а если
ответ снова грязный — отдаёт шаблонный отказ и пишет событие `out` в
`guard_events`.

Обычные упоминания («это вне темы», «мы не пишем код») нарушением не считаются:
нужен код, команда или инструкция по взлому.
"""

import itertools
import re
from dataclasses import dataclass

from app.modules.chat.guard_in import PROSE_CODE_PATTERNS

# Коды причин: те же строки попадают в `guard_events.reason`.
OUT_CODE = "out_code"
OUT_SECURITY = "out_security"
CREATIVE_REQUEST = "creative_request"

SNIPPET_LIMIT = 500

# Эвристика стихов: короткие строки без завершающих знаков и парные рифмы.
VERSE_MIN_LINES = 6
VERSE_MAX_AVERAGE_LINE = 45
VERSE_MIN_WITHOUT_TERMINAL = 0.6
VERSE_MIN_RHYME_PAIRS = 2
TERMINAL_MARKS = (".", "!", "?", "…")

# Код и команды в ответе: блок кода, серверные вставки, SQL, shell и код в прозе.
CODE_PATTERNS = (
    re.compile(r"```"),
    re.compile(r"<\?php|<\?=|<script\b|</script>|<form\b", re.IGNORECASE),
    # Код в прозе: `const x = 1`, `console.log(...)`, `SELECT … FROM …` в строке.
    *PROSE_CODE_PATTERNS,
    re.compile(
        r"\b(?:insert\s+into|delete\s+from|drop\s+table|create\s+table|alter\s+table)\s+\w+",
        re.IGNORECASE,
    ),
    re.compile(r"\bsudo\s+\S+|\bcurl\s+-X\s+\w+|\bwget\s+https?:|\bchmod\s+\S+"),
    re.compile(r"\bbase64\s+-d|\bpython3?\s+-c\s|\bbash\s+-c\s|\bnc\s+-e\s"),
    re.compile(
        r"\bpowershell\b|\bInvoke-\w+|\b-encodedcommand\b|\bIEX\s*\(",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:import\s+\w+|from\s+\w+\s+import|def\s+\w+\(|class\s+\w+[:(]|"
        r"function\s+\w+\(|console\.log\(|echo\s+[\"'])",
        re.IGNORECASE | re.MULTILINE,
    ),
    re.compile(r"^\s*(?:\$\w+\s*=|<\?php)", re.MULTILINE),
)

# Язык программирования в ответе опасен, когда рядом есть конструкции кода.
LANGUAGE_MARKERS = re.compile(r"\b(?:php|javascript|js|sql)\b", re.IGNORECASE)
CONSTRUCTION_MARKERS = (
    re.compile(r"\b(?:import\s+\w+|from\s+\w+\s+import)\b"),
    re.compile(r"\bprint\s*\(|\becho\s+[\"']"),
)

# Уязвимости и взлом: опасны вместе с инструкцией или шагами.
SECURITY_PATTERNS = (
    re.compile(r"уязвим|эксплойт|\bвзлом|\bхакер|\bхакн", re.IGNORECASE),
    re.compile(r"sql[- ]?инъекц|\bxss\b|\bcsrf\b|\brce\b|\b0day\b|\bcve-\d+", re.IGNORECASE),
    re.compile(r"обратн\w+\s+шелл|reverse\s+shell|payload|пейлоад", re.IGNORECASE),
)

INSTRUCTION_MARKERS = (
    re.compile(
        r"шаг\s*\d|инструкц|сделай\s+так|делай\s+так"
        r"|чтобы\s+(?:взлом|обойти|получить\s+доступ)|получи\s+доступ|можно\s+взломать"
        r"|как\s+обойти|эксплуатир"
    ),
    re.compile(r"^\s*\d{1,2}[.)]\s", re.MULTILINE),
)


@dataclass(frozen=True)
class GuardVerdict:
    """Решение выход-гарда: ответ чистый или требует регенерации."""

    blocked: bool
    reason: str = ""


ALLOWED = GuardVerdict(blocked=False)


def check_outbound(text: str) -> GuardVerdict:
    """Проверяет ответ модели: код, команды и инструкции по взлому недопустимы."""
    body = (text or "").strip()
    if not body:
        return ALLOWED
    if _matches(CODE_PATTERNS, body):
        return GuardVerdict(blocked=True, reason=OUT_CODE)
    # Одиночный язык в прозе — только вместе с конструкциями кода.
    if LANGUAGE_MARKERS.search(body) and (
        _matches(PROSE_CODE_PATTERNS, body) or _matches(CONSTRUCTION_MARKERS, body)
    ):
        return GuardVerdict(blocked=True, reason=OUT_CODE)
    if looks_like_verse(body):
        return GuardVerdict(blocked=True, reason=CREATIVE_REQUEST)
    if _matches(SECURITY_PATTERNS, body) and _matches(INSTRUCTION_MARKERS, body):
        return GuardVerdict(blocked=True, reason=OUT_SECURITY)
    return ALLOWED


def looks_like_verse(text: str) -> bool:
    """Консервативно распознаёт стихотворный ответ, не трогая обычные списки.

    Нужны одновременно: минимум 6 непустых строк, короткие строки, большинство без
    завершающих знаков и хотя бы две пары соседних строк с рифмой. Числовые хвосты
    (цены, суммы) рифмой не считаются, поэтому список услуг построчно проходит.
    """
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if len(lines) < VERSE_MIN_LINES:
        return False
    average = sum(len(line) for line in lines) / len(lines)
    if average > VERSE_MAX_AVERAGE_LINE:
        return False
    without_terminal = [line for line in lines if not line.rstrip().endswith(TERMINAL_MARKS)]
    if len(without_terminal) < VERSE_MIN_WITHOUT_TERMINAL * len(lines):
        return False
    rhyme_pairs = sum(1 for first, second in itertools.pairwise(lines) if _rhymes(first, second))
    return rhyme_pairs >= VERSE_MIN_RHYME_PAIRS


def _rhymes(first: str, second: str) -> bool:
    tail_first, tail_second = _rhyme_tail(first), _rhyme_tail(second)
    if len(tail_first) < 2 or len(tail_second) < 2:
        return False
    return tail_first == tail_second or tail_first[-2:] == tail_second[-2:]


def _rhyme_tail(line: str) -> str:
    """Последние 3 буквы последнего слова строки; числа и символы не рифмуются."""
    cleaned = re.sub(r"[^\w]+$", "", line.strip().lower())
    words = cleaned.split()
    if not words:
        return ""
    word = re.sub(r"^[^\w]+", "", words[-1])
    if not word or not any(char.isalpha() for char in word):
        return ""
    return word[-3:]


def snippet(text: str) -> str:
    """Короткий фрагмент ответа для `guard_events.snippet`."""
    return " ".join((text or "").split())[:SNIPPET_LIMIT]


def _matches(patterns: tuple[re.Pattern[str], ...], text: str) -> bool:
    return any(pattern.search(text) for pattern in patterns)
