# D-06 常驻测试站更新

关联 [#127](https://github.com/ElastingYun/campus_resource_management/issues/127)，依赖 [#126 版本管理](d06-cloud-rehearsal.md) 和 [#124 全栈验收](d06-automatic-staging.md)。范围仅限 D 的回环测试站。

## 工作过程

1. [systemd 定时器](../../infra/systemd/campus-d06-update.timer) 在上次检查结束十分钟后再执行。重启后初次检查从开机五分钟起算。[检查服务](../../infra/systemd/campus-d06-update.service) 运行固定的 [update.py](../../infra/cloud/update.py)，与人工发布互斥。不会从候选版本自动替换自身、服务单元或门禁。
2. 对比当前已登记的目录、运行版本、健康和公开 main 提交。已是同一提交时结束。只接受 main push 的同提交最新成功记录，要求工程、M2、C/B、C/E、D-06 全栈以及已接入的 B 共享宿主。缺项、取消、失败或过期会记录 blocked。退出码 3 代表检查完成且没有部署。GitHub 限流、拉取失败等实际错误返回失败，由下一轮重试。
3. [构建脚本](../../infra/cloud/build-candidate.sh) 使用独立无登录账号、临时工作目录及受限 CPU 和内存。检出时核对提交，按锁文件构建课堂前端，不接收来自 PR 的归档。服务器不需要 GitHub 私钥，CI 也不持有服务器凭据。
4. 拒绝链接、迁移、种子目录或后端依赖锁变化。这些变化要单独复核迁移与恢复方案。按完整提交号留存新目录和文件摘要，重复核对主线和检查结果，再仅切换 campus-d06。切换会短暂停止该测试站。健康失败会恢复上一版本并保持本轮失败状态。若恢复也失败，记录 recovery-required，运维人员应先暂停定时器检查服务。不会更新演练实例或公网入口。

## 安装与复核

由管理员人工核对并安装控制程序。仅支持当前公开仓库。前置条件见[隔离服务说明](d06-isolated-campus.md)。系统 Python 3.10+，Git 与 systemd。构建账号 d06build 无需访问部署目录。预先安装 Node 22 与 npm 到 /opt/d06build-tools/bin。/var/lib/campus-d06-builds 属于 root，模式 0711。独立账号只能写分配给本次任务的目录。

将 infra/cloud 下三个脚本和 infra/scripts/staging_gate.py 安装到 /opt/campus-d06/operations，目录仅管理员可读写。保留原目录的登记和运行记录。将两个 campus-d06-update 单元安装到 /etc/systemd/system/。先核对源代码、磁盘余量与回退点，确认后仅启用 campus-d06-update.timer。

```bash
systemctl list-timers campus-d06-update.timer --no-pager
systemctl show campus-d06-update.service -p Result -p ExecMainStatus
journalctl -u campus-d06-update.service -n 12 --no-pager
curl --noproxy '*' -fsS http://127.0.0.1:15231/version
```

暂停后续检查可用 `systemctl disable --now campus-d06-update.timer`。已开始的更新须另外检查状态。不要删除运行中目录，历史包和清单没有自动过期时间，低于 2 GiB 可用空间停止切换。

## 实测边界

2026-12-23，独立云端构建账号实际取回 ea798f9，npm ci、类型检查、Vite 构建和迁移及依赖比对成功，产物只留在临时目录并已清理。定时器首次触发运行 49974609915 对应的失败门禁，记录 blocked，原版本未变。未绕过失败门禁实际切换 main。

本地 `python3 -m unittest discover -s infra/tests -v` 共 22 项通过。包含模拟全部通过、构建时主线前移、失败和缺失工作流、迁移变化与恢复。失败恢复使用真实临时目录和链接，模拟 systemctl 与健康失败，观察到 starting、failed、restored 和原版本恢复。人工批准发布及回退在独立演练站实际执行，详见 #126。AI 辅助实现、测试、部署与记录。未代替非作者评审。
