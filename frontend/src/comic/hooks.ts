import { useQuery } from '@tanstack/react-query'
import { fetchComicBySlug, fetchCurrentComic, fetchPage, fetchPageIndex } from './api'

export const pageKey = (comicId: string | undefined, pageNumber?: number) =>
  ['page', comicId, pageNumber ?? 'latest'] as const

/** The comic at `slug`, or the one being told now when `slug` is omitted. */
export function useComic(slug?: string) {
  return useQuery({
    queryKey: ['comic', slug ?? 'current'],
    queryFn: () => (slug ? fetchComicBySlug(slug) : fetchCurrentComic()),
  })
}

/** Latest published page when `pageNumber` is omitted. Idle until the comic id is known. */
export function usePage(comicId: string | undefined, pageNumber?: number) {
  return useQuery({
    queryKey: pageKey(comicId, pageNumber),
    queryFn: () => fetchPage(comicId!, pageNumber),
    enabled: !!comicId,
  })
}

/** Published pages of a comic, oldest first (thumbnail index + prev/next). */
export function usePageIndex(comicId: string | undefined) {
  return useQuery({
    queryKey: ['pageIndex', comicId],
    queryFn: () => fetchPageIndex(comicId!),
    enabled: !!comicId,
  })
}
