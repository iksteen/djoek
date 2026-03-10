<template>
  <div>
    <div class="text-h3 panel-title">
      Search
    </div>
    <v-divider />
    <div class="search-field-row">
      <v-text-field
        ref="queryField"
        v-model="query"
        clearable
        variant="underlined"
        hide-details
        @keyup.enter="search('youtube', query)"
      />
      <div class="search-actions">
        <SearchButton
          icon="mdi-youtube"
          tooltip="Search on YouTube"
          @click="search('youtube', query)"
        />
        <SearchButton
          icon="mdi-soundcloud"
          tooltip="Search on SoundCloud"
          @click="search('soundcloud', query)"
        />
      </div>
    </div>

    <div
      v-if="lastQuery && results.length === 0"
      class="text-subtitle-1 empty-state"
    >
      <em>No results for {{ lastQuery }}.</em>
    </div>

    <v-alert
      v-if="error"
      type="error"
      class="mt-4"
    >
      Failed to download the song: {{ error }}
    </v-alert>

    <div v-if="lastQuery && results.length > 0">
      <SearchResult
        v-for="result in results"
        :key="`${result.provider}:${result.externalId}`"
        :provider="result.provider"
        :item="result"
        :disabled="Boolean(downloading)"
        :loading="downloading === result.externalId"
        @download="download(result.externalId, false)"
        @enqueue="download(result.externalId, true)"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import SearchButton from './SearchButton.vue'
import SearchResult from './SearchResult.vue'
import { usePlayer } from '../composables/usePlayer'
import { api } from '../services/api'
import type { Song } from '../types'

const player = usePlayer()

const queryField = ref<{ focus: () => void } | null>(null)
const query = ref('')
const lastQuery = ref('')
const results = ref<Song[]>([])
const pendingSearch = ref<[string, string] | null>(null)
const downloading = ref<string | null>(null)
const error = ref<string | null>(null)
let searchTimeout: number | null = null

function cancelSearchTimeout(): void {
  if (searchTimeout !== null) {
    window.clearTimeout(searchTimeout)
    searchTimeout = null
  }
  pendingSearch.value = null
}

async function search(provider: string, q: string): Promise<void> {
  if (!q) {
    return
  }

  pendingSearch.value = [provider, q]
  const searchResults = await api.search(provider, q)

  if (
    pendingSearch.value === null ||
    pendingSearch.value[0] !== provider ||
    pendingSearch.value[1] !== q
  ) {
    return
  }

  pendingSearch.value = null
  results.value = searchResults
  lastQuery.value = q
}

function reset(): void {
  query.value = ''
  lastQuery.value = ''
  results.value = []
  downloading.value = null
  error.value = null
  nextTick(() => {
    queryField.value?.focus()
  })
}

async function download(externalId: string, enqueue: boolean): Promise<void> {
  error.value = null
  downloading.value = externalId

  try {
    await api.download(externalId, enqueue)
    reset()
    await Promise.all([player.updateStatus(), player.updatePlaylist()])
  } catch (downloadError) {
    downloading.value = null
    error.value = downloadError instanceof Error ? downloadError.message : String(downloadError)
  }
}

watch(query, (value) => {
  cancelSearchTimeout()
  downloading.value = null
  error.value = null

  if (!value) {
    results.value = []
    lastQuery.value = ''
    return
  }

  searchTimeout = window.setTimeout(() => {
    void search('local', query.value)
  }, 100)
})

onMounted(() => {
  queryField.value?.focus()
})

onBeforeUnmount(() => {
  cancelSearchTimeout()
})
</script>
