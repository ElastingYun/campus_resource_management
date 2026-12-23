# D-06 版本留存与独立发布演练

对应 [#125](https://github.com/ElastingYun/campus_resource_management/issues/125)、ENG-03 和 AC-08。基线为 #124 的 7e8b203。按[原演练工具](../../infra/scripts/prepare-delivery-rehearsal.py)在临时仓库创建两版 Git tag，保留 Git bundle。下列 tag 和提交只存在于演练仓库。没有推送课程仓库 tag，也没有操作公网生产站。

## 2026-12-23 云端实测

两版分别从干净检出运行全栈 HTTP 验收，均通过。预构建课堂前端和应用包后分别核对摘要，按有独立运行账号、独立回环端口、独立数据库的 [systemd 演练单元](../../infra/systemd/campus-d06-demo.service) 启动。负责人在对话中明确批准了指定的两次发布和一次回退，AI 在每一步验证成功后代为输入对应的终端确认语句。没有模拟人工 Review。

| 北京时间 | 应用 | 演练提交 | 实际数据库 | 同一合成预约 |
| --- | --- | --- | --- | --- |
| 20:09:21 | v1.0.0-demo | afba78c | 0011 | 新建，booked |
| 20:10:07 | v1.1.0-demo | cdebc15 | 0012 | 完整响应一致 |
| 20:10:40 | v1.0.0-demo | afba78c | 0012 | 完整响应一致 |

先验证非交互发布被拒绝。升级由既有迁移增加待释放工单索引。回退使用新版的兼容清单，按 keep 模式保留 0012。使用 [verify-release-record.py](../../infra/scripts/verify-release-record.py) 比对整个预约响应。演练结束后停止额外服务，留存演练数据、两套不可由应用账号改写的目录及事件日志。常驻测试站与公网服务均未重启。

## 运维约定

[release.py](../../infra/cloud/release.py) 由管理员独立安装到 /opt/campus-d06/operations，勿从候选包直接以管理员身份运行。使用系统 Python 3.10+ 的隔离模式。预置无登录账号 d06demo、独立 demo-home 离线缓存、rehearsal-data，沿用只读 Python、uv 和 PG17 工具。离线镜像索引须与缓存匹配。安装演练单元，不启用开机启动。

- 管理员把核对过的应用目录放在 releases/ 下，包含 release.json、frontend/dist、backend、database 和 infra。检查 Git tag 对应提交及归档来源，再用 `python3 -I release.py register 版本名` 留存摘要。已有摘要不能被重复登记覆盖。使用 `check 版本名` 复核。
- 在 operations 目录交互运行 `python3 -I release.py release v1.0.0-demo` 等命令。仅发布已登记版本，按提示精确输入操作和标签。回退使用 `rollback v1.0.0-demo`，检查成功历史、摘要和数据库兼容性。回退后数据库已升级，重新演示空库必须创建新的隔离环境。
- 常驻测试站与演练共用互斥锁。history/events.jsonl 记录审批、结果及失败恢复。保留历史目录，不自动删除。可用空间不足 2 GiB 时停止新操作。保留的是可运行的应用包，未使用镜像仓库。文件摘要用于检测变更，不替代来源审核或异地备份。
- 本地执行 `python3 -m unittest infra.tests.test_cloud_release`，6 项通过。测试覆盖非交互拒绝、短语不匹配、归档变化、链接与路径、兼容清单和无历史版本回退。未演练真实生产切换。
