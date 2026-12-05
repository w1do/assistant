import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { hasPendingDocuments } from '@/entities/document'
import type { KnowledgeDocument } from '@/entities/document'

import { deleteDocument, listDocuments, reindexDocument, uploadDocuments } from './api'

export const documentKeys = {
  all: ['documents'] as const,
  list: (workspaceId: string, assistantId: string) =>
    [...documentKeys.all, workspaceId, assistantId] as const,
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
