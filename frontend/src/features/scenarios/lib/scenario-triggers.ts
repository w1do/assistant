import {
  MAX_SCENARIO_TRIGGERS,
  MAX_TRIGGER_LENGTH,
  MIN_TRIGGER_LENGTH,
  normalizeTriggerPhrase,
} from '@/entities/scenario'

export interface AppendTriggerPhrasesResult {
  triggers: string[]
  added: string[]
  error: string | null
}

function splitPhrases(raw: string): string[] {
  return raw
    .split(/[,\n]/)
    .map(normalizeTriggerPhrase)
    .filter((phrase) => phrase.length > 0)
}

/**
 * Добавляет фразы из поля ввода по правилам сервера: trim и нижний регистр,
 * длина 2..64, без повторов, не больше 30. Если хотя бы одна фраза не проходит
 * проверку, список не меняется — оператор видит причину в подсказке.
 */
export function appendTriggerPhrases(
  current: readonly string[],
  raw: string,
): AppendTriggerPhrasesResult {
  const phrases = splitPhrases(raw)
  if (phrases.length === 0) {
    return { triggers: [...current], added: [], error: null }
  }

  const invalid = phrases.find(
    (phrase) => phrase.length < MIN_TRIGGER_LENGTH || phrase.length > MAX_TRIGGER_LENGTH,
  )
  if (invalid) {
    return {
      triggers: [...current],
      added: [],
      error: `Фраза «${invalid}» должна быть длиной от ${MIN_TRIGGER_LENGTH} до ${MAX_TRIGGER_LENGTH} символов`,
    }
  }

  const added = phrases.filter(
    (phrase, index) => phrases.indexOf(phrase) === index && !current.includes(phrase),
  )
  if (added.length === 0) {
    return { triggers: [...current], added: [], error: null }
  }

  if (current.length + added.length > MAX_SCENARIO_TRIGGERS) {
    return {
      triggers: [...current],
      added: [],
      error: `Всего можно сохранить не больше ${MAX_SCENARIO_TRIGGERS} фраз`,
    }
  }

  return { triggers: [...current, ...added], added, error: null }
}
