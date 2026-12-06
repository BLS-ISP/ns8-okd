import Vue from "vue";
import Vuex from "vuex";

Vue.use(Vuex);

export default new Vuex.Store({
  state: {
    instanceName: "",
    instanceLabel: "",
    core: null,
    appName: "OKD",
    moduleImage: "ghcr.io/bls-isp/okd:latest",
    role: "server",
    isConfigured: false,
    serverModuleId: "",
  },
  mutations: {
    setInstanceNameInStore(state, instanceName) {
      state.instanceName = instanceName;
    },
    setInstanceLabelInStore(state, instanceLabel) {
      state.instanceLabel = instanceLabel;
    },
    setCoreInStore(state, core) {
      state.core = core;
    },
    setModuleImageInStore(state, moduleImage) {
      if (moduleImage) {
        state.moduleImage = moduleImage;
      }
    },
    setModuleConfigMetaInStore(state, payload) {
      if (payload.role) {
        state.role = payload.role;
      }
      if (typeof payload.configured === "boolean") {
        state.isConfigured = payload.configured;
      }
      if (typeof payload.server_module_id === "string") {
        state.serverModuleId = payload.server_module_id;
      }
    },
  },
});
