import type { Song } from './types'

export function formatDuration(duration: number | null): string {
  if (duration === null) {
    return '-:--'
  }

  const minutes = Math.trunc(duration / 60)
  const seconds = Math.trunc(duration % 60)
  return `${minutes}:${`00${seconds}`.slice(-2)}`
}

export function formatRating(song: Song | null): string | null {
  if (song === null || song.upvotes === null || song.downvotes === null) {
    return null
  }

  const rating = song.upvotes - song.downvotes
  if (song.upvotes === 0 && song.downvotes === 0) {
    return '\u2013'
  }

  return rating > 0 ? `+${rating}` : `${rating}`
}
