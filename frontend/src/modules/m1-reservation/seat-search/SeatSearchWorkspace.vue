<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from "vue";
import { roomCategory } from "../../../shared/departments";
import BookingPanel from "../booking/BookingPanel.vue";
import { createBookingFlow } from "../booking/flow";
import { createUnconfiguredBookingGateway } from "../booking/gateway";
import { createPrototypeBookingGateway } from "../booking/prototype";
import { BookingError, selectBooking } from "../booking/models";
import type { BookingGateway } from "../booking/models";
import type { BookingSession } from "../booking/session";
import type { ReservationReceipt } from "../booking/models";
import MyReservations from "../records/MyReservations.vue";
import { createCheckinSession } from "../records/checkin";
import type { CheckinSession } from "../records/checkin";
import { createPrototypeRecordsGateway } from "../records/prototype";
import { createUnconfiguredRecordsGateway } from "../records/gateway";
import type { RecordsGateway } from "../records/models";
import OperationsWorkspace from "../operations/OperationsWorkspace.vue";
import type { OperationsGateway } from "../operations/models";
import { createPrototypeOperationsGateway } from "../operations/prototype";
import { createUnconfiguredOperationsGateway } from "../operations/gateway";
import {
  businessDate,
  outletLabels,
  reasonLabel,
  SearchError,
  validQuery,
} from "./models";
import type {
  SearchResult,
  SearchRoom,
  SearchSettings,
  SearchSeat,
  SeatQuery,
  SeatSearchGateway,
} from "./models";

const props = withDefaults(defineProps<{
  gateway: SeatSearchGateway;
  bookingGateway?: BookingGateway;
  bookingSession?: BookingSession;
  recordsGateway?: RecordsGateway;
  checkinSession?: CheckinSession;
  operationsGateway?: OperationsGateway;
  operationsOnly?: boolean;
  showOperations?: boolean;
  showResourceLink?: boolean;
}>(), { showOperations: true, showResourceLink: true });
const emit = defineEmits<{ bookingPending: [pending: boolean] }>();
const demoReceipts = new Map<string, ReservationReceipt>();
const tab = ref(props.operationsOnly ? "operations" : "search");
const rebookTarget = ref<ReservationReceipt>();
const operationsGateway =
  props.operationsGateway?.mode === props.gateway.mode
    ? props.operationsGateway
    : !props.operationsGateway && props.gateway.mode === "prototype"
      ? createPrototypeOperationsGateway()
      : createUnconfiguredOperationsGateway();
const requestedBooking =
  props.bookingGateway ??
  (props.gateway.mode === "prototype"
    ? createPrototypeBookingGateway(demoReceipts)
    : createUnconfiguredBookingGateway());
const retainedSession =
  props.bookingSession?.mode === props.gateway.mode
    ? props.bookingSession
    : undefined;
const bookingGateway =
  !props.bookingSession &&
  requestedBooking.mode === "prototype" &&
  props.gateway.mode === "prototype"
    ? requestedBooking
    : createUnconfiguredBookingGateway();
const bookingMode = retainedSession?.mode ?? bookingGateway.mode;
const localBooking = createBookingFlow(bookingGateway);
const booking = computed(() => retainedSession?.current ?? localBooking);
const recordsGateway =
  props.recordsGateway?.mode === props.gateway.mode
    ? props.recordsGateway
    : !props.bookingSession &&
        !props.bookingGateway &&
        !props.recordsGateway &&
        props.gateway.mode === "prototype"
      ? createPrototypeRecordsGateway(demoReceipts)
      : createUnconfiguredRecordsGateway();
const retainedCheckin =
  props.checkinSession?.mode === recordsGateway.mode
    ? props.checkinSession
    : undefined;
const checkinSession =
  retainedCheckin ??
  (recordsGateway.mode === "prototype"
    ? createCheckinSession(recordsGateway)
    : undefined);
const pending = computed(
  () =>
    (retainedSession?.pending ?? booking.value.pending) ||
    (checkinSession?.pending ?? false),
);
watch(
  () => pending.value,
  (pending) => emit("bookingPending", pending),
  { immediate: true, flush: "sync" },
);
const leavingWarning = ref(false);
const bookingLocation = ref<HTMLElement>();
const canBook = computed(
  () =>
    bookingMode !== "unconfigured" &&
    (!retainedSession || retainedSession.current !== null),
);
const canChoose = computed(() => canBook.value &&
  (!booking.value.active || booking.value.state.phase === "confirming"));
