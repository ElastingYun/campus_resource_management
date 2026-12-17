import { expect, test, type Page } from "@playwright/test";

test.skip(process.env.CAMPUS_LOCAL_ACCEPTANCE !== "1", "需要启动本地完整系统");
if (process.env.CAMPUS_LOCAL_CHROME_CHANNEL) {
  test.use({ channel: process.env.CAMPUS_LOCAL_CHROME_CHANNEL });
}

async function login(page: Page, username: string) {
  await page.getByLabel("账号", { exact: true }).fill(username);
  await page.getByLabel("密码", { exact: true }).fill("Campus-local-demo-2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
}

test("学生由首页进入座位预约，管理地址按实际权限拦截", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "选择使用身份" })).toBeVisible();
  await page.getByRole("link", { name: /学生预约/ }).click();
  await expect(page.getByRole("heading", { name: "学生登录" })).toBeVisible();
  await login(page, "student");
  await expect(page.getByRole("heading", { name: "找一个适合学习的位置" })).toBeVisible();
  await page.getByRole("button", { name: "查询座位", exact: true }).click();
  await expect(page.getByRole("heading", { name: /个座位.*个可用/ })).toBeVisible();
  await expect(page.getByText("普通教室", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("院系专用自习室 · 计算机（CS）", { exact: true }).first()).toBeVisible();
  const availableSeats = page.locator('[data-status="available"]').getByRole("button");
  await availableSeats.first().click();
  const confirmation = page.getByRole("heading", { name: "确认预约", exact: true });
  await expect(confirmation).toBeInViewport();
  await expect(confirmation).toBeFocused();
  const otherSeat = await availableSeats.nth(1).getAttribute("aria-label");
  await availableSeats.nth(1).click();
  await expect(confirmation).toBeInViewport();
  const dialog = page.getByRole("region", { name: "确认预约" });
  await expect(dialog).toContainText(otherSeat!.split(" ")[2]!);
  let bookingId: string | undefined;
  if (process.env.CAMPUS_LOCAL_VERIFY_ROOM_CHANGES === "1") {
    await dialog.getByRole("button", { name: "确认预约", exact: true }).click();
    const receipt = page.locator(".booking-panel .receipt");
    await expect(receipt).toContainText("待签到");
    bookingId = (await receipt.innerText()).match(/预约 #(\d+)/)?.[1];
    expect(bookingId).toBeTruthy();
  }
  await page.getByRole("button", { name: "返回查询", exact: true }).click();
  await page.getByRole("button", { name: "我的预约与签到" }).click();
  await expect(page.getByRole("region", { name: "我的预约与签到" })).toBeVisible();
  if (bookingId) {
    const record = page.locator(".record").filter({
      has: page.getByText(new RegExp(`预约 #${bookingId}$`)),
    });
    await record.getByRole("button", { name: "取消预约" }).click();
    await expect(record.getByText("已取消", { exact: true })).toBeVisible();
  }
  await expect(page.getByRole("link", { name: "资源管理", exact: true })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "管理员工作台", exact: true })).toHaveCount(0);

  const nav = page.getByRole("navigation", { name: "模块导航" });
  await expect(nav.getByRole("link")).toHaveText(["身份选择", "座位预约"]);

  for (const hash of ["#admin", "#resources", "#admin-repairs", "#repairs", "#m2"]) {
    await page.evaluate((target) => { window.location.hash = target; }, hash);
    await expect(page.getByRole("heading", { name: "当前账号无权进入此工作台" })).toBeVisible();
  }
  const session = await page.request.post("/api/v1/auth/sessions", {
    data: { username: "student", password: "Campus-local-demo-2026" },
  });
  expect(session.ok()).toBeTruthy();
  const { access_token } = await session.json();
  const denied = await page.request.get("/api/v1/resources/rooms", {
    headers: { Authorization: `Bearer ${access_token}` },
  });
  expect(denied.status()).toBe(403);
  for (const [endpoint, data] of [
    ["/api/v1/m2/applications", {
      room_id: "1",
      starts_at: "2030-01-01T10:00:00+08:00",
      ends_at: "2030-01-01T11:00:00+08:00",
      purpose: "角色边界检查",
    }],
    ["/api/v1/m3/tickets", { room_id: "1", description: "角色边界检查" }],
  ] as const) {
    const forbidden = await page.request.post(endpoint, {
      headers: { Authorization: `Bearer ${access_token}`, "Idempotency-Key": "student-role-check" },
      data,
    });
    expect(forbidden.status()).toBe(403);
  }
});

