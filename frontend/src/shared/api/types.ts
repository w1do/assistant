export interface ApiErrorBody {
  error: {
    code: string
    message: string
    details: unknown | null
  }
  trace_id?: string | null
}

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown
  auth?: boolean
}
