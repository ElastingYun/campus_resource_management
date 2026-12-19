<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import type { createM3TicketAccess } from "./ticket-access";

const props = defineProps<{
  access: ReturnType<typeof createM3TicketAccess>;
  permissions: readonly string[];
  getToken: () => string | null;
  request: typeof fetch;
}>();
interface Option { id: string; code?: string; name?: string; username?: string; }
interface Ticket {
  id: string; room_id: string; description: string; status: string; version: number;
  created_at: string; allowed_actions: string[]; release_state: string | null; down_pending: boolean;
  work_note: string | null; review_note: string | null; rating: number | null;
  escalation: { stage: string; occurred_at: string } | null;
}
interface TicketDetail extends Ticket { room_name: string | null; }
const base = "/api/v1/m3/workflow/tickets";
const statuses: Record<string, string> = {
  REPORTED: "已上报", ASSIGNED: "已派单", REPAIRING: "维修中",
  AWAITING_ACCEPTANCE: "待验收", ACCEPTED: "验收通过", CANCELLED: "已取消",
};
const actions: Record<string, string> = {
  assign: "派单", transfer: "转派", start: "确认下架并开工", complete: "提交完工",
  accept: "验收通过", return: "退回维修", cancel: "取消报修", rate: "提交评价", "retry-release": "重新确认恢复",
};
const rooms = ref<Option[]>([]), technicians = ref<Option[]>([]), tickets = ref<Ticket[]>([]);
const selected = ref<Ticket>(), offset = ref(0), roomId = ref(""), description = ref("");
const selectedRoomName = ref<string | null>();
let selection = 0;
const note = ref(""), assignee = ref(""), rating = ref(5), roomQuery = ref("");
const loading = ref(false), busy = ref(false), error = ref(""), roomError = ref("");
const pendingReport = ref(false);
const canReport = computed(() => props.permissions.includes("m3.create"));
const needsAssignee = computed(() => selected.value?.allowed_actions.some((item) => ["assign", "transfer"].includes(item)));
const pending = ref<{ path: string; body: object; key: string }>();
const controller = new AbortController();
onUnmounted(() => controller.abort());

async function read<T>(path: string, payload?: { body: object; key: string }): Promise<T> {
  const token = props.getToken();
  if (!token) throw new Error("请先登录。");
  const response = await props.request(path, {
    signal: controller.signal, cache: "no-store",
    method: payload ? "POST" : "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      ...(payload ? { "Content-Type": "application/json", "Operation-Id": payload.key } : {}),
    },
    body: payload ? JSON.stringify(payload.body) : undefined,
  });
  if (token !== props.getToken()) throw new Error("会话已变化。");
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    if (payload && response.status < 500) pending.value = undefined;
    throw new Error(problem.detail?.message ?? problem.error?.message ?? "请求未成功，请重试。");
  }
  return response.json();
}

async function selectTicket(ticket: Ticket) {
  if (pending.value && selected.value?.id !== ticket.id) return;
  const current = ++selection;
  selected.value = ticket;
  selectedRoomName.value = undefined;
  technicians.value = [];
  note.value = "";
  assignee.value = "";
  const detail = read<TicketDetail>(`${base}/${ticket.id}`).then(
    (item) => { if (selection === current) selectedRoomName.value = item.room_name ?? null; },
    () => { if (selection === current) selectedRoomName.value = null; },
  );
  if (ticket.allowed_actions.some((action) => ["assign", "transfer"].includes(action))) {
    try {
      const list = await read<Option[]>(`${base}/${ticket.id}/technicians`);
      if (selection === current) technicians.value = list;
    } catch (cause) { if (selection === current) error.value = (cause as Error).message; }
  }
  await detail;
}
async function load(id = selected.value?.id) {
  if (pending.value) return;
  loading.value = true;
  try {
    const result = await read<{ items: Ticket[] }>(`${base}?offset=${offset.value}`);
    tickets.value = result.items;
    const item = result.items.find((ticket) => ticket.id === id) ?? result.items[0];
    if (item) await selectTicket(item);
    else selected.value = undefined;
  } catch (cause) { error.value = (cause as Error).message; }
  finally { loading.value = false; }
}
async function searchRooms() {
  roomError.value = "";
  try {
    rooms.value = (await read<{ items: Option[] }>(`/api/v1/resources/repair-room-options?q=${encodeURIComponent(roomQuery.value)}&limit=100`)).items;
    if (!rooms.value.some((room) => room.id === roomId.value)) roomId.value = "";
  } catch (cause) { roomError.value = (cause as Error).message; }
}
async function report(recover = false) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const ticket = recover ? await props.access.recover() : await props.access.submit({ roomId: roomId.value, description: description.value });
    description.value = "";
    offset.value = 0;
    await load(ticket.id);
  } catch (cause) { error.value = (cause as Error).message; }
  finally { busy.value = false; pendingReport.value = !!props.access.getPending(); }
}
async function act(action?: string) {
  const ticket = selected.value;
  if (!ticket || busy.value) return;
  if (action && !pending.value) {
    const endpoint = action === "assign" ? `/api/v1/m3/tickets/${ticket.id}/assign`
      : action === "start" ? `/api/v1/m3/tickets/${ticket.id}/work-starts` : `${base}/${ticket.id}/${action}`;
    const body = action === "assign" ? { expected_version: ticket.version, assignee_id: assignee.value }
      : action === "start" ? { expected_version: ticket.version }
      : { expected_version: ticket.version, note: note.value, rating: action === "rate" ? rating.value : undefined,
          assignee_id: action === "transfer" ? assignee.value : undefined };
    pending.value = { path: endpoint, body, key: crypto.randomUUID() };
  }
  const operation = pending.value;
  if (!operation) return;
  error.value = "";
  busy.value = true;
  try {
    await read(operation.path, operation);
    pending.value = undefined;
    await load(ticket.id);
  } catch (cause) { error.value = (cause as Error).message; }
  finally { busy.value = false; }
}
onMounted(() => {
  pendingReport.value = !!props.access.getPending();
  void load();
  if (canReport.value) void searchRooms();
});
</script>

