<template>
  <v-container
    fluid
    class="booth-grid"
  >
    <v-row>
      <v-col
        cols="12"
        md="6"
        order="2"
        order-md="1"
      >
        <SearchPanel />
      </v-col>
      <v-col
        cols="12"
        md="6"
        order="1"
        order-md="2"
      >
        <PlaylistPanel />
      </v-col>
    </v-row>
  </v-container>
</template>

<script setup lang="ts">
import PlaylistPanel from './PlaylistPanel.vue'
import SearchPanel from './SearchPanel.vue'
</script>