const settings = ref<SearchSettings>();
const loadingSettings = ref(false),
  searching = ref(false),
  error = ref("");
const result = ref<SearchResult>();
const rooms = ref<SearchRoom[]>();
const roomListUnavailable = ref(false);
const allRoomsLabel = computed(() => {
  if (rooms.value) return rooms.value.length ? "全部教室" : "暂无开放教室";
  return roomListUnavailable.value ? "教室列表暂不可用" : "正在加载教室…";
});
const query = reactive<SeatQuery>({
  date: props.gateway.businessTimeZone
    ? businessDate(
        new Date(Date.now() + 86400000),
        props.gateway.businessTimeZone,
      )
    : "",
  hour: 9,
  hours: 1,
  outlet: "",
  roomId: "",
  onlyAvailable: false,
});
let generation = 0,
  settingsGeneration = 0;
let refreshTimer: ReturnType<typeof setInterval> | undefined;
let searchController: AbortController | undefined,
  settingsController: AbortController | undefined,
  roomController: AbortController | undefined;
const disabled = computed(
  () =>
    props.gateway.mode === "unconfigured" ||
    !settings.value ||
    loadingSettings.value ||
    booking.value.active,
);
const availableCount = computed(
  () =>
    result.value?.seats.filter((seat) => seat.status === "available").length ??
    0,
);
function invalidate() {
  if (booking.value.active) return;
  generation++;
  searchController?.abort();
  searching.value = false;
  result.value = undefined;
  error.value = "";
}
function chooseSeat(seat: SearchSeat) {
  if (!result.value || !canChoose.value) return;
  try {
    const selection = selectBooking(seat, result.value);
    if (booking.value.active) booking.value.close();
    if (booking.value.open(selection)) void revealBooking();
    else
      error.value = "请先登录后预约。";
  } catch (cause) {
    error.value =
      cause instanceof BookingError ? cause.message : "请重新查询座位。";
  }
}
async function revealBooking() {
  tab.value = "search";
  await nextTick();
  const title = bookingLocation.value?.querySelector<HTMLElement>("#booking-title");
  title?.focus({ preventScroll: true });
  title?.scrollIntoView?.({ block: "start" });
}
function rebook(item: ReservationReceipt) {
  if (booking.value.active && !booking.value.close()) {
    void revealBooking();
    return;
  }
  rebookTarget.value = item;
  query.outlet = "";
  query.roomId = item.roomId;
  tab.value = "search";
  invalidate();
}
function discardStaleReceipt(id: string) {
  if (booking.value.visibleReceipt?.id === id && booking.value.close())
    invalidate();
}
watch(
  () => checkinSession?.current?.cancellation.state.result,
  (result) => {
    if (result) discardStaleReceipt(result.id);
  },
  { immediate: true },
);
function beforeUnload(event: BeforeUnloadEvent) {
  if (pending.value) {
    event.preventDefault();
    event.returnValue = "";
  }
}
function guardNavigation(event: MouseEvent) {
  if (
    pending.value &&
    event.target instanceof Element &&
    event.target.closest("a[href]") &&
    !(
      (!booking.value.pending || retainedSession) &&
      (!checkinSession?.pending || retainedCheckin) &&
      event.target.closest("a[href]")!.getAttribute("href")?.startsWith("#")
    )
  ) {
    event.preventDefault();
    leavingWarning.value = true;
  }
}
function closeBooking() {
  leavingWarning.value = false;
  if (result.value && props.gateway.mode === "live") void search();
  else invalidate();
}
function message(cause: unknown) {
  return cause instanceof SearchError
    ? cause.message
    : "查询服务暂时不可用，请稍后重试。";
}
async function loadSettings() {
  invalidate();
  settings.value = undefined;
  const current = ++settingsGeneration;
  settingsController?.abort();
  settingsController = new AbortController();
  loadingSettings.value = true;
  try {
    const loaded = await props.gateway.loadSettings(settingsController.signal);
    if (current !== settingsGeneration) return;
    settings.value = loaded;
    query.hours = Math.min(query.hours || 1, loaded.maxHours);
  } catch (cause) {
    if (current === settingsGeneration) error.value = message(cause);
  } finally {
    if (current === settingsGeneration) loadingSettings.value = false;
  }
}
function roomLabel(room: SearchRoom) {
  return [room.name, roomCategory(room.scope, room.department)]
    .filter(Boolean).join(" · ");
}
async function loadRooms() {
  if (roomController) return;
  const controller = new AbortController();
  roomController = controller;
  try {
    const loaded = await props.gateway.loadRooms(controller.signal);
    if (roomController !== controller) return;
    rooms.value = loaded;
    roomListUnavailable.value = false;
    if (query.roomId && !rebookTarget.value && !loaded.some((room) => room.id === query.roomId)) {
      query.roomId = "";
      invalidate();
    }
  } catch {
    if (roomController === controller && rooms.value === undefined) roomListUnavailable.value = true;
  } finally {
    if (roomController === controller) roomController = undefined;
  }
}
function clearRebook() {
  if (rebookTarget.value && !rooms.value?.some((room) => room.id === query.roomId)) {
    query.roomId = "";
    invalidate();
  }
  rebookTarget.value = undefined;
}
async function search(refresh = false) {
  if (disabled.value || searching.value || (refresh && (!result.value || searchController))) return;
  if (!refresh) invalidate();
  if (!validQuery(query, settings.value!)) {
    error.value = `请填写有效日期、0–23 点的整点和 1–${settings.value!.maxHours} 小时的时长。`;
    return;
  }
  const current = generation;
  const controller = new AbortController();
  searchController = controller;
  if (!refresh) searching.value = true;
  try {
    const loaded = await props.gateway.search(
      { ...query },
      controller.signal,
    );
    if (current !== generation || (refresh && booking.value.active)) return;
    result.value = loaded;
    if (rebookTarget.value) {
      const original = loaded.seats.find((seat) => seat.id === rebookTarget.value?.seatId);
      if (original?.status === "available") {
        rebookTarget.value = undefined;
        chooseSeat(original);
      }
    }
  } catch (cause) {
    if (current === generation && (!refresh || !booking.value.active)) {
      result.value = undefined;
      error.value = message(cause);
    }
  } finally {
    if (current === generation) searching.value = false;
    if (searchController === controller) searchController = undefined;
  }
}
function refreshWorkspace() {
  if (document.visibilityState === "visible" && tab.value === "search") {
    void loadRooms();
    void search(true);
  }
}
function formatTime(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: props.gateway.businessTimeZone!,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZoneName: "shortOffset",
  }).format(new Date(value));
}
watch(
  () => retainedSession?.currentActorId,
  (actor) => {
    generation++;
    settingsGeneration++;
    searchController?.abort();
    settingsController?.abort();
    roomController?.abort();
    roomController = undefined;
    searching.value = false;
    loadingSettings.value = false;
    result.value = undefined;
    rooms.value = undefined;
    query.roomId = "";
    rebookTarget.value = undefined;
    settings.value = undefined;
    error.value = "";
    roomListUnavailable.value = false;
    if (actor && !props.operationsOnly) {
      void loadSettings();
      void loadRooms();
    }
  },
  { flush: "sync" },
);
onMounted(() => {
  window.addEventListener("beforeunload", beforeUnload);
  if (props.gateway.mode === "live" && !props.operationsOnly) {
    window.addEventListener("focus", refreshWorkspace);
    document.addEventListener("visibilitychange", refreshWorkspace);
    refreshTimer = setInterval(refreshWorkspace, 5_000);
    if (booking.value.active) void revealBooking();
  }
  if (!props.operationsOnly && props.gateway.mode !== "unconfigured") {
    void loadSettings();
    void loadRooms();
  }
});
onUnmounted(() => {
  window.removeEventListener("beforeunload", beforeUnload);
  window.removeEventListener("focus", refreshWorkspace);
  document.removeEventListener("visibilitychange", refreshWorkspace);
  clearInterval(refreshTimer);
  // The application-owned session, including requests in flight, survives route destruction.
  localBooking.dispose();
  generation++;
  settingsGeneration++;
  searchController?.abort();
  settingsController?.abort();
  roomController?.abort();
  roomController = undefined;
});
</script>

