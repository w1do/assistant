export const endpoints = {
  auth: {
    register: '/auth/register',
    login: '/auth/login',
    refresh: '/auth/refresh',
    logout: '/auth/logout',
    me: '/auth/me',
    confirmEmail: '/auth/confirm-email',
    resendConfirmation: '/auth/resend-confirmation',
  },
  invites: {
    byToken: (token: string) => `/invites/${encodeURIComponent(token)}`,
    accept: (token: string) => `/invites/${encodeURIComponent(token)}/accept`,
  },
  modules: {
    catalog: (workspaceId: string) => `/workspaces/${workspaceId}/modules`,
    install: (workspaceId: string, moduleKey: string) =>
      `/workspaces/${workspaceId}/modules/${encodeURIComponent(moduleKey)}/install`,
    module: (workspaceId: string, moduleKey: string) =>
      `/workspaces/${workspaceId}/modules/${encodeURIComponent(moduleKey)}`,
    assistantModules: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/modules`,
    assistantModule: (workspaceId: string, assistantId: string, moduleKey: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/modules/${encodeURIComponent(moduleKey)}`,
  },
  workspaces: {
    list: '/workspaces',
    byId: (workspaceId: string) => `/workspaces/${workspaceId}`,
    remove: (workspaceId: string) => `/workspaces/${workspaceId}?confirm=true`,
    members: (workspaceId: string) => `/workspaces/${workspaceId}/members`,
    invites: (workspaceId: string) => `/workspaces/${workspaceId}/invites`,
    inviteById: (workspaceId: string, inviteId: string) =>
      `/workspaces/${workspaceId}/invites/${inviteId}`,
    reindexKnowledge: (workspaceId: string) => `/workspaces/${workspaceId}/knowledge/reindex`,
  },
  assistants: {
    list: (workspaceId: string) => `/workspaces/${workspaceId}/assistants`,
    byId: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}`,
    duplicate: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/duplicate`,
    activate: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/activate`,
    deactivate: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/deactivate`,
    avatar: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/avatar`,
    validateToken: (workspaceId: string, assistantId?: string) =>
      assistantId
        ? `/workspaces/${workspaceId}/assistants/${assistantId}/validate-token`
        : `/workspaces/${workspaceId}/assistants/validate-token`,
    testChat: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/test-chat`,
    testTelegram: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/test-telegram`,
    guardEvents: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/guard-events`,
  },
  scenarios: {
    list: (workspaceId: string) => `/workspaces/${workspaceId}/scenarios`,
    templates: (workspaceId: string) => `/workspaces/${workspaceId}/scenarios/templates`,
    generate: (workspaceId: string) => `/workspaces/${workspaceId}/scenarios/generate`,
    byId: (workspaceId: string, scenarioId: string) =>
      `/workspaces/${workspaceId}/scenarios/${scenarioId}`,
    publish: (workspaceId: string, scenarioId: string) =>
      `/workspaces/${workspaceId}/scenarios/${scenarioId}/publish`,
    apply: (workspaceId: string, scenarioId: string) =>
      `/workspaces/${workspaceId}/scenarios/${scenarioId}/apply`,
    assistantActivations: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/scenarios`,
    assistantActivation: (workspaceId: string, assistantId: string, scenarioId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/scenarios/${scenarioId}`,
    assistantActivationOrder: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/scenarios/order`,
  },
  documents: {
    list: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/documents`,
    byId: (workspaceId: string, assistantId: string, documentId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/documents/${documentId}`,
    reindex: (workspaceId: string, assistantId: string, documentId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/documents/${documentId}/reindex`,
  },
  externalKnowledge: {
    settings: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/external-knowledge`,
    check: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/external-knowledge/check`,
  },
  engagement: {
    // Бэкенд отдаёт теги по /users/tags; при переезде на /tags меняется только эта строка.
    users: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/users`,
    user: (workspaceId: string, assistantId: string, userId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/users/${userId}`,
    userMessages: (workspaceId: string, assistantId: string, userId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/users/${userId}/messages`,
    userTags: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/users/tags`,
    broadcasts: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/broadcasts`,
    broadcast: (workspaceId: string, assistantId: string, broadcastId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/broadcasts/${broadcastId}`,
    cancelBroadcast: (workspaceId: string, assistantId: string, broadcastId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/broadcasts/${broadcastId}/cancel`,
  },
  apiKeys: {
    list: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/api-keys`,
    rotate: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/api-keys/rotate`,
    revoke: (workspaceId: string, assistantId: string, keyId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/api-keys/${keyId}/revoke`,
  },
  requestLogs: (workspaceId: string, assistantId: string) =>
    `/workspaces/${workspaceId}/assistants/${assistantId}/request-logs`,
  leads: {
    list: (workspaceId: string, assistantId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/leads`,
    byId: (workspaceId: string, assistantId: string, leadId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/leads/${leadId}`,
    resend: (workspaceId: string, assistantId: string, leadId: string) =>
      `/workspaces/${workspaceId}/assistants/${assistantId}/leads/${leadId}/resend`,
  },
  billing: {
    byWorkspace: (workspaceId: string) => `/workspaces/${workspaceId}/billing`,
    transactions: (workspaceId: string) => `/workspaces/${workspaceId}/billing/transactions`,
    promoCode: (workspaceId: string) => `/workspaces/${workspaceId}/billing/promo-code`,
  },
  admin: {
    billingSettings: '/admin/billing/settings',
    accounts: '/admin/accounts',
    accountBalance: (workspaceId: string) => `/admin/accounts/${workspaceId}/balance`,
    promoCodes: '/admin/promo-codes',
    promoCode: (promoId: string) => `/admin/promo-codes/${promoId}`,
  },
} as const

export const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

/** Адрес публичного эндпоинта для примеров запросов. */
export const publicApiQueryUrl = `${apiBaseUrl}/public/assistant/query`

/** Swagger живёт на бэкенде рядом с API, а не в SPA. */
export const apiDocsUrl = apiBaseUrl.startsWith('http')
  ? `${apiBaseUrl.replace(/\/api\/v1$/, '')}/docs`
  : '/docs'
