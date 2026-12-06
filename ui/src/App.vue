<template>
  <div id="ns8-app" class="ns-app-container">
    <AppSideMenu />
    <AppMobileSideMenu />
    <main class="ns-main-content">
      <router-view />
    </main>
  </div>
</template>

<script>
import { mapState, mapActions } from "vuex";
import {
  QueryParamService,
  TaskService,
  UtilService,
  StorageService,
} from "@nethserver/ns8-ui-lib";
import to from "@/utils/to";
import AppSideMenu from "@/components/AppSideMenu.vue";
import AppMobileSideMenu from "@/components/AppMobileSideMenu.vue";

const VALID_PAGES = ["status", "nodes", "settings", "about"];

export default {
  name: "App",
  components: {
    AppSideMenu,
    AppMobileSideMenu,
  },
  mixins: [QueryParamService, TaskService, UtilService, StorageService],
  computed: {
    ...mapState(["instanceName", "instanceLabel", "core", "isAppSideMenuShown"]),
  },
  created() {
    const core = window.parent && window.parent.core ? window.parent.core : null;
    this.setCoreInStore(core);

    if (core && core.$root) {
      core.$root.$on("toggleMobileSideMenu", this.toggleMobileSideMenu);
    }

    // Listen for route changes dispatched by QueryParamService
    window.addEventListener("changeRoute", this.onChangeRoute);

    // Sync initial page query parameter from NS8 parent URL
    const initialPage = this.detectInitialPage(core);
    if (initialPage && this.$route.path !== `/${initialPage}`) {
      this.$router.replace(`/${initialPage}`).catch(() => {});
    }

    const instanceName = this.detectInstanceName(core);
    this.setInstanceNameInStore(instanceName);

    if (core && instanceName) {
      this.listInstalledModules();
    } else {
      this.setFirstLoadCompleteInStore(true);
    }
  },
  beforeDestroy() {
    if (this.core && this.core.$root) {
      this.core.$root.$off("toggleMobileSideMenu", this.toggleMobileSideMenu);
    }
    window.removeEventListener("changeRoute", this.onChangeRoute);
  },
  methods: {
    ...mapActions([
      "setInstanceNameInStore",
      "setInstanceLabelInStore",
      "setCoreInStore",
      "setModuleImageInStore",
      "setAppSideMenuShownInStore",
      "setFirstLoadCompleteInStore",
    ]),
    toggleMobileSideMenu() {
      this.setAppSideMenuShownInStore(!this.isAppSideMenuShown);
    },
    onChangeRoute(e) {
      const requestedPage = e && e.detail ? String(e.detail) : "";
      if (
        VALID_PAGES.includes(requestedPage) &&
        this.$route.path !== `/${requestedPage}`
      ) {
        this.$router.replace(`/${requestedPage}`).catch(() => {});
      }
    },
    detectInitialPage(core) {
      if (core) {
        try {
          const page = this.getPage();
          if (page && VALID_PAGES.includes(page)) {
            return page;
          }
        } catch (err) {
          console.warn("Unable to read page from QueryParamService:", err);
        }
      }
      return "status";
    },
    detectInstanceName(core) {
      // 1. Upstream NS8 Core exposes route param `appId` on `/apps/:appId`
      try {
        if (core && core.$route && core.$route.params && core.$route.params.appId) {
          return core.$route.params.appId;
        }
      } catch (err) {
        console.warn("Unable to read appId from parent core route:", err);
      }

      // 2. Parse parent URL hash (#/apps/okd1?page=status)
      try {
        if (window.parent && window.parent.location && window.parent.location.hash) {
          const match = /#\/apps\/([a-zA-Z0-9_-]+)/.exec(
            window.parent.location.hash
          );
          if (match && match[1]) {
            return match[1];
          }
        }
      } catch (err) {
        console.warn("Unable to read parent location hash:", err);
      }

      // 3. When running inside NS8 Core, never silently fall back to a hardcoded instance
      if (core) {
        return "";
      }

      // 4. Standalone local dev preview fallbacks
      const params = new URLSearchParams(window.location.search);
      if (params.get("instance")) {
        return params.get("instance");
      }

      const pathMatch = window.location.pathname.match(/\/apps\/([^/]+)/);
      if (pathMatch && pathMatch[1]) {
        return pathMatch[1];
      }

      return "";
    },
    async listInstalledModules() {
      const taskAction = "list-installed-modules";
      const eventId = this.getUuid();

      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.listInstalledModulesAborted
      );
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.listInstalledModulesCompleted
      );

      const [err] = await to(
        this.createClusterTaskForApp({
          action: taskAction,
          extra: {
            title: this.$t("action." + taskAction),
            isNotificationHidden: true,
            eventId,
          },
        })
      );

      if (err) {
        console.error(`Error creating task ${taskAction}`, err);
        this.createErrorNotificationForApp(
          err,
          this.$t("task.cannot_create_task", { action: taskAction })
        );
        this.setFirstLoadCompleteInStore(true);
      }
    },
    listInstalledModulesAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.createErrorNotificationForApp(
        taskResult,
        this.$t("error.cannot_retrieve_installed_modules")
      );
      this.setFirstLoadCompleteInStore(true);
    },
    listInstalledModulesCompleted(taskContext, taskResult) {
      const modules = (taskResult && taskResult.output) || {};
      let foundInstance = null;
      let foundSource = "";

      Object.keys(modules).forEach((appKey) => {
        const instances = modules[appKey];
        if (Array.isArray(instances)) {
          instances.forEach((inst) => {
            if (inst && inst.id === this.instanceName) {
              foundInstance = inst;
              const baseSource = inst.source || appKey || "";
              foundSource =
                baseSource && inst.version
                  ? `${baseSource}:${inst.version}`
                  : baseSource;
            }
          });
        }
      });

      if (foundInstance) {
        this.setInstanceLabelInStore(foundInstance.ui_name || "");
        if (foundSource) {
          this.setModuleImageInStore(foundSource);
        }
      } else {
        this.setInstanceLabelInStore("");
      }
      this.setFirstLoadCompleteInStore(true);
    },
  },
};
</script>
