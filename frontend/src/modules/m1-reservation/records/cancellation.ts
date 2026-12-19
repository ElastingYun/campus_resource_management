import { readonly, shallowReactive } from "vue";
import { isIdentifier } from "../booking/models";
import type { ReservationReceipt } from "../booking/models";
import { matchesReservation, RecordsError } from "./models";
import type { RecordsGateway } from "./models";

export function createCancellation(
  gateway: RecordsGateway,
  owner: string,
  actor: () => string | null,
  checkingIn: (id: string) => boolean,
) {
  const state = shallowReactive({
    phase: "idle" as
      | "idle"
      | "submitting"
      | "checking"
      | "unknown"
      | "rejected"
      | "resolved",
    result: null as ReservationReceipt | null,
    message: "",
  });
  let original: ReservationReceipt | undefined;
  const pending = () =>
    ["submitting", "checking", "unknown"].includes(state.phase);
  const unknown = () => {
    state.phase = "unknown";
    state.message = "取消结果尚未确认。请查询原预约，避免重复提交。";
  };
  function resolve(latest: ReservationReceipt) {
    state.message =
      latest.status === "cancelled" && latest.cancelReason === "user_cancelled"
        ? "已核实取消成功。"
        : latest.status === "checked_in"
          ? "预约已签到，无法取消。"
          : "预约已结束或取消，请查看最新记录。";
    state.phase = "resolved";
    state.result = { ...latest };
    original = undefined;
  }
  async function verify() {
    if (!original || actor() !== owner) {
      unknown();
      return;
    }
    state.phase = "checking";
    state.message = "正在查询原预约的取消结果。";
    try {
      const latest = await gateway.read(original.id, owner);
      if (
        actor() === owner &&
        matchesReservation(latest, original) &&
        latest.status !== "booked"
      ) {
        resolve(latest);
      } else {
        unknown();
      }
    } catch {
      unknown();
    }
  }
  return {
    state: readonly(state),
    get pending() {
      return pending();
    },
    get targetId() {
      return actor() === owner ? original?.id : undefined;
    },
    blocks(id: string) {
      return (pending() && original?.id === id) || state.result?.id === id;
    },
    async submit(item: ReservationReceipt) {
      if (
        !gateway.cancel ||
        actor() !== owner ||
        pending() ||
        state.result?.id === item.id ||
        checkingIn(item.id) ||
        !isIdentifier(item.id) ||
        item.status !== "booked"
      ) {
        return;
      }
      original = { ...item };
      state.result = null;
      state.phase = "submitting";
      state.message = "正在提交取消预约。";
      try {
        const latest = await gateway.cancel(original.id, owner);
        if (
          actor() === owner &&
          matchesReservation(latest, original) &&
          latest.status === "cancelled" &&
          latest.cancelReason === "user_cancelled"
        ) {
          resolve(latest);
          return;
        }
      } catch (error) {
        if (
          actor() === owner &&
          error instanceof RecordsError &&
          !error.uncertain
        ) {
          original = undefined;
          state.phase = "rejected";
          state.message = error.message;
          return;
        }
      }
      await verify();
    },
    async recover() {
      if (state.phase === "unknown" && actor() === owner) await verify();
    },
  };
}
