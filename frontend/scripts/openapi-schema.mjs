import { execFileSync } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const backendRoot = resolve(frontendRoot, '../backend')
const outputPath = resolve(frontendRoot, 'src/shared/api/generated/openapi.json')

const output = execFileSync(
  'uv',
  [
    'run',
    'python',
    '-c',
    'from app.main import create_app; import json; print(json.dumps(create_app().openapi()))',
  ],
  { cwd: backendRoot, encoding: 'utf8' },
)

JSON.parse(output)
mkdirSync(dirname(outputPath), { recursive: true })
writeFileSync(outputPath, output)
