from __future__ import annotations

import dataclasses
import json
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from django.shortcuts import render

from undine.settings import undine_settings

if TYPE_CHECKING:
    from django.http import HttpRequest, HttpResponse


__all__ = [
    "render_graphiql",
]


def render_graphiql(request: HttpRequest) -> HttpResponse:
    """Render GraphiQL."""
    return render(request, "undine/graphiql.html", context=get_graphiql_context())


class ModuleVersion(StrEnum):
    # Note that changing the versions here will break integrity checks!
    # Integrity values can be generated using the `update_import_map` management command.

    REACT = "19.3.1"
    GRAPHIQL = "6.1.0"
    GRAPHIQL_REACT = "1.1.0"
    GRAPHIQL_TOOLKIT = "1.0.1"
    GRAPHQL = "17.1.0"
    GRAPHQL_SSE = "2.6.4"
    GRAPHQL_WS = "6.5.0"


@dataclasses.dataclass(slots=True, frozen=True, kw_only=True)
class ModuleInfoItem:
    latest: str
    """URL to the latest version of the module."""

    version: ModuleVersion
    """Version of the module to use."""

    integrity: str
    """Subresource integrity hash for the module using the given version."""

    standalone: bool = False
    """
    Whether to bundle the module along with all of its `dependencies`,
    excluding `peerDependencies`, into a single JavaScript file.
    """

    external: list[str] = dataclasses.field(default_factory=list)
    """Dependencies that do not need to be imported as they are provided by the host environment."""

    deps: list[str] = dataclasses.field(default_factory=list)
    """Pinned versions for dependencies of the module, e.g. `@graphiql/react@1.1.0`."""

    @property
    def url(self) -> str:
        url = self.latest.replace("@latest", f"@{self.version.value}")  # type: ignore[arg-type]

        # Not using 'urlencode' since esm.sh expects 'standalone' without a value and unescaped commas.
        query_params: list[str] = []
        if self.standalone:
            query_params.append("standalone")
        if self.external:
            query_params.append(f"external={','.join(self.external)}")
        if self.deps:
            query_params.append(f"deps={','.join(self.deps)}")

        if query_params:
            url += "?" + "&".join(query_params)
        return url


class ModuleInfo:
    REACT = ModuleInfoItem(
        latest="https://esm.sh/react@latest/",
        version=ModuleVersion.REACT,
        integrity="sha384-ut1U+oIs0ClaOE7uF1+DZAaHVvYvEJZME3mUuqn95yVqQ70a+8u2LN2LD37JgJkO",
    )
    REACT_DOM = ModuleInfoItem(
        latest="https://esm.sh/react-dom@latest/",
        version=ModuleVersion.REACT,
        integrity="sha384-FKbbSw/nINZRM0ej/iwjfXbJeAZMJdBKqKmn/I+aIM4Io5qupmM8sZJxaJZDO0sv",
    )
    GRAPHIQL = ModuleInfoItem(
        latest="https://esm.sh/graphiql@latest/",
        version=ModuleVersion.GRAPHIQL,
        integrity="sha384-Aq+gTbmGm5NnM81lcoXEWCUJ5/nEAtoZhAwIhUiwEKYdpVHjygM0nlq4Nu+LReKb",
    )
    GRAPHIQL_STANDALONE = ModuleInfoItem(
        latest="https://esm.sh/graphiql@latest/",
        version=ModuleVersion.GRAPHIQL,
        integrity="sha384-k/3t/woRB38Pqc3o1G+HaUE7+rVkTjIgscS31DARh0N5JyGBHdrP0tAhbOeEK3jt",
        standalone=True,
        external=["react", "react-dom", "@graphiql/react", "graphql"],
    )
    GRAPHIQL_SETUP_WORKERS = ModuleInfoItem(
        latest="https://esm.sh/graphiql@latest/setup-workers/esm.sh",
        version=ModuleVersion.GRAPHIQL,
        integrity="sha384-/+mq5+SWudIz+2GKuALwU8Zz4tNUvcyE+wxkjh+ZfOIT4lPT5l2QIL64BhXNJpsZ",
        deps=[f"@graphiql/react@{ModuleVersion.GRAPHIQL_REACT.value}"],
    )
    GRAPHIQL_REACT = ModuleInfoItem(
        latest="https://esm.sh/@graphiql/react@latest/",
        version=ModuleVersion.GRAPHIQL_REACT,
        integrity="sha384-Ik1PtVqfSlX47kBXkIy8xNSkZAsvxKFt9KCf+rLpVJvxTZbUxBKPv09SJ5kJ2L0U",
        standalone=True,
        external=["react", "react-dom", "graphql", "@graphiql/toolkit", "@emotion/is-prop-valid"],
    )
    GRAPHIQL_TOOLKIT = ModuleInfoItem(
        latest="https://esm.sh/@graphiql/toolkit@latest/",
        version=ModuleVersion.GRAPHIQL_TOOLKIT,
        integrity="sha384-LJfJElsaFLvP+2p/Cv6GTlXk88pgwUa6vLWpPyyH1KAaiN5DqnxqSg261OtgXolz",
        standalone=True,
        external=["graphql"],
    )
    GRAPHQL = ModuleInfoItem(
        latest="https://esm.sh/graphql@latest/",
        version=ModuleVersion.GRAPHQL,
        integrity="sha384-hdUYl3n29QjYvHsW+Ytx5SmSpSVSoLFp2IN/zVmKJCSWHtHWJuoxez3Az1mFbBTC",
    )
    GRAPHQL_SSE = ModuleInfoItem(
        latest="https://esm.sh/graphql-sse@latest/",
        version=ModuleVersion.GRAPHQL_SSE,
        integrity="sha384-S8lLKsxEu8OPmBkz/Beshacshujpg2wvCw7e99pZZWfPJNgNkdCsqHQ3RGnv3BNn",
    )
    GRAPHQL_WS = ModuleInfoItem(
        latest="https://esm.sh/graphql-ws@latest/",
        version=ModuleVersion.GRAPHQL_WS,
        integrity="sha384-aMfXmWxqayDTDWSQ7GhITfvn7llTuKjfJsrVHnh46WQG7og2FCJo9Fng0IHR3OlI",
    )
    GRAPHIQL_CSS = ModuleInfoItem(
        latest="https://esm.sh/graphiql@latest/dist/style.css/",
        version=ModuleVersion.GRAPHIQL,
        integrity="sha384-E7IlzdD8DcNHPQYNqZq6dIA4RtT3ZYvL6Z0KXhws6HaS78ltNx8B/AYPuTRnxsZT",
    )


