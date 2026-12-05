export interface ApiErrorBody {
  error: {
    code: string
    message: string
    details: unknown | null
  }
}

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown
  auth?: boolean
}
