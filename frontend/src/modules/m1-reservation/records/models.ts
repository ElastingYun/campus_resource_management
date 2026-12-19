import type { ReservationReceipt } from "../booking/models";

export type ReservationStatus = ReservationReceipt["status"];
export interface RecordQuery {
  status: ReservationStatus | "";
  limit: number;
  offset: number;
}
export interface ReservationPage {
  items: ReservationReceipt[];
  limit: number;
  offset: number;
}
export interface Violation {
  id: string;
  reservationId: string;
  reason: string;
  occurredAt: string;
  corrected?: boolean;
}
export interface RecordsGateway {
  mode: "prototype" | "live" | "unconfigured";
  currentActorId(): string | null;
  list(
    query: RecordQuery,
    actorId: string,
    signal?: AbortSignal,
  ): Promise<ReservationPage>;
  read(
    id: string,
    actorId: string,
    signal?: AbortSignal,
  ): Promise<ReservationReceipt>;
  cancel?(id: string, actorId: string): Promise<ReservationReceipt>;
  violations(actorId: string, signal?: AbortSignal): Promise<Violation[]>;
  checkIn(
    id: string,
    code: string,
    actorId: string,
    signal?: AbortSignal,
  ): Promise<ReservationReceipt>;
}
export class RecordsError extends Error {
  constructor(
    message: string,
    readonly uncertain = false,
  ) {
    super(message);
  }
}

export function matchesReservation(
  latest: ReservationReceipt,
  original: ReservationReceipt,
): boolean {
  return (
    latest.id === original.id &&
    latest.seatId === original.seatId &&
    latest.roomId === original.roomId &&
    Date.parse(latest.startAt) === Date.parse(original.startAt) &&
    Date.parse(latest.endAt) === Date.parse(original.endAt)
  );
}
