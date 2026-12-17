<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";

const props = defineProps<{
  permissions: string[];
  getToken: () => string | null;
  request: typeof fetch;
}>();
const fields = [
  { key: "max_hours", label: "单次最长小时数", min: 1, max: 12 },
  { key: "booking_horizon_days", label: "可提前预约天数", min: 1, max: 60 },
  { key: "remind_before_minutes", label: "开始前提醒分钟数", min: 1, max: 120 },
  { key: "late_remind_minutes", label: "开始后未签到提醒分钟数", min: 1, max: 60 },
  { key: "no_show_minutes", label: "开始后未签到取消分钟数", min: 1, max: 60 },
  { key: "checkin_open_before_minutes", label: "开始前允许签到分钟数", min: 0, max: 60 },
] as const;
const draft = reactive<Record<(typeof fields)[number]["key"], number>>({
  max_hours: 4,
  booking_horizon_days: 7,
  remind_before_minutes: 15,
  late_remind_minutes: 10,
  no_show_minutes: 15,
  checkin_open_before_minutes: 15,
});
const settingsReady = ref(false);
const violation = ref("");
const reason = ref("");
const busy = ref(false);
const message = ref("");
const settingsUrl = "/api/v1/m1/settings";

async function send(path: string, method: string, body?: object) {
  const token = props.getToken();
  if (!token) throw new Error("请先登录");
  const response = await props.request(path, {
    method,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error?.message ?? "操作失败，请核对权限和编号");
  return result;
}

async function change(kind: "read" | "settings" | "correction") {
  if (busy.value) return;
  busy.value = true;
  message.value = "";
  try {
    if (kind === "correction") {
      await send(`/api/v1/m1/ops/violations/${encodeURIComponent(violation.value)}/correction`,
        "POST", { reason: reason.value });
      message.value = "已记录更正";
      reason.value = "";
      return;
    }
    const settings = kind === "read"
      ? await send(settingsUrl, "GET")
      : await send(settingsUrl, "PUT", draft);
    for (const field of fields) {
      if (!Number.isInteger(settings[field.key])) throw new Error("暂时无法核对预约规则");
    }
    for (const field of fields) draft[field.key] = settings[field.key];
    settingsReady.value = true;
    if (kind === "settings") message.value = "预约规则已保存";
  } catch (error) {
    message.value = error instanceof Error ? error.message : "服务暂不可用";
  } finally {
    busy.value = false;
  }
}
onMounted(() => {
  if (props.permissions.includes("m1:settings:manage")) void change("read");
});
</script>

<template>
  <section v-if="permissions.includes('m1:settings:manage') || permissions.includes('m1:violations:correct')"
    class="admin-controls" aria-label="预约管理">
    <form v-if="permissions.includes('m1:settings:manage')" @submit.prevent="change('settings')">
      <h2>预约规则</h2>
      <fieldset v-if="settingsReady" class="settings-grid" :disabled="busy">
        <label v-for="field in fields" :key="field.key">{{ field.label }}
          <input v-model.number="draft[field.key]" type="number" :min="field.min" :max="field.max" required />
        </label>
      </fieldset>
      <button v-if="settingsReady" :disabled="busy">保存预约规则</button>
      <button v-else type="button" :disabled="busy" @click="change('read')">读取预约规则</button>
    </form>
    <form v-if="permissions.includes('m1:violations:correct')" @submit.prevent="change('correction')">
      <h2>更正违约</h2>
      <label>违约编号 <input v-model.trim="violation" inputmode="numeric" pattern="[1-9][0-9]*" required /></label>
      <label>更正理由 <textarea v-model.trim="reason" maxlength="500" required /></label>
      <button :disabled="busy">保存更正</button>
    </form>
    <p v-if="message" role="status">{{ message }}</p>
  </section>
</template>

<style scoped>
.admin-controls { display: grid; gap: 1rem; margin-block: 1rem; }
.settings-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr)); gap: 0 1rem; padding: 0; border: 0; }
form { background: white; border: 1px solid #d4e0d5; border-radius: .75rem; padding: 1rem; }
label { display: block; margin-block: .6rem; }
input, textarea { display: block; max-width: 100%; font: inherit; }
</style>
