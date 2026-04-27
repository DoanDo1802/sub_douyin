import type { Caption } from '@remotion/captions'

const MAX_CHARS_PER_LINE = 24
const MAX_LINES = 2

export function activeCaption(captions: Caption[], timeMs: number): Caption | null {
  return captions.find((caption) => timeMs >= caption.startMs && timeMs < caption.endMs) ?? null
}

export function splitCaptionText(text: string): string[] {
  const words = text.replace(/\s+/g, ' ').trim().split(' ').filter(Boolean)
  if (words.length === 0) return []

  const lines: string[] = []
  let current = ''

  for (const word of words) {
    const next = current ? `${current} ${word}` : word
    if (next.length > MAX_CHARS_PER_LINE && current) {
      lines.push(current)
      current = word
      continue
    }
    current = next
  }

  if (current) lines.push(current)

  if (lines.length <= MAX_LINES) return lines

  const visibleWords = lines.slice(0, MAX_LINES).join(' ').split(' ')
  const balanced = [visibleWords.slice(0, Math.ceil(visibleWords.length / 2)).join(' '), visibleWords.slice(Math.ceil(visibleWords.length / 2)).join(' ')]
  return balanced.filter(Boolean)
}
