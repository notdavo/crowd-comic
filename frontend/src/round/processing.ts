/** "page 3" or "pages 3–4": the pages a round makes. */
export function pagesLabel(n: number, count = 1): string {
  return count > 1 ? `pages ${n}–${n + count - 1}` : `page ${n}`
}

function cap(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1)
}

/** What a reader is told while the pipeline works on the round's pages, step by step. */
export function processingText(status: string, n: number, count = 1): [string, string] {
  const pages = pagesLabel(n, count)
  const many = count > 1
  switch (status) {
    case 'scripting':
      return [`Writing ${pages}…`, 'The AI is turning the most suggested idea into a script.']
    case 'illustrating':
      return [
        many ? 'Drawing the next pages…' : 'Drawing the next page…',
        `${cap(pages)} ${many ? 'are' : 'is'} being drawn. ${many ? 'They appear' : 'It appears'} here when done.`,
      ]
    case 'publishing':
      return [`${cap(pages)} ${many ? 'are' : 'is'} almost here…`, 'Putting the pages together.']
    case 'waiting_budget':
      return [
        `${cap(pages)} ${many ? 'are' : 'is'} delayed.`,
        `Today's AI budget is used up; ${many ? 'they' : 'it'} will be drawn as soon as it resets.`,
      ]
    case 'failed':
      return [
        `${cap(pages)} ${many ? 'are' : 'is'} taking longer than usual.`,
        `Something went wrong while making ${many ? 'them' : 'it'}. It will be fixed soon.`,
      ]
    default:
      return [
        `Round closed. ${cap(pages)} ${many ? 'are' : 'is'} being made.`,
        'The ideas are in. The AI is grouping them to find the most suggested one.',
      ]
  }
}
