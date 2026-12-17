<script setup lang="ts">
import { computed } from "vue";
import type { campusAccess } from "./campus-access";

const props = defineProps<{ access: ReturnType<typeof campusAccess> }>();
const cards = computed(() => [
  {
    title: "教室与座位",
    allowed: props.access.resources,
    description: props.access.canEditResources
      ? "上架或停用教室和座位，维护开放时间与准入范围。"
      : "查看教室和座位的开放配置。",
    label: props.access.canEditResources ? "管理教室上架与停用" : "查看教室与座位",
    link: "#resources",
  },
  {
    title: "维修工单",
    allowed: props.access.repairs,
    description: "按授权上报、派单、开工和验收。",
    label: "处理维修工单",
    link: "#admin-repairs",
  },
  {
    title: "预约运营",
    allowed: props.access.operations,
    description: "查看预约统计、教室签到码或调整预约规则。",
    label: "打开预约运营",
    link: "#seat-operations",
  },
  {
    title: props.access.review ? "整室审批" : "整室申请与审批",
    allowed: props.access.apply || props.access.review,
    description: "按授权提交或审批申请，跟踪整室占用。",
    label: props.access.review ? "打开整室审批" : "打开整室申请",
    link: "#m2",
  },
]);
</script>

<template>
  <main class="admin-home">
    <a href="#">← 返回身份选择</a>
    <h1>管理员工作台</h1>
    <section class="identity" aria-label="当前管理员权限">
      <h2>您是{{ access.roleLabel }}</h2>
      <p v-if="access.actions.length">您可进行{{ access.actions.join("、") }}。</p>
    </section>
    <div class="actions">
      <section v-for="card in cards" :key="card.link"
        :class="{ available: card.allowed, unavailable: !card.allowed }">
        <h2>{{ card.title }}</h2>
        <p>{{ card.description }}</p>
        <a v-if="card.allowed" :href="card.link">{{ card.label }}</a>
        <span v-else aria-disabled="true">未授权</span>
      </section>
    </div>
  </main>
</template>

<style scoped>
.admin-home { max-width: 64rem; margin: auto; padding: 2rem 1.25rem; }
.admin-home a { color: #295340; }
.identity { margin-bottom: 1.25rem; }
.identity h2 { margin-bottom: .35rem; font-size: 1.15rem; }
.identity p { margin: 0; color: #425d51; line-height: 1.6; }
.actions { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr)); gap: 1rem; }
.actions section { border: 1px solid; border-radius: .75rem; padding: 1.25rem; }
.actions .available { background: #edf7ef; border-color: #83af91; }
.actions .unavailable { background: #eef0ef; color: #57635e; border-color: #d1d7d3; }
.actions h2 { margin-top: 0; }
.actions a { font-weight: 650; }
.actions span { font-size: .9rem; color: #57635e; }
</style>
