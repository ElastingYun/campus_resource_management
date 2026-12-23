import { afterEach, describe, expect, it, vi } from "vitest";
import { nextTick } from "vue";
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import M2Workspace from "./M2Workspace.vue";
import { createPrototypeGateway, createUnconfiguredGateway } from "./gateways";
import { GatewayMessage } from "./models";
import type {
  ApplicationDetails,
  ApplicationView,
  M2Gateway,
  WorkspaceData,
} from "./models";

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

async function openForm(wrapper: ReturnType<typeof mount>) {
  const button = wrapper
    .findAll("nav button")
    .find((item) => item.text() === "新建申请")!;
  await button.trigger("click");
}
async function fillForm(wrapper: ReturnType<typeof mount>) {
  await wrapper.get("#m2-room").setValue("DEMO-ROOM-01");
  await wrapper.get("#m2-purpose").setValue("  测试用途  ");
  await wrapper.get("#m2-start").setValue("2026-10-29T09:00");
  await wrapper.get("#m2-end").setValue("2026-10-29T11:00");
}

describe("M2 workspace observable behavior", () => {
  it("labels synthetic data, loads applications and opens a selected detail", async () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    const wrapper = mount(M2Workspace, {
      props: { gateway: createPrototypeGateway() },
    });
    await flushPromises();
    expect(wrapper.text()).toContain("交互原型 · 合成数据");
    expect(wrapper.findAll(".record-card")).toHaveLength(3);
    await wrapper.findAll(".record-card")[1]!.trigger("click");
    expect(wrapper.get('[aria-label="申请详情"]').text()).toContain("DEMO-002");
    expect(fetch).not.toHaveBeenCalled();
  });

  it("shows an empty result and removes unrelated details after filtering", async () => {
    const wrapper = mount(M2Workspace, {
      props: { gateway: createPrototypeGateway() },
    });
    await flushPromises();
    await wrapper.get("#m2-search").setValue("不存在的申请");
    expect(wrapper.text()).toContain("没有符合条件的申请");
    expect(wrapper.find('[aria-label="申请详情"]').exists()).toBe(false);
  });

  it("rejects missing or reversed time input before submitting, then adds a demo record", async () => {
    const gateway = createPrototypeGateway();
    const submit = vi.spyOn(gateway, "submit");
    const wrapper = mount(M2Workspace, { props: { gateway } });
    await flushPromises();
    await openForm(wrapper);
    await wrapper.get("form").trigger("submit");
    expect(wrapper.get('[role="alert"]').text()).toContain(
      "填写用途和完整时段",
    );
    await fillForm(wrapper);
    await wrapper.get("#m2-end").setValue("2026-10-29T08:00");
    await wrapper.get("form").trigger("submit");
    expect(wrapper.get('[role="alert"]').text()).toContain(
      "结束时间需要晚于开始时间",
    );
    expect(submit).not.toHaveBeenCalled();
    await wrapper.get("#m2-end").setValue("2026-10-29T11:00");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(submit).toHaveBeenCalledTimes(1);
    expect(submit.mock.calls[0]![0].purpose).toBe("测试用途");
    expect(wrapper.findAll(".record-card")).toHaveLength(4);
    expect(wrapper.get('[role="status"]').text()).toContain("没有发送真实申请");
  });

  it("shows classroom boundaries without using the device clock to veto a write", async () => {
    vi.stubEnv("VITE_CAMPUS_LOCAL_SYSTEM", "1");
    const clock = vi.spyOn(Date, "now");
    const hour = 3_600_000;
    const start = Date.parse("2026-10-29T09:00");
    clock.mockReturnValue(start - 72 * hour);
    const submit = vi.fn().mockRejectedValue(new GatewayMessage("请调整时段"));
    const gateway: M2Gateway = { mode: "live", load: createPrototypeGateway().load, submit };
    const wrapper = mount(M2Workspace, { props: { gateway } });
    await flushPromises();
    await openForm(wrapper);
    await fillForm(wrapper);
    expect(wrapper.get("#m2-window").text()).toContain("72 小时至 14 天");
    const hint = () => wrapper.get("#m2-time-hint").text();
    expect(hint()).toBe("");
    for (const [time, expected] of [
      ["09:30", "时长"], ["10:00", ""], ["10:15", "整点或半点"],
      ["15:00", ""], ["15:30", "时长"],
    ]) {
      await wrapper.get("#m2-end").setValue("2026-10-29T" + time);
      if (expected) expect(hint()).toContain(expected);
      else expect(hint()).toBe("");
    }
    clock.mockReturnValue(start - 14 * 24 * hour);
    await wrapper.get("#m2-end").setValue("2026-10-29T11:00");
    expect(hint()).toBe("");
    await wrapper.get("#m2-start").setValue("2026-10-29T09:30");
    expect(hint()).toContain("超过 14 天");
    clock.mockReturnValue(start - 72 * hour);
    await wrapper.get("#m2-start").setValue("2026-10-29T08:30");
    expect(hint()).toContain("不足 72 小时");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(submit).toHaveBeenCalledOnce();
    expect(wrapper.get('[role="alert"]').text()).toContain("请调整时段");
    expect((wrapper.get("#m2-start").element as HTMLInputElement).value)
      .toBe("2026-10-29T08:30");
  });

  it("keeps the fixed classroom rules out of other C profiles", async () => {
    vi.stubEnv("VITE_CAMPUS_LOCAL_SYSTEM", "0");
    const gateway: M2Gateway = { ...createPrototypeGateway(), mode: "live" };
    const wrapper = mount(M2Workspace, { props: { gateway } });
    await flushPromises();
    await openForm(wrapper);
    expect(wrapper.find("#m2-window").exists()).toBe(false);
  });

  it("retains input and does not report success when submit fails", async () => {
    const demo = createPrototypeGateway();
    const gateway: M2Gateway = {
      mode: "live",
      load: demo.load,
      submit: vi
        .fn()
        .mockRejectedValue(
          new GatewayMessage("服务拒绝了本次操作，请检查权限。"),
        ),
    };
    const wrapper = mount(M2Workspace, { props: { gateway } });
    await flushPromises();
    await openForm(wrapper);
    await fillForm(wrapper);
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("请检查权限");
    expect(
      (wrapper.get("#m2-purpose").element as HTMLTextAreaElement).value,
    ).toBe("  测试用途  ");
    expect(wrapper.find(".notice").exists()).toBe(false);
  });

  it("prevents duplicate writes while a request is pending", async () => {
    const demo = createPrototypeGateway();
    let resolve!: (record: ApplicationView) => void;
    const data = await demo.load();
    const submit = vi.fn(
      () =>
        new Promise<ApplicationView>((done) => {
          resolve = done;
        }),
    );
    const wrapper = mount(M2Workspace, {
      props: { gateway: { ...demo, submit } },
    });
    await flushPromises();
    await openForm(wrapper);
    await fillForm(wrapper);
    await wrapper.get("form").trigger("submit");
    await wrapper.get("form").trigger("submit");
    expect(submit).toHaveBeenCalledTimes(1);
    expect(
      wrapper.get('button[type="submit"]').attributes("disabled"),
    ).toBeDefined();
    resolve(data.applications[0]!);
    await flushPromises();
    expect(wrapper.find(".notice").exists()).toBe(true);
  });

  it("does not silently fall back to fixtures when real integration is unconfigured", async () => {
    const wrapper = mount(M2Workspace, {
      props: { gateway: createUnconfiguredGateway() },
    });
    await flushPromises();
    expect(wrapper.text()).toContain("申请服务尚未接入");
    expect(wrapper.text()).not.toContain("DEMO-001");
    expect(wrapper.find(".prototype-banner").exists()).toBe(false);
    await openForm(wrapper);
    expect(
      wrapper.get('button[type="submit"]').attributes("disabled"),
    ).toBeDefined();
    expect(wrapper.findAll("option")).toHaveLength(1);
  });

  it("distinguishes loading and an empty workspace", async () => {
    let resolve!: (data: WorkspaceData) => void;
    const gateway: M2Gateway = {
      mode: "live",
      load: () =>
        new Promise((done) => {
          resolve = done;
        }),
      submit: vi.fn(),
    };
    const wrapper = mount(M2Workspace, { props: { gateway } });
    await nextTick();
    expect(wrapper.get('[role="status"]').text()).toContain("正在载入");
    resolve({ rooms: [], applications: [] });
    await flushPromises();
    expect(wrapper.text()).toContain("没有符合条件的申请");
    expect(wrapper.text()).not.toContain("正在载入");
  });

  it("changes synthetic review results only through explicitly labelled preview actions", async () => {
    const wrapper = mount(M2Workspace, {
      props: { gateway: createPrototypeGateway() },
    });
    await flushPromises();
    await wrapper.findAll("nav button")[2]!.trigger("click");
    expect(wrapper.text()).toContain("不代表当前账号拥有审批权限");
    await wrapper.get(".decision-actions .primary").trigger("click");
    await flushPromises();
    expect(wrapper.get('[aria-label="申请详情"]').text()).toContain(
      "示例已处理",
    );
    expect(wrapper.get('[role="status"]').text()).toContain("没有执行真实审批");
  });
  it("masks unexpected load errors and can recover without synthetic fallback", async () => {
    const load = vi
      .fn()
      .mockRejectedValueOnce(
        new Error("internal-host-and-token-must-not-be-rendered"),
      )
      .mockResolvedValue({ rooms: [], applications: [] });
    const wrapper = mount(M2Workspace, {
      props: { gateway: { mode: "live", load, submit: vi.fn() } },
    });
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("暂时无法完成操作");
    expect(wrapper.text()).not.toContain("internal-host-and-token");
    expect(wrapper.text()).not.toContain("DEMO-001");
    await wrapper.get(".page-heading button").trigger("click");
    await flushPromises();
    expect(load).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.text()).toContain("没有符合条件的申请");
  });
  it("separates approved review from unconfirmed occupancy in a live detail", async () => {
    const record: ApplicationDetails = {
      id: "00000000-0000-4000-8000-000000000010",
      roomId: "1",
      roomName: "教室 1",
      purpose: "服务端用途",
      startsAt: "2030-01-02T01:00:00Z",
      endsAt: "2030-01-02T03:00:00Z",
      createdAt: "2030-01-01T01:00:00Z",
      reviewStatus: "PASSED",
      stepIndex: 1,
      revoked: false,
      statusLabel: "审批已通过",
      statusTone: "neutral",
      note: "尚未确认占用",
      reviewLabel: "审批已通过",
      integrationLabel: "正在确认占用",
      integrationStatus: "APPLY_PENDING",
      effective: false,
      version: 1,
      allowedActions: [],
      history: [
        {
          id: "decision-1",
          stepIndex: 0,
          actorId: "reviewer-1",
          decision: "APPROVE",
          comment: "院系同意",
          occurredAt: "2030-01-01T02:00:00Z",
        },
        {
          id: "decision-2",
          stepIndex: 1,
          actorId: "reviewer-2",
          decision: "APPROVE",
          comment: "教室可使用",
          occurredAt: "2030-01-01T03:00:00Z",
        },
      ],
    };
    const wrapper = mount(M2Workspace, {
      props: {
        gateway: {
          mode: "live",
          load: async () => ({
            rooms: [],
            applications: [record],
            canSubmit: false,
          }),
          submit: vi.fn(),
          detail: async () => record,
          integration: async () => ({
            applicationId: record.id,
            version: record.version,
            generation: 1,
            effective: false,
            integrationStatus: "APPLY_PENDING",
            operations: [
              {
                id: "apply-1",
                generation: 1,
                kind: "APPLY",
                state: "PENDING",
                attempts: 0,
                errorCode: null,
              },
            ],
          }),
        },
      },
    });
    await flushPromises();
    const detail = wrapper.get('[aria-label="申请详情"]').text();
    expect(detail).toContain("审批已通过");
    expect(detail).toContain("正在确认占用");
    expect(detail).not.toContain("服务端已确认生效");
    const timeline = wrapper.get('[aria-label="申请处理时间线"]');
    expect(
      timeline.findAll("time").map((time) => time.attributes("datetime")),
    ).toEqual([
      record.createdAt,
      record.history[0]?.occurredAt,
      record.history[1]?.occurredAt,
    ]);
    expect(timeline.findAll("time")[0]!.text()).toContain("09:00");
    expect(timeline.text()).toContain("第 1 级审批 · 通过");
    expect(timeline.text()).toContain("第 2 级审批 · 通过");
    expect(timeline.text()).toContain("教室可使用");
    expect(wrapper.find('[aria-label="服务端允许操作"]').text()).toContain(
      "当前没有服务端允许的操作",
    );
    expect(
      wrapper
        .findAll("button")
        .some((button) => button.text() === "通过当前节点"),
    ).toBe(false);
  });
  it("uses only backend allowed actions and the correlated detail version", async () => {
    vi.stubEnv("VITE_CAMPUS_LOCAL_SYSTEM", "1");
    const record: ApplicationDetails = {
      id: "00000000-0000-4000-8000-000000000010",
      roomId: "1",
      roomName: "教室 1",
      purpose: "服务端用途",
      startsAt: "2030-01-02T01:00:00Z",
      endsAt: "2030-01-02T03:00:00Z",
      createdAt: "2030-01-01T01:00:00Z",
      reviewStatus: "REVIEWING",
      stepIndex: 0,
      revoked: false,
      statusLabel: "审批中",
      statusTone: "neutral",
      note: "等待决定",
      version: 7,
      allowedActions: ["REJECT"],
      history: [],
    };
    const decide = vi
      .fn()
      .mockResolvedValue({ ...record, version: 8, statusLabel: "已驳回" });
    const detail = vi
      .fn()
      .mockResolvedValueOnce(record)
      .mockResolvedValue({
        ...record,
        version: 8,
        statusLabel: "已驳回",
        allowedActions: [],
      });
    const wrapper = mount(M2Workspace, {
      props: {
        gateway: {
          mode: "live",
          load: async () => ({ rooms: [], applications: [record] }),
          submit: vi.fn(),
          detail,
          decide,
        },
      },
    });
    await flushPromises();
    expect(
      wrapper
        .findAll("button")
        .some((button) => button.text() === "通过当前节点"),
    ).toBe(false);
    await wrapper.get("#m2-comment").setValue("   ");
    await wrapper.get(".decision-actions button").trigger("click");
    expect(decide).not.toHaveBeenCalled();
    expect(wrapper.get('[role="alert"]').text()).toContain("驳回理由");
    await wrapper.get("#m2-comment").setValue("请补充资料");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "驳回申请")!
      .trigger("click");
    await flushPromises();
    expect(decide).toHaveBeenCalledWith(record.id, "REJECT", "请补充资料", 7);
  });
  it("exposes manual recovery and disables fresh submission while a write is uncertain", async () => {
    const demo = createPrototypeGateway(),
      data = await demo.load();
    let pending = false;
    const submit = vi.fn(async () => {
      pending = true;
      throw new GatewayMessage("结果未知");
    });
    const recover = vi.fn(async () => {
      pending = false;
      return data.applications[0]!;
    });
    const wrapper = mount(M2Workspace, {
      props: {
        gateway: {
          mode: "live",
          load: demo.load,
          submit,
          pending: () => (pending ? { label: "申请提交" } : undefined),
          recover,
        },
      },
    });
    await flushPromises();
    await openForm(wrapper);
    await fillForm(wrapper);
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(
      wrapper.get('button[type="submit"]').attributes("disabled"),
    ).toBeDefined();
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "恢复上次操作结果")!
      .trigger("click");
    await flushPromises();
    expect(recover).toHaveBeenCalledTimes(1);
    expect(submit).toHaveBeenCalledTimes(1);
    expect(wrapper.get('[role="status"]').text()).toContain("没有新建重复操作");
  });
  it("requeries allowed actions when reloading the same application and version", async () => {
    const record: ApplicationDetails = {
      id: "00000000-0000-4000-8000-000000000010",
      roomId: "1",
      roomName: "教室 1",
      purpose: "服务端用途",
      startsAt: "2030-01-02T01:00:00Z",
      endsAt: "2030-01-02T03:00:00Z",
      createdAt: "2030-01-01T01:00:00Z",
      reviewStatus: "REVIEWING",
      stepIndex: 0,
      revoked: false,
      statusLabel: "审批中",
      statusTone: "neutral",
      note: "等待决定",
      version: 1,
      allowedActions: ["APPROVE"],
      history: [],
    };
    const detail = vi
      .fn()
      .mockResolvedValueOnce(record)
      .mockResolvedValue({ ...record, allowedActions: [] });
    const wrapper = mount(M2Workspace, {
      props: {
        gateway: {
          mode: "live",
          load: async () => ({ rooms: [], applications: [record] }),
          submit: vi.fn(),
          detail,
          decide: vi.fn(),
        },
      },
    });
    await flushPromises();
    expect(
      wrapper
        .findAll("button")
        .some((button) => button.text() === "通过当前节点"),
    ).toBe(true);
    await wrapper.get(".page-heading button").trigger("click");
    await flushPromises();
    expect(detail).toHaveBeenCalledTimes(2);
    expect(
      wrapper
        .findAll("button")
        .some((button) => button.text() === "通过当前节点"),
    ).toBe(false);
  });
});
