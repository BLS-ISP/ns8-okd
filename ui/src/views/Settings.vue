<template>
  <div>
    <h1 class="page-title">{{ $t("settings.title") }}</h1>

    <!-- Error notifications -->
    <NsInlineNotification
      v-if="error.getConfiguration"
      kind="error"
      :title="$t('action.get-configuration')"
      :description="error.getConfiguration"
      :showCloseButton="false"
      class="mg-bottom-md"
    />
    <NsInlineNotification
      v-if="error.listUserDomains"
      kind="warning"
      :title="$t('action.list-user-domains')"
      :description="error.listUserDomains"
      :showCloseButton="true"
      class="mg-bottom-md"
      @close="error.listUserDomains = ''"
    />
    <NsInlineNotification
      v-if="error.listDomainGroups"
      kind="warning"
      :title="$t('action.list-domain-groups')"
      :description="error.listDomainGroups"
      :showCloseButton="true"
      class="mg-bottom-md"
      @close="error.listDomainGroups = ''"
    />
    <NsInlineNotification
      v-if="error.configureModule"
      kind="error"
      :title="$t('action.configure-module')"
      :description="error.configureModule"
      :showCloseButton="true"
      class="mg-bottom-md"
      @close="error.configureModule = ''"
    />
    <NsInlineNotification
      v-if="successMessage"
      kind="success"
      :title="successMessage"
      :showCloseButton="true"
      class="mg-bottom-md"
      @close="successMessage = ''"
    />

    <!-- Agent read-only settings -->
    <div v-if="role === 'agent'" class="ns-card form-section">
      <div class="ns-card-header">
        <h2 class="ns-card-title">
          <BareMetalServer20 />
          <span>{{ $t("settings.agent_settings_title") }}</span>
        </h2>
      </div>
      <p class="mg-bottom-md">{{ $t("settings.agent_settings_description") }}</p>

      <div class="key-value-row">
        <span class="key-label">{{ $t("status.control_plane_module") }}</span>
        <span class="key-value mono">{{ serverModuleId || "-" }}</span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("status.control_plane_url") }}</span>
        <span class="key-value mono">{{ serverUrl || "-" }}</span>
      </div>
      <div class="key-value-row">
        <span class="key-label">{{ $t("status.wireguard_ip") }}</span>
        <span class="key-value mono">{{ wgIp || "-" }}</span>
      </div>

      <div v-if="serverModuleId" class="mg-top-md">
        <NsButton kind="primary" :icon="ArrowRight20" @click="openControlPlane">
          {{
            $t("status.open_control_plane", {
              module: serverModuleId,
            })
          }}
        </NsButton>
      </div>
    </div>

    <!-- Server configuration form -->
    <div v-else class="ns-card form-section">
      <div v-if="loading.getConfiguration" class="helper-text mg-bottom-md">
        {{ $t("common.loading") }}
      </div>

      <form v-else @submit.prevent="configureModule">
        <!-- DNS & Wildcard TLS Info Banner -->
        <NsInlineNotification
          kind="info"
          :title="$t('settings.dns_tls_info_title')"
          :description="
            $t('settings.dns_tls_info_description', {
              host: host || 'okd.example.com',
              appsDomain: effectiveAppsDomain,
            })
          "
          :showCloseButton="false"
          class="mg-bottom-md"
        />

        <div class="settings-grid">
          <!-- Left Column: Domains, TLS, Storage & External API -->
          <div>
            <!-- Console Hostname -->
            <div class="form-field">
              <NsTextInput
                ref="host"
                v-model.trim="host"
                :label="$t('settings.host_label')"
                :placeholder="$t('settings.host_placeholder')"
                :helperText="$t('settings.host_helper')"
                :invalidMessage="error.host"
                :disabled="loading.configureModule"
                @input="onHostInput"
              />
            </div>

            <!-- Wildcard Apps Domain -->
            <div class="form-field">
              <NsTextInput
                ref="apps_domain"
                v-model.trim="appsDomain"
                :label="$t('settings.apps_domain_label')"
                :placeholder="defaultAppsDomainPlaceholder"
                :helperText="
                  $t('settings.apps_domain_helper', {
                    appsDomain: effectiveAppsDomain,
                  })
                "
                :invalidMessage="error.apps_domain"
                :disabled="loading.configureModule"
                @input="appsDomainCustomized = true"
              />
            </div>

            <!-- Multi-Node Traefik Instance Selector (Ingress) -->
            <div class="form-field">
              <cv-select
                id="okd-traefik-instance"
                v-model="traefikInstance"
                :label="$t('settings.traefik_instance_label')"
                :helper-text="$t('settings.traefik_instance_helper')"
                :invalid-message="error.traefik_instance"
                :disabled="loading.configureModule"
              >
                <cv-select-option value="">
                  {{
                    localTraefikInstance
                      ? $t("settings.traefik_instance_default_named", {
                          instance: localTraefikInstance,
                        })
                      : $t("settings.traefik_instance_default")
                  }}
                </cv-select-option>
                <cv-select-option
                  v-for="item in availableTraefikInstances"
                  :key="item.id || item.instance"
                  :value="item.id || item.instance"
                >
                  {{ formatTraefikOption(item) }}
                </cv-select-option>
              </cv-select>
            </div>

            <!-- Let's Encrypt -->
            <div class="form-field">
              <NsToggle
                v-model="letsEncrypt"
                value="letsEncrypt"
                :label="$t('settings.lets_encrypt_label')"
                :disabled="loading.configureModule"
              >
                <template slot="text-left">{{ $t("common.disabled") }}</template>
                <template slot="text-right">{{ $t("common.enabled") }}</template>
              </NsToggle>
              <div class="helper-text">
                {{ $t("settings.lets_encrypt_helper") }}
              </div>
            </div>

            <!-- Force HTTPS -->
            <div class="form-field">
              <NsToggle
                v-model="http2https"
                value="http2https"
                :label="$t('settings.http2https_label')"
                :disabled="loading.configureModule"
              >
                <template slot="text-left">{{ $t("common.disabled") }}</template>
                <template slot="text-right">{{ $t("common.enabled") }}</template>
              </NsToggle>
              <div class="helper-text">
                {{ $t("settings.http2https_helper") }}
              </div>
            </div>

            <!-- Shared Storage (Userspace NFS-Ganesha + CSI-Driver-NFS) -->
            <div class="form-field">
              <NsToggle
                v-model="nfsEnabled"
                value="nfsEnabled"
                :label="$t('settings.nfs_enabled_label')"
                :disabled="loading.configureModule"
              >
                <template slot="text-left">{{ $t("common.disabled") }}</template>
                <template slot="text-right">{{ $t("common.enabled") }}</template>
              </NsToggle>
              <div class="helper-text">
                {{ $t("settings.nfs_enabled_helper") }}
              </div>
            </div>

            <!-- External Kubernetes API (:6443 via NS8 firewall) -->
            <div class="form-field">
              <NsToggle
                v-model="externalApiEnabled"
                value="externalApiEnabled"
                :label="$t('settings.external_api_enabled_label')"
                :disabled="loading.configureModule"
              >
                <template slot="text-left">{{ $t("common.disabled") }}</template>
                <template slot="text-right">{{ $t("common.enabled") }}</template>
              </NsToggle>
              <div class="helper-text">
                {{ $t("settings.external_api_enabled_helper") }}
              </div>
              <NsInlineNotification
                v-if="externalApiEnabled"
                kind="warning"
                :title="$t('settings.external_api_warning_title')"
                :description="$t('settings.external_api_warning_description')"
                :showCloseButton="false"
                class="mg-top-sm"
              />
            </div>
          </div>

          <!-- Right Column: NS8 User Domain (AD/LDAP SSO) & Live Group Picker -->
          <div>
            <div class="form-field">
              <label for="okd-user-domain" class="bx--label">
                {{ $t("settings.user_domain_label") }}
              </label>
              <div class="domain-select-row">
                <select
                  id="okd-user-domain"
                  v-model="userDomain"
                  class="bx--select-input"
                  style="background-color: #f4f4f4; border-bottom: 1px solid #8d8d8d"
                  :disabled="loading.configureModule || loading.listUserDomains"
                  @change="onUserDomainChange"
                >
                  <option value="">
                    {{ $t("settings.user_domain_none") }}
                  </option>
                  <option
                    v-for="dom in userDomains"
                    :key="dom.name"
                    :value="dom.name"
                  >
                    {{ dom.name }} ({{ dom.schema === "ad" ? "Samba AD" : dom.schema || dom.location || "LDAP" }})
                  </option>
                </select>
                <NsButton
                  v-if="userDomain"
                  kind="ghost"
                  size="field"
                  type="button"
                  :icon="Renew20"
                  :disabled="loading.listDomainGroups || loading.configureModule"
                  @click="reloadDirectory"
                >
                  {{ $t("settings.reload_directory") }}
                </NsButton>
              </div>
              <div class="helper-text">
                {{ $t("settings.user_domain_helper") }}
              </div>
            </div>

            <!-- Live Searchable AD/LDAP Admin Groups Picker -->
            <DomainPrincipalPicker
              ref="admin_groups"
              v-model="selectedAdminGroups"
              principalType="group"
              tagKind="teal"
              :items="allDirectoryGroups"
              :totalCount="allDirectoryGroups.length"
              :loading="loading.listDomainGroups"
              :disabled="loading.configureModule || !userDomain"
              :title="$t('settings.admin_groups_label')"
              :placeholder="
                userDomain
                  ? $t('settings.group_search_placeholder')
                  : $t('settings.select_domain_first_placeholder')
              "
              :helperText="
                userDomain
                  ? $t('settings.admin_groups_helper')
                  : $t('settings.admin_groups_disabled_helper')
              "
              :invalidMessage="error.admin_groups || error.admin_group"
              :emptySelectionLabel="$t('settings.no_groups_selected')"
              :noResultsLabel="$t('settings.no_matching_groups')"
              :loadingLabel="$t('settings.loading_directory')"
              :countTemplate="$t('settings.groups_count_summary')"
              :memberCountTemplate="$t('settings.group_members_count')"
              :addCustomTemplate="$t('settings.add_custom_group')"
              :browseListLabel="$t('settings.browse_directory')"
              :hideListLabel="$t('settings.hide_directory')"
              :removeAriaLabel="$t('settings.remove_principal')"
              :clearSearchLabel="$t('settings.clear_search')"
            />
          </div>
        </div>

        <!-- Submit -->
        <div class="mg-top-sm">
          <NsButton
            kind="primary"
            type="submit"
            :icon="Save20"
            :loading="loading.configureModule"
            :disabled="loading.configureModule"
          >
            {{ $t("settings.save") }}
          </NsButton>
        </div>
      </form>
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
import DomainPrincipalPicker from "@/components/DomainPrincipalPicker.vue";

