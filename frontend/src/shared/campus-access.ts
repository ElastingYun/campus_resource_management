/** Workspace links use the capabilities in the authenticated campus session. */
export function campusAccess(permissions: readonly string[]) {
  const has = (...values: string[]) =>
    values.some((permission) => permissions.includes(permission));
  const student = has("m1:reservation:use");
  const resources = has("resources.read", "auth.manage");
  const repairWork = has("m3.assign", "m3.start", "m3.accept");
  const operations = has(
    "m1:ops:view",
    "m1:checkin_code:view",
    "m1:settings:manage",
    "m1:violations:correct",
  );
  const review = has("m2.review", "m2.read_all", "m2.revoke");
  const admin = resources || repairWork || operations || review;
  const roles = [
    has("resources.manage") && "教室管理员",
    has("m1:ops:view", "m1:settings:manage", "m1:violations:correct") && "预约运营管理员",
    has("review.first") && "一级审批管理员",
    has("review.second") && "二级审批管理员",
    review && !has("review.first", "review.second") && "整室审批管理员",
    has("m3.assign") && "维修派单管理员",
    has("m3.start") && "维修管理员",
    has("m3.accept") && "维修验收管理员",
    has("m1:checkin_code:view") && "教室签到终端管理员",
  ].filter(Boolean);
  const actions = [
    has("auth.manage") && "维护账号与权限",
    has("resources.read") && "查看教室和座位",
    has("resources.manage") && "上架、停用教室与座位并维护开放规则",
    has("resources.create") && "新增教室",
    has("m2.submit") && "提交整室申请",
    review && "查看整室申请或处理授权审批",
    has("m3.create") && "上报教室故障",
    repairWork && "处理授权的维修工单",
    has("m1:ops:view") && "查看预约统计与状态来源",
    has("m1:settings:manage") && "维护预约规则",
    has("m1:violations:correct") && "更正误记的违约",
    has("m1:checkin_code:view") && "展示教室签到码",
  ].filter((action): action is string => typeof action === "string");
  return {
    student,
    admin,
    roleLabel: has("auth.manage") ? "系统管理员" : roles.join("、") || "校园资源管理员",
    actions,
    canEditResources: has("resources.manage"),
    resources,
    repairs: admin && (repairWork || has("m3.create", "m3.read_own")),
    operations,
    review,
    apply: admin && has("m2.submit"),
  };
}
