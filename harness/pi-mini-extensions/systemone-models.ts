// @ts-nocheck
/**
 * System One decision models as pi `classifier` models.
 *
 * One provider, registered only when its environment is present:
 *   systemone  SYSTEMONE_BASE_URL, SYSTEMONE_API_KEY and SYSTEMONE_MODEL required;
 *              SYSTEMONE_CONTEXT_WINDOW optional, 32000 when absent
 *
 * The server speaks POST {baseUrl}/v1/systemone and names the yes/no question type
 * "noul", answering { type: "noul", noul: <P(true)> }; pi's public type is "bool",
 * so classify() translates in both directions.
 *
 * Every model of this provider carries the published field `decisionSeat: true`, which
 * the catalog keeps, so a script finds the seat without reading the environment:
 *   const model = (await models.getAvailableOfType("classifier")).find((m) => m.decisionSeat === true);
 *   const r = await models.classify(model, { state, questions });
 */
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const API = "systemone-http";
const ZERO_COST = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 };
const DEFAULT_CONTEXT_WINDOW = 32000;

function toWire(question) {
	if (question.type === "bool") {
		return { type: "noul", instructions: question.instructions };
	}
	return question;
}

function fromWire(question, answer) {
	if (!answer) throw new Error("missing answer");
	if (question.type === "bool") {
		const p = answer.noul ?? answer.probability;
		if (typeof p !== "number") throw new Error("bool answer without probability");
		return { type: "bool", probability: p };
	}
	return answer;
}

async function classify(model, context, options) {
	const result = {
		provider: model.provider,
		model: model.id,
		answers: {},
		stopReason: "stop",
	};
	try {
		const headers = { "content-type": "application/json", ...(model.headers ?? {}) };
		if (options?.apiKey) headers.authorization = `Bearer ${options.apiKey}`;
		const questions = Object.fromEntries(
			Object.entries(context.questions).map(([id, q]) => [id, toWire(q)]),
		);
		const response = await fetch(`${model.baseUrl.replace(/\/$/, "")}/v1/systemone`, {
			method: "POST",
			headers,
			body: JSON.stringify({ model: model.id, state: context.state, questions }),
			signal: options?.signal,
		});
		if (!response.ok) {
			throw new Error(`HTTP ${response.status}: ${(await response.text()).slice(0, 500)}`);
		}
		const data = await response.json();
		for (const [id, question] of Object.entries(context.questions)) {
			result.answers[id] = fromWire(question, data.answers?.[id]);
		}
		const usage = data.usage;
		if (usage) {
			const input = usage.input_tokens ?? 0;
			const output = usage.output_tokens ?? 0;
			result.usage = { input, output, totalTokens: input + output, cost: { total: 0 } };
		}
	} catch (error) {
		result.stopReason = options?.signal?.aborted ? "aborted" : "error";
		result.errorMessage = error instanceof Error ? error.message : String(error);
	}
	return result;
}

export default function (pi: ExtensionAPI) {
	const {
		SYSTEMONE_BASE_URL: baseUrl,
		SYSTEMONE_API_KEY: key,
		SYSTEMONE_MODEL: id,
		SYSTEMONE_CONTEXT_WINDOW: window,
	} = process.env;
	if (!baseUrl || !key || !id) return;
	pi.registerProvider("systemone", {
		baseUrl,
		apiKey: "$SYSTEMONE_API_KEY",
		models: [
			{
				type: "classifier",
				id,
				name: `${id} (systemone)`,
				api: API,
				baseUrl,
				input: ["text"],
				contextWindow: Number(window) || DEFAULT_CONTEXT_WINDOW,
				cost: ZERO_COST,
				decisionSeat: true,
			},
		],
		classifiers: { [API]: { classify } },
	});
}
