export interface Song {
  title: string
  duration: number | null
  externalId: string
  previewUrl: string | null
  username: string | null
  upvotes: number | null
  downvotes: number | null
  provider?: string
}

export interface StatusResponse {
  currentSong: Song | null
  nextSong: Song | null
}

export interface AuthConfig {
  domain: string
  clientId: string
  audience?: string
}
