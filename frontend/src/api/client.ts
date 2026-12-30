// SPDX-License-Identifier: Apache-2.0
import createClient from "openapi-fetch";

import type { paths } from "./generated/schema";

/**
 * Typed fetch client generated from `api-spec/openapi.yaml` (foundation AD-9).
 * This is the only fetch entry point in the app — no hand-written `fetch` paths.
 */
export const apiClient = createClient<paths>({});
