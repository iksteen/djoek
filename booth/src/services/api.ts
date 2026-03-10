import axios from 'axios'
import { getTokenSilently } from './auth'
import type { Song, StatusResponse } from '../types'

interface ApiSong {
  title: string
  duration: number | null
  external_id: string
  preview_url: string | null
  username: string | null
  upvotes: number | null
  downvotes: number | null
}

function transformItemSchema(song: ApiSong | null): Song | null {
  if (song === null) {
    return null
  }

  return {
    title: song.title,
    duration: song.duration,
    externalId: song.external_id,
    previewUrl: song.preview_url,
    username: song.username,
    upvotes: song.upvotes,
    downvotes: song.downvotes,
  }
}

async function authRequest<T>(method: 'get' | 'post', url: string, data?: unknown): Promise<T> {
  const token = await getTokenSilently()

  const response = await axios.request<T>({
    method,
    url,
    data,
    headers: {
      Authorization: `Bearer ${token}`,
    },
  })

  return response.data
}

export const api = {
  async getStatus(): Promise<StatusResponse> {
    const data = await authRequest<{ current_song: ApiSong | null; next_song: ApiSong | null }>('get', '/api/')

    return {
      currentSong: transformItemSchema(data.current_song),
      nextSong: transformItemSchema(data.next_song),
    }
  },

  async getPlaylist(): Promise<Song[]> {
    const data = await authRequest<ApiSong[]>('get', '/api/playlist/')
    return data.map((item) => transformItemSchema(item)).filter((item): item is Song => item !== null)
  },

  async download(externalId: string, enqueue = true): Promise<void> {
    await authRequest('post', '/api/library/', {
      external_id: externalId,
      enqueue,
    })
  },

  async search(provider: string, query: string): Promise<Song[]> {
    const data = await authRequest<ApiSong[]>('post', '/api/search/', {
      q: query,
      provider,
    })

    return data
      .map((item) => transformItemSchema(item))
      .filter((item): item is Song => item !== null)
      .map((item) => ({
        ...item,
        provider,
      }))
  },

  async vote(direction: 'up' | 'down'): Promise<void> {
    await authRequest('post', `/api/current/vote/${direction}`)
  },

  async claim(): Promise<void> {
    await authRequest('post', '/api/current/user')
  },
}
