export const departments = {
  cs: "计算机（CS）",
  physics: "物理",
  law: "法学",
  literature: "文学",
  math: "数学",
  chemistry: "化学",
};

export function departmentName(id?: string | null) {
  if (!id) return "";
  return departments[id as keyof typeof departments] ?? id;
}

export function roomCategory(scope?: "campus" | "department", department?: string | null) {
  if (scope === "campus") return "普通教室";
  if (scope === "department") return `院系专用自习室 · ${departmentName(department)}`;
  return "";
}
