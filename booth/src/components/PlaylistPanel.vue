<template>
  <div>
    <div class="d-flex align-center">
      <div class="text-h3 panel-title">
        Playlist
      </div>
      <div class="ml-auto d-flex align-center">
        <StreamPlayer />
      </div>
    </div>
    <v-divider class="mb-5" />

    <v-subheader class="px-0 panel-subheader">
      Now playing
    </v-subheader>
    <PlaylistItem
      :item="player.currentSong"
      activated
    >
      <template #actions>
        <v-tooltip
          v-if="player.currentSong !== null && player.currentSong.username === null"
          location="bottom"
        >
          <template #activator="{ props }">
            <v-btn
              icon
              v-bind="props"
              @click.stop="claim"
            >
              <v-icon>mdi-hand</v-icon>
            </v-btn>
          </template>
          <span>Claim as yours.</span>
        </v-tooltip>
        <VoteButton
          direction="up"
          :votes="player.currentSong?.upvotes ?? null"
          @click="vote('up')"
        />
        <VoteButton
          direction="down"
          :votes="player.currentSong?.downvotes ?? null"
          @click="vote('down')"
        />
      </template>
    </PlaylistItem>

    <v-subheader class="px-0 panel-subheader">
      Up next
    </v-subheader>
    <PlaylistItem
      v-for="item in player.upNext"
      :key="item.externalId"
      :item="item"
      :activated="isActive(item)"
      @activate="toggleActive(item)"
    />
  </div>
</template>

<script setup lang="ts">
import { watch, ref } from 'vue'
import PlaylistItem from './PlaylistItem.vue'
import StreamPlayer from './StreamPlayer.vue'
import VoteButton from './VoteButton.vue'
import { usePlayer } from '../composables/usePlayer'
import { api } from '../services/api'
import type { Song } from '../types'

const player = usePlayer()
const active = ref<string | null>(null)

watch(
  () => player.upNext,
  (playlist) => {
    if (active.value !== null && !playlist.some((item) => item.externalId === active.value)) {
      active.value = null
    }
  },
  { deep: true },
)

function toggleActive(song: Song | null): void {
  if (song === null || song.externalId === active.value) {
    active.value = null
    return
  }

  active.value = song.externalId
}

function isActive(song: Song | null): boolean {
  return song !== null && song.externalId === active.value
}

async function vote(direction: 'up' | 'down'): Promise<void> {
  await api.vote(direction)
}

async function claim(): Promise<void> {
  await api.claim()
}
</script>
