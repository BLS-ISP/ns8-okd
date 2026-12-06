import Vue from "vue";
import axios from "axios";
import CarbonComponentsVue from "@carbon/vue";
import ns8UiLib, { Filters } from "@nethserver/ns8-ui-lib";
import VueI18n from "vue-i18n";

import App from "./App.vue";
import router from "./router";
import store from "./store";
import "./styles/_carbon.scss";

import enMessages from "../public/i18n/en/translation.json";
import deMessages from "../public/i18n/de/translation.json";

Vue.config.productionTip = false;
Vue.prototype.axios = axios;

Vue.use(CarbonComponentsVue);
Vue.use(ns8UiLib);
Vue.use(VueI18n);

// Register NS8 UI filters globally (byteFormat, humanFormat, mibFormat, etc.)
Object.keys(Filters).forEach((filterName) => {
  Vue.filter(filterName, Filters[filterName]);
});

// Guard window.parent.CONFIG so PageTitleService never throws when opened standalone
try {
  if (window.parent && !window.parent.CONFIG) {
    window.parent.CONFIG = { PRODUCT_NAME: "NethServer 8" };
  }
} catch (err) {
  // Ignore cross-origin parent frame access restrictions
}

function detectInitialLocale() {
  try {
    const coreLocale =
      window.parent &&
      window.parent.core &&
      window.parent.core.$root &&
      window.parent.core.$root.$i18n &&
      window.parent.core.$root.$i18n.locale;
    if (coreLocale) {
      const normalized = String(coreLocale).toLowerCase().slice(0, 2);
      if (normalized === "de" || normalized === "en") {
        return normalized;
      }
    }
  } catch (err) {
    console.warn("Unable to read parent core locale:", err);
  }

  const navLang = (navigator.language || "en").toLowerCase().slice(0, 2);
  return navLang === "de" ? "de" : "en";
}

const i18n = new VueI18n({
  locale: detectInitialLocale(),
  fallbackLocale: "en",
  silentFallbackWarn: true,
  messages: {
    en: enMessages,
    de: deMessages,
  },
});

new Vue({
  router,
  store,
  i18n,
  render: (h) => h(App),
}).$mount("#ns8-app");