def get_graphiql_context() -> dict[str, Any]:
    """Get the GraphiQL context."""
    return {
        "http_path": undine_settings.GRAPHQL_PATH,
        "ws_path": undine_settings.WEBSOCKET_PATH,
        "sse_enabled": undine_settings.GRAPHIQL_SSE_ENABLED,
        "sse_single_connection": undine_settings.GRAPHIQL_SSE_SINGLE_CONNECTION,
        "importmap": get_importmap(),
        "graphiql_css": ModuleInfo.GRAPHIQL_CSS.url,
        "graphiql_css_integrity": ModuleInfo.GRAPHIQL_CSS.integrity,
    }


def get_importmap() -> str:
    """Get the importmap for GraphiQL."""
    importmap = {
        "imports": {
            "react": ModuleInfo.REACT.url,
            "react/": ModuleInfo.REACT.url,
            "react-dom": ModuleInfo.REACT_DOM.url,
            "react-dom/": ModuleInfo.REACT_DOM.url,
            "graphiql": ModuleInfo.GRAPHIQL_STANDALONE.url,
            "graphiql/": ModuleInfo.GRAPHIQL.url,
            "graphiql/setup-workers/esm.sh": ModuleInfo.GRAPHIQL_SETUP_WORKERS.url,
            "@graphiql/react": ModuleInfo.GRAPHIQL_REACT.url,
            "@graphiql/toolkit": ModuleInfo.GRAPHIQL_TOOLKIT.url,
            "graphql": ModuleInfo.GRAPHQL.url,
            "graphql-sse": ModuleInfo.GRAPHQL_SSE.url,
            "graphql-ws": ModuleInfo.GRAPHQL_WS.url,
            "@emotion/is-prop-valid": "data:text/javascript,",
        },
        "integrity": {
            ModuleInfo.REACT.url: ModuleInfo.REACT.integrity,
            ModuleInfo.REACT_DOM.url: ModuleInfo.REACT_DOM.integrity,
            ModuleInfo.GRAPHIQL.url: ModuleInfo.GRAPHIQL.integrity,
            ModuleInfo.GRAPHIQL_STANDALONE.url: ModuleInfo.GRAPHIQL_STANDALONE.integrity,
            ModuleInfo.GRAPHIQL_SETUP_WORKERS.url: ModuleInfo.GRAPHIQL_SETUP_WORKERS.integrity,
            ModuleInfo.GRAPHIQL_REACT.url: ModuleInfo.GRAPHIQL_REACT.integrity,
            ModuleInfo.GRAPHIQL_TOOLKIT.url: ModuleInfo.GRAPHIQL_TOOLKIT.integrity,
            ModuleInfo.GRAPHQL.url: ModuleInfo.GRAPHQL.integrity,
            ModuleInfo.GRAPHQL_SSE.url: ModuleInfo.GRAPHQL_SSE.integrity,
            ModuleInfo.GRAPHQL_WS.url: ModuleInfo.GRAPHQL_WS.integrity,
        },
    }
    return json.dumps(importmap, indent=2)
