<template>
  <aside class="side-menu app-desktop-side-menu" :aria-label="$t('common.navigation')">
    <AppSideMenuContent />
  </aside>
</template>

<script>
import AppSideMenuContent from "@/components/AppSideMenuContent.vue";

export default {
  name: "AppSideMenu",
  components: {
    AppSideMenuContent,
  },
};
</script>

<style scoped lang="scss">
@media (max-width: 900px) {
  .app-desktop-side-menu {
    display: none;
  }
}
</style>
