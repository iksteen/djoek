<template>
  <v-tooltip location="bottom">
    <template #activator="{ props }">
      <v-btn
        class="mx-2"
        variant="outlined"
        icon
        size="small"
        v-bind="props"
        @click="emit('click')"
      >
        <v-icon>{{ icon }}</v-icon>
      </v-btn>
    </template>
    <span>{{ tooltip }}</span>
  </v-tooltip>
</template>

<script setup lang="ts">
defineProps<{
  icon: string
  tooltip: string
}>()

const emit = defineEmits<{
  click: []
}>()
</script>
