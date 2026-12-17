# 校园资源平台期末展示

课堂功能统一从 [校园资源平台](http://127.0.0.1:5211/) 演示。首页选择学生或管理员后，在同一个端口完成座位预约、整室申请与审批、教室和维修管理。切换账号时，退出登录后返回首页选择身份。

流水线部署课堂展示环境。发布与回退演练使用独立的 PostgreSQL 与版本状态，在终端确认版本。跨模块调用使用独立的 FastAPI 进程。华为云发布另行配置。

## 展示准备

需要 Python 3.12+、npm、uv、Git、PostgreSQL 17 的命令行工具和 OpenSSL。演示用初始账号、页面入口和端口见[本地开发指南](development-local-campus.md)。

在仓库根目录创建一个独立 Git 演练仓库。该目录取当前工作内容准备可追溯的演示版本，日常仓库与演示仓库各自独立。

```bash
demo_root="$(python3 infra/scripts/prepare-delivery-rehearsal.py)"
repo_root="$PWD"
delivery="$demo_root/repo/infra/scripts/local-delivery.py"
state="$demo_root/state"
python3 "$delivery" --state "$state" install-hook
```

## 1. 空环境部署

```bash
python3 "$delivery" --state "$state" pipeline v1.0.0-demo
curl -fsS http://127.0.0.1:5211/version
```

打开 [测试环境](http://127.0.0.1:5211/)。展示终端中的前端构建、后端 PostgreSQL 测试和部署记录。测试数据库从空库初始化至 `0011_local_mail_and_checkin`，版本页显示 Git 提交以及应用和数据库的 Schema 版本。

## 2. 提交并触发流水线

在发布升级前，先发布基线并经页面同源接口创建一条学生预约。终端出现审批提示时输入 `v1.0.0-demo`。

```bash
python3 "$delivery" --state "$state" release v1.0.0-demo
python3 "$repo_root/infra/scripts/verify-release-record.py" \
  http://127.0.0.1:5212 "$demo_root/record.json" --create

python3 "$repo_root/infra/scripts/prepare-delivery-rehearsal.py" --stage-candidate "$demo_root"
git -C "$demo_root/repo" diff --stat
git -C "$demo_root/repo" add backend infra/release-compatibility.json
git -C "$demo_root/repo" -c user.name='Campus rehearsal' -c user.email='rehearsal@campus.test' \
  commit -m 'demo: index the repair release queue'
git -C "$demo_root/repo" tag v1.1.0-demo
```

提交后，Git 的 `post-commit` 钩子调用同一流水线。现场观察构建和测试输出。测试通过后自动部署测试环境。用 `curl -fsS http://127.0.0.1:5211/version` 核对它已经运行新提交。

## 3. Schema 演进

`0012_pending_repair_release` 为待确认释放的报修工单增加按到期时间排序的部分索引。Alembic 在运行应用前执行迁移。测试环境的部署日志记录 `0011 → 0012`，集成测试会先建旧库并写入合成资料，再执行升级并核对数据。

```bash
cat "$state/test/history.jsonl"
```

## 4. 生产演练发布与回退

打开 [生产演练环境](http://127.0.0.1:5212/)。上线和回退时分别在审批提示输入拟切换的 Git tag。

```bash
python3 "$delivery" --state "$state" release v1.1.0-demo
python3 "$repo_root/infra/scripts/verify-release-record.py" \
  http://127.0.0.1:5212 "$demo_root/record.json"

python3 "$delivery" --state "$state" rollback v1.0.0-demo
python3 "$repo_root/infra/scripts/verify-release-record.py" \
  http://127.0.0.1:5212 "$demo_root/record.json"

curl -fsS http://127.0.0.1:5212/version
cat "$state/production-rehearsal/history.jsonl"
```

回退使用以前构建通过的应用产物。兼容性清单记录了旧应用可以使用新增索引后的数据库，因此回退时保留 Schema `0012` 及业务数据。演示时对比应用版本、数据库版本和同一条预约的完整响应。

## 5. 跨模块链路

在测试环境用管理员账号提交整室申请，两名审批员按顺序审批，再以学生账号打开座位查询。对同一教室和时间段，M1 显示整室占用。管理员上报故障后演示维修下架，验收后单独解除维修限制。管理员在预约运营中按教室查看两条来源的状态记录。

也可现场运行真实 HTTP 验收，终端会打印两个业务来源 ID 和最终确认结果。

```bash
CAMPUS_LOCAL_HUB_URL=http://127.0.0.1:18110 \
CAMPUS_LOCAL_M1_URL=http://127.0.0.1:18111 \
CAMPUS_LOCAL_INBOX_URL=http://127.0.0.1:8211 \
  python3 "$repo_root/infra/scripts/verify-local-campus.py"
```

现场用教室终端账号从「管理员工作台 → 预约运营」选择 `A101`，开启终端展示。该演示账号只授权一间自习室，页面会自动选中。展示会在验证码失效时重新取码。用学生账号在签到窗口内录入该码。展示前可提前准备当场进入签到窗口的预约，签到窗口为开始前 15 分钟至开始后 15 分钟。

脚本还可以展示 M1 定时规则。它在隔离测试库中给同一条预约按顺序执行开始前 15 分钟、开始后 10 分钟、开始后 15 分钟的真实后台任务，并检查本地邮箱、座位释放和唯一违约记录。

```bash
python3 "$repo_root/infra/scripts/verify-local-reminders.py" "$state"
```

演练网络故障时在同一测试环境运行 `python3 "$repo_root/infra/scripts/verify-local-recovery.py" "$state"`。脚本暂停 M1，观察 M2 占用待确认，再恢复 M1，验证 M2 用原操作标识重试并写回。默认等待首次重试约一分钟。

结束时运行 `python3 "$delivery" --state "$state" stop`。该命令停止演练服务，保留数据库与日志以便复查。

## 工程过程

展示测试失败时没有生成发布产物，跨模块和 Schema 变更由成员检查差异及测试结果。课堂展示的生产演练确认由现场负责人完成。GitHub Actions 在推送及 PR 时运行仓库现有检查。如从 GitHub 或华为云实际交付，先配置各自的环境、审批权限与发布目标。
