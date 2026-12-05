export interface BotUsersFilters {
  tag: string | null
  search: string
  page: number
  pageSize: number
}

export const DEFAULT_USERS_PAGE_SIZE = 20

export function buildBotUsersQuery(filters: BotUsersFilters): string {
  const params = new URLSearchParams()

  if (filters.tag) {
    params.set('tag', filters.tag)
  }

  const search = filters.search.trim()
  if (search) {
    params.set('search', search)
  }

  params.set('page', String(filters.page))
  params.set('page_size', String(filters.pageSize))

  return params.toString()
}
