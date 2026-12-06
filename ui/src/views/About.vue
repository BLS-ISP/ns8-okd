<template>
  <div>
    <h1 class="page-title">{{ $t("about.title") }}</h1>

    <div class="ns-card form-section">
      <div class="ns-card-header">
        <h2 class="ns-card-title">
          <Information20 />
          <span>{{ metadata.name || appName }}</span>
        </h2>
        <span class="status-pill status-pill--neutral">
          {{ metadata.upstream_name || "OKD / k3s" }}
        </span>
      </div>

      <p class="mg-bottom-md">{{ localizedDescription }}</p>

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
import { QueryParamService, PageTitleService } from "@nethserver/ns8-ui-lib";
import Information20 from "@carbon/icons-vue/es/information/20";
import Launch20 from "@carbon/icons-vue/es/launch/20";

export default {
  name: "About",
  components: {
    Information20,
  },
  mixins: [QueryParamService, PageTitleService],
  pageTitle() {
    return `${this.$t("about.title")} - ${this.appName}`;
  },
  data() {
    return {
      q: {
        page: "about",
      },
      urlCheckInterval: null,
      Launch20,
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
    ...mapState(["appName", "moduleImage", "core"]),
    localizedDescription() {
      const desc = this.metadata.description || {};
      const locale = this.$i18n.locale || "en";
      return desc[locale] || desc.en || "";
    },
    authorsText() {
      if (!Array.isArray(this.metadata.authors) || this.metadata.authors.length === 0) {
        return "-";
      }
      return this.metadata.authors
        .map((a) => (a.email ? `${a.name} <${a.email}>` : a.name))
        .join(", ");
    },
    categoriesText() {
      if (!Array.isArray(this.metadata.categories) || this.metadata.categories.length === 0) {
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
    openExternal(url) {
      if (url) {
        window.open(url, "_blank", "noopener,noreferrer");
      }
    },
  },
};
</script>
