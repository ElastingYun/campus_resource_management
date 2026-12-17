<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import EngineeringHome from "./shared/EngineeringHome.vue";
import CampusHome from "./shared/CampusHome.vue";
import CampusAdministrationHome from "./shared/CampusAdministrationHome.vue";
import { campusAccess } from "./shared/campus-access";
import M2Workspace from "./modules/m2-approval/M2Workspace.vue";
import M2SessionWorkspace from "./modules/m2-approval/M2SessionWorkspace.vue";
import { createCSession } from "./modules/m2-approval/c-session";
import { createCGateway } from "./modules/m2-approval/c-gateway";
import ResourceWorkspace from "./modules/m1-reservation/resources/ResourceWorkspace.vue";
import SeatSearchWorkspace from "./modules/m1-reservation/seat-search/SeatSearchWorkspace.vue";
import { createPrototypeSeatSearchGateway } from "./modules/m1-reservation/seat-search/prototype";
import { createUnconfiguredSeatSearchGateway } from "./modules/m1-reservation/seat-search/gateway";
import { createHttpSeatSearchGateway } from "./modules/m1-reservation/seat-search/gateway";
import { createHttpBookingGateway } from "./modules/m1-reservation/booking/gateway";
import { createBookingSession } from "./modules/m1-reservation/booking/session";
import { createHttpRecordsGateway } from "./modules/m1-reservation/records/gateway";
import { createCheckinSession } from "./modules/m1-reservation/records/checkin";
import { createHttpOperationsGateway } from "./modules/m1-reservation/operations/gateway";
import { createAuthenticatedResourceAccess } from "./modules/m1-reservation/resources/access";
import AccessAdministration from "./modules/m1-reservation/resources/AccessAdministration.vue";
import LocalAdministration from "./modules/m1-reservation/operations/LocalAdministration.vue";
import RepairWorkspace from "./modules/m3-repair/RepairWorkspace.vue";
import { createM3TicketAccess } from "./modules/m3-repair/ticket-access";
import { createPrototypeResourceGateway } from "./modules/m1-reservation/resources/prototype";
import { createUnconfiguredResourceGateway } from "./modules/m1-reservation/resources/gateway";
import {
  createPrototypeGateway,
  createUnconfiguredGateway,
} from "./modules/m2-approval/gateways";

const cSession = createCSession();
const localSystem = import.meta.env.VITE_CAMPUS_LOCAL_SYSTEM === "1";
const cGateway = createCGateway(cSession, { localMaintenance: localSystem });
const getSession = () => {
  const session = cSession.state.value;
  return session && {
    subjectId: session.identity.subject_id,
    accessToken: session.accessToken,
    permissions: session.identity.permissions,
    dataScopes: {
      allRooms: session.identity.data_scopes.all_rooms,
      roomIds: session.identity.data_scopes.room_ids,
    },
  };
};
const getAccessToken = () => getSession()?.accessToken ?? null;
const request: typeof fetch = async (input, init) => {
  const token = new Headers(init?.headers).get("Authorization")?.slice(7);
  const response = await fetch(input, init);
  if (response.status === 401 && token) cSession.invalidate(token);
  return response;
};
const businessTimeZone = "Asia/Shanghai";
const liveSearch = createHttpSeatSearchGateway({ businessTimeZone, getAccessToken, request });
const bookingSession = createBookingSession(createHttpBookingGateway({ getSession, request }));
const recordsGateway = createHttpRecordsGateway({ getSession, request });
const checkinSession = createCheckinSession(recordsGateway);
const operationsGateway = createHttpOperationsGateway({ getSession, request, businessTimeZone });
const resourceAccess = createAuthenticatedResourceAccess({
  getSession, request,
  permissions: { read: "resources.read", manage: "resources.manage", createRooms: "resources.create" },
});
const repairAccess = createM3TicketAccess({
  getSession: () => {
    const session = getSession();
    return session && { ...session, canCreate: session.permissions.includes("m3.create"),
      canReadOwn: session.permissions.includes("m3.read_own") };
  },
  onUnauthorized: (_subject, token) => cSession.invalidate(token),
});
const warnPending = (event: BeforeUnloadEvent) => {
  if (cGateway.hasAnyPending() || bookingSession.pending || checkinSession.pending || resourceAccess.session.pending || repairAccess.hasUnresolvedReports()) {
    event.preventDefault();
    event.returnValue = "";
  }
};
const screen = ref(window.location.hash);
const updateScreen = () => {
  screen.value = window.location.hash;
};
const isM2 = computed(() => ["#m2", "#m2-prototype"].includes(screen.value));
const access = computed(() => campusAccess(getSession()?.permissions ?? []));
const studentEntry = computed(() => ["#student", "#seat-search"].includes(screen.value));
const loginAudience = computed(() => {
  if (!localSystem) return undefined;
  if (studentEntry.value) return "student";
  if (["#admin", "#resources", "#admin-repairs", "#repairs", "#m2", "#seat-operations"].includes(screen.value))
    return "admin";
  return undefined;
});
const authenticated = computed(() => screen.value === "#m2" || loginAudience.value !== undefined);
const allowScreen = computed(() => {
  if (!localSystem) return true;
  if (studentEntry.value) return access.value.student;
  switch (screen.value) {
    case "#admin": return access.value.admin;
    case "#resources": return access.value.resources;
    case "#admin-repairs":
    case "#repairs": return access.value.repairs;
    case "#seat-operations": return access.value.operations;
    case "#m2": return access.value.apply || access.value.review;
    default: return false;
  }
});
const isSeatSearch = computed(() =>
  ["#seat-search", "#seat-search-prototype"].includes(screen.value),
);
const seatSearchGateway = computed(() =>
  screen.value === "#seat-search-prototype"
    ? createPrototypeSeatSearchGateway()
    : createUnconfiguredSeatSearchGateway(),
);
const isResources = computed(() =>
  ["#resources", "#resources-prototype"].includes(screen.value),
);
const resourceGateway = computed(() =>
  screen.value === "#resources-prototype"
    ? createPrototypeResourceGateway()
    : createUnconfiguredResourceGateway(),
);
const gateway = computed(() =>
  screen.value === "#m2-prototype"
    ? createPrototypeGateway()
    : createUnconfiguredGateway(),
);
onMounted(() => {
  window.addEventListener("hashchange", updateScreen);
  window.addEventListener("beforeunload", warnPending);
});
onUnmounted(() => {
  window.removeEventListener("hashchange", updateScreen);
  window.removeEventListener("beforeunload", warnPending);
});
</script>

