import assert from 'node:assert/strict'
import test from 'node:test'
import { joinApiUrl, resolveApiBaseUrl } from '../src/apiBaseUrl.ts'

test('empty configuration preserves relative API requests for local proxying', () => {
  assert.equal(resolveApiBaseUrl(undefined), '')
  assert.equal(resolveApiBaseUrl(''), '')
  assert.equal(resolveApiBaseUrl('  '), '')
})

test('accepts and normalizes HTTP and HTTPS backend origins', () => {
  assert.equal(resolveApiBaseUrl('https://api.example.com/'), 'https://api.example.com')
  assert.equal(resolveApiBaseUrl(' http://localhost:5000 '), 'http://localhost:5000')
})

test('rejects malformed or non-HTTP(S) URLs, including database URLs', () => {
  for (const value of [
    'not-a-url',
    'https:api.example.com',
    'https://',
    'https://invalid host',
    'ftp://api.example.com',
    'postgres://db.example.com/database',
    'postgresql://db.example.com/database',
  ]) {
    assert.throws(() => resolveApiBaseUrl(value), /VITE_API_BASE_URL/)
  }
})

test('rejects credentials, API paths, queries, and fragments', () => {
  for (const value of [
    'https://user:password@api.example.com',
    'https://api.example.com/api',
    'https://api.example.com?mode=prod',
    'https://api.example.com?',
    'https://api.example.com#section',
    'https://api.example.com#',
  ]) {
    assert.throws(() => resolveApiBaseUrl(value), /VITE_API_BASE_URL/)
  }
})

test('joins API paths without duplicate boundary slashes and preserves the local proxy', () => {
  assert.equal(joinApiUrl('', '/api/csrf'), '/api/csrf')
  assert.equal(joinApiUrl('https://api.example.com/', '///api/csrf'), 'https://api.example.com/api/csrf')
})
