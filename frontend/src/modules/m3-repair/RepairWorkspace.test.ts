import { mount, flushPromises } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import RepairWorkspace from "./RepairWorkspace.vue";

describe("repair operation navigation", () => {
  it("keeps the selected ticket while an operation has an unknown result", async () => {
    const tickets = Array.from({ length: 50 }, (_, index) => ({
      id: String(index + 1), room_id: "1", description: "合成报修",
      status: "ASSIGNED", version: 1, created_at: "2026-01-01T00:00:00Z",
      allowed_actions: ["start"], release_state: null, down_pending: false,
      work_note: null, review_note: null, rating: null, escalation: null,
    }));
    const request = vi.fn(async (url: string, options?: RequestInit) => {
      if (options?.method === "POST") throw new Error("响应超时");
      return new Response(JSON.stringify(url.includes("?") ? { items: tickets } : tickets[0]));
    });
    const wrapper = mount(RepairWorkspace, {
      props: {
        access: { getPending: () => null } as never,
        permissions: [], getToken: () => "synthetic-token", request: request as typeof fetch,
      },
    });
    await flushPromises();
    const button = (label: string) => wrapper.findAll("button").find((item) => item.text() === label)!;
    await button("确认下架并开工").trigger("click");
    await flushPromises();
    expect(button("恢复本次操作").exists()).toBe(true);
    for (const label of ["刷新工单", "下一页"]) {
      expect(button(label).attributes("disabled")).toBeDefined();
    }
    expect(wrapper.findAll("li button")[1].attributes("disabled")).toBeDefined();
    expect(wrapper.find(".ticket-details").text()).toContain("1");
    wrapper.unmount();
  });
});
