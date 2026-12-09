<template>
  <div>
    <h1 class="page-title">{{ $t("about.title") }}</h1>

    <NsInlineNotification
      v-if="error.listInstalledModules"
      kind="error"
      :title="$t('action.list-installed-modules')"
      :description="error.listInstalledModules"
      :showCloseButton="true"
      class="mg-bottom-md"
      @close="error.listInstalledModules = ''"
    />

    <div class="ns-card form-section">
      <div class="ns-card-header">
        <div class="about-title-group">
          <img
            :src="appLogoUrl"
            :alt="metadata.name || appName"
            class="about-app-logo"
            width="48"
            height="48"
          />
          <div>
            <h2 class="ns-card-title">{{ metadata.name || appName }}</h2>
            <div v-if="instanceName" class="helper-text mono">
              {{ instanceLabel ? `${instanceLabel} (${instanceName})` : instanceName }}
            </div>
          </div>
        </div>
        <span class="status-pill status-pill--neutral">
          {{ metadata.upstream_name || "OKD / k3s" }}
        </span>
      </div>

      <p class="mg-bottom-md">{{ localizedDescription }}</p>

      <div class="key-value-row">
        <span class="key-label">{{ $t("about.version") }}</span>
        <span class="key-value mono">
          {{ loading.version ? $t("common.loading") : version || "-" }}
        </span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("about.source_image") }}</span>
        <span class="key-value mono">{{ metadata.source || moduleImage }}</span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("about.license") }}</span>
        <span class="key-value">GPL-3.0-or-later</span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("about.authors") }}</span>
        <span class="key-value">{{ authorsText }}</span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("about.categories") }}</span>
        <span class="key-value">{{ categoriesText }}</span>
      </div>

      <div v-if="metadata.docs" class="actions-row mg-top-lg">
        <NsButton
          v-if="metadata.docs.documentation_url"
          kind="secondary"
          size="field"
          :icon="Launch20"
          @click="openExternal(metadata.docs.documentation_url)"
        >
          {{ $t("about.documentation") }}
        </NsButton>
        <NsButton
          v-if="metadata.docs.code_url"
          kind="tertiary"
          size="field"
          :icon="Launch20"
          @click="openExternal(metadata.docs.code_url)"
        >
          {{ $t("about.source_code") }}
        </NsButton>
        <NsButton
          v-if="metadata.docs.bug_url"
          kind="ghost"
          size="field"
          :icon="Launch20"
          @click="openExternal(metadata.docs.bug_url)"
        >
          {{ $t("about.report_issue") }}
        </NsButton>
      </div>
    </div>
  </div>
</template>

<script>
import { mapState } from "vuex";
import {
  QueryParamService,
  PageTitleService,
  TaskService,
  UtilService,
} from "@nethserver/ns8-ui-lib";
import to from "@/utils/to";
import Launch20 from "@carbon/icons-vue/es/launch/20";

export default {
  name: "About",
  mixins: [QueryParamService, PageTitleService, TaskService, UtilService],
  pageTitle() {
    return `${this.$t("about.title")} - ${this.appName}`;
  },
  data() {
    return {
      q: {
        page: "about",
      },
      urlCheckInterval: null,
      appLogoUrl: "./img/module_default_logo.png",
      Launch20,
      version: "",
      loading: {
        version: false,
      },
      error: {
        listInstalledModules: "",
      },
      metadata: {
        name: "OKD",
        upstream_name: "OKD / k3s",
        description: {},
        categories: [],
        authors: [],
        docs: {},
        source: "ghcr.io/bls-isp/okd",
      },
    };
  },
  computed: {
    ...mapState([
      "appName",
      "instanceName",
      "instanceLabel",
      "moduleImage",
      "core",
    ]),
    localizedDescription() {
      const desc = this.metadata.description || {};
      const locale = this.$i18n.locale || "en";
      return desc[locale] || desc.en || "";
    },
    authorsText() {
      if (
        !Array.isArray(this.metadata.authors) ||
        this.metadata.authors.length === 0
      ) {
        return "-";
      }
      return this.metadata.authors
        .map((a) => (a.email ? `${a.name} <${a.email}>` : a.name))
        .join(", ");
    },
    categoriesText() {
      if (
        !Array.isArray(this.metadata.categories) ||
        this.metadata.categories.length === 0
      ) {
        return "-";
      }
      return this.metadata.categories.join(", ");
    },
  },
  async created() {
    try {
      const res = await this.axios.get("./metadata.json");
      if (res && res.data) {
        this.metadata = Object.assign({}, this.metadata, res.data);
      }
    } catch (err) {
      console.warn("Unable to load metadata.json:", err);
    }

    if (this.core && this.instanceName) {
      this.listInstalledModules();
    } else if (this.moduleImage && this.moduleImage.includes(":")) {
      this.version = this.moduleImage.split(":").pop();
    }
  },
  beforeRouteEnter(toRoute, fromRoute, next) {
    next((vm) => {
      vm.watchQueryData(vm);
      if (vm.core) {
        vm.urlCheckInterval = vm.initUrlBindingForApp(vm, vm.q.page);
      }
    });
  },
  beforeRouteLeave(toRoute, fromRoute, next) {
    if (this.urlCheckInterval) {
      clearInterval(this.urlCheckInterval);
    }
    next();
  },
  methods: {
    async listInstalledModules() {
      this.loading.version = true;
      this.error.listInstalledModules = "";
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
        this.error.listInstalledModules = this.getErrorMessage(err);
        this.createErrorNotificationForApp(
          err,
          this.$t("task.cannot_create_task", { action: taskAction })
        );
        this.loading.version = false;
      }
    },
    listInstalledModulesAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.listInstalledModules = this.$t(
        "error.cannot_retrieve_installed_modules"
      );
      this.loading.version = false;
    },
    listInstalledModulesCompleted(taskContext, taskResult) {
      const modules = (taskResult && taskResult.output) || {};
      let foundVersion = "";

      Object.keys(modules).forEach((appKey) => {
        const instances = modules[appKey];
        if (Array.isArray(instances)) {
          const match = instances.find(
            (el) => el && el.id === this.instanceName
          );
          if (match && match.version) {
            foundVersion = String(match.version);
          }
        }
      });

      this.version = foundVersion;
      this.loading.version = false;
    },
    openExternal(url) {
      if (url) {
        window.open(url, "_blank", "noopener,noreferrer");
      }
    },
  },
};
</script>

<style scoped lang="scss">
.about-title-group {
  display: flex;
  align-items: center;
  gap: 0.875rem;
}

.about-app-logo {
  width: 48px;
  height: 48px;
  border-radius: 8px;
  flex-shrink: 0;
  display: block;
}
</style>
