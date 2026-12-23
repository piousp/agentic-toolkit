# pi mini extensions

Small single-file pi extensions. Copy one into the pi extensions directory of the agent configuration and run `/reload`.

## systemone-models.ts

Registers System One decision models as pi `classifier` models, so agents with the `codemode` tool can call them with `models.classify()`.

| Provider | Model ids | Environment |
|---|---|---|
| `systemone` | `SYSTEMONE_MODEL` | `SYSTEMONE_BASE_URL`, `SYSTEMONE_API_KEY` and `SYSTEMONE_MODEL`, all required; `SYSTEMONE_CONTEXT_WINDOW`, optional, 32000 when absent |

The provider registers only when the three required variables are present. Its model carries the published field `decisionSeat: true` and the catalog keeps it, so a script finds the seat without reading the environment:

```js
const model = (await models.getAvailableOfType("classifier")).find((m) => m.decisionSeat === true);
const r = await models.classify(model, {
  state: { text: "Checkout fails for every customer." },
  questions: { urgent: { type: "bool", instructions: "Is this urgent?",
    criteria: { true: "urgent", false: "not urgent" } } },
});
```

The model declares pi's built-in decision API `typesafe-system-one`: the request, the `bool` translation to the wire type `noul` and the answer parsing are pi's. The extension only declares the provider and the seat, so it needs pi 1.11.0 or later, the first version with a built-in decision API to resolve. `SYSTEMONE_BASE_URL` may or may not end in `/v1`; the extension normalizes it before registering the provider. `state` must be an object.

Images are not sent: the models are registered with text input only.
