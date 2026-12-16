// Reader URLs: `/` (current comic, latest page), `/c/:slug` (latest page), `/c/:slug/p/:n`.

export const comicHref = (slug: string) => `/c/${slug}`
export const pageHref = (slug: string, n: number) => `/c/${slug}/p/${n}`

/**
 * The `:n` URL segment: undefined when absent, null when invalid. Valid means a positive
 * integer with no leading zeros, within Postgres smallint (pages.page_number).
 */
export function parsePageNumber(raw: string | undefined): number | null | undefined {
  if (raw === undefined) return undefined
  return /^[1-9][0-9]{0,4}$/.test(raw) && Number(raw) <= 32767 ? Number(raw) : null
}
