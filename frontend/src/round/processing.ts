/** What a reader is told while the pipeline works on page `n`, step by step. */
export function processingText(status: string, n: number): [string, string] {
  switch (status) {
    case 'scripting':
      return [`Writing page ${n}…`, 'The AI is turning the most suggested idea into a script.']
    case 'illustrating':
      return [`Drawing the next page…`, `The panels of page ${n} are being drawn. It appears here when it's done.`]
    case 'publishing':
      return [`Page ${n} is almost here…`, 'Putting the panels together.']
    case 'waiting_budget':
      return [`Page ${n} is delayed.`, "Today's AI budget is used up; it will be drawn as soon as it resets."]
    case 'failed':
      return [`Page ${n} is taking longer than usual.`, 'Something went wrong while making it. It will be fixed soon.']
    default:
      return [`Round closed. Page ${n} is being made.`, 'The ideas are in. The AI is grouping them to find the most suggested one.']
  }
}
