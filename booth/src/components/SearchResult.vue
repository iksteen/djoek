<template>
  <div class="mt-4">
    <ItemCard
      :item="item"
      :disabled="disabled"
      :loading="loading"
    >
      <template #actions>
        <v-tooltip location="bottom">
          <template #activator="{ props }">
            <v-btn
              v-if="provider !== 'local'"
              icon
              v-bind="props"
              @click="emit('download')"
            >
              <v-icon>mdi-cloud-download</v-icon>
            </v-btn>
          </template>
          <span>Add to library</span>
        </v-tooltip>
        <v-tooltip location="bottom">
          <template #activator="{ props }">
            <v-btn
              icon
              v-bind="props"
              @click="emit('enqueue')"
            >
              <v-icon>mdi-play</v-icon>
            </v-btn>
          </template>
          <span>Add to playlist</span>
        </v-tooltip>
      </template>
    </ItemCard>
  </div>
</template>

<script setup lang="ts">
import ItemCard from './ItemCard.vue'
import type { Song } from '../types'

defineProps<{
  provider?: string
  item: Song
  disabled?: boolean
  loading?: boolean
}>()

const emit = defineEmits<{
  download: []
  enqueue: []
}>()
</script>
