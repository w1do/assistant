export const ALLOWED_EXTENSIONS = ['pdf', 'docx', 'txt', 'md', 'csv', 'html'] as const
export const MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024
export const MAX_DOCUMENTS = 20

export type UploadValidationCode = 'unsupported_file' | 'file_too_large' | 'documents_limit_reached'

export interface UploadFileLike {
  name: string
  size: number
}

export interface RejectedUploadFile {
  file: UploadFileLike
  code: UploadValidationCode
  message: string
}

export interface UploadValidationResult {
  accepted: UploadFileLike[]
  rejected: RejectedUploadFile[]
}

export function getFileExtension(filename: string): string {
  const parts = filename.toLowerCase().split('.')
  return parts.length > 1 ? (parts.at(-1) ?? '') : ''
}

export function validateUploadFiles(
  files: UploadFileLike[],
  existingCount: number,
): UploadValidationResult {
  const accepted: UploadFileLike[] = []
  const rejected: RejectedUploadFile[] = []
  let remaining = Math.max(MAX_DOCUMENTS - existingCount, 0)

  for (const file of files) {
    const extension = getFileExtension(file.name)

    if (!ALLOWED_EXTENSIONS.includes(extension as (typeof ALLOWED_EXTENSIONS)[number])) {
      rejected.push({
        file,
        code: 'unsupported_file',
        message: `${file.name}: поддерживаются только PDF, DOCX, TXT, MD, CSV и HTML`,
      })
      continue
    }

    if (file.size > MAX_FILE_SIZE_BYTES) {
      rejected.push({
        file,
        code: 'file_too_large',
        message: `${file.name}: файл больше 20 МБ`,
      })
      continue
    }

    if (remaining <= 0) {
      rejected.push({
        file,
        code: 'documents_limit_reached',
        message: `${file.name}: достигнут лимит ${MAX_DOCUMENTS} документов`,
      })
      continue
    }

    accepted.push(file)
    remaining -= 1
  }

  return { accepted, rejected }
}
