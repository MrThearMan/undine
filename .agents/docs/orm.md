# Django ORM traps

Code that reaches the database must not make queries per row. Look for these traps when you write
or review such code. `docs/optimizer.md` explains how the optimizer fetches data for a query.

- A loop that makes a query per row: `get()`, `refresh_from_db()`, `get_or_create()`, or reading a relation
  that is not fetched.
- A missing, extra or wrong `select_related`, `prefetch_related` or `only`.
- A field that `.only()` leaves out, which the code reads later. It makes one query per row.
- A `.filter()`, `.exclude()` or `.order_by()` on a prefetched relation. It skips the prefetch cache and
  makes a new query. `.first()` does too when the relation has no ordering.
- `obj.fk.id` where `obj.fk_id` is enough.
- A custom resolver or a permission check that reads model data which the query did not ask for,
  without an `optimize` method that adds it.
- An annotation or a filter callback on a relation that is not promoted to a prefetch.
  See "Promotion to prefetch" in `docs/optimizer.md`.
- Annotations and filters that the optimizer drops or adds twice.
