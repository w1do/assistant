import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { hasPendingDocuments } from '@/entities/document'
import type { KnowledgeDocument } from '@/entities/document'

import {
  checkExternalKnowledge,
  deleteDocument,
  getExternalKnowledgeSettings,
  listDocuments,
  reindexDocument,
  updateExternalKnowledgeSettings,
  uploadDocuments,
} from './api'
import type {
  ExternalKnowledgeCheckPayload,
  ExternalKnowledgeUpdatePayload,
} from './types'

export const documentKeys = {
  all: ['documents'] as const,
  list: (workspaceId: string, assistantId: string) =>
    [...documentKeys.all, workspaceId, assistantId] as const,
}

export const externalKnowledgeKeys = {
  all: ['external-knowledge'] as const,
  settings: (workspaceId: string, assistantId: string) =>
    [...externalKnowledgeKeys.all, workspaceId, assistantId] as const,
}

export function useDocuments(workspaceId: string, assistantId: string) {
  return useQuery({
    queryKey: documentKeys.list(workspaceId, assistantId),
    queryFn: () => listDocuments(workspaceId, assistantId),
    refetchInterval: (query) =>
      hasPendingDocuments(query.state.data as KnowledgeDocument[] | undefined) ? 2000 : false,
  })
}

export function useUploadDocuments(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (files: File[]) => uploadDocuments(workspaceId, assistantId, files),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: documentKeys.list(workspaceId, assistantId),
      })
      void queryClient.invalidateQueries({ queryKey: ['assistants'] })
    },
  })
}

export function useDeleteDocument(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (documentId: string) => deleteDocument(workspaceId, assistantId, documentId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: documentKeys.list(workspaceId, assistantId),
      })
      void queryClient.invalidateQueries({ queryKey: ['assistants'] })
    },
  })
}

export function useReindexDocument(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (documentId: string) => reindexDocument(workspaceId, assistantId, documentId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: documentKeys.list(workspaceId, assistantId),
      })
    },
  })
}

export function useExternalKnowledgeSettings(workspaceId: string, assistantId: string) {
  return useQuery({
    queryKey: externalKnowledgeKeys.settings(workspaceId, assistantId),
    queryFn: () => getExternalKnowledgeSettings(workspaceId, assistantId),
  })
}

export function useUpdateExternalKnowledge(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (payload: ExternalKnowledgeUpdatePayload) =>
      updateExternalKnowledgeSettings(workspaceId, assistantId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: externalKnowledgeKeys.settings(workspaceId, assistantId),
      })
    },
  })
}

export function useCheckExternalKnowledge(workspaceId: string, assistantId: string) {
  return useMutation({
    mutationFn: (payload: ExternalKnowledgeCheckPayload) =>
      checkExternalKnowledge(workspaceId, assistantId, payload),
  })
}
