"""What a response shows on the deck's projection (DK-30 to DK-32). No drawing.

A response carries `content`: items of four kinds (`autobot.agents.response`).
`project` turns them into the items of the `projection` event, and is the
one place that decides what may be shown:

- `text` and `table` pass through as they are;
- an `image` is admitted only when the file it names is a regular file in
  the session's own scratch directory, and is given its address,
  `/s/<session>/<name>`, which the daemon serves to that session's device
  and to no other (DK-31);
- a `page` is admitted only when its address stands in the `pages` list of
  the agent's definition, which the configuration has already held to
  `https` on the house's own network (DK-32). A page never comes from a
  model's answer: `parse_model_response` drops it before it gets here.

An item that is refused is left out, and one line says so for the detail
panel: `projection: <kind> refused: <reason>`.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from autobot.agents.response import (
    KIND_IMAGE,
    KIND_PAGE,
    KINDS,
    Response,
)
from autobot.config import AgentConfig

REFUSED = "projection: {kind} refused: {reason}"
NOT_IN_SCRATCH = "{name} is not a file in the session's scratch directory"
NOT_A_PAGE_OF_THE_AGENT = "{url} is not in the agent's pages"
UNKNOWN_KIND = "it is not a kind of content"
SCRATCH_URL = "/s/{session}/{name}"


def project(
    response: Response,
    definition: AgentConfig | None,
    session: str,
    scratch: Callable[[str, str], Path | None],
) -> tuple[list[dict[str, Any]], list[str]]:
    """The `projection` event's items for `response`, and a line for each one refused.

    `scratch(session, name)` gives the file an image names, or None when
    it is not a regular file of the session's scratch.
    """
    pages = definition.pages if definition is not None else ()
    items: list[dict[str, Any]] = []
    refused: list[str] = []
    for content in response.projection():
        if content.kind not in KINDS:
            refused.append(REFUSED.format(kind=content.kind, reason=UNKNOWN_KIND))
        elif content.kind == KIND_IMAGE:
            if scratch(session, content.name) is None:
                reason = NOT_IN_SCRATCH.format(name=content.name or "(no name)")
                refused.append(REFUSED.format(kind=KIND_IMAGE, reason=reason))
                continue
            items.append(
                {
                    "kind": KIND_IMAGE,
                    "url": SCRATCH_URL.format(session=session, name=content.name),
                    "alt": content.alt,
                }
            )
        elif content.kind == KIND_PAGE:
            if content.url not in pages:
                reason = NOT_A_PAGE_OF_THE_AGENT.format(
                    url=content.url or "(no address)"
                )
                refused.append(REFUSED.format(kind=KIND_PAGE, reason=reason))
                continue
            items.append(content.to_json())
        else:
            items.append(content.to_json())
    return items, refused
