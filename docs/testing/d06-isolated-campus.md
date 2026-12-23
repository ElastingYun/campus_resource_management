# D-06 独立全栈验收

[任务 #121](https://github.com/ElastingYun/campus_resource_management/issues/121) · ENG-01 / ENG-02 / AC-06 / AC-08

在一次性非 root 工作机使用 Python 3.13、uv、Node 22、PostgreSQL 17 命令行工具、OpenSSL 和 Git。根目录执行 `python3 infra/scripts/isolated_campus.py --browser`。浏览器验收使用已安装的 Chrome。不带该选项仅跑全栈 HTTP 验收。

脚本导出 HEAD，忽略未提交文件。按锁文件构建课堂前端，启动独立的 PostgreSQL、Hub、M1、后台任务、测试邮件及静态服务。仅使用回环 15231 和 18310 至 18313。占用端口时退出，不停止已有进程。应用不继承调用方的数据库、代理、服务地址或凭据。核对本次运行 ID、版本与就绪状态后才执行合成用户写入。成功或验收失败均通知本次启动器清理。强制断电或 SIGKILL 不能保证清理，使用可销毁工作机。

## 常驻测试机

[systemd 示例](../../infra/systemd/campus-d06.service) 专用于独立测试站。它与一次性验收使用相同端口，请勿在同一主机并行运行。使用没有登录权限的专用账号 campusd06。仅管理员可写发布目录和工具目录。/opt/campus-d06 下需要 tools/python、tools/pg、tools/uv、专用 home 和 data，current 指向带 release.json、frontend/dist 和后端源码的独立版本目录。预置锁定依赖的离线 uv 缓存，不从其他站点继承环境或数据库。预构建版本启动无需 npm。

审核目标路径、端口和系统资源后，由管理员仅安装本单元。检查 /version 中的环境为 d06-staging，核对提交、数据库版本及 /health/ready。仅通过受控隧道访问，不配置公共路由。脚本使用合成演示账号，不能面向公网。变更时仅操作 campus-d06，切换前必须核对迁移兼容性。切勿把一次性验收直接指向常驻站点。

## 2026-12-23 验证

在 macOS 独立目录导出 ea798f9。Node 22.16.0、Python 3.13.2、PostgreSQL 17.11。初次 12 项浏览器用例通过，2 项需开启独立可写模式。限定临时测试实例后启用该模式，复测桌面和移动 14 项全部通过。真实 HTTP 验收覆盖 M2 个人预约冲突、占用与释放、M3 叠加及恢复、M1 来源记录、邮件与权限。已停止临时进程并清理。

`python3 -m unittest discover -s infra/tests -v` 中 4 项隔离测试通过。端口冲突测试最初使用 macOS 不支持的 SO_ACCEPTCONN，改为实际回环连接收发。Ruff 检查新增文件、bash -n 和 git diff --check 通过。AI 辅助实现和验证，业务规则、API 和迁移未变。常驻站验证单独记录。
