/**
 * The rejection vocabulary of the pipeline, declared once.
 *
 * Two families, and nothing else:
 *
 * - A domain rejection is recorded in the receipt and names why the request was
 *   refused: the state stays where it was, and the paths that caused it travel
 *   with the code.
 * - A protocol error is a transport-level refusal: the request never reaches the
 *   rules, so nothing is written at all.
 *
 * Both families are closed. The runtime list is the single declaration and the
 * union is derived from it, so a code cannot exist in one shape and not in the
 * other, and a producer or a consumer that needs a new code adds it here.
 */

/** Domain rejections raised by an objective guard. */
export const DOMAIN_REJECTION_CODES = [
  // Objective guards, measured outside the model.
  "BASELINE_FAILED",
  "WORKSPACE_MISMATCH",
  "EMPTY_DIFF",
  "DIFF_OUTSIDE_PATHS",
  "DIFF_INVALID",
  "CHECK_FAILED",
  "CHECK_TIMEOUT",
  "EVIDENCE_TOO_LARGE",
  // Recorded in the run document beside the transition, so it refuses nothing.
  "CHECK_DISAGREEMENT",
  // Artifact validation, rejected by the parsers.
  "TICKET_INVALID",
  "GOAL_INVALID",
  "DECISION_INVALID",
  "SCHEMA_UNSUPPORTED",
  // Worker tool boundaries, refused by the tool layer.
  "TOOL_REFUSED",
  "TOOL_ENV_MISSING",
  // Lifecycle transitions.
  "INVALID_TRANSITION",
  "RUN_COMPLETED",
  "HUMAN_APPROVAL_REQUIRED",
  "DERIVATION_PENDING",
  "TICKET_OUTSIDE_GOAL",
  "ATTEMPT_IN_FLIGHT",
  "OBJECTIVE_RECHECK_FAILED",
  "RESTART_LIMIT_REACHED",
  "REVIEW_BLOCKED",
  "MODEL_UNAVAILABLE",
  "DECISION_PENDING",
  "ROUND_PENDING",
  "ESCALATION_EXHAUSTED",
] as const;

/** A rejection that the receipt records. */
export type DomainRejectionCode = (typeof DOMAIN_REJECTION_CODES)[number];

/** Protocol errors: the request is refused before any rule runs. */
export const PROTOCOL_ERROR_CODES = [
  "RUN_BUSY",
  "REQUEST_ID_CONFLICT",
  "REVISION_CONFLICT",
  "STORE_INCONSISTENT",
] as const;

/** A refusal that mutates nothing. */
export type ProtocolErrorCode = (typeof PROTOCOL_ERROR_CODES)[number];
