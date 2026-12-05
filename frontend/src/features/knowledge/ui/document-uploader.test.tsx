import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { DocumentUploader } from './document-uploader'

function renderUploader(existingCount = 0) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  render(
    <QueryClientProvider client={queryClient}>
      <DocumentUploader
        workspaceId="w-1"
        assistantId="a-1"
        existingCount={existingCount}
        canManage
      />
    </QueryClientProvider>,
  )

  return screen.getByLabelText('Выбрать документы для загрузки')
}

describe('DocumentUploader client validation', () => {
  it('показывает ошибку для неподдерживаемого формата', () => {
    const input = renderUploader()

    fireEvent.change(input, {
      target: { files: [new File(['data'], 'virus.exe', { type: 'application/octet-stream' })] },
    })

    expect(
      screen.getByText(/поддерживаются только PDF, DOCX, TXT, MD, CSV и HTML/),
    ).toBeInTheDocument()
  })

  it('показывает ошибку при превышении лимита документов', () => {
    const input = renderUploader(20)

    fireEvent.change(input, {
      target: { files: [new File(['data'], 'guide.pdf', { type: 'application/pdf' })] },
    })

    expect(screen.getByText(/достигнут лимит 20 документов/)).toBeInTheDocument()
  })
})
