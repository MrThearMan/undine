---
description: Frequently asked questions about Undine.
---

# FAQ

Here are some common questions you might have when it comes to using Undine
or why it's designed the way it is. If you don't find an answer here,
please ask a question on [the discussion page](https://github.com/MrThearMan/undine/discussions).

## Why are all the methods dunder methods on, e.g., the `QueryType` class?

This is to avoid name collisions with possible names of `Fields` that
can be added to the class body of a `QueryType` class. In GraphQL, all names
starting with two underscores are reserved by GraphQL, e.g. `__typename`,
so by this logic, all dunder methods cannot collide with any fields you might want.

## How do I serve multiple schemas from one project?

Undine serves one schema, set with the [`SCHEMA`](settings.md#schema) setting.
If you need, for example, a public API and an admin API, you have two options.

If the schemas are mostly the same, use [visibility](visibility.md) to hide parts of
the schema from some users. This way you only need one schema and one service.

If the schemas are very different, or the per-request overhead of visibility is too much,
run two services from the same codebase. Point the `SCHEMA` setting of each service to
a different schema file, for example using a separate settings module or an environment variable.
This also lets the services use different settings, since all Undine settings are global.

Note that the [`QueryType` registry](queries.md#querytype-registry) allows only one `QueryType`
for each model. If a service imports both schemas, two `QueryTypes` for the same model will
conflict. Make sure each service only imports its own schema, or set `register=False` on
the additional `QueryType`.

## Why can't I use a model property as a `Field` reference?

A model property hides database access behind normal attribute access.
If the property reads a related object or a deferred field, each row runs its own query,
and nothing catches this N+1 problem before runtime. This can happen even later,
when someone adds a single model value to an existing property.

Instead, compute the value in the database, so that the optimizer can fetch it with the rest of the query.
Use an [expression reference](queries.md#expression-references) for values that can be written
as an ORM expression, or a [`Calculation` reference](queries.md#calculation-references) for values
that also need input arguments.

If the value must be computed in Python, use a [function reference](queries.md#function-references)
and add [custom optimizations](queries.md#custom-optimizations) for the data it needs.

## Why doesn't my model's `save()` method run in mutations?

Undine saves model instances with `bulk_create()`, so that it can save many instances,
including related ones, with few queries. Because of this, overrides of `Model.save()`
are not called during mutations.

Undine still sends the `pre_save` and `post_save` signals for each instance.
If you have logic that must run every time a model instance is saved, put it in
a `pre_save` signal receiver instead of a `save()` override.
`pre_save` receivers can also change the instance before it's saved.

If the logic only belongs to a single mutation, use a [custom mutation](mutations.md#custom-mutations)
or an [`Input` conversion](mutations.md#conversion) instead.

## Does Undine support query batching?

No, on purpose. Query batching sends a JSON array of operations in one HTTP request,
which saved round trips over HTTP/1.1. With HTTP/2 or HTTP/3, many requests share
one connection, so batching no longer saves round trips. It would also need extra
limits, since each operation in a batch could use all of the per-request limits.

Serve your API over HTTP/2 or HTTP/3, and turn off batching in your client,
for example Apollo Client's [`BatchHttpLink`]{:target="_blank"}.

[`BatchHttpLink`]: https://www.apollographql.com/docs/react/api/link/apollo-link-batch-http

To fetch several things in one request, select several root fields in one operation.
Use aliases if you need the same entrypoint more than once.

```graphql
query {
  tasks { name }
  projects { name }
  firstTask: task(pk: 1) { name }
  secondTask: task(pk: 2) { name }
}
```

## Can I send operations with the HTTP `QUERY` method?

Yes. The [`QUERY` method]{:target="_blank"} is safe and idempotent like `GET`,
but the request has a body like `POST`. This way, a read request has no URL length limit,
and proxies know that they can retry it.

[`QUERY` method]: https://www.rfc-editor.org/info/rfc10008/

Send the operation in the body with the `application/json` or `application/graphql` content type.

```shell
curl -X QUERY http://localhost:8000/graphql/ \
  -H "Content-Type: application/json" \
  -H "Accept: application/graphql-response+json" \
  --data '{"query": "query { tasks { name } }"}'
```

/// details | Response

```json
{
  "data": {
    "tasks": [
      {"name": "Task 1"},
      {"name": "Task 2"}
    ]
  }
}
```

///

The GraphQL view accepts the `GET`, `POST` and `QUERY` methods. Other methods get
status code `405` with the `Allow: GET, POST, QUERY` header.

Undine handles a `QUERY` request like a `POST` request, with these differences:

- Form-encoded and `multipart/form-data` bodies are not supported. The response has status code `415`.
  This also means that you cannot [upload files](file-upload.md) with `QUERY`.
- Mutations are not allowed. The response has status code `405` and the `Allow: POST` header.
- [Server-Sent Events](subscriptions.md) in [Single Connection mode](subscriptions.md#single-connection-mode) do not use `QUERY`.
  A `QUERY` request with a stream token is handled as a normal request.

[Persisted documents](persisted-documents.md) and the [response cache](caching.md) work
in the same way as for `POST`. The `Cache-Control` header is the same as for `GET`.
Whether a CDN caches `QUERY` responses depends on the CDN.
[GraphiQL](settings.md#graphiql_enabled) keeps using `POST`.

### CSRF protection

Browsers always send a [CORS preflight request]{:target="_blank"} for `QUERY`,
so a CSRF token is not needed for it. Django 6.2 and later do not check CSRF for `QUERY`.
Older versions of `CsrfViewMiddleware` reject a `QUERY` request without a CSRF token
with status code `403`. On these versions, send the CSRF token in the `X-CSRFToken` header,
in the same way as for `POST`.

Do not decorate the GraphQL view with `@csrf_exempt`. It also removes the CSRF check for `POST`,
and then a form on another site can send mutations with the user's session.

[CORS preflight request]: https://developer.mozilla.org/en-US/docs/Glossary/Preflight_request

### Server support

`QUERY` was tested with these servers. Each passed `QUERY` requests and their body
to the application without extra configuration:

- uvicorn 0.58.0
- gunicorn 27.0.1
- Daphne 4.2.3
- nginx 1.26.3, as a reverse proxy in front of uvicorn

Check other servers and proxies in front of your API before your clients use `QUERY`.

## What HTTP status codes does Undine use for errors?

Undine follows the [GraphQL over HTTP spec]{:target="_blank"}.
A **request error** stops the request before execution starts, for example
when the GraphQL document cannot be parsed or does not pass validation.
The response for a request error has no `data` entry, and it uses a 4xx status code.

[GraphQL over HTTP spec]: https://http-spec.graphql.org/September2026/#sec-Status-Codes

```json
{
  "errors": [
    {
      "message": "Cannot query field 'unknown' on type 'Query'.",
      "extensions": {
        "status_code": 422
      }
    }
  ]
}
```

The status code depends on the kind of request error:

- `400`: The request body or the GraphQL document cannot be parsed.
- `405`: A mutation is sent with another method than `POST`, for example `GET` or `QUERY`.
  The response has the `Allow: POST` header.
- `415`: The `Content-Type` header of the request is missing or not supported.
- `422`: The request is missing the document, or a parameter (`query`, `operationName`,
  `variables`, `extensions`) has the wrong type or is not valid JSON. Also when the document
  does not pass validation, the operation to execute cannot be determined,
  or the variables do not match the operation's variable definitions.

The `status_code` in the error `extensions` is the same as the status code of the response.
Request errors use the `application/graphql-response+json` content type,
also when the client only accepts `application/json`.

Errors that happen during execution keep the `data` entry and use status code `200`.
This way, the client gets the data that could be resolved.