<template>
  <main class="repair">
    <a href="#">← 平台首页</a>
    <h1>物业报修</h1>
    <p v-if="error" role="alert">{{ error }}</p>
    <form v-if="canReport" @submit.prevent="report()" class="repair-panel">
      <h2>上报故障</h2>
      <div class="repair-actions">
        <label>搜索教室 <input v-model="roomQuery" /></label>
        <button type="button" @click="searchRooms">查询教室</button>
      </div>
      <p v-if="roomError" role="alert">{{ roomError }}</p>
      <label>选择教室 <select v-model="roomId" required :disabled="pendingReport">
        <option value="">请选择</option><option v-for="room in rooms" :key="room.id" :value="room.id">{{ room.name }}</option>
      </select></label>
      <label>故障描述 <input v-model="description" maxlength="2000" required :disabled="pendingReport" /></label>
      <button type="submit" :disabled="busy || pendingReport">提交报修</button>
      <button v-if="pendingReport" type="button" :disabled="busy" @click="report(true)">恢复上次报修</button>
    </form>
    <section class="repair-panel" aria-label="工单列表">
      <h2>可访问的工单</h2><button :disabled="loading || busy || !!pending" @click="load()">刷新工单</button>
      <p v-if="loading" role="status">正在读取工单…</p>
      <p v-else-if="tickets.length === 0">暂无工单。</p>
      <ul><li v-for="item in tickets" :key="item.id">
        <button :aria-pressed="selected?.id === item.id" :disabled="busy || !!pending" @click="selectTicket(item)">
          {{ statuses[item.status] ?? item.status }} · {{ item.description }}
        </button>
      </li></ul>
      <button v-if="offset" :disabled="loading || busy || !!pending" @click="offset -= 50; load()">上一页</button>
      <button v-if="tickets.length === 50" :disabled="loading || busy || !!pending" @click="offset += 50; load()">下一页</button>
    </section>
    <section v-if="selected" class="repair-panel" aria-label="工单详情">
      <h2>工单详情</h2>
      <dl class="ticket-details">
        <div><dt>工单编号：</dt><dd>{{ selected.id }}</dd></div>
        <div><dt>自习室名称：</dt><dd>{{ selectedRoomName ?? (selectedRoomName === undefined ? "正在读取…" : "暂无法读取") }}</dd></div>
        <div><dt>状态：</dt><dd>{{ statuses[selected.status] ?? selected.status }}</dd></div>
        <div><dt>故障描述：</dt><dd>{{ selected.description }}</dd></div>
        <div v-if="selected.escalation">
          <dt>超时升级：</dt>
          <dd><span role="status">{{ statuses[selected.escalation.stage] }} · {{ new Date(selected.escalation.occurred_at).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" }) }}</span></dd>
        </div>
        <div v-if="selected.work_note"><dt>完工说明：</dt><dd>{{ selected.work_note }}</dd></div>
        <div v-if="selected.review_note"><dt>验收意见：</dt><dd>{{ selected.review_note }}</dd></div>
        <div v-if="selected.rating"><dt>评价：</dt><dd>{{ selected.rating }} 星</dd></div>
      </dl>
      <p v-if="selected.down_pending" role="status">整室下架待确认</p>
      <p v-if="selected.release_state === 'PENDING'" role="status">验收通过，恢复待确认</p>
      <p v-if="selected.release_state === 'ATTENTION'" role="status">释放待人工核查</p>
      <p v-if="selected.release_state === 'RELEASED'">本工单的维修限制已解除</p>
      <label v-if="needsAssignee">维修人员 <select v-model="assignee">
        <option value="">请选择</option><option v-for="item in technicians" :key="item.id" :value="item.id">{{ item.username }}</option>
      </select></label>
      <label v-if="selected.allowed_actions.some((item) => ['complete', 'accept', 'return', 'transfer', 'rate'].includes(item))">说明 <textarea v-model="note" maxlength="2000" /></label>
      <label v-if="selected.allowed_actions.includes('rate')">评分 <select v-model.number="rating"><option v-for="value in 5" :key="value" :value="value">{{ value }} 星</option></select></label>
      <div class="repair-actions">
        <button v-for="action in selected.allowed_actions" :key="action" :disabled="busy || !!pending || (['assign', 'transfer'].includes(action) && !assignee)" @click="act(action)">{{ actions[action] }}</button>
        <button v-if="pending" :disabled="busy" @click="act()">恢复本次操作</button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.repair { max-width: 62rem; margin: 1.5rem auto; padding: 1rem; }
.repair-panel { background: #fff; padding: 1rem 1.25rem; margin: 1rem 0; border: 1px solid #dce4e2; border-radius: .65rem; overflow-wrap: anywhere; }
.repair-panel h2 { margin-top: 0; }
.repair-panel label { display: grid; gap: .3rem; margin: .6rem 0; }
.repair-panel button, .repair-panel select, .repair-panel input, .repair-panel textarea { padding: .45rem .65rem; font: inherit; }
.repair-panel li { margin-block: .4rem; }
.ticket-details { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: .55rem .5rem; margin: 0; }
.ticket-details > div { display: contents; }
.ticket-details dt { font-weight: 600; }
.ticket-details dd { margin: 0; min-width: 0; white-space: pre-wrap; }
.repair-actions { display: flex; flex-wrap: wrap; align-items: end; gap: .45rem; }
</style>
