# pi mini extensions

Small single-file pi extensions. Copy one into the pi extensions directory of the agent configuration and run `/reload`.

## systemone-models.ts

Registers System One decision models as pi `classifier` models, so agents with the `codemode` tool can call them with `models.classify()`.

| Provider | Model ids | Environment |
|---|---|---|
| `elephant-local` | `elephant-1` | `ELEPHANT_BASE_URL`, optional, defaults to `http://localhost:8000` |
| `systemone-remote` | the ids in `SYSTEMONE_REMOTE_MODELS`, as `id` or `id:contextWindow`, comma separated | `SYSTEMONE_REMOTE_BASE_URL`, `SYSTEMONE_REMOTE_API_KEY` and `SYSTEMONE_REMOTE_MODELS`, all required |

The servers name the yes/no question type `noul`; the extension translates it to pi's `bool` in both directions. `state` must be an object.

```js
const m = await models.getModelOfType("classifier", "elephant-local", "elephant-1");
const r = await models.classify(m, {
  state: { text: "Checkout fails for every customer." },
  questions: { urgent: { type: "bool", instructions: "Is this urgent?",
    criteria: { true: "urgent", false: "not urgent" } } },
});
```

Images are not sent: the models are registered with text input only.
