#!/usr/bin/env bash
set -euo pipefail

# validate-collection-files.sh
# Validates ALL collection files (collections/curated/ and collections/omz/)
# referenced in manifest.json and present on disk.
#
# Usage:
#   scripts/ci/validate-collection-files.sh
#   scripts/ci/validate-collection-files.sh --help|-h

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
	cat <<'EOF'
Validates all collection files exist and have valid structure.

Usage:
  scripts/ci/validate-collection-files.sh

Checks:
  - All curated collections referenced in manifest exist
  - Validates every JSON file under collections/curated/ and collections/omz/
  - Each collection has required fields (id, name, description, version, aliases)
  - Manifest aliasCount matches actual aliases.length
  - No duplicate alias names within a collection
  - Alias names, values, descriptions, global, and requires fields are valid
    and free of raw newlines or control characters
  - Attribution fields match supported curated or OMZ schemas

Exit codes:
  0 - All collections valid
  1 - Validation failed
EOF
	exit 0
fi

# Resolve paths from script location for path-independent execution
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export ROOT_DIR

node -e "
const fs = require('fs');
const path = require('path');
const root = process.env.ROOT_DIR;
const manifest = JSON.parse(fs.readFileSync(path.join(root, 'manifest.json'), 'utf8'));

// Disallow raw control characters (including CR/LF) in shell-written fields
const CONTROL_RE = /[\x00-\x1f\x7f]/;
// Allow valid zsh alias names including '..', '000', '755', punctuation without whitespace/quotes/shell breaks
const ALIAS_NAME_RE = /^[^\s'\"=\x00-\x1f\x7f;<>|&]+$/;

const manifestByPath = new Map();
console.log('Checking manifest collection files exist...');
for (const col of manifest.collections) {
  if (col.source.type === 'curated') {
    const relPath = path.posix.normalize(col.source.path);
    if (manifestByPath.has(relPath)) {
      throw new Error('Duplicate collection source.path in manifest: ' + relPath);
    }
    const filePath = path.join(root, relPath);
    if (!fs.existsSync(filePath)) {
      throw new Error('Collection file not found: ' + relPath);
    }
    manifestByPath.set(relPath, col);
    console.log('  ✓ ' + relPath);
  }
}

console.log('');
console.log('Validating all collection files (curated + omz)...');
const dirs = ['collections/curated', 'collections/omz'];
const validatedPaths = new Set();

for (const relDir of dirs) {
  const absDir = path.join(root, relDir);
  if (!fs.existsSync(absDir)) continue;
  const files = fs.readdirSync(absDir).filter((f) => f.endsWith('.json')).sort();
  for (const file of files) {
    const relPath = path.posix.join(relDir, file);
    const filePath = path.join(absDir, file);
    const col = JSON.parse(fs.readFileSync(filePath, 'utf8'));
    validatedPaths.add(relPath);

    if (typeof col.id !== 'string' || !col.id || CONTROL_RE.test(col.id)) {
      throw new Error(relPath + ' missing valid id');
    }
    if (typeof col.name !== 'string' || !col.name || CONTROL_RE.test(col.name)) {
      throw new Error(relPath + ' missing valid name');
    }
    if (typeof col.description !== 'string' || !col.description || CONTROL_RE.test(col.description)) {
      throw new Error(relPath + ' missing valid description');
    }
    if (typeof col.version !== 'string' || !col.version) {
      throw new Error(relPath + ' missing version');
    }
    if (!Array.isArray(col.aliases) || col.aliases.length === 0) {
      throw new Error(relPath + ' missing non-empty aliases array');
    }

    // Validate attribution if present
    if (col.attribution !== undefined) {
      if (typeof col.attribution !== 'object' || col.attribution === null) {
        throw new Error(relPath + ' has invalid attribution');
      }
      if (col.attribution.inspirations !== undefined) {
        if (!Array.isArray(col.attribution.inspirations)) {
          throw new Error(relPath + ' attribution.inspirations must be an array');
        }
        for (const insp of col.attribution.inspirations) {
          if (!insp || typeof insp.name !== 'string' || typeof insp.url !== 'string') {
            throw new Error(relPath + ' has invalid inspiration entry');
          }
        }
      }
    }
    if (relDir === 'collections/omz') {
      if (!col.attribution || !col.attribution.source || !col.attribution.sourceUrl || !col.attribution.license) {
        throw new Error(relPath + ' missing required OMZ attribution fields (source, sourceUrl, license)');
      }
      if (!Array.isArray(col.attribution.inspirations) || col.attribution.inspirations.length === 0) {
        throw new Error(relPath + ' missing backwards-compatible attribution.inspirations');
      }
    }

    // Validate aliases
    const aliasNames = new Set();
    for (const alias of col.aliases) {
      if (typeof alias.name !== 'string' || !ALIAS_NAME_RE.test(alias.name)) {
        throw new Error(relPath + ' has invalid alias name: ' + JSON.stringify(alias.name));
      }
      if (typeof alias.value !== 'string' || !alias.value || CONTROL_RE.test(alias.value)) {
        throw new Error(relPath + ' has invalid value for alias ' + alias.name);
      }
      if (alias.description !== undefined) {
        if (typeof alias.description !== 'string' || CONTROL_RE.test(alias.description)) {
          throw new Error(relPath + ' has invalid description for alias ' + alias.name);
        }
      }
      if (alias.global !== undefined && typeof alias.global !== 'boolean') {
        throw new Error(relPath + ' has non-boolean global flag for alias ' + alias.name);
      }
      if (alias.requires !== undefined) {
        if (
          !Array.isArray(alias.requires) ||
          alias.requires.length === 0 ||
          alias.requires.some((r) => typeof r !== 'string' || !r || CONTROL_RE.test(r))
        ) {
          throw new Error(relPath + ' has invalid requires array for alias ' + alias.name);
        }
      }
      if (aliasNames.has(alias.name)) {
        throw new Error(relPath + ' has duplicate alias: ' + alias.name);
      }
      aliasNames.add(alias.name);
    }

    // Cross-check manifest aliasCount and id
    const manifestEntry = manifestByPath.get(relPath);
    if (manifestEntry) {
      if (manifestEntry.id !== col.id) {
        throw new Error(relPath + ' id mismatch with manifest: ' + col.id + ' vs ' + manifestEntry.id);
      }
      if (manifestEntry.aliasCount !== col.aliases.length) {
        throw new Error(
          relPath + ' aliasCount mismatch: manifest=' + manifestEntry.aliasCount + ' actual=' + col.aliases.length
        );
      }
    }

    console.log('  ✓ ' + relPath + ': ' + col.aliases.length + ' aliases');
  }
}

for (const relPath of manifestByPath.keys()) {
  if (!validatedPaths.has(relPath)) {
    throw new Error('Manifest collection was not validated: ' + relPath);
  }
}

console.log('All ' + validatedPaths.size + ' collections are valid!');
"
