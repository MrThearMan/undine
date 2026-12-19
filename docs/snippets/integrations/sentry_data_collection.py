import sentry_sdk

sentry_sdk.init(
    dsn="...",
    data_collection={
        "graphql": {"document": True, "variables": False},
    },
)
