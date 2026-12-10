export function resolveApiBaseUrl(configuredUrl: string | undefined): string {
  const value = (configuredUrl ?? '').trim()
  if (!value) return ''

  if (!/^https?:\/\//i.test(value)) {
    throw new Error('VITE_API_BASE_URL must be an HTTP(S) backend URL, not a database URL')
  }

  let parsedUrl: URL
  try {
    parsedUrl = new URL(value)
  } catch {
    throw new Error('VITE_API_BASE_URL must be an HTTP(S) backend URL, not a database URL')
  }

  if (
    !['http:', 'https:'].includes(parsedUrl.protocol) ||
    parsedUrl.username ||
    parsedUrl.password ||
    parsedUrl.pathname !== '/' ||
    value.includes('?') ||
    value.includes('#')
  ) {
    throw new Error('VITE_API_BASE_URL must be an HTTP(S) backend origin, not a database URL')
  }

  return parsedUrl.origin
}

export function joinApiUrl(baseUrl: string, path: string): string {
  const normalizedBaseUrl = baseUrl.replace(/\/+$/, '')
  const normalizedPath = `/${path.replace(/^\/+/, '')}`

  return `${normalizedBaseUrl}${normalizedPath}`
}
