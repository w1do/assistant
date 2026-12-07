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
  workspaces: {
    list: '/workspaces',
    byId: (workspaceId: string) => `/workspaces/${workspaceId}`,
    remove: (workspaceId: string) => `/workspaces/${workspaceId}?confirm=true`,
    members: (workspaceId: string) => `/workspaces/${workspaceId}/members`,
    invites: (workspaceId: string) => `/workspaces/${workspaceId}/invites`,
    inviteById: (workspaceId: string, inviteId: string) =>
      `/workspaces/${workspaceId}/invites/${inviteId}`,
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
} as const

export const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')