<template>
  <M2SessionWorkspace
    v-if="authenticated"
    :session="cSession"
    :platform-login="localSystem"
    :login-audience="loginAudience"
    :gateway="cGateway"
  >
    <template v-if="localSystem" #navigation>
      <nav class="campus-navigation" aria-label="模块导航">
        <a href="#">身份选择</a>
        <a v-if="access.student" href="#student">座位预约</a>
        <a v-if="access.admin" href="#admin">管理员工作台</a>
        <a v-if="access.resources" href="#resources">资源管理</a>
        <a v-if="access.repairs" href="#admin-repairs">维修管理</a>
        <a v-if="access.apply || access.review" href="#m2">{{ access.review ? "整室审批" : "整室申请" }}</a>
      </nav>
    </template>
    <template #default="{ identity }">
      <main v-if="!allowScreen" class="campus-access-message">
        <h1>当前账号无权进入此工作台</h1>
        <p>可以返回身份选择，或退出后使用对应账号登录。</p>
        <a v-if="access.student" href="#student">进入学生端</a>
        <a v-else-if="access.admin" href="#admin">进入管理员工作台</a>
        <a v-else href="#">返回身份选择</a>
      </main>
      <CampusAdministrationHome v-else-if="screen === '#admin'" :access="access" />
      <SeatSearchWorkspace v-else-if="studentEntry || screen === '#seat-operations'"
        :key="`${identity.subject_id}:${screen === '#seat-operations' ? 'operations' : 'student'}`"
        :gateway="liveSearch" :booking-session="bookingSession" :records-gateway="recordsGateway"
        :checkin-session="checkinSession" :operations-gateway="operationsGateway"
        :operations-only="screen === '#seat-operations'"
        :show-operations="access.operations"
        :show-resource-link="access.resources">
        <template #administration>
          <LocalAdministration :permissions="identity.permissions" :get-token="getAccessToken" :request="request" />
        </template>
      </SeatSearchWorkspace>
      <template v-else-if="screen === '#resources'">
        <ResourceWorkspace :key="identity.subject_id"
          :gateway="resourceAccess.gateway" :resource-session="resourceAccess.session"
          :standard-room-names="localSystem" />
        <AccessAdministration v-if="identity.permissions.includes('auth.manage')"
          :key="identity.subject_id" :get-token="getAccessToken" :request="request" />
      </template>
      <RepairWorkspace v-else-if="screen === '#repairs' || screen === '#admin-repairs'" :key="identity.subject_id"
        :access="repairAccess" :permissions="identity.permissions" :get-token="getAccessToken" :request="request" />
      <M2Workspace v-else :key="identity.subject_id" :gateway="cGateway" />
    </template>
  </M2SessionWorkspace>
  <M2Workspace v-else-if="isM2" :key="screen" :gateway="gateway" />
  <SeatSearchWorkspace
    v-else-if="isSeatSearch"
    :key="screen"
    :gateway="seatSearchGateway"
  />
  <ResourceWorkspace
    v-else-if="isResources"
    :key="screen"
    :gateway="resourceGateway"
  />
  <CampusHome v-else-if="localSystem" />
  <EngineeringHome v-else />
</template>

<style scoped>
.campus-navigation a,
.campus-access-message a { color: #234b39; }
.campus-access-message { max-width: 45rem; margin: 2rem auto; padding: 1.25rem; }
</style>
