<template>
  <div>
    <div class="ns-card-header mg-bottom-md">
      <h1 class="page-title" style="margin-bottom: 0">
        {{ $t("status.title") }}
      </h1>
      <NsButton
        kind="ghost"
        size="field"
        :icon="Renew20"
        :disabled="loading.status || loading.config"
        @click="refreshAll"
      >
        {{ $t("common.refresh") }}
      </NsButton>
    </div>

    <!-- Error notifications -->
    <NsInlineNotification
      v-if="error.getStatus"
      kind="error"
      :title="$t('action.get-status')"
      :description="error.getStatus"
      :showCloseButton="false"
      class="mg-bottom-md"
    />
    <NsInlineNotification
      v-if="error.getConfiguration"
      kind="error"
      :title="$t('action.get-configuration')"
      :description="error.getConfiguration"
      :showCloseButton="false"
      class="mg-bottom-md"
    />
    <NsInlineNotification
      v-if="error.getCredentials"
      kind="error"
      :title="$t('action.get-credentials')"
      :description="error.getCredentials"
      :showCloseButton="false"
      class="mg-bottom-md"
    />

    <!-- Copy / download feedback -->
    <NsInlineNotification
      v-if="feedbackMessage"
      kind="success"
      :title="feedbackMessage"
      :showCloseButton="true"
      class="mg-bottom-md"
      @close="feedbackMessage = ''"
    />

    <!-- Unconfigured CTA Banner -->
    <div v-if="!loading.config && !config.configured" class="ns-card mg-bottom-lg">
      <NsInlineNotification
        kind="warning"
        :title="$t('status.not_configured_title')"
        :description="$t('status.not_configured_description')"
        :showCloseButton="false"
        class="mg-bottom-md"
      />
      <NsButton kind="primary" :icon="Settings20" @click="goToSettings">
        {{ $t("status.configure_now") }}
      </NsButton>
    </div>

    <!-- Worker / Agent Role Card -->
    <div
      v-if="!loading.config && config.configured && config.role === 'agent'"
      class="ns-card mg-bottom-lg"
    >
      <div class="ns-card-header">
        <h2 class="ns-card-title">
          <BareMetalServer20 />
          <span>{{ $t("status.worker_node_title") }}</span>
        </h2>
        <span class="status-pill status-pill--info">
          {{ $t("common.role_agent") }}
        </span>
      </div>

      <p class="mg-bottom-md">{{ $t("status.worker_node_description") }}</p>

      <div class="key-value-row">
        <span class="key-label">{{ $t("status.control_plane_module") }}</span>
        <span class="key-value mono">{{ config.server_module_id || "-" }}</span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("status.control_plane_url") }}</span>
        <span class="key-value mono">{{ config.server_url || "-" }}</span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("status.wireguard_ip") }}</span>
        <span class="key-value mono">{{ config.wg_ip || "-" }}</span>
      </div>

      <div v-if="config.server_module_id" class="mg-top-md">
        <NsButton
          kind="primary"
          :icon="ArrowRight20"
          @click="openControlPlane"
        >
          {{
            $t("status.open_control_plane", {
              module: config.server_module_id,
            })
          }}
        </NsButton>
      </div>
    </div>

    <!-- Control Plane Access & Credentials Card -->
    <div
      v-if="!loading.config && config.configured && config.role === 'server'"
      class="ns-card mg-bottom-lg"
    >
      <div class="ns-card-header">
        <h2 class="ns-card-title">
          <Cloud20 />
          <span>{{ $t("status.console_access_title") }}</span>
        </h2>
        <span class="status-pill status-pill--info">
          {{ $t("common.role_server") }}
        </span>
      </div>

      <div class="actions-row mg-bottom-md">
        <NsButton
          kind="primary"
          :icon="Launch20"
          :disabled="!config.console_url"
          @click="openConsole"
        >
          {{ $t("status.open_console") }}
        </NsButton>
        <NsButton
          kind="secondary"
          :icon="Download20"
          :disabled="loading.credentials || !credentials.kubeconfig"
          @click="downloadKubeconfig"
        >
          {{ $t("status.download_kubeconfig") }}
        </NsButton>
      </div>

      <div class="key-value-row">
        <span class="key-label">{{ $t("status.console_url") }}</span>
        <span class="key-value mono">{{ config.console_url || "-" }}</span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("status.apps_wildcard_domain") }}</span>
        <span class="key-value">
          <span class="status-pill status-pill--neutral mono">
            {{ config.apps_wildcard_url || "-" }}
          </span>
        </span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("status.wireguard_ip") }}</span>
        <span class="key-value mono">{{ config.wg_ip || "-" }}</span>
      </div>

      <!-- Local Admin Credentials -->
      <div class="mg-top-md">
        <h3 class="mg-bottom-sm" style="font-size: 0.9375rem; font-weight: 600">
          {{ $t("status.local_admin_credentials") }}
        </h3>

        <div v-if="loading.credentials" class="helper-text">
          {{ $t("common.loading") }}
        </div>
        <div v-else class="cred-box">
          <div class="cred-row">
            <span class="cred-label">{{ $t("status.admin_username") }}</span>
            <div class="cred-value-group">
              <span class="mono">{{
                credentials.local_admin_user || config.local_admin_user || "-"
              }}</span>
              <button
                type="button"
                class="bx--btn bx--btn--ghost bx--btn--sm bx--btn--icon-only"
                :title="$t('common.copy')"
                :disabled="!(credentials.local_admin_user || config.local_admin_user)"
                @click="
                  copyText(
                    credentials.local_admin_user || config.local_admin_user,
                    $t('status.username_copied')
                  )
                "
              >
                <Copy20 />
              </button>
            </div>
          </div>

          <div class="cred-row">
            <span class="cred-label">{{ $t("status.admin_password") }}</span>
            <div class="cred-value-group">
              <span class="mono">
                {{
                  showPassword
                    ? credentials.local_admin_password || "-"
                    : "••••••••••••••••"
                }}
              </span>
              <button
                type="button"
                class="bx--btn bx--btn--ghost bx--btn--sm bx--btn--icon-only"
                :title="
                  showPassword
                    ? $t('status.hide_password')
                    : $t('status.show_password')
                "
                :disabled="!credentials.local_admin_password"
                @click="showPassword = !showPassword"
              >
                <ViewOff20 v-if="showPassword" />
                <View20 v-else />
              </button>
              <button
                type="button"
                class="bx--btn bx--btn--ghost bx--btn--sm bx--btn--icon-only"
                :title="$t('common.copy')"
                :disabled="!credentials.local_admin_password"
                @click="
                  copyText(
                    credentials.local_admin_password,
                    $t('status.password_copied')
                  )
                "
              >
                <Copy20 />
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Core NS8 Module Status Cards -->
    <div class="card-grid-2">
      <!-- Module & Feature Summary -->
      <div class="ns-card">
        <div class="ns-card-header">
          <h2 class="ns-card-title">
            <Security20 />
            <span>{{ $t("status.module_info") }}</span>
          </h2>
        </div>

        <div v-if="loading.status" class="helper-text">
          {{ $t("common.loading") }}
        </div>
        <div v-else>
          <div class="key-value-row">
            <span class="key-label">{{ $t("status.app_instance") }}</span>
            <span class="key-value mono">{{
              status.instance || instanceName
            }}</span>
          </div>
          <div class="key-value-row">
            <span class="key-label">{{ $t("status.installation_node") }}</span>
            <span class="key-value">
              {{
                status.node_ui_name
                  ? `${status.node_ui_name} (${$t("common.node")} ${status.node})`
                  : status.node
                  ? `${$t("common.node")} ${status.node}`
                  : "-"
              }}
            </span>
          </div>
          <div class="key-value-row">
            <span class="key-label">{{ $t("status.user_domain") }}</span>
            <span class="key-value">
              {{ config.user_domain || $t("settings.user_domain_none") }}
            </span>
          </div>
          <div class="key-value-row">
            <span class="key-label">{{ $t("status.shared_storage") }}</span>
            <span class="key-value">
              {{
                config.nfs_enabled
                  ? $t("common.enabled")
                  : $t("common.disabled")
              }}
            </span>
          </div>
          <div class="key-value-row">
            <span class="key-label">{{ $t("status.external_api") }}</span>
            <span class="key-value">
              {{
                config.external_api_enabled
                  ? $t("common.enabled")
                  : $t("common.disabled")
              }}
            </span>
          </div>
        </div>
      </div>

      <!-- Systemd Services -->
      <div class="ns-card">
        <div class="ns-card-header">
          <h2 class="ns-card-title">
            <BareMetalServer20 />
            <span>{{ $t("status.services") }}</span>
          </h2>
        </div>

        <div v-if="loading.status" class="helper-text">
          {{ $t("common.loading") }}
        </div>
        <div v-else-if="!status.services || status.services.length === 0" class="helper-text">
          {{ $t("status.no_services") }}
        </div>
        <div v-else>
          <div
            v-for="svc in status.services"
            :key="svc.name"
            class="key-value-row"
          >
            <span class="key-label mono">{{ svc.name }}</span>
            <span
              class="status-pill"
              :class="
                svc.active
                  ? 'status-pill--ready'
                  : svc.failed
                  ? 'status-pill--not-ready'
                  : 'status-pill--neutral'
              "
            >
              <CheckmarkFilled16 v-if="svc.active" />
              <ErrorFilled16 v-else-if="svc.failed" />
              <span>
                {{
                  svc.active
                    ? $t("status.active")
                    : svc.failed
                    ? $t("status.failed")
                    : $t("status.inactive")
                }}
              </span>
            </span>
          </div>
        </div>
      </div>

      <!-- Container Images -->
      <div class="ns-card">
        <div class="ns-card-header">
          <h2 class="ns-card-title">
            <DataBase20 />
            <span>{{ $t("status.images") }}</span>
          </h2>
        </div>

        <div v-if="loading.status" class="helper-text">
          {{ $t("common.loading") }}
        </div>
        <div v-else-if="!status.images || status.images.length === 0" class="helper-text">
          {{ $t("status.no_images") }}
        </div>
        <div v-else>
          <div
            v-for="img in status.images"
            :key="img.name"
            class="key-value-row"
          >
            <span class="key-label mono">{{ img.name }}</span>
            <span class="key-value">{{ img.size | byteFormat }}</span>
          </div>
        </div>
      </div>

      <!-- Volumes -->
      <div class="ns-card">
        <div class="ns-card-header">
          <h2 class="ns-card-title">
            <DataBase20 />
            <span>{{ $t("status.volumes") }}</span>
          </h2>
        </div>

        <div v-if="loading.status" class="helper-text">
          {{ $t("common.loading") }}
        </div>
        <div v-else-if="!status.volumes || status.volumes.length === 0" class="helper-text">
          {{ $t("status.no_volumes") }}
        </div>
        <div v-else>
          <div
            v-for="vol in status.volumes"
            :key="vol.name"
            class="key-value-row"
          >
            <span class="key-label mono">{{ vol.name }}</span>
            <span class="key-value mono">{{ vol.mount || "-" }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { mapState, mapMutations } from "vuex";
import {
  QueryParamService,
  TaskService,
  UtilService,
  PageTitleService,
} from "@nethserver/ns8-ui-lib";
import to from "@/utils/to";

import Launch20 from "@carbon/icons-vue/es/launch/20";
import Copy20 from "@carbon/icons-vue/es/copy/20";
import Download20 from "@carbon/icons-vue/es/download/20";
import Settings20 from "@carbon/icons-vue/es/settings/20";
import Renew20 from "@carbon/icons-vue/es/renew/20";
import View20 from "@carbon/icons-vue/es/view/20";
import ViewOff20 from "@carbon/icons-vue/es/view--off/20";
import CheckmarkFilled16 from "@carbon/icons-vue/es/checkmark--filled/16";
import ErrorFilled16 from "@carbon/icons-vue/es/error--filled/16";
import Cloud20 from "@carbon/icons-vue/es/cloud/20";
import BareMetalServer20 from "@carbon/icons-vue/es/bare-metal-server/20";
import Security20 from "@carbon/icons-vue/es/security/20";
import DataBase20 from "@carbon/icons-vue/es/data--base/20";
import ArrowRight20 from "@carbon/icons-vue/es/arrow--right/20";

export default {
  name: "Status",
  components: {
    Copy20,
    View20,
    ViewOff20,
    CheckmarkFilled16,
    ErrorFilled16,
    Cloud20,
    BareMetalServer20,
    Security20,
    DataBase20,
  },
  mixins: [QueryParamService, TaskService, UtilService, PageTitleService],
  pageTitle() {
    return `${this.$t("status.title")} - ${this.appName}`;
  },
  data() {
    return {
      q: {
        page: "status",
      },
      urlCheckInterval: null,
      Launch20,
      Download20,
      Settings20,
      Renew20,
      ArrowRight20,
      status: {
        instance: "",
        ui_name: "",
        node: null,
        node_ui_name: "",
        images: [],
        services: [],
        volumes: [],
      },
      config: {
        role: "server",
        configured: false,
        host: "",
        apps_domain: "",
        lets_encrypt: true,
        http2https: true,
        user_domain: "",
        admin_group: "Domain Admins",
        nfs_enabled: false,
        external_api_enabled: false,
        server_module_id: "",
        server_url: "",
        local_admin_user: "admin",
        wg_ip: "",
        console_url: "",
        apps_wildcard_url: "",
      },
      credentials: {
        local_admin_user: "",
        local_admin_password: "",
        kubeconfig: "",
        server_url: "",
        join_token: "",
      },
      showPassword: false,
      feedbackMessage: "",
      loading: {
        status: false,
        config: false,
        credentials: false,
      },
      error: {
        getStatus: "",
        getConfiguration: "",
        getCredentials: "",
      },
    };
  },
  computed: {
    ...mapState(["instanceName", "core", "appName"]),
  },
  created() {
    this.refreshAll();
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
    ...mapMutations(["setModuleConfigMetaInStore"]),
    refreshAll() {
      if (!this.core || !this.instanceName) {
        return;
      }
      this.getStatus();
      this.getConfiguration();
    },
    async getStatus() {
      this.loading.status = true;
      this.error.getStatus = "";
      const taskAction = "get-status";
      const eventId = this.getUuid();

      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.getStatusAborted
      );
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.getStatusCompleted
      );

      const [err] = await to(
        this.createModuleTaskForApp(this.instanceName, {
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
        this.error.getStatus = this.getErrorMessage(err);
        this.createErrorNotificationForApp(
          err,
          this.$t("task.cannot_create_task", { action: taskAction })
        );
        this.loading.status = false;
      }
    },
    getStatusAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.getStatus = this.$t("error.cannot_retrieve_module_info");
      this.loading.status = false;
    },
    getStatusCompleted(taskContext, taskResult) {
      this.status = Object.assign(
        {
          instance: this.instanceName,
          ui_name: "",
          node: null,
          node_ui_name: "",
          images: [],
          services: [],
          volumes: [],
        },
        taskResult.output || {}
      );
      this.loading.status = false;
    },
    async getConfiguration() {
      this.loading.config = true;
      this.error.getConfiguration = "";
      const taskAction = "get-configuration";
      const eventId = this.getUuid();

      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.getConfigurationAborted
      );
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.getConfigurationCompleted
      );

      const [err] = await to(
        this.createModuleTaskForApp(this.instanceName, {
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
        this.error.getConfiguration = this.getErrorMessage(err);
        this.createErrorNotificationForApp(
          err,
          this.$t("task.cannot_create_task", { action: taskAction })
        );
        this.loading.config = false;
      }
    },
    getConfigurationAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.getConfiguration = this.$t("error.cannot_retrieve_module_info");
      this.loading.config = false;
    },
    getConfigurationCompleted(taskContext, taskResult) {
      const cfg = (taskResult && taskResult.output) || {};
      this.config = Object.assign({}, this.config, cfg);
      this.setModuleConfigMetaInStore({
        role: this.config.role,
        configured: Boolean(this.config.configured),
        server_module_id: this.config.server_module_id || "",
      });
      this.loading.config = false;

      if (this.config.role === "server" && this.config.configured) {
        this.getCredentials();
      }
    },
    async getCredentials() {
      this.loading.credentials = true;
      this.error.getCredentials = "";
      const taskAction = "get-credentials";
      const eventId = this.getUuid();

      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.getCredentialsAborted
      );
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.getCredentialsCompleted
      );

      const [err] = await to(
        this.createModuleTaskForApp(this.instanceName, {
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
        this.error.getCredentials = this.getErrorMessage(err);
        this.createErrorNotificationForApp(
          err,
          this.$t("task.cannot_create_task", { action: taskAction })
        );
        this.loading.credentials = false;
      }
    },
    getCredentialsAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.getCredentials = this.$t("error.cannot_retrieve_credentials");
      this.loading.credentials = false;
    },
    getCredentialsCompleted(taskContext, taskResult) {
      this.credentials = Object.assign(
        {},
        this.credentials,
        (taskResult && taskResult.output) || {}
      );
      this.loading.credentials = false;
    },
    openConsole() {
      if (this.config.console_url) {
        window.open(this.config.console_url, "_blank", "noopener,noreferrer");
      }
    },
    openControlPlane() {
      if (this.core && this.config.server_module_id) {
        this.goToAppPage(this.config.server_module_id, "nodes");
      }
    },
    goToSettings() {
      if (this.core && this.instanceName) {
        this.goToAppPage(this.instanceName, "settings");
      } else {
        this.$router.push("/settings");
      }
    },
    async copyText(value, successMsg) {
      if (!value) {
        return;
      }
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(value);
        } else {
          const textarea = document.createElement("textarea");
          textarea.value = value;
          textarea.style.position = "fixed";
          textarea.style.opacity = "0";
          document.body.appendChild(textarea);
          textarea.focus();
          textarea.select();
          document.execCommand("copy");
          document.body.removeChild(textarea);
        }
        this.feedbackMessage = successMsg;
      } catch (err) {
        this.createErrorNotificationForApp(err, this.$t("error.copy_failed"));
      }
    },
    downloadKubeconfig() {
      if (!this.credentials.kubeconfig) {
        return;
      }
      const blob = new Blob([this.credentials.kubeconfig], {
        type: "application/x-yaml;charset=utf-8",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `okd-${this.instanceName || "cluster"}-kubeconfig.yaml`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
      this.feedbackMessage = this.$t("status.kubeconfig_downloaded");
    },
  },
};
</script>