test("管理员从首页进入工作台，可管理教室上架与查看维修工单", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: /管理员工作台/ }).click();
  await expect(page.getByRole("heading", { name: "管理员登录" })).toBeVisible();
  await login(page, "admin");
  await expect(page.getByRole("heading", { name: "管理员工作台" })).toBeVisible();
  const home = page.getByRole("main");
  await expect(home.getByRole("link", { name: "管理教室上架与停用" })).toBeVisible();
  await home.getByRole("link", { name: "打开整室申请" }).click();
  await expect(page.getByRole("heading", { name: "申请与审批" })).toBeVisible();
  await page.getByRole("button", { name: "新建申请", exact: true }).click();
  await expect(page.getByRole("button", { name: "提交申请" })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "模块导航" });
  await nav.getByRole("link", { name: "管理员工作台", exact: true }).click();
  await home.getByRole("link", { name: "处理维修工单" }).click();
  await expect(page.getByRole("heading", { name: "物业报修" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "上报故障" })).toBeVisible();
  await page.getByRole("button", { name: "查询教室" }).click();
  await expect(page.getByLabel("选择教室").locator("option").filter({ hasText: "A101" })).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "可访问的工单" })).toBeVisible();

  await nav.getByRole("link", { name: "资源管理", exact: true }).click();
  await expect(page.getByRole("heading", { name: "教室与座位管理" })).toBeVisible();
  await page.getByRole("button", { name: /^B102\s/ }).click();
  await expect(page.getByRole("row").filter({ hasText: "B-102-16" })).toContainText("已启用");
  await page.getByRole("button", { name: /^A101\s/ }).click();
  await page.getByRole("button", { name: "编辑教室" }).click();
  const listed = page.getByRole("checkbox", { name: "上架教室" });
  await expect(listed).toBeChecked();
  if (process.env.CAMPUS_LOCAL_VERIFY_ROOM_CHANGES === "1") {
    const roomFacts = page.locator(".room-facts");
    await listed.uncheck();
    await page.getByRole("button", { name: "保存", exact: true }).click();
    try {
      await expect(roomFacts.getByText("已停用", { exact: true })).toBeVisible();
    } finally {
      await page.getByRole("button", { name: "编辑教室" }).click();
      await listed.check();
      await page.getByRole("button", { name: "保存", exact: true }).click();
      await expect(roomFacts.getByText("已启用", { exact: true })).toBeVisible();
    }
  }
  await nav.getByRole("link", { name: "管理员工作台", exact: true }).click();
  await page.getByRole("link", { name: "打开预约运营" }).click();
  await expect(page.getByLabel("单次最长小时数")).toHaveValue("4");
  await expect(page.getByLabel("开始前提醒分钟数")).toHaveValue("15");
  await expect(page.getByLabel("开始后未签到提醒分钟数")).toHaveValue("10");
  await expect(page.getByLabel("开始后未签到取消分钟数")).toHaveValue("15");
  await expect(page.getByLabel("开始前允许签到分钟数")).toHaveValue("15");
  await page.getByRole("button", { name: "退出登录" }).click();
  await expect(page.getByRole("heading", { name: "管理员登录" })).toBeVisible();
});

test("学生账号从管理员登录页登录后仍使用学生权限", async ({ page }) => {
  await page.goto("/#admin");
  await login(page, "student");
  await expect(page.getByRole("heading", { name: "当前账号无权进入此工作台" })).toBeVisible();
  await page.getByRole("link", { name: "进入学生端" }).click();
  await expect(page.getByRole("heading", { name: "找一个适合学习的位置" })).toBeVisible();
});

test("获授权的教室终端可以开启并结束动态签到码展示", async ({ page }) => {
  await page.goto("/#admin");
  await login(page, "terminal");
  await page.getByRole("link", { name: "打开预约运营" }).click();
  const rooms = page.getByRole("combobox", { name: "自习室名称", exact: true });
  await expect(rooms.locator("option")).toHaveText(["请选择自习室", "A101"]);
  await expect(rooms).toHaveValue("1");
  await page.getByRole("button", { name: "开启终端展示" }).click();
  await expect(page.locator(".code-display strong")).toHaveText(/^\d{6}$/);
  await page.getByRole("button", { name: "结束终端展示" }).click();
  await expect(page.locator(".code-display")).toHaveCount(0);
});

test("教室管理员显示职责，只高亮有权限的模块", async ({ page }) => {
  await page.goto("/#admin");
  await login(page, "roomadmin1");
  await expect(page.getByRole("heading", { name: "您是教室管理员" })).toBeVisible();
  await expect(page.locator(".actions .available")).toHaveCount(1);
  await expect(page.locator(".actions .unavailable")).toHaveCount(3);
  await expect(page.locator(".actions .unavailable a")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "管理教室上架与停用" })).toBeVisible();
});

