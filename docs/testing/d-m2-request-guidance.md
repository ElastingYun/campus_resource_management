# M2 申请与审批提示验收

[任务 #119](https://github.com/ElastingYun/campus_resource_management/issues/119) · [M2-01 至 M2-04](../requirements/target-requirements-v1.md) · 基线 ea798f9

课堂真实入口按 [local-campus-v1 配置](../../infra/scripts/local-campus-config.py)提示北京时间整点或半点、提前 72 小时到 14 天、时长 1 至 6 小时。按设备时区解析表单，输入改变时给出提示。设备时钟可能偏差，申请仍提交到服务器校验。空白驳回理由在课堂模式发请求前拦截，其他宿主沿用自己的流程配置。错误按 C 的机器码展示，页面不回显内部响应，不推断授权。

2026-12-23，Node 22.16.0，在 frontend 目录执行。

- npm run test 通过 443 项，6 项独立 HTTP 验收按环境跳过。VITE_CAMPUS_LOCAL_SYSTEM=1 npm run test -- src/modules/m2-approval 通过 133 项。
- npm run build 与 VITE_CAMPUS_LOCAL_SYSTEM=1 npm run build 均通过类型检查和构建。
- 额外强制整个套件进入课堂模式时，441 项通过、6 项跳过，App.test.ts 的两项默认未接线入口断言失败。在 ea798f9 同配置单跑该文件，两项同名断言也失败。保留共享测试及入口原样。
- 临时副本用 jsdom 去掉空白驳回拦截，审批测试观察到不应出现的 1 次调用，恢复后通过。补丁不含破坏代码。
- 人工复核时用独立合成账号核对课堂表单、空白驳回与超时后刷新。真实业务政策由服务端执行。AI 辅助实现、测试和记录，未改数据库或在线站点。
