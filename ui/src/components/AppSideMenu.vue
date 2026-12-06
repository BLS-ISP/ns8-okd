<template>
  <aside class="side-menu" :aria-label="$t('common.navigation')">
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