test("物理院系只看到本院专用自习室和普通教室", async ({ page }) => {
  await page.goto("/#student");
  await login(page, "studentphysics");
  const rooms = page.getByRole("combobox", { name: "教室", exact: true });
  const options = rooms.locator("option");
  await expect(options).toContainText(["A203", "PHYS203"]);
  await expect(options.filter({ hasText: "CS307" })).toHaveCount(0);
  await expect(options.filter({ hasText: "LAW203" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "重试读取教室" })).toHaveCount(0);
  await expect(page.locator(".seat-card")).toHaveCount(0);
  await rooms.selectOption({ label: "PHYS203 · 院系专用自习室 · 物理" });
  await page.getByRole("button", { name: "查询座位", exact: true }).click();
  await expect(page.getByRole("heading", { name: /^12 个座位/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /^预约 PHYS203 PHYS-203-12/ })).toBeEnabled();
  await expect(page.getByText("院系专用自习室 · 物理", { exact: true }).first()).toBeVisible();
});

test("管理员上下架后学生已打开的座位页自动更新", async ({ page, browser }) => {
  test.skip(process.env.CAMPUS_LOCAL_VERIFY_ROOM_CHANGES !== "1", "需要独立可写演示环境");
  const studentContext = await browser.newContext();
  const student = await studentContext.newPage();
  try {
    await student.goto("/#student");
    await login(student, "student");
    await student.getByRole("button", { name: "查询座位", exact: true }).click();
    const roomOption = student.getByRole("combobox", { name: "教室", exact: true })
      .locator("option").filter({ hasText: "A203" });
    await expect(roomOption).toHaveCount(1);
    const seat = student.locator(".seat-card").filter({
      has: student.getByRole("heading", { name: /^A-203-01\s/ }),
    });
    const choose = seat.getByRole("button", { name: /^预约 A203 A-203-01/ });
    await expect(choose).toBeEnabled();

    await page.goto("/#admin");
    await login(page, "admin");
    await page.getByRole("link", { name: "管理教室上架与停用" }).click();
    await page.getByRole("button", { name: /^A203\s/ }).click();
    await page.getByRole("button", { name: "编辑教室" }).click();
    const listed = page.getByRole("checkbox", { name: "上架教室" });
    const submit = page.getByRole("button", { name: "保存", exact: true });
    await listed.uncheck();
    await submit.click();
    try {
      await expect(page.locator(".room-facts").getByText("已停用")).toBeVisible();
      await student.bringToFront();
      await expect(seat.getByText("教室已停用")).toBeVisible({ timeout: 12_000 });
      await expect(choose).toBeDisabled();
      await expect(roomOption).toHaveCount(0, { timeout: 12_000 });
    } finally {
      await page.bringToFront();
      await page.getByRole("button", { name: "编辑教室" }).click();
      await listed.check();
      await submit.click();
      await expect(page.locator(".room-facts").getByText("已启用")).toBeVisible();
    }
    await student.bringToFront();
    await expect(choose).toBeEnabled({ timeout: 12_000 });
    await expect(roomOption).toHaveCount(1, { timeout: 12_000 });

    const selectedDate = await student.locator('input[type="date"]').inputValue();
    await page.bringToFront();
    await page.getByRole("navigation", { name: "模块导航" })
      .getByRole("link", { name: "管理员工作台", exact: true }).click();
    await page.getByRole("link", { name: "打开预约运营" }).click();
    await page.locator('input[type="date"]').fill(selectedDate);
    await page.getByRole("button", { name: "查询汇总" }).click();
    const bookedCount = page.getByRole("row")
      .filter({ has: page.getByRole("rowheader", { name: "A203", exact: true }) }).getByRole("cell").nth(1);
    await expect(bookedCount).toBeVisible();
    const before = Number(await bookedCount.innerText());

    await student.bringToFront();
    await choose.click();
    await student.getByRole("button", { name: "确认预约", exact: true }).click();
    const receipt = student.locator(".booking-panel .receipt");
    await expect(receipt).toContainText("待签到");
    const bookingId = (await receipt.innerText()).match(/预约 #(\d+)/)?.[1];
    expect(bookingId).toBeTruthy();
    try {
      await page.bringToFront();
      await expect(bookedCount).toHaveText(String(before + 1), { timeout: 12_000 });
    } finally {
      await student.bringToFront();
      await student.getByRole("button", { name: "返回查询", exact: true }).click();
      await student.getByRole("button", { name: "我的预约与签到" }).click();
      const record = student.locator(".record").filter({
        has: student.getByText(new RegExp(`预约 #${bookingId}$`)),
      });
      await record.getByRole("button", { name: "取消预约" }).click();
      await expect(record.getByText("已取消", { exact: true })).toBeVisible();
    }
  } finally {
    await studentContext.close();
  }
});
