/** Mirrors backend/src/crowdcomic/ideas.py: the server is the judge, this only guides typing. */
export const MIN_IDEA_CHARS = 10

/**
 * Characters as the API counts them: after Unicode NFKC and collapsing whitespace, in code
 * points (an emoji is one, not two UTF-16 units).
 */
export function ideaLength(text: string): number {
  return [...text.normalize('NFKC').replace(/\s+/g, ' ').trim()].length
}
