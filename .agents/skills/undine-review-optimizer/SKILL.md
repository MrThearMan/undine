---
name: undine-review-optimizer
description: Use when reviewing a change for N+1 queries and wrong prefetches in the query optimizer.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read:

- `docs/optimizer.md`
- "Query optimizer", "Optimization data" and "Data loader" in `.agents/domain/execution-and-infrastructure.md`
- `.agents/docs/orm.md`

## Steps

1. **Trace every call.** For each changed line that can reach the database, follow each call into `undine/`.
   This includes resolvers, permission checks, `__optimize__` and `<field>.optimize` methods, calculations,
   filters, orders, mutation hooks and data loaders.
   The step is done when every call path ends in a known query or in code that does not touch the database.
2. **Look for the traps** in `orm.md` on each path.
3. **Measure** each finding that depends on the query count, with a throwaway test. See "Throwaway tests".
   Give the count in the finding.

## Throwaway tests

- Put the test in `tests/test_optimizer/test_review_tmp.py`. Run only that file with `uv run pytest`.
  Delete it when you have the numbers.
- Build a schema in the test, then count the queries:

  ```python
  import pytest

  from example_project.app.models import Project, Task
  from tests.factories import TaskFactory
  from undine import Entrypoint, Field, QueryType, RootType, create_schema


  @pytest.mark.django_db
  @pytest.mark.parametrize("rows", [2, 3])
  def test_count(graphql, undine_settings, rows) -> None:
      class ProjectType(QueryType[Project], auto=False):
          name = Field()

      class TaskType(QueryType[Task], auto=False):
          name = Field()
          project = Field(ProjectType)

      class Query(RootType):
          tasks = Entrypoint(TaskType, many=True)

      undine_settings.SCHEMA = create_schema(query=Query)
      TaskFactory.create_batch(rows)

      response = graphql("query { tasks { name project { name } } }", count_queries=True)
      assert response.has_errors is False, response.errors
      print(rows, len(response.queries), response.query_log)
  ```

  Run it with `-s` to see the output.
- To find an N+1, run the same query with 2 rows and then with 3 rows.
  If the count grows with the rows, the code makes queries in a loop.
- Give the count before and after the change. To measure before, run the test in a temporary
  `git worktree` of the merge base, and remove the worktree after.
- When a path has a fixed query count and no test asserts it, suggest a real test with `response.assert_query_count()`.
