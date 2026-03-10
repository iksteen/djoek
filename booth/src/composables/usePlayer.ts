import { computed, reactive } from 'vue'
import { api } from '../services/api'
import type { Song } from '../types'

const state = reactive({
  currentSong: null as Song | null,
  nextSong: null as Song | null,
  playlist: [] as Song[],
  connected: false,
})

let socket: WebSocket | null = null
let reconnectHandle: number | null = null

const upNext = computed(() => {
  const items: Song[] = []
  if (state.nextSong !== null) {
    items.push(state.nextSong)
  }
  items.push(...state.playlist)
  return items
})

async function updateStatus(): Promise<void> {
  const status = await api.getStatus()
  state.currentSong = status.currentSong
  state.nextSong = status.nextSong
}

async function updatePlaylist(): Promise<void> {
  state.playlist = await api.getPlaylist()
}

async function refreshAll(): Promise<void> {
  await Promise.all([updateStatus(), updatePlaylist()])
}

function clearReconnect(): void {
  if (reconnectHandle !== null) {
    window.clearTimeout(reconnectHandle)
    reconnectHandle = null
  }
}

function scheduleReconnect(): void {
  clearReconnect()
  reconnectHandle = window.setTimeout(() => {
    connectEvents()
  }, 5000)
}

function connectEvents(): void {
  clearReconnect()

  if (socket !== null) {
    socket.close()
    socket = null
  }

  const wsOrigin = window.location.origin.replace(/^http(?=s?:\/\/)/, 'ws')
  socket = new WebSocket(`${wsOrigin}/api/events`)

  socket.addEventListener('open', () => {
    state.connected = true
  })

  socket.addEventListener('message', async (messageEvent) => {
    try {
      const payload = JSON.parse(messageEvent.data) as { event?: string }
      if (payload.event === 'update') {
        await refreshAll()
      }
    } catch {
      // Ignore malformed events.
    }
  })

  socket.addEventListener('close', () => {
    state.connected = false
    socket = null
    scheduleReconnect()
  })

  socket.addEventListener('error', () => {
    state.connected = false
  })
}

function disconnectEvents(): void {
  clearReconnect()
  if (socket !== null) {
    socket.close()
    socket = null
  }
  state.connected = false
}

const player = {
  get connected(): boolean {
    return state.connected
  },
  get currentSong(): Song | null {
    return state.currentSong
  },
  get nextSong(): Song | null {
    return state.nextSong
  },
  get playlist(): Song[] {
    return state.playlist
  },
  get upNext(): Song[] {
    return upNext.value
  },
  connectEvents,
  disconnectEvents,
  refreshAll,
  updatePlaylist,
  updateStatus,
}

export function usePlayer() {
  return player
}
