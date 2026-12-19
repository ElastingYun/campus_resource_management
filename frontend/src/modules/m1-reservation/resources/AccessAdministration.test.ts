import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import AccessAdministration from "./AccessAdministration.vue";

it("refreshes renamed and new rooms without resetting unsaved choices or losing existing grants", async () => {
  const directory = {
    users: [
      {
        id: "account",
        username: "operator",
        role_names: ["operator"],
        room_ids: ["1", "3", "4"],
        all_rooms: false,
        enabled: true,
      },
    ],
    roles: [{ name: "operator", permissions: [] }],
    permissions: [],
  };
  const initial = [
    { id: "1", name: "A101" },
    { id: "2", name: "A102" },
  ];
  const updated = [
    { id: "1", name: "A301" },
    initial[1],
    { id: "3", name: "A103" },
    { id: "5", name: "A105" },
  ];
  const request = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(directory))
    .mockResolvedValueOnce(Response.json({ items: initial, total: 2 }))
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce(Response.json({ items: updated, total: 4 }))
    .mockResolvedValueOnce(Response.json({}))
    .mockResolvedValueOnce(Response.json(directory));
  const wrapper = mount(AccessAdministration, {
    props: { getToken: () => "synthetic", request },
  });
  try {
    await flushPromises();
    await wrapper.get("select").setValue("account");
    const options = wrapper.findAll("select[multiple]")[1]!;
    await options.setValue(["2"]);
    const refresh = wrapper
      .findAll("button")
      .find((button) => button.text() === "刷新教室列表");
    expect(refresh).toBeDefined();
    await refresh!.trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="status"]').text()).toContain("刷新失败");
    expect(options.text()).toContain("A101");
    await refresh!.trigger("click");
    await flushPromises();
    expect(options.text()).toContain("A301");
    expect(options.text()).toContain("A105");
    expect(options.text()).not.toContain("A101");
    expect(
      [...(options.element as HTMLSelectElement).selectedOptions].map(
        (item) => item.value,
      ),
    ).toEqual(["2", "3"]);
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(request.mock.calls[4]?.[0]).toBe(
      "/api/v1/auth/users/account/access",
    );
    expect(
      JSON.parse(String(request.mock.calls[4]?.[1]?.body)).room_ids,
    ).toEqual(["2", "3", "4"]);
  } finally {
    wrapper.unmount();
  }
});

it("keeps explicit room edits even while rooms are temporarily missing from the directory", async () => {
  const rooms = [
    { id: "1", name: "A101" },
    { id: "9007199254740993", name: "A102" },
    { id: "3", name: "A103" },
  ];
  const directory = {
    users: [{
      id: "account",
      username: "operator",
      role_names: ["operator"],
      room_ids: ["1", "3"],
      all_rooms: false,
      enabled: true,
    }],
    roles: [{ name: "operator", permissions: [] }],
    permissions: [],
  };
  const written = vi.fn();
  let visible = rooms.slice(0, 2);
  const request: typeof fetch = vi.fn(async (input, init) => {
    const path = String(input);
    if (path.startsWith("/api/v1/resources/rooms?")) {
      return Response.json({ items: visible, total: visible.length });
    }
    if (init?.method === "PUT") {
      written(JSON.parse(String(init.body)));
      return Response.json({});
    }
    return Response.json(directory);
  });
  const wrapper = mount(AccessAdministration, {
    props: { getToken: () => "synthetic", request },
  });
  try {
    await flushPromises();
    await wrapper.get("select").setValue("account");
    const picker = wrapper.findAll("select[multiple]")[1]!;
    const picked = () =>
      Array.from((picker.element as HTMLSelectElement).selectedOptions, (option) => option.value);
    const refresh = wrapper.findAll("button").find((node) => node.text() === "刷新教室列表")!;
    await picker.setValue(["9007199254740993"]);
    visible = [];
    await refresh.trigger("click");
    await flushPromises();
    expect(picked()).toEqual([]);
    visible = rooms;
    await refresh.trigger("click");
    await flushPromises();
    expect(picked()).toEqual(["9007199254740993", "3"]);

    visible = [rooms[0]!];
    await refresh.trigger("click");
    await flushPromises();
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(written).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      room_ids: ["9007199254740993", "3"],
      all_rooms: false,
    }));
  } finally {
    wrapper.unmount();
  }
});
