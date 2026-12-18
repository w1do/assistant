import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const schemaPath = resolve(frontendRoot, 'src/shared/api/generated/openapi.json')
const committedPath = resolve(frontendRoot, 'src/shared/api/generated/schema.d.ts')
const tempDir = mkdtempSync(join(tmpdir(), 'assistent-openapi-'))

try {
  const outputPath = join(tempDir, 'schema.d.ts')
  execFileSync(
    resolve(frontendRoot, 'node_modules/.bin/openapi-typescript'),
    [schemaPath, '-o', outputPath],
    { cwd: frontendRoot, stdio: ['ignore', 'ignore', 'inherit'] },
  )

  const generated = readFileSync(outputPath, 'utf8')
  const committed = readFileSync(committedPath, 'utf8')

  if (generated !== committed) {
    console.error(
      'Типы OpenAPI расходятся с src/shared/api/generated/schema.d.ts. Запустите: npm run api:schema && npm run api:types',
    )
    process.exitCode = 1
  } else {
    console.log('Типы OpenAPI совпадают с закоммиченными.')
  }
} finally {
  rmSync(tempDir, { recursive: true, force: true })
}
