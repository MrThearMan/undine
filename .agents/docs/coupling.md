# Coupling

Pick the loosest coupling that fits the relationship. Looser than the relationship needs adds an
abstraction that carries no meaning. Tighter spreads one change across many files.

Coupling has two axes. Mechanism is how the parts touch. Reason is why a change in one
reaches the other. Name both before changing shared code.

## Mechanism, strongest first

- Content: one part reads or writes another's internals. Private attributes, `_`-prefixed names, monkey-patching, reaching through an object into its members.
- Common: parts share mutable global state. Module-level dicts, singletons, thread locals.
- External: parts share a format, protocol, or schema imposed from outside. Neither side owns the change.
- Control: a caller passes a flag that picks the callee's branch, so the caller holds the callee's structure.
- Stamp: a caller passes a whole object where the callee uses two fields, so the callee holds the whole shape.
- Data: the callee takes exactly the values it uses. This is the target.

## Reason

- Functional: the parts implement pieces of one behavior, so a change to that behavior lands in both.
- Semantic: the parts share one domain concept, so a change in what the concept means lands in both.
- Development: a change to one part forces an edit to the other. This is the cost while writing code.
- Operational: one part cannot run without the other. This is the cost at runtime.
- Incidental: the parts share no behavior and no concept. The link is an accident of how the code grew. Delete it rather than manage it.

## Chains

Coupling composes. A view stamp-coupled to a serializer that is semantically coupled to a model
means a change in the model's meaning reaches the view. Follow the chain before changing a shared
type. What must change is the whole chain, not the direct caller.

Distance sets the price. A strong link inside one module is cheap, because the whole chain is in
front of you. The same link across a package boundary carries the change further at every step.

## Choosing strength

Judge by volatility: how often the interface has changed, and how often it is expected to change.

- Stable interface: couple directly and strongly. An abstraction here is one more layer to read through.
- Volatile interface: put an abstraction between the parts, so the change stops at the abstraction instead of reaching every caller.

Practicality beats purity. A strong coupling that is easy to read and easy to find beats an
indirection that hides where the behavior lives.
