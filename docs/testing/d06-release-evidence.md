# D-06 · Compose 镜像版本与回退预检

关联 [#117](https://github.com/ElastingYun/campus_resource_management/issues/117)，对应 [ENG-03、AC-08](../requirements/target-requirements-v1.md)。适用于独立 Compose 项目和同一台 Docker 主机。[课堂发布演练](../final-demonstration.md)继续使用本机应用产物。

## 获取运行证据

Engineering CI 的 Compose 作业先运行回退规则测试，再构建容器、执行迁移、登录、断库和恢复检查。通过后，日志和作业摘要输出 JSON。普通分支和 PR 记录检出的提交，PR 可能检出 GitHub 的测试合并提交。只有推送匹配的版本 tag 才记录该 tag。临时运行器结束后不保留镜像。

本地手动复核时，先按[运行说明](../development.md)配置合成环境。使用干净检出、独立项目名和空闲端口。构建前检查下列 Git 命令无输出，确认工作区与待验收提交一致。先设置 PROJECT 和现有版本 TAG，例如在演练仓库中使用 v1.0.0-demo。没有版本 tag 时省略 --tag 参数，只生成提交级证据。

```bash
git status --porcelain -- frontend backend infra .dockerignore
export CAMPUS_REVISION="$(git rev-parse --verify HEAD)"
docker compose -p "$PROJECT" -f infra/compose.yaml -f infra/compose.evidence.yaml \
  up --build --detach --wait --wait-timeout 180
python3 infra/scripts/release_evidence.py --project "$PROJECT" --tag "$TAG"
```

保存成功输出至工作树外受控的只读记录。前后端分别使用 campus-frontend 和 campus-backend，镜像标签为完整提交号。检查器比对 Git tag 指向、镜像 revision 标签、Docker 本地镜像 ID 与运行容器实际镜像，要求两项服务健康。后端查询 Alembic 唯一 head 与数据库实际版本并要求二者一致。任一步失败均返回非零退出码。

本记录中的 sha256 是 Docker 本地镜像 ID。远端仓库 manifest 摘要、可信构建签名与跨主机分发仍待发布方案确认。同一提交再次构建可能覆盖本地标签。保留先前镜像和可信记录，在验收结束前不要清理它们。

## 回退前核对

在当前版本仍健康且检出对应提交时，提供上次已验收的带 tag 记录。两版 tag 和对象须在本机 Git 仓库可读。

```bash
python3 infra/scripts/release_evidence.py --project "$PROJECT" --rollback-to "$PREVIOUS_JSON"
```

预检检查旧 tag、保留镜像与原记录一致，拒绝相同提交、缺失镜像和不健康的目标记录。Schema 相同可通过。跨版本仅按当前提交的 [兼容清单](../../infra/release-compatibility.json) 判断。例如数据库为 0012 时可使用获准的 0011 应用。目标 Schema 来自受信任的旧记录，不能将任意 JSON 用作批准依据。

此命令只读，不切换服务、不执行迁移、不降级数据库。预检通过仍须人工审批。实际切换、回退后原预约核对和生产发布另行验收。请勿对旧应用直接执行默认的升级迁移命令。

## 2026-12-23 本机验证

以 main ea798f9 为基线，Python 3.13、Ruff 0.17.3、PostgreSQL 17.11。AI 辅助实现、测试及记录，留待非作者复核。

- 仓库根目录执行 `python3 -m unittest discover -s infra/tests -v`，11 项通过。使用临时 Git 仓库、真实轻量和附注 tag，模拟 Docker 命令输出。覆盖工作区变化、tag 错位、镜像缺失或漂移、健康失败、迁移落后和回退边界。
- 临时副本移除运行镜像 ID 比对，test_rejects_running_image_drift 失败。恢复脚本后同一测试通过。
- 临时 PostgreSQL 仅开 Unix 套接字。迁移至 0011 后执行脚本内的 SCHEMA_QUERY，读到应用 0012、数据库 0011。连续执行两次 `python -m alembic upgrade head` 后读到两者均为 0012。实例已停止。
- `bash -n infra/scripts/ci-smoke.sh` 和 `ruff check infra/scripts/release_evidence.py infra/tests` 通过。工作流与 Compose 覆盖文件通过 YAML 解析。
- 本机缺 Docker，真实 Compose 检查以本次提交的 Actions 为准。未执行生产发布、镜像推送或真实应用切换。
