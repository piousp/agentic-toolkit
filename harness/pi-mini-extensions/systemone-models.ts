// @ts-nocheck
/**
 * System One decision models as pi `classifier` models.
 *
 * One provider, registered only when its environment is present:
 *   systemone  SYSTEMONE_BASE_URL, SYSTEMONE_API_KEY and SYSTEMONE_MODEL required;
 *              SYSTEMONE_CONTEXT_WINDOW optional, 32000 when absent
 *
 * The model declares pi's built-in decision API `typesafe-system-one`, which posts to
 * {baseUrl}/systemone and translates pi's `bool` question to the wire type `noul` and
 * back. pi resolves that API because the provider carries no classifier of its own, so
 * this file needs pi 1.11.0 or later. SYSTEMONE_BASE_URL may or may not end in `/v1`.
 *
 * Every model of this provider carries the published field `decisionSeat: true`, which
 * the catalog keeps, so a script finds the seat without reading the environment:
 *   const model = (await models.getAvailableOfType("classifier")).find((m) => m.decisionSeat === true);
 *   const r = await models.classify(model, { state, questions });
 */
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const API = "typesafe-system-one";
const ZERO_COST = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 };
const DEFAULT_CONTEXT_WINDOW = 32000;

function systemOneBaseUrl(raw) {
	const base = raw.replace(/\/+$/, "");
	return base.endsWith("/v1") ? base : `${base}/v1`;
}

export default function (pi: ExtensionAPI) {
	const {
		SYSTEMONE_BASE_URL: baseUrl,
		SYSTEMONE_API_KEY: key,
		SYSTEMONE_MODEL: id,
		SYSTEMONE_CONTEXT_WINDOW: window,
	} = process.env;
	if (!baseUrl || !key || !id) return;
	const base = systemOneBaseUrl(baseUrl);
	pi.registerProvider("systemone", {
		baseUrl: base,
		apiKey: "$SYSTEMONE_API_KEY",
		models: [
			{
				type: "classifier",
				id,
				name: `${id} (systemone)`,
				api: API,
				baseUrl: base,
				input: ["text"],
				contextWindow: Number(window) || DEFAULT_CONTEXT_WINDOW,
				cost: ZERO_COST,
				decisionSeat: true,
			},
		],
	});
}
