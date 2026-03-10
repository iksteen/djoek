<template>
  <v-tooltip location="bottom">
    <template #activator="{ props }">
      <v-btn
        variant="text"
        v-bind="props"
        @click.stop="emit('click')"
      >
        <v-icon>mdi-thumb-{{ direction }}</v-icon>
        <span class="ml-1">({{ votes }})</span>
      </v-btn>
    </template>
    <span>Vote {{ direction }}</span>
  </v-tooltip>
</template>

<script setup lang="ts">
defineProps<{
  votes: number | null
  direction: 'up' | 'down'
}>()

const emit = defineEmits<{
  click: []
}>()
</script>
