# B-88 统一入口浏览器验收

#89 同步 main ea798f9 后保留主线 App.vue、M2SessionWorkspace.vue 和现有权限配置。没有第二套登录界面。原 #85 固定版本隔离页继续独立验收。

GitHub Actions 的 B shared resource host acceptance 使用 PostgreSQL 17 临时子库，完整 Alembic 连续升级两次。当前源码的 C/B HTTP 宿主和 Vite 分进程运行。测试账号使用合成数据，Vite 以 VITE_CAMPUS_LOCAL_SYSTEM=1 加载统一入口。仅全局管理夹具额外获得 m2.submit 以验证跨页会话。

先运行 access.acceptance.test.ts 的 6 项真实 HTTP 测试，再由 resources-host.spec.ts 在桌面和 Pixel 7 模拟视口分别验证以下流程。

- 教室和座位创建、编辑、刷新回读，切换整室申请且只登录一次。
- 只读和限定教室的管理权限隔离，超大教室 ID 保持精确。
- 服务端创建成功后模拟丢失响应，返回身份选择页仍保护未确认写入，切换账号不串数据且不重复提交。
- 服务端注销后资源查询返回 401，整室申请也需要重新登录。

运行命令和隔离条件见 .github/workflows/b-resource-host.yml。默认 Vitest 跳过的 HTTP 用例以专用工作流为准。此套件未覆盖生产部署、真实手机和 M1/M3 写回。完整本地演示另见 docs/development-local-campus.md。
