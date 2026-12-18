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

The servers name the yes/no question type `noul`; the extension translates it to pi's `bool` in both directions. `state` must be an object.

Images are not sent: the models are registered with text input only.
