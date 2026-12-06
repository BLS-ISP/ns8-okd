<template>
  <div id="ns8-app" class="ns-app-container">
    <AppSideMenu />
    <main class="ns-main-content">
      <router-view />
    </main>
  </div>
</template>

<script>
import { mapState, mapMutations } from "vuex";
import { TaskService, UtilService, StorageService } from "@nethserver/ns8-ui-lib";
import to from "@/utils/to";
import AppSideMenu from "@/components/AppSideMenu.vue";

export default {
  name: "App",
  components: {
    AppSideMenu,
  },
  mixins: [TaskService, UtilService, StorageService],
  computed: {
    ...mapState(["instanceName", "instanceLabel", "core"]),
  },
  created() {
    const core = window.parent && window.parent.core ? window.parent.core : null;
    this.setCoreInStore(core);

    const instanceName = this.detectInstanceName(core);
    this.setInstanceNameInStore(instanceName);

    if (core && core.$root) {
      core.$root.$on("changeLocale", this.onCoreLocaleChange);
    }

    this.syncPageFromQuery();

    if (core && instanceName) {
      this.listInstalledModules();
    }
  },
  beforeDestroy() {
    if (this.core && this.core.$root) {
      this.core.$root.$off("changeLocale", this.onCoreLocaleChange);
    }
  },
  methods: {
    ...mapMutations([
      "setInstanceNameInStore",
      "setInstanceLabelInStore",
      "setCoreInStore",
      "setModuleImageInStore",
    ]),
    detectInstanceName(core) {
      try {
        if (core && core.$route && core.$route.params && core.$route.params.appName) {
          return core.$route.params.appName;
        }
      } catch (err) {
        console.warn("Unable to read appName from parent core route:", err);
      }

      const params = new URLSearchParams(window.location.search);
      if (params.get("instance")) {
        return params.get("instance");
      }

      const pathMatch = window.location.pathname.match(/\/apps\/([^/]+)/);
      if (pathMatch && pathMatch[1]) {
        return pathMatch[1];
      }

      return "okd1";
    },
    syncPageFromQuery() {
      try {
        const parentQuery =
          this.core && this.core.$route && this.core.$route.query
            ? this.core.$route.query
            : null;
        const page = parentQuery && parentQuery.page ? parentQuery.page : "";
        if (page && ["status", "nodes", "settings", "about"].includes(page)) {
          if (this.$route.path !== `/${page}`) {
            this.$router.replace(`/${page}`);
          }
        }
      } catch (err) {
        console.warn("Unable to sync page query:", err);
      }
    },
    onCoreLocaleChange(locale) {
      if (!locale) {
        return;
      }
      const normalized = String(locale).toLowerCase().slice(0, 2);
      this.$i18n.locale = normalized === "de" ? "de" : "en";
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
      }
    },
    listInstalledModulesAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.createErrorNotificationForApp(
        new Error(this.$t("error.cannot_retrieve_installed_modules")),
        this.$t("error.cannot_retrieve_installed_modules")
      );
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
              foundSource = inst.version
                ? `${inst.source}:${inst.version}`
                : inst.source || "";
            }
          });
        }
      });

      if (foundInstance) {
        this.setInstanceLabelInStore(foundInstance.ui_name || "");
        if (foundSource) {
          this.setModuleImageInStore(foundSource);
        }
      }
    },
  },
};
</script>
