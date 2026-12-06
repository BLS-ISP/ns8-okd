<template>
  <div>
    <div class="ns-card-header mg-bottom-md">
      <h1 class="page-title" style="margin-bottom: 0">
        {{ $t("nodes.title") }}
      </h1>
      <div class="actions-row">
        <NsButton
          v-if="roleLoaded && role !== 'agent'"
          kind="ghost"
          size="field"
          :icon="Renew20"
          :disabled="loading.config || loading.nodes || loading.addingWorker || loading.removingWorker"
          @click="getClusterNodes"
        >
          {{ $t("common.refresh") }}
        </NsButton>
        <NsButton
          v-if="roleLoaded && role !== 'agent'"
          kind="primary"
          size="field"
          :icon="Add20"
          :disabled="
            loading.config ||
            loading.nodes ||
            loading.addingWorker ||
            loading.removingWorker ||
            eligibleNs8Nodes.length === 0
          "
          @click="openAddWorkerModal"
        >
          {{ $t("nodes.add_worker") }}
        </NsButton>
      </div>
    </div>

    <!-- Loading role check before querying Control Plane actions -->
    <div v-if="loading.config && !roleLoaded" class="ns-card mg-bottom-md">
      <div class="helper-text">{{ $t("common.loading") }}</div>
    </div>

    <!-- Agent info notice -->
    <div v-else-if="role === 'agent'" class="ns-card mg-bottom-md">
      <NsInlineNotification
        kind="info"
        :title="$t('nodes.agent_only_notice_title')"
        :description="$t('nodes.agent_only_notice_description')"
        :showCloseButton="false"
      />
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

    <template v-else>
      <NsInlineNotification
        v-if="error.getClusterNodes"
        kind="error"
        :title="$t('action.get-cluster-nodes')"
        :description="error.getClusterNodes"
        :showCloseButton="false"
        class="mg-bottom-md"
      />
      <NsInlineNotification
        v-if="error.workerAction"
        kind="error"
        :title="$t('nodes.worker_action_error')"
        :description="error.workerAction"
        :showCloseButton="true"
        class="mg-bottom-md"
        @close="error.workerAction = ''"
      />
      <NsInlineNotification
        v-if="successMessage"
        kind="success"
        :title="successMessage"
        :showCloseButton="true"
        class="mg-bottom-md"
        @close="successMessage = ''"
      />

      <!-- Progress indicator during multi-step add/remove -->
      <NsInlineNotification
        v-if="progressMessage"
        kind="info"
        :title="progressMessage"
        :showCloseButton="false"
        class="mg-bottom-md"
      />

      <!-- Cluster Nodes Table -->
      <div class="table-wrapper mg-bottom-lg">
        <div v-if="loading.nodes" style="padding: 1.5rem" class="helper-text">
          {{ $t("common.loading") }}
        </div>
        <div
          v-else-if="nodes.length === 0"
          style="padding: 1.5rem"
          class="helper-text"
        >
          {{ $t("nodes.no_nodes_found") }}
        </div>
        <table v-else class="okd-table">
          <thead>
            <tr>
              <th>{{ $t("nodes.col_name") }}</th>
              <th>{{ $t("nodes.col_role") }}</th>
              <th>{{ $t("nodes.col_status") }}</th>
              <th>{{ $t("nodes.col_ip") }}</th>
              <th>{{ $t("nodes.col_resources") }}</th>
              <th>{{ $t("nodes.col_version") }}</th>
              <th>{{ $t("nodes.col_actions") }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="node in nodes" :key="node.name">
              <td class="mono">
                <div>{{ node.name }}</div>
                <div v-if="node.module_id" class="helper-text">
                  {{ node.module_id }}
                  <span v-if="node.ns8_node_id">
                    ({{ $t("common.node") }} {{ node.ns8_node_id }})
                  </span>
                </div>
              </td>
              <td>
                <span class="status-pill status-pill--info">
                  {{ formatK8sRole(node.k8s_role) }}
                </span>
              </td>
              <td>
                <span
                  class="status-pill"
                  :class="
                    isNodeReady(node.status)
                      ? 'status-pill--ready'
                      : 'status-pill--not-ready'
                  "
                >
                  <CheckmarkFilled16 v-if="isNodeReady(node.status)" />
                  <ErrorFilled16 v-else />
                  <span>{{ node.status || $t("nodes.status_unknown") }}</span>
                </span>
              </td>
              <td class="mono">{{ node.internal_ip || "-" }}</td>
              <td>{{ formatResources(node.cpu, node.memory) }}</td>
              <td class="mono">{{ node.version || "-" }}</td>
              <td>
                <NsButton
                  v-if="isWorkerNode(node)"
                  kind="danger--ghost"
                  size="sm"
                  :icon="TrashCan20"
                  :disabled="loading.removingWorker || loading.addingWorker"
                  @click="confirmRemoveWorker(node)"
                >
                  {{ $t("nodes.remove_worker") }}
                </NsButton>
                <span v-else class="helper-text">
                  {{ $t("nodes.control_plane_protected") }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Available NS8 Nodes Summary -->
      <div class="ns-card">
        <div class="ns-card-header">
          <h2 class="ns-card-title">
            <BareMetalServer20 />
            <span>{{ $t("nodes.available_ns8_nodes_title") }}</span>
          </h2>
        </div>
        <p class="helper-text mg-bottom-md">
          {{ $t("nodes.available_ns8_nodes_description") }}
        </p>

        <div v-if="availableNs8Nodes.length === 0" class="helper-text">
          {{ $t("nodes.no_ns8_nodes") }}
        </div>
        <div v-else>
          <div
            v-for="nsNode in availableNs8Nodes"
            :key="nsNode.id"
            class="key-value-row"
          >
            <div>
              <strong>{{ nsNode.hostname || `${$t("common.node")} ${nsNode.id}` }}</strong>
              <span class="helper-text mono mg-left-sm">
                ({{ $t("common.node") }} {{ nsNode.id }} — {{ nsNode.vpn_ip || "-" }})
              </span>
            </div>
            <div>
              <span
                v-if="nsNode.okd_module_id"
                class="status-pill status-pill--neutral mono"
              >
                {{
                  $t("nodes.installed_module", {
                    module: nsNode.okd_module_id,
                  })
                }}
              </span>
              <NsButton
                v-else
                kind="tertiary"
                size="sm"
                :icon="Add20"
                :disabled="loading.addingWorker || loading.removingWorker"
                @click="openAddWorkerModal(nsNode.id)"
              >
                {{ $t("nodes.add_as_worker") }}
              </NsButton>
            </div>
          </div>
        </div>
      </div>

      <!-- Add Worker Modal -->
      <NsModal
        size="default"
        :visible="isAddModalVisible"
        :primaryButtonDisabled="!selectedNodeId || loading.addingWorker"
        :isLoading="loading.addingWorker"
        @modal-hidden="closeAddWorkerModal"
        @primary-click="addWorkerNode"
      >
        <template slot="title">{{ $t("nodes.add_worker_modal_title") }}</template>
        <template slot="content">
          <p class="mg-bottom-md">
            {{ $t("nodes.add_worker_modal_description") }}
          </p>

          <div v-if="eligibleNs8Nodes.length === 0" class="helper-text">
            {{ $t("nodes.no_eligible_nodes") }}
          </div>
          <div v-else class="form-field">
            <label for="okd-target-node" class="bx--label">
              {{ $t("nodes.select_ns8_node") }}
            </label>
            <select
              id="okd-target-node"
              v-model="selectedNodeId"
              class="bx--select-input"
              style="width: 100%; background-color: #ffffff; border: 1px solid #8d8d8d"
              :disabled="loading.addingWorker"
            >
              <option value="" disabled>
                {{ $t("nodes.select_ns8_node_placeholder") }}
              </option>
              <option
                v-for="nsNode in eligibleNs8Nodes"
                :key="nsNode.id"
                :value="nsNode.id"
              >
                {{ nsNode.hostname || `${$t("common.node")} ${nsNode.id}` }}
                ({{ $t("common.node") }} {{ nsNode.id }} — {{ nsNode.vpn_ip || "-" }})
              </option>
            </select>
            <div class="helper-text">
              {{ $t("nodes.wireguard_auto_join_hint") }}
            </div>
          </div>
        </template>
        <template slot="secondary-button">{{ $t("common.cancel") }}</template>
        <template slot="primary-button">{{ $t("nodes.add_worker") }}</template>
      </NsModal>

      <!-- Remove Worker Confirmation Modal -->
      <NsModal
        size="default"
        kind="danger"
        :visible="isRemoveModalVisible"
        :primaryButtonDisabled="loading.removingWorker"
        :isLoading="loading.removingWorker"
        @modal-hidden="closeRemoveModal"
        @primary-click="removeWorkerNode"
      >
        <template slot="title">{{ $t("nodes.remove_worker_modal_title") }}</template>
        <template slot="content">
          <p v-if="nodeToRemove">
            {{
              $t("nodes.remove_worker_modal_description", {
                name: nodeToRemove.name,
                module: nodeToRemove.module_id || "-",
              })
            }}
          </p>
        </template>
        <template slot="secondary-button">{{ $t("common.cancel") }}</template>
        <template slot="primary-button">{{ $t("nodes.remove_worker") }}</template>
      </NsModal>
    </template>
  </div>
</template>

<script>
import { mapState, mapActions } from "vuex";
import {
  QueryParamService,
  TaskService,
  UtilService,
  PageTitleService,
} from "@nethserver/ns8-ui-lib";
import to from "@/utils/to";

import Add20 from "@carbon/icons-vue/es/add/20";
import TrashCan20 from "@carbon/icons-vue/es/trash-can/20";
import Renew20 from "@carbon/icons-vue/es/renew/20";
import BareMetalServer20 from "@carbon/icons-vue/es/bare-metal-server/20";
import CheckmarkFilled16 from "@carbon/icons-vue/es/checkmark--filled/16";
import ErrorFilled16 from "@carbon/icons-vue/es/error--filled/16";
import ArrowRight20 from "@carbon/icons-vue/es/arrow--right/20";

export default {
  name: "Nodes",
  components: {
    BareMetalServer20,
    CheckmarkFilled16,
    ErrorFilled16,
  },
  mixins: [QueryParamService, TaskService, UtilService, PageTitleService],
  pageTitle() {
    return `${this.$t("nodes.title")} - ${this.appName}`;
  },
  data() {
    return {
      q: {
        page: "nodes",
      },
      urlCheckInterval: null,
      Add20,
      TrashCan20,
      Renew20,
      ArrowRight20,
      roleLoaded: false,
      nodes: [],
      availableNs8Nodes: [],
      isAddModalVisible: false,
      selectedNodeId: "",
      isRemoveModalVisible: false,
      nodeToRemove: null,
      progressMessage: "",
      successMessage: "",
      loading: {
        config: false,
        nodes: false,
        addingWorker: false,
        removingWorker: false,
      },
      error: {
        getClusterNodes: "",
        workerAction: "",
      },
    };
  },
  computed: {
    ...mapState([
      "instanceName",
      "core",
      "appName",
      "moduleImage",
      "role",
      "serverModuleId",
    ]),
    eligibleNs8Nodes() {
      return this.availableNs8Nodes.filter((n) => !n.okd_module_id);
    },
  },
  created() {
    if (this.core && this.instanceName) {
      this.loadRoleAndNodes();
    } else {
      this.roleLoaded = true;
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
    ...mapActions(["setModuleConfigMetaInStore"]),
    async loadRoleAndNodes() {
      this.loading.config = true;
      this.error.getClusterNodes = "";

      const [err, cfgResult] = await to(
        this.runModuleTask(
          this.instanceName,
          "get-configuration",
          {},
          this.$t("action.get-configuration"),
          true
        )
      );

      if (err) {
        console.error("Error fetching module configuration:", err);
        this.error.getClusterNodes = (err && err.message) || this.getErrorMessage(err);
        this.roleLoaded = true;
        this.loading.config = false;
        return;
      }

      const cfg = (cfgResult && cfgResult.output) || {};
      const detectedRole = cfg.role || "server";
      this.setModuleConfigMetaInStore({
        role: detectedRole,
        configured: Boolean(cfg.configured),
        server_module_id: cfg.server_module_id || "",
      });
      this.roleLoaded = true;
      this.loading.config = false;

      if (detectedRole !== "agent") {
        await this.getClusterNodes();
      }
    },
    openControlPlane() {
      if (this.core && this.serverModuleId) {
        this.goToAppPage(this.serverModuleId, "nodes");
      }
    },
    isNodeReady(status) {
      return String(status || "").toLowerCase() === "ready";
    },
    isWorkerNode(node) {
      const roleStr = String((node && node.k8s_role) || "").toLowerCase();
      return !roleStr.includes("control-plane") && !roleStr.includes("master");
    },
    formatK8sRole(k8sRole) {
      if (!k8sRole) {
        return this.$t("nodes.role_worker");
      }
      const lower = String(k8sRole).toLowerCase();
      if (lower.includes("control-plane") || lower.includes("master")) {
        return this.$t("nodes.role_control_plane");
      }
      return this.$t("nodes.role_worker");
    },
    formatResources(cpu, memory) {
      const cpuStr = cpu ? `${cpu} CPU` : "-";
      const memStr = memory || "-";
      return `${cpuStr} / ${memStr}`;
    },
    runClusterTask(action, data, title, hideNotification = true) {
      return new Promise((resolve, reject) => {
        const eventId = this.getUuid();

        const onAborted = (taskResult) => {
          this.core.$root.$off(`${action}-completed-${eventId}`, onCompleted);
          this.core.$root.$off(
            `${action}-validation-failed-${eventId}`,
            onValidationFailed
          );
          reject(
            new Error(
              (taskResult && taskResult.error) ||
                this.$t("error.task_aborted", { action })
            )
          );
        };
        const onValidationFailed = (validationErrors) => {
          this.core.$root.$off(`${action}-aborted-${eventId}`, onAborted);
          this.core.$root.$off(`${action}-completed-${eventId}`, onCompleted);
          reject(
            new Error(
              JSON.stringify(validationErrors) ||
                this.$t("error.task_aborted", { action })
            )
          );
        };
        const onCompleted = (taskContext, taskResult) => {
          this.core.$root.$off(`${action}-aborted-${eventId}`, onAborted);
          this.core.$root.$off(
            `${action}-validation-failed-${eventId}`,
            onValidationFailed
          );
          resolve(taskResult);
        };

        this.core.$root.$once(`${action}-aborted-${eventId}`, onAborted);
        this.core.$root.$once(
          `${action}-validation-failed-${eventId}`,
          onValidationFailed
        );
        this.core.$root.$once(`${action}-completed-${eventId}`, onCompleted);

        this.createClusterTaskForApp({
          action,
          data,
          extra: {
            title,
            isNotificationHidden: hideNotification,
            eventId,
          },
        }).catch((err) => {
          this.core.$root.$off(`${action}-aborted-${eventId}`, onAborted);
          this.core.$root.$off(
            `${action}-validation-failed-${eventId}`,
            onValidationFailed
          );
          this.core.$root.$off(`${action}-completed-${eventId}`, onCompleted);
          reject(err);
        });
      });
    },
    runModuleTask(moduleId, action, data, title, hideNotification = true) {
      return new Promise((resolve, reject) => {
        const eventId = this.getUuid();

        const onAborted = (taskResult) => {
          this.core.$root.$off(`${action}-completed-${eventId}`, onCompleted);
          this.core.$root.$off(
            `${action}-validation-failed-${eventId}`,
            onValidationFailed
          );
          reject(
            new Error(
              (taskResult && taskResult.error) ||
                this.$t("error.task_aborted", { action })
            )
          );
        };
        const onValidationFailed = (validationErrors) => {
          this.core.$root.$off(`${action}-aborted-${eventId}`, onAborted);
          this.core.$root.$off(`${action}-completed-${eventId}`, onCompleted);
          reject(
            new Error(
              JSON.stringify(validationErrors) ||
                this.$t("error.task_aborted", { action })
            )
          );
        };
        const onCompleted = (taskContext, taskResult) => {
          this.core.$root.$off(`${action}-aborted-${eventId}`, onAborted);
          this.core.$root.$off(
            `${action}-validation-failed-${eventId}`,
            onValidationFailed
          );
          resolve(taskResult);
        };

        this.core.$root.$once(`${action}-aborted-${eventId}`, onAborted);
        this.core.$root.$once(
          `${action}-validation-failed-${eventId}`,
          onValidationFailed
        );
        this.core.$root.$once(`${action}-completed-${eventId}`, onCompleted);

        this.createModuleTaskForApp(moduleId, {
          action,
          data,
          extra: {
            title,
            isNotificationHidden: hideNotification,
            eventId,
          },
        }).catch((err) => {
          this.core.$root.$off(`${action}-aborted-${eventId}`, onAborted);
          this.core.$root.$off(
            `${action}-validation-failed-${eventId}`,
            onValidationFailed
          );
          this.core.$root.$off(`${action}-completed-${eventId}`, onCompleted);
          reject(err);
        });
      });
    },
    async getClusterNodes() {
      this.loading.nodes = true;
      this.error.getClusterNodes = "";

      const [err, taskResult] = await to(
        this.runModuleTask(
          this.instanceName,
          "get-cluster-nodes",
          {},
          this.$t("action.get-cluster-nodes"),
          true
        )
      );

      if (err) {
        console.error("Error fetching cluster nodes:", err);
        this.error.getClusterNodes = (err && err.message) || this.getErrorMessage(err);
        this.createErrorNotificationForApp(
          err,
          this.$t("task.cannot_create_task", { action: "get-cluster-nodes" })
        );
      } else {
        const output = (taskResult && taskResult.output) || {};
        this.nodes = Array.isArray(output.nodes) ? output.nodes : [];
        this.availableNs8Nodes = Array.isArray(output.available_ns8_nodes)
          ? output.available_ns8_nodes
          : [];
      }

      this.loading.nodes = false;
    },
    openAddWorkerModal(preselectedNodeId) {
      this.error.workerAction = "";
      if (preselectedNodeId && typeof preselectedNodeId !== "object") {
        this.selectedNodeId = preselectedNodeId;
      } else if (this.eligibleNs8Nodes.length > 0) {
        this.selectedNodeId = this.eligibleNs8Nodes[0].id;
      } else {
        this.selectedNodeId = "";
      }
      this.isAddModalVisible = true;
    },
    closeAddWorkerModal() {
      if (!this.loading.addingWorker) {
        this.isAddModalVisible = false;
      }
    },
    async addWorkerNode() {
      if (!this.selectedNodeId) {
        return;
      }
      const targetNodeId = Number(this.selectedNodeId);
      this.loading.addingWorker = true;
      this.error.workerAction = "";
      this.successMessage = "";

      try {
        // Step 1: Install OKD module on target NS8 node
        this.progressMessage = this.$t("nodes.step_installing_module", {
          node: targetNodeId,
        });
        const addResult = await this.runClusterTask(
          "add-module",
          {
            image: this.moduleImage,
            node: targetNodeId,
          },
          this.$t("action.add-module"),
          false
        );

        const newModuleId =
          addResult && addResult.output && addResult.output.module_id;
        if (!newModuleId) {
          throw new Error(this.$t("error.missing_new_module_id"));
        }

        // Step 2: Fetch server_url & join_token from Control Plane
        this.progressMessage = this.$t("nodes.step_fetching_join_token");
        const credResult = await this.runModuleTask(
          this.instanceName,
          "get-credentials",
          {},
          this.$t("action.get-credentials"),
          true
        );

        const creds = (credResult && credResult.output) || {};
        if (!creds.server_url || !creds.join_token) {
          throw new Error(this.$t("error.cannot_retrieve_credentials"));
        }

        // Step 3: Configure new module instance as Kubernetes agent
        this.progressMessage = this.$t("nodes.step_joining_cluster", {
          module: newModuleId,
        });
        await this.runModuleTask(
          newModuleId,
          "configure-module",
          {
            role: "agent",
            server_module_id: this.instanceName,
            server_url: creds.server_url,
            join_token: creds.join_token,
          },
          this.$t("action.configure-module"),
          false
        );

        this.isAddModalVisible = false;
        this.successMessage = this.$t("nodes.worker_added_success", {
          module: newModuleId,
          node: targetNodeId,
        });
        await this.getClusterNodes();
      } catch (err) {
        console.error("Failed to add worker node:", err);
        this.error.workerAction = err.message || this.getErrorMessage(err);
        this.createErrorNotificationForApp(
          err,
          this.$t("nodes.worker_action_error")
        );
      } finally {
        this.progressMessage = "";
        this.loading.addingWorker = false;
      }
    },
    confirmRemoveWorker(node) {
      this.nodeToRemove = node;
      this.error.workerAction = "";
      this.isRemoveModalVisible = true;
    },
    closeRemoveModal() {
      if (!this.loading.removingWorker) {
        this.isRemoveModalVisible = false;
        this.nodeToRemove = null;
      }
    },
    async removeWorkerNode() {
      if (!this.nodeToRemove) {
        return;
      }
      const targetNode = this.nodeToRemove;
      this.loading.removingWorker = true;
      this.error.workerAction = "";
      this.successMessage = "";

      try {
        // Step 1: Drain & delete node from Kubernetes
        this.progressMessage = this.$t("nodes.step_draining_node", {
          name: targetNode.name,
        });
        await this.runModuleTask(
          this.instanceName,
          "drain-node",
          {
            node_name: targetNode.name,
          },
          this.$t("action.drain-node"),
          false
        );

        // Step 2: Remove NS8 module instance on worker node
        if (targetNode.module_id) {
          this.progressMessage = this.$t("nodes.step_removing_module", {
            module: targetNode.module_id,
          });
          await this.runClusterTask(
            "remove-module",
            {
              module_id: targetNode.module_id,
              preserve_data: false,
            },
            this.$t("action.remove-module"),
            false
          );
        }

        this.isRemoveModalVisible = false;
        this.nodeToRemove = null;
        this.successMessage = this.$t("nodes.worker_removed_success", {
          name: targetNode.name,
        });
        await this.getClusterNodes();
      } catch (err) {
        console.error("Failed to remove worker node:", err);
        this.error.workerAction = err.message || this.getErrorMessage(err);
        this.createErrorNotificationForApp(
          err,
          this.$t("nodes.worker_action_error")
        );
      } finally {
        this.progressMessage = "";
        this.loading.removingWorker = false;
      }
    },
  },
};
</script>
