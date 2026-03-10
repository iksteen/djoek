<template>
  <div>
    <v-progress-circular
      v-if="loading"
      indeterminate
      size="24"
    />
    <v-btn
      v-else
      icon
      @click="toggle"
    >
      <v-icon>{{ icon }}</v-icon>
    </v-btn>
    <audio
      ref="stream"
      preload="none"
      @pause="state = 'paused'"
      @canplay="unmute"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

const stream = ref<HTMLAudioElement | null>(null)
const state = ref<'paused' | 'loading' | 'playing' | 'failed'>('paused')

const icon = computed(() => ({
  paused: 'mdi-play',
  playing: 'mdi-pause',
  failed: 'mdi-alert-circle',
  loading: 'mdi-play',
}[state.value]))

const loading = computed(() => state.value === 'loading')

function unmute(): void {
  window.setTimeout(() => {
    if (!stream.value) {
      return
    }

    stream.value.muted = false
    state.value = 'playing'
  }, 2000)
}

function toggle(): void {
  if (!stream.value) {
    return
  }

  if (state.value !== 'playing') {
    stream.value.src = `/mpd.ogg?${Date.now()}`
    state.value = 'loading'
    queueMicrotask(() => {
      if (!stream.value) {
        return
      }

      stream.value.muted = true
      stream.value.play().catch(() => {
        state.value = 'failed'
      })
    })
    return
  }

  stream.value.pause()
}
</script>
