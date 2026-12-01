# Worked Examples: Scala

These are the blocks of [detection-examples.md](detection-examples.md) written in Scala 2: read
that file first, the block format, the gate, the priority reasoning and the area-mode and N9
examples there apply unchanged. Each example pairs the before-snippet as it appears in a branch's
diff with the exact block the run emits, in diff mode. Counts use `--include='*.scala'`, and paths
follow the sbt layout (`src/main/scala`). These blocks are for Scala 2 sources; a `.scala` file that
uses Scala 3-only syntax is read with the generic cues, as the last example shows.

## A1: Structural duplication (same algorithm, different type)

The branch adds `invoiceTotal` to `src/main/scala/shop/billing/InvoiceService.scala`;
`refundTotal`, identical except for its line type, already lives in the same file and the branch
does not touch it.

```scala
// src/main/scala/shop/billing/InvoiceService.scala:12 (touched by this branch)
def invoiceTotal(lines: List[InvoiceLine]): BigDecimal =
  lines.map(line => line.amount * line.quantity).sum

// src/main/scala/shop/billing/InvoiceService.scala:15 (pre-existing, untouched)
def refundTotal(lines: List[RefundLine]): BigDecimal =
  lines.map(line => line.amount * line.quantity).sum
```

```markdown
#### [RF-1] A1 Structural duplication (same algorithm, different type): P1
- Evidence: `src/main/scala/shop/billing/InvoiceService.scala:12`, `src/main/scala/shop/billing/InvoiceService.scala:15` (2 occurrences, identical modulo type: `InvoiceLine` vs `RefundLine`; count: `grep -rnF "line.amount * line.quantity" --include='*.scala' src/` -> 2 hits)
- Anchored in scope: `src/main/scala/shop/billing/InvoiceService.scala:12` (added hunk)
- Gate: passes; closest row N2 doesn't apply because both copies apply the same line-total rule, `amount * quantity` over the same two fields, so a change to that rule changes both
- Refactor direction: one line-total function generic over a type carrying `amount` and `quantity` (direction only, never the how)
```

The copy the branch adds is itself a root-cause line, which is what makes this P1 rather than P2.

## A2: Mutable internals escaping

The branch adds a class whose accessor hands out the live backing buffer.

```scala
// src/main/scala/shop/orders/OrderTracker.scala:12 (touched by this branch)
class OrderTracker {
  private val pendingOrders = mutable.ListBuffer.empty[Order]

  def pending: mutable.ListBuffer[Order] = pendingOrders
}
```

```markdown
#### [RF-1] A2 Mutable internals escaping: P1
- Evidence: `src/main/scala/shop/orders/OrderTracker.scala:15` (accessor), `src/main/scala/shop/orders/OrderTracker.scala:13` (field) (escapes: `mutable.ListBuffer[Order]`, returned live with no copy)
- Anchored in scope: `src/main/scala/shop/orders/OrderTracker.scala:12-16` (added hunk)
- Gate: passes; closest row N3 doesn't apply because returning an immutable `List[Order]` snapshot is no harder to read than returning the live buffer
- Refactor direction: hand out an immutable snapshot (`List[Order]`) and keep the backing buffer private (direction only, never the how)
```

The field is private, so no second row fires here; the accessor is the single root-cause line.

## A3: null as domain absence

The branch adds two call sites that guard the same producer's return value.

```scala
// src/main/scala/shop/customers/CustomerLookup.scala:77 (pre-existing producer, untouched)
def findCustomerById(id: CustomerId): Customer = repository.find(id).orNull

// src/main/scala/shop/customers/CustomerLookup.scala:104 (touched by this branch; first guard)
val customer = lookup.findCustomerById(id)
if (customer != null) greet(customer)

// src/main/scala/shop/orders/OrderService.scala:33 (touched by this branch; second guard)
val found = customerLookup.findCustomerById(order.customerId)
val label = Option(found).map(_.name).getOrElse("unknown")
```

```markdown
#### [RF-1] A3 null as domain absence: P2
- Evidence: `src/main/scala/shop/customers/CustomerLookup.scala:77` (producer), `src/main/scala/shop/customers/CustomerLookup.scala:104`, `src/main/scala/shop/orders/OrderService.scala:33` (2 guards on the same producer's result; count: `grep -rnF ".findCustomerById(" --include='*.scala' src/` -> 2 hits)
- Anchored in scope: `src/main/scala/shop/customers/CustomerLookup.scala:104`, `src/main/scala/shop/orders/OrderService.scala:33` (both added hunks)
- Gate: passes; closest row N6 doesn't apply because the absence is guarded at 2 call sites, not one
- Refactor direction: return `Option[Customer]` so the absence is a case of the return type (direction only, never the how)
```

Mixed evidence: the root-cause line is the pre-existing producer, and the branch only adds
occurrences that reference it, so the priority follows the root cause and stays P2.

## A4: Duplicated dispatch over the same discriminator

The branch adds a second `match` over the status field that already had one dispatch site.

```scala
// src/main/scala/shop/payments/Payment.scala:3 (pre-existing, untouched: the discriminator's declaration)
object PaymentStatus {
  val Pending = 0
  val Settled = 1
  val Failed = 2
}
final case class Payment(amount: Cents, status: Int) // one of the PaymentStatus values

// src/main/scala/shop/payments/PaymentView.scala:22 (pre-existing dispatch, untouched)
payment.status match {
  case PaymentStatus.Pending => "Pending"
  case PaymentStatus.Settled => "Settled"
  case PaymentStatus.Failed  => "Failed"
}

// src/main/scala/shop/payments/PaymentNotifier.scala:45 (touched by this branch; second dispatch, same discriminator)
payment.status match {
  case PaymentStatus.Pending => sendPendingEmail(payment)
  case PaymentStatus.Settled => sendReceiptEmail(payment)
  case PaymentStatus.Failed  => sendFailureEmail(payment)
}
```

