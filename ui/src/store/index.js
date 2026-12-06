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
    isAppSideMenuShown: false,
    firstLoadComplete: false,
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
    setAppSideMenuShownInStore(state, isShown) {
      state.isAppSideMenuShown = Boolean(isShown);
    },
    setFirstLoadCompleteInStore(state, isComplete) {
      state.firstLoadComplete = Boolean(isComplete);
    },
  },
  actions: {
    setInstanceNameInStore({ commit }, instanceName) {
      commit("setInstanceNameInStore", instanceName);
    },
    setInstanceLabelInStore({ commit }, instanceLabel) {
      commit("setInstanceLabelInStore", instanceLabel);
    },
    setCoreInStore({ commit }, core) {
      commit("setCoreInStore", core);
    },
    setModuleImageInStore({ commit }, moduleImage) {
      commit("setModuleImageInStore", moduleImage);
    },
    setModuleConfigMetaInStore({ commit }, payload) {
      commit("setModuleConfigMetaInStore", payload);
    },
    setAppSideMenuShownInStore({ commit }, isShown) {
      commit("setAppSideMenuShownInStore", isShown);
    },
    setFirstLoadCompleteInStore({ commit }, isComplete) {
      commit("setFirstLoadCompleteInStore", isComplete);
    },
  },
});
