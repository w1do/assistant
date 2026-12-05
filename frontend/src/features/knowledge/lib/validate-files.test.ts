import { describe, expect, it } from 'vitest'

import { MAX_DOCUMENTS, MAX_FILE_SIZE_BYTES, validateUploadFiles } from './validate-files'

describe('validateUploadFiles', () => {
  it('принимает поддерживаемые файлы в пределах лимита', () => {
    const result = validateUploadFiles(
      [
        { name: 'guide.pdf', size: 1024 },
        { name: 'faq.docx', size: 2048 },
        { name: 'notes.TXT', size: 10 },
        { name: 'readme.md', size: 5 },
        { name: 'table.csv', size: 20 },
        { name: 'page.html', size: 30 },
      ],
      0,
    )

    expect(result.rejected).toHaveLength(0)
    expect(result.accepted).toHaveLength(6)
  })

  it('отклоняет неподдерживаемый формат', () => {
    const result = validateUploadFiles([{ name: 'virus.exe', size: 100 }], 0)

    expect(result.accepted).toHaveLength(0)
    expect(result.rejected[0]?.code).toBe('unsupported_file')
  })

  it('отклоняет файл больше 20 МБ', () => {
    const result = validateUploadFiles([{ name: 'big.pdf', size: MAX_FILE_SIZE_BYTES + 1 }], 0)

    expect(result.accepted).toHaveLength(0)
    expect(result.rejected[0]?.code).toBe('file_too_large')
  })

  it('не принимает документы сверх лимита 20', () => {
    const result = validateUploadFiles(
      [
        { name: 'first.pdf', size: 100 },
        { name: 'second.pdf', size: 100 },
      ],
      MAX_DOCUMENTS,
    )

    expect(result.accepted).toHaveLength(0)
    expect(result.rejected).toHaveLength(2)
    expect(result.rejected[0]?.code).toBe('documents_limit_reached')
  })

  it('учитывает остаток лимита в одной пачке', () => {
    const result = validateUploadFiles(
      [
        { name: 'first.pdf', size: 100 },
        { name: 'second.pdf', size: 100 },
      ],
      MAX_DOCUMENTS - 1,
    )

    expect(result.accepted).toHaveLength(1)
    expect(result.rejected).toHaveLength(1)
  })
})
