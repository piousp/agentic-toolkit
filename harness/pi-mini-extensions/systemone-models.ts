// @ts-nocheck
/**
 * System One decision models as pi `classifier` models.
 *
 * Providers (each registers only when its environment is present):
 *   elephant-local  ELEPHANT_BASE_URL (default http://localhost:8000), model elephant-1, no auth
 *   systemone-remote  SYSTEMONE_REMOTE_BASE_URL, SYSTEMONE_REMOTE_API_KEY and
 *                     SYSTEMONE_REMOTE_MODELS, a comma list of id or id:contextWindow
 *
 * Both speak POST {baseUrl}/v1/systemone. These servers name the yes/no question
 * type "noul" and answer { type: "noul", noul: <P(true)> }; pi's public type is
 * "bool", so classify() translates in both directions.
 *
 * Agents reach the models through the codemode tool:
 *   const m = await models.getModelOfType("classifier", "elephant-local", "elephant-1");
 *   const r = await models.classify(m, { state, questions });
 */
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const API = "systemone-http";
const ZERO_COST = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 };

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

function provider(baseUrl, apiKey, entries) {
	return {
		baseUrl,
		apiKey,
		models: entries.map(([id, name, contextWindow]) => ({
			type: "classifier",
			id,
			name,
			api: API,
			baseUrl,
			input: ["text"],
			contextWindow,
			cost: ZERO_COST,
		})),
		classifiers: { [API]: { classify } },
	};
}

export default function (pi: ExtensionAPI) {
	pi.registerProvider(
		"elephant-local",
		provider(process.env.ELEPHANT_BASE_URL || "http://localhost:8000", "none", [
			["elephant-1", "Elephant-1 (local)", 32000],
		]),
	);

	const { SYSTEMONE_REMOTE_BASE_URL: url, SYSTEMONE_REMOTE_API_KEY: key, SYSTEMONE_REMOTE_MODELS: list } = process.env;
	if (url && key && list) {
		const entries = list
			.split(",")
			.map((item) => item.trim())
			.filter(Boolean)
			.map((item) => {
				const [id, window] = item.split(":");
				return [id, `${id} (remote)`, Number(window) || 32000];
			});
		pi.registerProvider("systemone-remote", provider(url, "$SYSTEMONE_REMOTE_API_KEY", entries));
	}
}