`PaymentView.scala` entered the run only through the occurrence count: the branch changes no
symbol that file defines or uses, so the file sits outside the 1-hop radius. Replacing the integer
status edits that file, so the fix exceeds the 1-hop context and lands in P3. The root-cause line,
the status field's declaration, pre-exists, so the branch-added dispatch site alone could never
make it P1.

```markdown
#### [RF-1] A4 Duplicated dispatch over the same discriminator: P3
- Evidence: `src/main/scala/shop/payments/PaymentView.scala:22`, `src/main/scala/shop/payments/PaymentNotifier.scala:45` (2 dispatch sites over the same `status` discriminator, 3 variants each; count: `grep -rn "payment\.status match" --include='*.scala' src/` -> 2 hits)
- Anchored in scope: `src/main/scala/shop/payments/PaymentNotifier.scala:45` (added hunk)
- Gate: passes; closest row N5 doesn't apply because the discriminator carries 3 variants, not 2 simple ones
- Refactor direction: replace the integer status code with a sealed trait of variants that carry their own payload and match over it exhaustively (direction only, never the how)
```

## Excluded by the row's own clause: a logger on an object singleton

The branch adds `place`, which logs through the shared logger of an `object`.

```scala
// src/main/scala/shop/orders/OrderPlacer.scala:8 (touched by this branch)
def place(order: Order): Receipt = {
  OrderService.log.info(s"placing ${order.id}")
  Receipt(order.id, order.total)
}
```

The `OrderService.log` read matches the cue for A2 "Hidden dependency on ambient state", but its
only use is to emit an effect no caller observes through the return value or a mutated field, so
the row's own clause removes it before the gate. It lands as one Filtered out line, never a
Finding.

```markdown
### Filtered out
- A2 Hidden dependency on ambient state at `src/main/scala/shop/orders/OrderPlacer.scala:9`, excluded by its row's own clause: "Does not count: a dependency whose only use is to emit an effect no caller observes through the return value or a mutated field (a logger, a counter, a tracer)" (`OrderService.log.info` only writes a log line)
```

## Mixed-language diff, with a Scala 3 file

The branch touches six files: `OrderTracker.scala` (the A2 case above), `LegacyCart.java`,
`PriceOrdering.scala`, `build.sbt`, `scripts/seed.sc` and `README.md`. Each file is classified by
its own extension. `LegacyCart.java` is read with the Java cues; `PriceOrdering.scala` declares a
`given` instance, which is Scala 3-only syntax, so it is read with the generic cues, and so are
`build.sbt` and `scripts/seed.sc`, whose extensions no row of the scope table maps; none of the
three shows the shape of a row. `README.md` is docs, not code, so it is `out of language scope`.

```java
// src/main/java/shop/cart/LegacyCart.java:6 (touched by this branch)
public class LegacyCart {
  public List<Item> items = new ArrayList<>();

  public void add(Item item) {
    items.add(item);
  }
}
```

```scala
// src/main/scala/shop/pricing/PriceOrdering.scala:4 (touched by this branch)
given Ordering[Price] = Ordering.by(_.cents)
```

The full report, in diff mode. The two candidates are in different languages and so never merge,
even though both concern a mutable collection.

```markdown
## Refactor Candidates: feature/cart-tracking

### Scope
- Diff: git diff main...HEAD | Base: main
- Files in scope: 6 | Context files read (1-hop): 0
- Coverage: complete
- Out of language scope: README.md

### Findings

#### [RF-1] A2 Public mutable field: P1
- Evidence: `src/main/java/shop/cart/LegacyCart.java:7` (`items` is a non-final public field, mutated by `LegacyCart.add` at `src/main/java/shop/cart/LegacyCart.java:10`)
- Anchored in scope: `src/main/java/shop/cart/LegacyCart.java:7` (added hunk)
- Gate: passes; closest row N3 doesn't apply because a private field behind the existing `add` method is no harder to read than the public one
- Refactor direction: make the field private and final, and let `add` be the only way to change it (direction only, never the how)

#### [RF-2] A2 Mutable internals escaping: P1
- Evidence: `src/main/scala/shop/orders/OrderTracker.scala:15` (accessor), `src/main/scala/shop/orders/OrderTracker.scala:13` (field) (escapes: `mutable.ListBuffer[Order]`, returned live with no copy)
- Anchored in scope: `src/main/scala/shop/orders/OrderTracker.scala:12-16` (added hunk)
- Gate: passes; closest row N3 doesn't apply because returning an immutable `List[Order]` snapshot is no harder to read than returning the live buffer
- Refactor direction: hand out an immutable snapshot (`List[Order]`) and keep the backing buffer private (direction only, never the how)

### Unresolved (needs out-of-scope evidence)
- (none)

### Filtered out
- (none)

### Summary: 2 candidates (2 P1, 0 P2, 0 P3), 0 unresolved, 0 filtered out
```

RF-1 is judged with the Java cues and RF-2 with the Scala cues; neither counts the other's file as
evidence or as an occurrence, and no candidate lists a file of the other language.
