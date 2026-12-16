import { useQuery } from '@tanstack/react-query'
import { fetchCurrentComic, fetchPage } from './api'

export function useActiveComic() {
  return useQuery({ queryKey: ['comic', 'current'], queryFn: fetchCurrentComic })
}

/** Latest published page when `pageNumber` is omitted. Idle until the comic id is known. */
export function usePage(comicId: string | undefined, pageNumber?: number) {
  return useQuery({
    queryKey: ['page', comicId, pageNumber ?? 'latest'],
    queryFn: () => fetchPage(comicId!, pageNumber),
    enabled: !!comicId,
  })
}
