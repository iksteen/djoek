<template>
  <v-card
    class="item-card mx-auto"
    variant="outlined"
    :disabled="disabled"
    :loading="loading"
  >
    <v-card-text class="subtitle-1">
      <div class="d-flex align-center">
        <div
          class="white--text item-title"
          :title="item.title"
        >
          {{ item.title }}
        </div>
        <div class="ml-auto">
          {{ duration }}
        </div>
        <div
          v-if="rating !== null"
          class="pl-1 caption"
        >
          ({{ rating }})
        </div>
      </div>
      <div
        v-if="item.username"
        class="caption font-italic font-weight-light"
      >
        First added by {{ item.username }}.
      </div>
    </v-card-text>
    <v-card-actions>
      <v-spacer />
      <slot name="actions" />
      <v-tooltip location="bottom">
        <template #activator="{ props: tooltipProps }">
          <v-btn
            icon
            v-bind="tooltipProps"
            @click.stop="preview"
          >
            <v-icon>mdi-open-in-new</v-icon>
          </v-btn>
        </template>
        <span>Preview</span>
      </v-tooltip>
    </v-card-actions>
  </v-card>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { formatDuration, formatRating } from '../utils'
import type { Song } from '../types'

const props = defineProps<{
  item: Song
  disabled?: boolean
  loading?: boolean
}>()

const duration = computed(() => formatDuration(props.item.duration))
const rating = computed(() => formatRating(props.item))

function preview(): void {
  if (!props.item.previewUrl) {
    return
  }

  window.open(props.item.previewUrl, '_blank', 'noopener,noreferrer')
}
</script>