<template>
  <main class="seat-search" @click.capture="guardNavigation">
    <header class="search-heading">
      <div>
        <a :href="operationsOnly ? '#admin' : '#'">{{ operationsOnly ? "← 管理员工作台" : "← 返回首页" }}</a>
        <p class="eyebrow">M1 · 自习座位</p>
        <h1>{{ operationsOnly ? "预约运营" : "找一个适合学习的位置" }}</h1>
        <p v-if="!operationsOnly">选好时间，查看座位及当前不可用原因。</p>
      </div>
      <a v-if="showResourceLink" class="manage-link" href="#resources">资源管理 →</a>
    </header>
    <aside
      v-if="gateway.mode === 'prototype'"
      class="search-banner"
      role="note"
    >
      <strong>合成数据演示</strong> ·
      座位状态为固定示例，不随时段计算；预约仅记录在页面内存，不修改真实数据。
    </aside>
    <aside
      v-else-if="gateway.mode === 'unconfigured'"
      class="search-banner"
      role="status"
    >
      <strong>座位查询尚未接入</strong> · 服务配置完成后开放查询。<a
        href="#seat-search-prototype"
        >查看合成演示</a
      >
    </aside>
    <nav v-if="!operationsOnly" class="workspace-tabs" aria-label="自习座位功能">
      <button :aria-pressed="tab === 'search'" @click="tab = 'search'">
        座位查询
      </button>
      <button :aria-pressed="tab === 'records'" @click="tab = 'records'">
        我的预约与签到
      </button>
      <button v-if="showOperations" :aria-pressed="tab === 'operations'" @click="tab = 'operations'">
        运营与教室终端
      </button>
    </nav>
    <MyReservations
      v-if="tab === 'records'"
      :gateway="recordsGateway"
      :checkin-session="checkinSession"
      :business-time-zone="gateway.businessTimeZone ?? undefined"
      @rebook="rebook"
      @reservation-changed="discardStaleReceipt"
    />
    <OperationsWorkspace
      v-if="tab === 'operations'"
      :gateway="operationsGateway"
      :business-time-zone="gateway.businessTimeZone ?? undefined"
    />
    <slot v-if="tab === 'operations'" name="administration" />
    <div v-if="!operationsOnly" v-show="tab === 'search'">
      <p v-if="rebookTarget" role="status">
        已选历史座位 {{ rebookTarget.roomName }} / {{ rebookTarget.seatCode }}。请选择新时段并查询。
        <button @click="clearRebook">清除预选</button>
      </p>
      <form
        class="search-form"
        novalidate
        @submit.prevent="search()"
        @input="invalidate"
        @change="invalidate"
      >
        <div class="form-heading">
          <h2>查询条件</h2>
          <span v-if="gateway.businessTimeZone"
            >业务时区：{{ gateway.businessTimeZone }}</span
          >
        </div>
        <fieldset :disabled="disabled">
          <div class="search-fields">
            <label for="search-date"
              >日期<input
                id="search-date"
                v-model="query.date"
                type="date"
                required
            /></label>
            <label for="search-hour"
              >开始整点<select id="search-hour" v-model.number="query.hour">
                <option v-for="hour in 24" :key="hour" :value="hour - 1">
                  {{ String(hour - 1).padStart(2, "0") }}:00
                </option>
              </select></label
            >
            <label for="search-hours"
              >时长（小时）<input
                id="search-hours"
                v-model.number="query.hours"
                type="number"
                min="1"
                :max="settings?.maxHours"
                step="1"
                required
            /></label>
            <label for="search-outlet"
              >插座<select id="search-outlet" v-model="query.outlet">
                <option value="">不限插座</option>
                <option
                  v-for="(label, value) in outletLabels"
                  :key="value"
                  :value="value"
                >
                  {{ label }}
                </option>
              </select></label
            >
            <label for="search-room"
              >教室<select id="search-room" v-model="query.roomId" :disabled="!rooms?.length"
                :aria-busy="rooms === undefined && !roomListUnavailable">
                <option value="">{{ allRoomsLabel }}</option>
                <option v-for="room in rooms" :key="room.id" :value="room.id">
                  {{ roomLabel(room) }}
                </option>
                <option v-if="rebookTarget && !rooms?.some((room) => room.id === rebookTarget?.roomId)"
                  :value="rebookTarget.roomId">{{ rebookTarget.roomName }}</option>
              </select></label
            >
          </div>
          <div class="search-actions">
            <label class="checkbox"
              ><input
                v-model="query.onlyAvailable"
                type="checkbox"
              />仅看可用座位</label
            ><button type="submit" :disabled="disabled || searching">
              {{ searching ? "查询中…" : "查询座位" }}
            </button>
          </div>
        </fieldset>
        <p v-if="settings" class="search-hint">
          {{
            gateway.mode === "prototype" ? "演示规则" : "服务当前规则"
          }}：单次最多 {{ settings.maxHours }} 小时，可预约
          {{ settings.bookingHorizonDays }}
          天内时段。日期、开放时间及准入由服务端最终校验。
        </p>
      </form>
      <div v-if="gateway.businessTimeZone" ref="bookingLocation">
        <BookingPanel
          :flow="booking"
          :time-zone="gateway.businessTimeZone"
          :prototype="bookingMode === 'prototype'"
          :retained="!!retainedSession"
          @closed="closeBooking"
        />
      </div>
      <p
        v-if="leavingWarning && booking.pending"
        class="search-error"
        role="alert"
      >
        请先核对原预约结果，再离开当前页面。
      </p>
      <div v-if="loadingSettings" class="search-state" role="status">
        正在读取预约规则…
      </div>
      <div v-if="error" class="search-error" role="alert">
        <p>{{ error }}</p>
        <button
          v-if="!settings && gateway.mode !== 'unconfigured'"
          :disabled="loadingSettings"
          @click="loadSettings"
        >
          重新读取规则
        </button>
      </div>
      <div v-if="searching" class="search-state" role="status">
        正在查询座位… <button @click="invalidate">取消查询</button>
      </div>
      <section
        v-else-if="result"
        class="search-results"
        aria-labelledby="search-result-title"
      >
        <div class="result-heading">
          <div>
            <h2 id="search-result-title">
              {{ result.seats.length }} 个座位 · {{ availableCount }} 个可用
            </h2>
            <p>
              {{ formatTime(result.startAt) }} →
              {{ formatTime(result.endAt) }} · {{ result.hours }} 小时
            </p>
          </div>
          <button v-if="booking.active" class="secondary" @click="revealBooking">
            查看当前预约操作
          </button>
          <span v-else>{{
            canBook
              ? bookingMode === "prototype"
                ? "合成预约演示"
                : "选择可用座位继续预约"
              : "仅查询 · 预约提交待接入"
          }}</span>
        </div>
        <p v-if="result.seats.length === 0" class="search-state" role="status">
          没有符合条件的座位，请调整时间、教室或插座条件。
        </p>
        <div v-else class="seat-cards">
          <article
            v-for="seat in result.seats"
            :key="seat.id"
            class="seat-card"
            :data-status="seat.status"
          >
            <div class="seat-card-top">
              <span>{{ seat.roomName }}</span
              ><strong class="seat-status">{{
                seat.status === "available"
                  ? "可用"
                  : seat.status === "unavailable"
                    ? "不可用"
                    : "状态未知"
              }}</strong>
            </div>
            <h3>{{ seat.code }} <small>号座位</small></h3>
            <p v-if="seat.roomScope" class="outlet">{{ roomCategory(seat.roomScope, seat.roomDepartment) }}</p>
            <p class="outlet">{{ outletLabels[seat.outlet] }}</p>
            <ul v-if="seat.reasons.length">
              <li v-for="reason in seat.reasons" :key="reason">
                {{ reasonLabel(reason) }}
              </li>
            </ul>
            <p v-if="seat.status === 'unknown'" class="unknown-note">
              可用性未确认，不能据此预约。
            </p>
            <button
              :disabled="
                seat.status !== 'available' || !canChoose
              "
              :aria-label="`预约 ${seat.roomName} ${seat.code} 号座位`"
              @click="chooseSeat(seat)"
            >
              {{ booking.state.phase === "confirming" ? "改选此座位" : "选择此座位" }}
            </button>
          </article>
        </div>
      </section>
      <div
        v-else-if="
          !searching &&
          !loadingSettings &&
          !error &&
          gateway.mode !== 'unconfigured'
        "
        class="search-state"
      >
        选择条件后点击“查询座位”。
      </div>
    </div>
  </main>