import Save20 from "@carbon/icons-vue/es/save/20";
import Renew20 from "@carbon/icons-vue/es/renew/20";
import BareMetalServer20 from "@carbon/icons-vue/es/bare-metal-server/20";
import ArrowRight20 from "@carbon/icons-vue/es/arrow--right/20";

const FQDN_REGEX = /^(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$/;
const DEFAULT_ADMIN_GROUPS = ["Domain Admins"];

export default {
  name: "Settings",
  components: {
    BareMetalServer20,
    DomainPrincipalPicker,
  },
  mixins: [QueryParamService, TaskService, UtilService, PageTitleService],
  pageTitle() {
    return `${this.$t("settings.title")} - ${this.appName}`;
  },
  data() {
    return {
      q: {
        page: "settings",
      },
      urlCheckInterval: null,
      Save20,
      Renew20,
      ArrowRight20,
      role: "server",
      configured: false,
      host: "",
      appsDomain: "",
      appsDomainCustomized: false,
      traefikInstance: "",
      localTraefikInstance: "",
      availableTraefikInstances: [],
      letsEncrypt: true,
      http2https: true,
      userDomain: "",
      selectedAdminGroups: [...DEFAULT_ADMIN_GROUPS],
      allDirectoryGroups: [],
      directoryCache: {},
      fallbackTriggeredForDomain: "",
      nfsEnabled: false,
      externalApiEnabled: false,
      serverModuleId: "",
      serverUrl: "",
      wgIp: "",
      userDomains: [],
      successMessage: "",
      loading: {
        getConfiguration: false,
        listUserDomains: false,
        listDomainGroups: false,
        configureModule: false,
      },
      error: {
        getConfiguration: "",
        listUserDomains: "",
        listDomainGroups: "",
        configureModule: "",
        host: "",
        apps_domain: "",
        traefik_instance: "",
        admin_group: "",
        admin_groups: "",
      },
    };
  },
  computed: {
    ...mapState(["instanceName", "core", "appName"]),
    defaultAppsDomainPlaceholder() {
      return this.host ? `apps.${this.host}` : "apps.okd.example.com";
    },
    effectiveAppsDomain() {
      return this.appsDomain || this.defaultAppsDomainPlaceholder;
    },
  },
  created() {
    if (this.core && this.instanceName) {
      this.getConfiguration();
      this.listUserDomains();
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
    ...mapMutations(["setModuleConfigMetaInStore"]),
    openControlPlane() {
      if (this.core && this.serverModuleId) {
        this.goToAppPage(this.serverModuleId, "settings");
      }
    },
    onHostInput() {
      this.error.host = "";
      if (!this.appsDomainCustomized) {
        this.appsDomain = this.host ? `apps.${this.host}` : "";
      }
    },
    formatTraefikOption(item) {
      if (!item) {
        return "";
      }
      const id = item.id || item.instance || "";
      const nodeBase = item.ui_name
        ? `${item.ui_name} (${this.$t("common.node")} ${item.node_id})`
        : `${this.$t("common.node")} ${item.node_id}`;
      const ipPart = item.vpn_ip ? ` (${item.vpn_ip})` : "";
      const key = item.is_local
        ? "settings.traefik_instance_option_local"
        : "settings.traefik_instance_option_remote";
      return this.$t(key, {
        instance: id,
        node: `${nodeBase}${ipPart}`,
      });
    },
    onUserDomainChange() {
      this.error.listDomainGroups = "";
      this.error.admin_groups = "";
      this.error.admin_group = "";
      if (this.userDomain) {
        this.loadDomainGroups(this.userDomain, false);
      } else {
        this.allDirectoryGroups = [];
      }
    },
    reloadDirectory() {
      if (this.userDomain) {
        this.$delete(this.directoryCache, this.userDomain);
        this.loadDomainGroups(this.userDomain, true);
      }
    },
    parseAdminGroups(groupsArr, singleStr) {
      if (Array.isArray(groupsArr)) {
        const cleaned = groupsArr
          .map((g) => String(g || "").trim())
          .filter(Boolean);
        return cleaned;
      }
      if (typeof singleStr === "string" && singleStr.trim()) {
        return singleStr
          .split(",")
          .map((g) => g.trim())
          .filter(Boolean);
      }
      return [...DEFAULT_ADMIN_GROUPS];
    },
    normalizeDirectoryGroups(rawGroups) {
      if (!Array.isArray(rawGroups)) {
        return [];
      }
      return rawGroups
        .filter((g) => g && g.group)
        .map((g) => ({
          group: String(g.group),
          description: String(g.description || ""),
          member_count:
            typeof g.member_count === "number"
              ? g.member_count
              : Array.isArray(g.users)
              ? g.users.length
              : undefined,
        }))
        .sort((a, b) => a.group.localeCompare(b.group));
    },
    loadDomainGroups(domain, forceReload = false) {
      if (!this.core || !domain) {
        return;
      }
      this.error.listDomainGroups = "";
      this.fallbackTriggeredForDomain = "";

      const cached = this.directoryCache[domain];
      if (!forceReload && cached && cached.loaded) {
        this.allDirectoryGroups = cached.groups;
        return;
      }

      this.listClusterDomainGroups(domain);
    },
    async listClusterDomainGroups(domain) {
      this.loading.listDomainGroups = true;
      const eventId = this.getUuid();

      this.core.$root.$once(
        `list-domain-groups-completed-${eventId}`,
        (taskContext, taskResult) => {
          const rawGroups =
            (taskResult && taskResult.output && taskResult.output.groups) || [];
          const normalized = this.normalizeDirectoryGroups(rawGroups);
          this.$set(this.directoryCache, domain, {
            groups: normalized,
            loaded: true,
          });
          if (this.userDomain === domain) {
            this.allDirectoryGroups = normalized;
          }
          this.loading.listDomainGroups = false;
        }
      );
      this.core.$root.$once(`list-domain-groups-aborted-${eventId}`, () => {
        this.loading.listDomainGroups = false;
        this.triggerFallbackPrincipalsOnce(domain);
      });

      const [err] = await to(
        this.createClusterTaskForApp({
          action: "list-domain-groups",
          data: {
            domain,
          },
          extra: {
            title: this.$t("action.list-domain-groups"),
            isNotificationHidden: true,
            eventId,
          },
        })
      );

      if (err) {
        this.loading.listDomainGroups = false;
        this.triggerFallbackPrincipalsOnce(domain);
      }
    },
    triggerFallbackPrincipalsOnce(domain) {
      if (this.fallbackTriggeredForDomain === domain) {
        return;
      }
      this.fallbackTriggeredForDomain = domain;
      this.fallbackListDomainPrincipals(domain);
    },
    async fallbackListDomainPrincipals(domain) {
      if (!this.core || !this.instanceName || !domain) {
        return;
      }
      this.loading.listDomainGroups = true;
      const eventId = this.getUuid();

      this.core.$root.$once(
        `list-domain-principals-completed-${eventId}`,
        (taskContext, taskResult) => {
          const out = (taskResult && taskResult.output) || {};
          const normalized = this.normalizeDirectoryGroups(out.groups);
          this.$set(this.directoryCache, domain, {
            groups: normalized,
            loaded: true,
          });
          if (this.userDomain === domain) {
            this.allDirectoryGroups = normalized;
          }
          this.loading.listDomainGroups = false;
        }
      );
      this.core.$root.$once(
        `list-domain-principals-aborted-${eventId}`,
        (taskResult) => {
          this.loading.listDomainGroups = false;
          this.error.listDomainGroups = this.$t(
            "settings.cannot_load_domain_groups"
          );
          this.createErrorNotificationForApp(
            taskResult,
            this.$t("settings.cannot_load_domain_groups")
          );
        }
      );
      this.core.$root.$once(
        `list-domain-principals-validation-failed-${eventId}`,
        () => {
          this.loading.listDomainGroups = false;
          this.error.listDomainGroups = this.$t(
            "settings.cannot_load_domain_groups"
          );
        }
      );

      const [err] = await to(
        this.createModuleTaskForApp(this.instanceName, {
          action: "list-domain-principals",
          data: {
            domain,
            kind: "groups",
            search: "",
          },
          extra: {
            title: this.$t("action.list-domain-principals"),
            isNotificationHidden: true,
            eventId,
          },
        })
      );

      if (err) {
        this.loading.listDomainGroups = false;
        this.error.listDomainGroups = this.$t(
          "settings.cannot_load_domain_groups"
        );
      }
    },
    async getConfiguration() {
      this.loading.getConfiguration = true;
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
        this.loading.getConfiguration = false;
      }
    },
    getConfigurationAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.getConfiguration = this.$t("error.cannot_retrieve_module_info");
      this.loading.getConfiguration = false;
    },
    getConfigurationCompleted(taskContext, taskResult) {
      const cfg = (taskResult && taskResult.output) || {};
      this.role = cfg.role || "server";
      this.configured = Boolean(cfg.configured);
      this.host = cfg.host || "";
      this.appsDomain = cfg.apps_domain || (this.host ? `apps.${this.host}` : "");
      this.appsDomainCustomized = Boolean(
        cfg.apps_domain && this.host && cfg.apps_domain !== `apps.${this.host}`
      );
      this.traefikInstance =
        typeof cfg.traefik_instance === "string" ? cfg.traefik_instance : "";
      this.localTraefikInstance =
        typeof cfg.local_traefik_instance === "string"
          ? cfg.local_traefik_instance
          : "";
      this.availableTraefikInstances = Array.isArray(
        cfg.available_traefik_instances
      )
        ? cfg.available_traefik_instances
        : [];
      this.letsEncrypt =
        typeof cfg.lets_encrypt === "boolean" ? cfg.lets_encrypt : true;
      this.http2https =
        typeof cfg.http2https === "boolean" ? cfg.http2https : true;
      this.userDomain = cfg.user_domain || "";
      this.selectedAdminGroups = this.parseAdminGroups(
        cfg.admin_groups,
        cfg.admin_group
      );
      this.nfsEnabled = Boolean(cfg.nfs_enabled);
      this.externalApiEnabled = Boolean(cfg.external_api_enabled);
      this.serverModuleId = cfg.server_module_id || "";
      this.serverUrl = cfg.server_url || "";
      this.wgIp = cfg.wg_ip || "";

      this.setModuleConfigMetaInStore({
        role: this.role,
        configured: this.configured,
        server_module_id: this.serverModuleId,
      });

      this.loading.getConfiguration = false;

      if (this.role !== "agent" && this.userDomain) {
        this.loadDomainGroups(this.userDomain, false);
      }
    },
    async listUserDomains() {
      this.loading.listUserDomains = true;
      this.error.listUserDomains = "";
      const taskAction = "list-user-domains";
      const eventId = this.getUuid();

      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.listUserDomainsAborted
      );
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.listUserDomainsCompleted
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
        this.error.listUserDomains = this.getErrorMessage(err);
        this.loading.listUserDomains = false;
      }
    },
    listUserDomainsAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.listUserDomains = this.$t("error.cannot_retrieve_user_domains");
      this.loading.listUserDomains = false;
    },
    listUserDomainsCompleted(taskContext, taskResult) {
      const output = (taskResult && taskResult.output) || {};
      this.userDomains = Array.isArray(output.domains) ? output.domains : [];
      this.loading.listUserDomains = false;
    },
    validateConfigureModule() {
      this.clearErrors();
      let isValid = true;

      if (!this.host) {
        this.error.host = this.$t("common.required");
        isValid = false;
      } else if (!FQDN_REGEX.test(this.host)) {
        this.error.host = this.$t("error.invalid_hostname");
        isValid = false;
      }

      const finalAppsDomain = this.appsDomain || (this.host ? `apps.${this.host}` : "");
      if (!finalAppsDomain) {
        this.error.apps_domain = this.$t("common.required");
        isValid = false;
      } else if (!FQDN_REGEX.test(finalAppsDomain)) {
        this.error.apps_domain = this.$t("error.invalid_hostname");
        isValid = false;
      } else if (
        this.host &&
        finalAppsDomain.toLowerCase() === this.host.toLowerCase()
      ) {
        this.error.apps_domain = this.$t("error.apps_domain_equals_host");
        isValid = false;
      }

      return isValid;
    },
    async configureModule() {
      this.successMessage = "";
      if (!this.validateConfigureModule()) {
        return;
      }

      this.loading.configureModule = true;
      this.error.configureModule = "";
      const taskAction = "configure-module";
      const eventId = this.getUuid();

      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.configureModuleAborted
      );
      this.core.$root.$once(
        `${taskAction}-validation-failed-${eventId}`,
        this.configureModuleValidationFailed
      );
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.configureModuleCompleted
      );

      const cleanGroups = (this.selectedAdminGroups || [])
        .map((g) => String(g || "").trim())
        .filter(Boolean);

      const payload = {
        role: "server",
        host: this.host.toLowerCase(),
        apps_domain: (this.appsDomain || `apps.${this.host}`).toLowerCase(),
        traefik_instance: this.traefikInstance || "",
        lets_encrypt: Boolean(this.letsEncrypt),
        http2https: Boolean(this.http2https),
        user_domain: this.userDomain || "",
        admin_groups: cleanGroups,
        admin_group: cleanGroups[0] || "",
        nfs_enabled: Boolean(this.nfsEnabled),
        external_api_enabled: Boolean(this.externalApiEnabled),
      };

      const [err] = await to(
        this.createModuleTaskForApp(this.instanceName, {
          action: taskAction,
          data: payload,
          extra: {
            title: this.$t("action." + taskAction),
            description: this.$t("settings.configuring_okd", {
              host: payload.host,
            }),
            eventId,
          },
        })
      );

      if (err) {
        console.error(`Error creating task ${taskAction}`, err);
        this.error.configureModule = this.getErrorMessage(err);
        this.createErrorNotificationForApp(
          err,
          this.$t("task.cannot_create_task", { action: taskAction })
        );
        this.loading.configureModule = false;
      }
    },
    configureModuleValidationFailed(validationErrors) {
      this.loading.configureModule = false;
      const errors = Array.isArray(validationErrors) ? validationErrors : [];
      let focusAlreadySet = false;

      errors.forEach((validationError) => {
        const param = validationError.parameter || validationError.field;
        const errCode = validationError.error || "invalid";
        const i18nKey = `error.${errCode}`;
        const message = this.$te(i18nKey)
          ? this.$t(i18nKey)
          : this.$t("error.validation_failed");

        if (param && Object.prototype.hasOwnProperty.call(this.error, param)) {
          this.error[param] = message;
          if (
            !focusAlreadySet &&
            this.$refs[param] &&
            typeof this.$refs[param].focus === "function"
          ) {
            this.focusElement(param);
            focusAlreadySet = true;
          }
        } else {
          this.error.configureModule = message;
        }
      });
    },
    configureModuleAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.configureModule =
        (taskResult && taskResult.error) ||
        this.$t("error.configure_module_failed");
      this.loading.configureModule = false;
    },
    configureModuleCompleted() {
      this.loading.configureModule = false;
      this.configured = true;
      this.setModuleConfigMetaInStore({
        role: "server",
        configured: true,
        server_module_id: "",
      });
      this.successMessage = this.$t("settings.save_success");
      this.getConfiguration();
    },
  },
};
</script>
