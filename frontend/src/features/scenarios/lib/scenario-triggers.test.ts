import { describe, expect, it } from 'vitest'

import { appendTriggerPhrases } from './scenario-triggers'

describe('добавление триггерных фраз', () => {
  it('добавляет фразы через запятую в нижнем регистре и без пробелов по краям', () => {
    expect(appendTriggerPhrases(['привет'], ' Цена, ЦЕНА ,  срок ')).toEqual({
      triggers: ['привет', 'цена', 'срок'],
      added: ['цена', 'срок'],
      error: null,
    })
  })

  it('не добавляет фразу из одного символа и фразу длиннее 64 символов', () => {
    expect(appendTriggerPhrases([], 'ц')).toEqual({
      triggers: [],
      added: [],
      error: 'Фраза «ц» должна быть длиной от 2 до 64 символов',
    })
    expect(appendTriggerPhrases([], 'я'.repeat(65)).error).toContain('длиной от 2 до 64')
  })

  it('не даёт выйти за лимит 30 фраз', () => {
    const current = Array.from({ length: 30 }, (_, index) => `фраза ${index}`)

    expect(appendTriggerPhrases(current, 'новая фраза')).toEqual({
      triggers: current,
      added: [],
      error: 'Всего можно сохранить не больше 30 фраз',
    })
  })

  it('пропускает уже добавленные фразы и пустой ввод', () => {
    expect(appendTriggerPhrases(['привет'], 'Привет, ,')).toEqual({
      triggers: ['привет'],
      added: [],
      error: null,
    })
  })
})
