# Worked Examples: Java

These are the blocks of [detection-examples.md](detection-examples.md) written in Java; read that
file first, because the block format, the priority reasoning and the filtered-out wording are the
same. The area-mode example and the N9 example there apply unchanged to Java. Counts use
`--include='*.java'` and paths follow the Maven layout.

## A1: Structural duplication (same algorithm, different type)

The branch adds `computeInvoiceTotal` to `src/main/java/shop/billing/InvoiceService.java`;
`computeRefundTotal`, identical except for its line type, already lives in the same file and the
branch does not touch it.

```java
// src/main/java/shop/billing/InvoiceService.java:41 (touched by this branch)
public static long computeInvoiceTotal(List<InvoiceLine> lines) {
  long total = 0;
  for (InvoiceLine line : lines) total += line.getAmount() * line.getQuantity();
  return total;
}

// src/main/java/shop/billing/InvoiceService.java:52 (pre-existing, untouched)
public static long computeRefundTotal(List<RefundLine> lines) {
  long total = 0;
  for (RefundLine line : lines) total += line.getAmount() * line.getQuantity();
  return total;
}
```

```markdown
#### [RF-1] A1 Structural duplication (same algorithm, different type): P1
- Evidence: `src/main/java/shop/billing/InvoiceService.java:41`, `src/main/java/shop/billing/InvoiceService.java:52` (2 occurrences, identical modulo type: `InvoiceLine` vs `RefundLine`; count: `grep -rnF "line.getAmount() * line.getQuantity()" --include='*.java' src/` -> 2 hits)
- Anchored in scope: `src/main/java/shop/billing/InvoiceService.java:41` (added hunk)
- Gate: passes; closest row N2 doesn't apply because both copies apply the same line-total rule, `getAmount() * getQuantity()` over the same two accessors, so a change to that rule changes both
- Refactor direction: one line-total method generic over a line type exposing amount and quantity (direction only, never the how)
```

The copy the branch adds is itself a root-cause line, which is what makes this P1 rather than P2.

## A2: Mutable internals escaping

The branch adds a class whose accessor hands out the live backing list.

```java
// src/main/java/shop/orders/OrderTracker.java:12 (touched by this branch)
public class OrderTracker {
  private final List<Order> pendingOrders = new ArrayList<>();

  public List<Order> getPending() {
    return pendingOrders;
  }
}
```

```markdown
#### [RF-1] A2 Mutable internals escaping: P1
- Evidence: `src/main/java/shop/orders/OrderTracker.java:15` (accessor), `src/main/java/shop/orders/OrderTracker.java:13` (field) (escapes: `List<Order>`, returned live with no copy)
- Anchored in scope: `src/main/java/shop/orders/OrderTracker.java:12-17` (added hunk)
- Gate: passes; closest row N3 doesn't apply because returning an unmodifiable copy is no harder to read than returning the live list
- Refactor direction: hand out an unmodifiable copy of the list and keep the backing list private (direction only, never the how)
```

## A3: null as domain absence

The branch adds a second call site that guards the same producer's return value.

```java
// src/main/java/shop/customers/CustomerLookup.java:77 (pre-existing producer, untouched)
public Customer findCustomerById(CustomerId id) {
  return repository.find(id).orElse(null);
}

// src/main/java/shop/customers/CustomerLookup.java:104 (touched by this branch; first guard)
Customer customer = lookup.findCustomerById(id);
if (customer != null) greet(customer);

// src/main/java/shop/orders/OrderService.java:33 (touched by this branch; second guard)
Customer found = customerLookup.findCustomerById(order.getCustomerId());
String label = found == null ? "unknown" : found.getName();
```

```markdown
#### [RF-1] A3 null as domain absence: P2
- Evidence: `src/main/java/shop/customers/CustomerLookup.java:77` (producer), `src/main/java/shop/customers/CustomerLookup.java:104`, `src/main/java/shop/orders/OrderService.java:33` (2 guards on the same producer's result; count: `grep -rnF ".findCustomerById(" --include='*.java' src/` -> 2 hits)
- Anchored in scope: `src/main/java/shop/customers/CustomerLookup.java:104`, `src/main/java/shop/orders/OrderService.java:33` (both added hunks)
- Gate: passes; closest row N6 doesn't apply because the absence is guarded at 2 call sites, not one
- Refactor direction: return `Optional<Customer>` so the absence is a case of the return type instead of `null` (direction only, never the how)
```

Mixed evidence: the root-cause line is the pre-existing producer, and the branch only adds
occurrences that reference it, so the priority follows the root cause and stays P2.

## A4: Duplicated dispatch over the same discriminator

The branch adds a second `switch` over the status field that already had one dispatch site.

```java
// src/main/java/shop/payments/PaymentStatus.java:3 (pre-existing, untouched: the discriminator's declaration)
static final int PENDING = 0, SETTLED = 1, FAILED = 2;

// src/main/java/shop/payments/PaymentView.java:22 (pre-existing dispatch, untouched)
switch (payment.getStatus()) {
  case PaymentStatus.PENDING: return "Pending";
  case PaymentStatus.SETTLED: return "Settled";
  case PaymentStatus.FAILED: return "Failed";
}

// src/main/java/shop/payments/PaymentNotifier.java:45 (touched by this branch; second dispatch, same discriminator)
switch (payment.getStatus()) {
  case PaymentStatus.PENDING: sendPendingEmail(payment); break;
  case PaymentStatus.SETTLED: sendReceiptEmail(payment); break;
  case PaymentStatus.FAILED: sendFailureEmail(payment); break;
}
```

`PaymentView.java` entered the run only through the occurrence count: the branch changes no symbol
that file defines or uses, so the file sits outside the 1-hop radius. Replacing the integer status
edits that file, so the fix exceeds the 1-hop context and lands in P3. The root-cause line, the
status constants' declaration, pre-exists, so the branch-added dispatch site alone could never
make it P1.

```markdown
#### [RF-1] A4 Duplicated dispatch over the same discriminator: P3
- Evidence: `src/main/java/shop/payments/PaymentView.java:22`, `src/main/java/shop/payments/PaymentNotifier.java:45` (2 dispatch sites over the same `getStatus()` discriminator, 3 variants each; count: `grep -rn "switch (payment\.getStatus())" --include='*.java' src/` -> 2 hits)
- Anchored in scope: `src/main/java/shop/payments/PaymentNotifier.java:45` (added hunk)
- Gate: passes; closest row N5 doesn't apply because the discriminator carries 3 variants, not 2 simple ones
- Refactor direction: replace the integer status code with a closed set of variants that carry their own payload and dispatch over it exhaustively (direction only, never the how)
```

## Excluded by the row's own clause

The branch adds `src/main/java/shop/orders/OrderNotFoundException.java`, a subclass that overrides
nothing.

```java
// src/main/java/shop/orders/OrderNotFoundException.java:3 (touched by this branch)
public class OrderNotFoundException extends RuntimeException {
  public OrderNotFoundException(String message) { super(message); }
}
```

This reads as A1 "Inheritance used for reuse, not variation", but the row's own `Does not count`
clause names a subclass the language requires, and Java throws only `Throwable` subclasses. It is
no candidate, so the gate is not consulted, and it goes to Filtered out with the clause quoted.

```markdown
### Filtered out
- A1 Inheritance used for reuse, not variation at `src/main/java/shop/orders/OrderNotFoundException.java:3`, excluded by its row's own clause: "Does not count: a subclass the framework or the language requires" (Java throws only `Throwable` subclasses)
```
