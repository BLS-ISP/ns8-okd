<template>
  <div>
    <div class="side-menu-header">
      <div class="side-menu-app-name">
        <Cloud20 />
        <span>{{ instanceLabel || appName }}</span>
      </div>
      <div class="side-menu-instance mono">
        {{ instanceName }}
        <span v-if="role === 'agent'">({{ $t("common.role_agent") }})</span>
        <span v-else>({{ $t("common.role_server") }})</span>
      </div>
    </div>

    <nav>
      <ul class="side-menu-list">
        <li>
          <button
            type="button"
            class="side-menu-item"
            :class="{ 'side-menu-item--active': isLinkActive('status') }"
            @click="navigateTo('status')"
          >
            <Activity20 />
            <span>{{ $t("status.title") }}</span>
          </button>
        </li>
        <li v-if="role !== 'agent'">
          <button
            type="button"
            class="side-menu-item"
            :class="{ 'side-menu-item--active': isLinkActive('nodes') }"
            @click="navigateTo('nodes')"
          >
            <BareMetalServer20 />
            <span>{{ $t("nodes.title") }}</span>
          </button>
        </li>
        <li>
          <button
            type="button"
            class="side-menu-item"
            :class="{ 'side-menu-item--active': isLinkActive('settings') }"
            @click="navigateTo('settings')"
          >
            <Settings20 />
            <span>{{ $t("settings.title") }}</span>
          </button>
        </li>
        <li>
          <button
            type="button"
            class="side-menu-item"
            :class="{ 'side-menu-item--active': isLinkActive('about') }"
            @click="navigateTo('about')"
          >
            <Information20 />
            <span>{{ $t("about.title") }}</span>
          </button>
        </li>
      </ul>
    </nav>
  </div>
</template>

<script>
import { mapState, mapActions } from "vuex";
import { QueryParamService, UtilService } from "@nethserver/ns8-ui-lib";
import Cloud20 from "@carbon/icons-vue/es/cloud/20";
import Activity20 from "@carbon/icons-vue/es/activity/20";
import BareMetalServer20 from "@carbon/icons-vue/es/bare-metal-server/20";
import Settings20 from "@carbon/icons-vue/es/settings/20";
import Information20 from "@carbon/icons-vue/es/information/20";

export default {
  name: "AppSideMenuContent",
  components: {
    Cloud20,
    Activity20,
    BareMetalServer20,
    Settings20,
    Information20,
  },
  mixins: [QueryParamService, UtilService],
  computed: {
    ...mapState(["instanceName", "instanceLabel", "appName", "core", "role"]),
  },
  methods: {
    ...mapActions(["setAppSideMenuShownInStore"]),
    isLinkActive(page) {
      if (this.core) {
        try {
          return this.getPage() === page || this.$route.path === `/${page}`;
        } catch (err) {
          // Fall back to Vue router path
        }
      }
      return this.$route.path === `/${page}`;
    },
    navigateTo(page) {
      if (this.core && this.instanceName) {
        try {
          this.goToAppPage(this.instanceName, page);
        } catch (err) {
          if (this.$route.path !== `/${page}`) {
            this.$router.push(`/${page}`).catch(() => {});
          }
        }
      } else if (this.$route.path !== `/${page}`) {
        this.$router.push(`/${page}`).catch(() => {});
      }
      this.setAppSideMenuShownInStore(false);
    },
  },
};
</script>
