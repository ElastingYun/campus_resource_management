<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { departments } from "../../../shared/departments";

const props = defineProps<{ getToken: () => string | null; request: typeof fetch }>();
interface Account {
  id: string;
  username: string;
  department_id: string;
  room_ids: string[];
  all_rooms: boolean;
  enabled: boolean;
  role_names: string[];
}
interface Directory {
  permissions: string[];
  users: Account[];
  roles: { name: string; permissions: string[] }[];
}
const directory = ref<Directory>();
const selectedUser = ref("");
const editRoles = ref<string[]>([]);
const editRooms = ref<string[]>([]);
const rooms = ref<{ id: string; name: string }[]>([]);
const originalUnavailable = computed(() => directory.value?.users.find((row) => row.id === selectedUser.value)
  ?.room_ids.filter((id) => !rooms.value.some((room) => room.id === id)) ?? []);
const allRooms = ref(false);
const enabled = ref(true);
const username = ref("");
const password = ref("");
const department = ref("");
const roleName = ref("");
const newPermissions = ref<string[]>([]);
const busy = ref(false);
const message = ref("");
const base = "/api/v1/local/access";

async function send(path: string, method = "GET", body?: object) {
  const token = props.getToken();
  if (!token) throw new Error("请先登录");
  const response = await props.request(path, {
    method, cache: "no-store",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error?.message ?? "操作未完成，请核对资料");
  return result;
}

function choose() {
  const user = directory.value?.users.find((row) => row.id === selectedUser.value);
  editRoles.value = user?.role_names ?? [];
  editRooms.value = user?.room_ids.filter((id) => rooms.value.some((room) => room.id === id)) ?? [];
  allRooms.value = user?.all_rooms ?? false;
  enabled.value = user?.enabled ?? true;
}

async function loadRooms() {
  const available = [];
  for (let offset = 0; ; offset += 100) {
    const result = await send(`/api/v1/resources/rooms?limit=100&offset=${offset}`);
    available.push(...result.items);
    if (available.length >= result.total || result.items.length === 0) break;
  }
  // Keep edits to visible rooms and restore existing grants that just became visible.
  const selected = new Set([...editRooms.value, ...originalUnavailable.value]);
  rooms.value = available;
  editRooms.value = available.filter((room) => selected.has(room.id)).map((room) => room.id);
}

async function refreshRooms() {
  if (busy.value) return;
  busy.value = true;
  message.value = "";
  try {
    await loadRooms();
    message.value = "教室列表已刷新";
  } catch {
    message.value = "教室列表刷新失败，已保留原选择。请重试。";
  } finally {
    busy.value = false;
  }
}

async function run(kind: "read" | "role" | "user") {
  if (busy.value) return;
  busy.value = true;
  message.value = "";
  try {
    if (kind === "role") {
      await send(base + "/roles", "POST", { name: roleName.value, permissions: newPermissions.value });
      roleName.value = "";
      newPermissions.value = [];
    } else if (kind === "user") {
      const access = { role_names: editRoles.value,
        room_ids: [...editRooms.value, ...originalUnavailable.value], all_rooms: allRooms.value };
      if (selectedUser.value) {
        await send(`/api/v1/auth/users/${selectedUser.value}/access`, "PUT", { ...access, enabled: enabled.value });
      } else {
        const account = await send(base + "/users", "POST", { ...access, username: username.value,
          department_id: department.value, password: password.value });
        selectedUser.value = account.id;
      }
    }
    directory.value = await send(base);
    if (kind === "read") await loadRooms();
    choose();
    if (kind !== "read") message.value = "已保存";
  } catch (error) {
    message.value = error instanceof Error ? error.message : "账号管理暂不可用";
  } finally {
    password.value = "";
    busy.value = false;
  }
}
onMounted(() => void run("read"));
</script>

<template>
  <section class="accounts" aria-label="账号与授权">
    <h2>账号与授权</h2>
    <p v-if="message" role="status">{{ message }}</p>
    <form v-if="directory" @submit.prevent="run('user')">
      <h3>开设账号或更新授权</h3>
      <label>账号 <select v-model="selectedUser" @change="choose">
        <option value="">开设新账号</option>
        <option v-for="user in directory.users" :key="user.id" :value="user.id">{{ user.username }}</option>
      </select></label>
      <template v-if="!selectedUser">
        <label>新账号 <input v-model.trim="username" maxlength="64" required /></label>
        <label>初始密码 <input v-model="password" type="password" autocomplete="new-password" minlength="12" required /></label>
        <label>院系编号 <input v-model.trim="department" maxlength="64" list="account-departments" required /></label>
        <datalist id="account-departments">
          <option v-for="(label, id) in departments" :key="id" :value="id">{{ label }}</option>
        </datalist>
      </template>
      <label>角色 <select v-model="editRoles" multiple>
        <option v-for="role in directory.roles" :key="role.name" :value="role.name">{{ role.name }}</option>
      </select></label>
      <label>授权教室名称 <select v-model="editRooms" multiple :disabled="allRooms" size="5">
        <option v-for="room in rooms" :key="room.id" :value="room.id">{{ room.name }}</option>
      </select></label>
      <button type="button" :disabled="busy" @click="refreshRooms">刷新教室列表</button>
      <label><input v-model="allRooms" type="checkbox" />允许全校教室</label>
      <label v-if="selectedUser"><input v-model="enabled" type="checkbox" />启用账号</label>
      <button :disabled="busy">保存账号</button>
    </form>
    <form v-if="directory" @submit.prevent="run('role')">
      <h3>定义角色</h3>
      <label>角色名 <input v-model.trim="roleName" maxlength="64" required /></label>
      <label>权限 <select v-model="newPermissions" multiple required>
        <option v-for="permission in directory.permissions" :key="permission">{{ permission }}</option>
      </select></label>
      <button :disabled="busy">创建角色</button>
    </form>
  </section>
</template>

<style scoped>
.accounts { max-width: 70rem; margin: auto; padding: 1rem; }
form { padding: 1rem; background: white; border: 1px solid #d4e0d5; border-radius: .75rem; margin-bottom: 1rem; }
label { display: block; margin: .6rem 0; }
select, input { font: inherit; max-width: 100%; }
</style>
