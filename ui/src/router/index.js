import Vue from "vue";
import VueRouter from "vue-router";
import Status from "@/views/Status.vue";
import Nodes from "@/views/Nodes.vue";
import Settings from "@/views/Settings.vue";
import About from "@/views/About.vue";

Vue.use(VueRouter);

const routes = [
  {
    path: "/",
    redirect: "/status",
  },
  {
    path: "/status",
    name: "Status",
    component: Status,
  },
  {
    path: "/nodes",
    name: "Nodes",
    component: Nodes,
  },
  {
    path: "/settings",
    name: "Settings",
    component: Settings,
  },
  {
    path: "/about",
    name: "About",
    component: About,
  },
  {
    path: "*",
    redirect: "/status",
  },
];

const router = new VueRouter({
  mode: "hash",
  routes,
});

export default router;
