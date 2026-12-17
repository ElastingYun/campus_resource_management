<script setup lang="ts">
import M2IntegrationProgress from "./M2IntegrationProgress.vue";
import type { ApplicationDetails, M2Gateway } from "./models";

defineProps<{
  application?: ApplicationDetails;
  loading: boolean;
  error: string;
  writing: boolean;
  loadProgress?: M2Gateway["integration"];
  formatTime: (time: string) => string;
}>();
const emit = defineEmits<{ refresh: [] }>();
</script>

<template>
  <section aria-label="申请处理时间线" class="application-timeline">
    <div class="timeline-heading">
      <h4>申请处理时间线</h4>
      <button
        type="button"
        :disabled="loading || writing"
        @click="emit('refresh')"
      >
        刷新时间线
      </button>
    </div>
    <p v-if="loading" role="status">正在读取申请详情和审批历史…</p>
    <p v-else-if="error" role="alert">{{ error }} 当前处理结果待确认。</p>
    <ol v-else-if="application" class="timeline-events">
      <li>
        <strong>已提交</strong>
        <time :datetime="application.createdAt">{{
          formatTime(application.createdAt)
        }}</time>
      </li>
      <li v-for="entry in application.history" :key="entry.id">
        <strong
          >第 {{ entry.stepIndex + 1 }} 级审批 ·
          {{ entry.decision === "APPROVE" ? "通过" : "驳回" }}</strong
        >
        <time :datetime="entry.occurredAt">{{
          formatTime(entry.occurredAt)
        }}</time>
        <p class="reviewer">处理人 {{ entry.actorId }}</p>
        <p v-if="entry.comment">{{ entry.comment }}</p>
      </li>
      <li v-if="application.revoked"><strong>申请已撤销</strong></li>
      <li v-else-if="application.reviewStatus === 'TIMED_OUT'">
        <strong>审批已超时</strong>
      </li>
      <li v-else-if="application.reviewStatus === 'REVIEWING'">
        <strong>第 {{ application.stepIndex + 1 }} 级审批 · 待审批</strong>
      </li>
      <li>
        <M2IntegrationProgress
          v-if="loadProgress"
          :application="application"
          :load-progress="loadProgress"
          hide-refresh
          class="timeline-progress"
        />
        <p v-else>占用进度暂不可查，尚未确认生效。</p>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.application-timeline {
  border-top: 1px solid #dce4e2;
  margin-top: 1rem;
  padding-top: 1rem;
  overflow-wrap: anywhere;
}
.timeline-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.6rem;
}
h4 {
  margin: 0;
}
button {
  background: white;
  border: 1px solid #b8c8c3;
  border-radius: 7px;
  padding: 0.5rem 0.7rem;
  color: #28584d;
  cursor: pointer;
}
button:disabled {
  opacity: 0.6;
  cursor: wait;
}
.timeline-events {
  list-style: none;
  padding-left: 1.1rem;
}
.timeline-events > li {
  position: relative;
  padding: 0 0 1rem 1rem;
  border-left: 1px solid #b8c8c3;
}
.timeline-events > li:last-child {
  border-left-color: transparent;
  padding-bottom: 0;
}
.timeline-events > li::before {
  content: "";
  position: absolute;
  left: -5px;
  top: 0.35rem;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: #477366;
}
time,
.reviewer {
  display: block;
  color: #536b64;
  font-size: 0.85rem;
}
p,
time {
  margin: 0.3rem 0;
}
.timeline-progress {
  border: 0;
  margin: 0;
  padding: 0;
}
</style>
