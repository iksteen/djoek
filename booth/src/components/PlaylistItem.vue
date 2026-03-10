<template>
  <div @click="emit('activate')">
    <div
      v-if="!activated"
      class="my-3 d-flex align-center playlist-row"
    >
      <div class="text-truncate mr-auto">
        {{ title }}
      </div>
      <div class="ml-1 text-medium-emphasis">
        {{ duration }}
      </div>
      <div
        v-if="rating !== null"
        class="ml-1 caption text-medium-emphasis"
      >
        ({{ rating }})
      </div>
    </div>
    <div
      v-else
      class="my-3"
    >
      <ItemCard
        v-if="item"
        :item="item"
      >
        <template #actions>
          <slot name="actions" />
        </template>
      </ItemCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import ItemCard from './ItemCard.vue'
import { formatDuration, formatRating } from '../utils'
import type { Song } from '../types'

const props = defineProps<{
  item: Song | null
  activated?: boolean
}>()

const emit = defineEmits<{
  activate: []
}>()

const title = computed(() => (props.item ? props.item.title : 'unknown'))
const duration = computed(() => formatDuration(props.item ? props.item.duration : null))
const rating = computed(() => formatRating(props.item))
</script>
