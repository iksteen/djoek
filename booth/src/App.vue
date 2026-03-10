<template>
  <v-app>
    <v-main>
      <div class="app-shell">
        <div
          v-if="auth.loading"
          class="auth-panel"
        >
          <v-progress-circular
            indeterminate
            size="32"
          />
        </div>
        <div
          v-else-if="!auth.isAuthenticated"
          class="auth-panel"
        >
          <v-btn
            color="primary"
            size="large"
            @click="handleLogin"
          >
            Log in
          </v-btn>
        </div>
        <BoothView v-else />
      </div>
    </v-main>
  </v-app>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, watch } from 'vue'
import BoothView from './components/BoothView.vue'
import { initAuth, loginWithRedirect, useAuthState } from './services/auth'
import { usePlayer } from './composables/usePlayer'

const auth = useAuthState()
const player = usePlayer()
let updateHandle: number | null = null

function clearUpdateHandle(): void {
  if (updateHandle !== null) {
    window.clearTimeout(updateHandle)
    updateHandle = null
  }
}

async function update(): Promise<void> {
  clearUpdateHandle()

  try {
    if (!auth.isAuthenticated) {
      return
    }

    await player.refreshAll()
  } finally {
    if (!player.connected) {
      updateHandle = window.setTimeout(() => {
        void update()
      }, 5000)
    }
  }
}

async function handleLogin(): Promise<void> {
  await loginWithRedirect()
}

onMounted(async () => {
  await initAuth()
  if (auth.isAuthenticated) {
    player.connectEvents()
    await update()
  }
})

watch(
  () => auth.isAuthenticated,
  async (isAuthenticated) => {
    if (!isAuthenticated) {
      clearUpdateHandle()
      player.disconnectEvents()
      return
    }

    player.connectEvents()
    await update()
  },
)

watch(
  () => player.connected,
  async () => {
    await update()
  },
)

onBeforeUnmount(() => {
  clearUpdateHandle()
  player.disconnectEvents()
})
</script>
