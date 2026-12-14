import type {
  ReferenceStatusV1,
  ReferenceStatusV2,
} from "@/core/evaluation/result-types";

export function referenceStatusOptions(
  schema: string,
): readonly (ReferenceStatusV1 | ReferenceStatusV2)[] {
  if (schema === "qa-json-plan.v1" || schema === "qa-json-plan.v2")
    return ["provided", "absent"];
  if (schema === "qa-json-plan.v3" || schema === "qa-json-plan.v4")
    return ["not_provided", "candidate", "approved", "rejected", "revoked"];
  return [];
}
