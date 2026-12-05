import { describe, expect, it } from 'vitest'

import { buildBotUsersQuery } from './user-filters'

describe('buildBotUsersQuery', () => {
  it('передаёт страницу и размер без пустых фильтров', () => {
    const query = buildBotUsersQuery({ tag: null, search: '', page: 1, pageSize: 20 })
    const params = new URLSearchParams(query)

    expect(params.get('page')).toBe('1')
    expect(params.get('page_size')).toBe('20')
    expect(params.has('tag')).toBe(false)
    expect(params.has('search')).toBe(false)
  })

  it('добавляет тег и обрезает поисковую строку', () => {
    const query = buildBotUsersQuery({
      tag: 'vip',
      search: '  Анна  ',
      page: 2,
      pageSize: 20,
    })
    const params = new URLSearchParams(query)

    expect(params.get('tag')).toBe('vip')
    expect(params.get('search')).toBe('Анна')
    expect(params.get('page')).toBe('2')
  })

  it('не добавляет поиск из одних пробелов', () => {
    const query = buildBotUsersQuery({
      tag: null,
      search: '   ',
      page: 1,
      pageSize: 20,
    })

    expect(new URLSearchParams(query).has('search')).toBe(false)
  })
})
