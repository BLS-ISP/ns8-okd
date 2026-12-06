<template>
  <transition name="slide-menu">
    <div
      v-if="isAppSideMenuShown"
      class="mobile-side-nav-backdrop"
      @click.self="setAppSideMenuShownInStore(false)"
    >
      <div class="mobile-side-nav">
        <AppSideMenuContent />
      </div>
    </div>
  </transition>
</template>

<script>
import { mapState, mapActions } from "vuex";
import AppSideMenuContent from "@/components/AppSideMenuContent.vue";

export default {
  name: "AppMobileSideMenu",
  components: {
    AppSideMenuContent,
  },
  computed: {
    ...mapState(["isAppSideMenuShown"]),
  },
  methods: {
    ...mapActions(["setAppSideMenuShownInStore"]),
  },
};
</script>

<style scoped lang="scss">
.mobile-side-nav-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(0, 0, 0, 0.5);
  z-index: 2000;
}

.mobile-side-nav {
  width: 16rem;
  height: 100%;
  background-color: #ffffff;
  color: #161616;
  overflow-y: auto;
  border-right: 1px solid #e0e0e0;
}
</style>