</template>

<style scoped>
.seat-search {
  max-width: 1160px;
  margin: 0 auto;
  padding: 36px 24px 64px;
}
.workspace-tabs {
  display: flex;
  gap: 12px;
  margin: 24px 0;
  flex-wrap: wrap;
}
.workspace-tabs button[aria-pressed="false"] {
  color: #245b42;
  background: white;
}
.search-heading,
.form-heading,
.search-actions,
.result-heading,
.seat-card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}
.search-heading {
  align-items: flex-start;
  margin-bottom: 26px;
}
.search-heading h1 {
  margin: 12px 0;
  font-size: clamp(26px, 4vw, 38px);
}
.search-heading p,
.result-heading p {
  color: #526661;
}
.manage-link {
  margin-top: 36px;
  white-space: nowrap;
}
.search-banner {
  background: #fff3d6;
  border: 1px solid #e5cb8a;
  border-radius: 12px;
  padding: 14px 18px;
  margin-bottom: 22px;
  color: #634c19;
}
.search-form {
  background: white;
  border: 1px solid #d9e2dc;
  border-radius: 18px;
  padding: 24px;
}
.form-heading h2,
.result-heading h2 {
  margin: 0 0 12px;
  font-size: 20px;
}
.form-heading span,
.result-heading span {
  font-size: 13px;
  color: #526661;
}
fieldset {
  border: 0;
  padding: 0;
  margin: 12px 0;
  min-width: 0;
}
.search-fields {
  display: grid;
  grid-template-columns: 1.3fr 1fr 1fr 1.2fr 1.8fr;
  gap: 14px;
}
.search-fields label {
  display: grid;
  gap: 8px;
  color: #3a524a;
  font-size: 14px;
}
.search-fields input,
.search-fields select {
  width: 100%;
  min-width: 0;
  border: 1px solid #bccdc3;
  border-radius: 8px;
  padding: 10px 8px;
  background: #fff;
  color: #173d30;
  font: inherit;
}
.search-actions {
  margin-top: 20px;
}
.checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
}
.checkbox input {
  width: 17px;
  height: 17px;
  accent-color: #245b42;
}
button {
  border: 1px solid #245b42;
  border-radius: 8px;
  background: #245b42;
  color: #fff;
  padding: 10px 18px;
  cursor: pointer;
  font: inherit;
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.search-hint {
  font-size: 13px;
  color: #65766b;
  line-height: 1.7;
  margin: 8px 0 0;
}
.search-error {
  background: #fff0ed;
  color: #8b3025;
  border-radius: 12px;
  padding: 16px 20px;
  margin-top: 20px;
}
.search-state {
  padding: 32px 12px;
  color: #526661;
  text-align: center;
}
.search-results {
  margin-top: 30px;
}
.result-heading {
  align-items: flex-start;
  margin-bottom: 20px;
}
.result-heading p {
  font-size: 14px;
  line-height: 1.6;
  margin: 0;
}
.seat-cards {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 18px;
}
.seat-card {
  background: white;
  border: 1px solid #d9e2dc;
  border-radius: 14px;
  padding: 20px;
  border-top: 4px solid #8e9b94;
}
.seat-card[data-status="available"] {
  border-top-color: #3b8758;
}
.seat-card[data-status="unavailable"] {
  border-top-color: #b08243;
}
.seat-card-top {
  font-size: 13px;
  color: #526661;
}
.seat-status {
  border-radius: 20px;
  background: #eef1ee;
  padding: 5px 10px;
}
[data-status="available"] .seat-status {
  background: #e2f2e5;
  color: #286039;
}
[data-status="unavailable"] .seat-status {
  background: #fbefdc;
  color: #856023;
}
.seat-card h3 {
  font-size: 28px;
  margin: 22px 0 12px;
}
.seat-card h3 small {
  font-size: 14px;
  font-weight: 400;
  color: #65766b;
}
.seat-card p {
  font-size: 14px;
  color: #526661;
}
.seat-card .outlet {
  display: inline-block;
  background: #f3f5ef;
  padding: 5px 9px;
  border-radius: 5px;
}
.seat-card ul {
  padding-left: 20px;
  font-size: 13px;
  color: #785324;
  line-height: 1.9;
}
.unknown-note {
  border-top: 1px solid #e3e8e2;
  padding-top: 12px;
}
@media (max-width: 900px) {
  .search-fields {
    grid-template-columns: repeat(2, 1fr);
  }
  .seat-cards {
    grid-template-columns: repeat(2, 1fr);
  }
}
@media (max-width: 560px) {
  .seat-search {
    padding: 22px 16px;
  }
  .search-heading,
  .form-heading,
  .result-heading {
    flex-direction: column;
    gap: 8px;
  }
  .manage-link {
    margin-top: 0;
  }
  .search-form {
    padding: 18px;
  }
  .search-fields,
  .seat-cards {
    grid-template-columns: 1fr;
  }
}
</style>
