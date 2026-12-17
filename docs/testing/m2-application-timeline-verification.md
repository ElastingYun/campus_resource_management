# M2 申请处理时间线测试记录

2026-12-16 在 `feat/m2-application-timeline` 工作区验证，代码基线 `600c659`。对应 [AC-04](../requirements/target-requirements-v1.md#7-工程交付与最低验收)及[开发记录](../architecture/m2-application-timeline.md)。使用 Node 22.24、Python 3.13.18、PostgreSQL 17.11 和本机 Chrome，浏览器验收运行桌面及移动视口。数据库与账号均为隔离临时环境中的合成数据。

## 实际结果

| 检查 | 命令或方法 | 结果 |
| --- | --- | --- |
| 前端全量行为测试 | `npm exec --yes --package=node@22 -- npm run test`，在 `frontend/` 执行 | 429 通过，6 跳过。跳过项为缺少独立服务配置的资源验收用例。 |
| 类型检查和生产构建 | `npm exec --yes --package=node@22 -- npm run build`，在 `frontend/` 执行 | Vue 类型检查、集成 TypeScript 类型检查及 Vite 构建通过。 |
| 真实 HTTP 集成 | 在临时副本运行 `infra/scripts/ci-m2-c-v1.sh` 的 `npm run test:integration --prefix frontend` | 1 通过。当前树中的 C/B、D 接入宿主及 PostgreSQL 实际处理登录、目录、提交、原键恢复和两级审批。 |
| 真实浏览器 | 同一临时环境执行 `npm run test:e2e --prefix frontend`，桌面和移动项目均使用系统 Chrome | 2 通过。浏览器提交申请，两个合成审批账号经真实 API 依次处理，手动刷新时间线后核对提交与两级审批时间、审批意见及占用待确认。 |
| 文档与差异检查 | `git diff --check`，并校验两份新增文档的相对链接 | 通过。 |

首次类型检查发现新增测试缺少 `actor` 夹具导入。补齐导入后，类型检查及生产构建通过。

## 边界场景和负对照

- 行为测试覆盖审批节点顺序、详情和历史不一致时的错误提示、切换会话后丢弃旧响应、同版本刷新、读取失败后清除旧的生效状态，以及占用冲突、释放待确认和释放确认。
- 在临时前端副本将时间线提交时间从 `created_at` 改为 `updated_at`。执行 `vitest run src/modules/m2-approval/c-gateway.test.ts -t 'maps server timestamps'`，目标用例 **1 失败**，准确指出错误的提交时间。恢复原字节后，同一用例 **1 通过**。该临时变更未进入工作区。

## 未运行与人工验收

- 本轮真实浏览器测试使用本机运行的 C/B 和 PostgreSQL，C 的 `m1` 配置为 `null`。因此验证了审批通过后的待确认展示；真实 M2→M1 占用和释放写回仍待 #23 验收。
- GitHub Actions 远端运行、Compose 和生产部署本轮 **NOT RUN**。D 可在现有配置的工作台手动提交一次申请，再用两个审批账号处理并刷新，核对两级意见、时间和占用提示。
