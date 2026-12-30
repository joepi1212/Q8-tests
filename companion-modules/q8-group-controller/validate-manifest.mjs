import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { validateManifest } from '@companion-module/base/manifest'

const root = path.dirname(fileURLToPath(import.meta.url))
const read = name => JSON.parse(fs.readFileSync(path.join(root, name), 'utf8'))
const manifest = read('companion/manifest.json')
const pkg = read('package.json')
const actualBase = read('node_modules/@companion-module/base/package.json')
validateManifest(manifest, false)
if (manifest.version !== pkg.version ||
    manifest.runtime.apiVersion !== pkg.dependencies['@companion-module/base'] ||
    actualBase.version !== manifest.runtime.apiVersion) {
  throw new Error('Companion package, runtime API and installed SDK versions differ')
}
if (path.resolve(root, 'companion', manifest.runtime.entrypoint) !== path.resolve(root, pkg.main) ||
    !fs.existsSync(path.resolve(root, pkg.main))) {
  throw new Error('Companion entry point is missing or inconsistent')
}
console.log('Strict Companion manifest validation passed with SDK ' + actualBase.version)
