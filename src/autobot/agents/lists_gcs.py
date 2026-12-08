"""The lists in Cloud Storage: `GcsListStore`, one object per list (TK-9). No drawing.

The store speaks to `storage.googleapis.com` only through the `GoogleCloud`
it is given, which `autobot.gcp.client.connect` makes as the service account
(GC-4) and which refuses every host but that one and Google's sign-in host
(GC-13). The bucket is the only copy of the lists: nothing is kept beside it
on this machine.

A list is the object `<prefix><its key, hyphenated>.json`:

    {"name": "Camping", "items": [{"text": "tent", "added": "<ISO 8601>"}],
     "changed": "<ISO 8601>"}

A write never overwrites a change it did not read. It is conditional on the
generation the object was read at; when that fails the list is read again and
the write tried once more, and then it fails with one line. A list is made
with generation 0, which is "must not exist".

Every failure is a `ListError` whose line holds no URL, no token and no key.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

from autobot.agents.lists_names import item_key, list_key, list_slug
from autobot.agents.lists_store import ListError, ListStore, NoSuchList
from autobot.gcp.client import GcpConflict, GcpError, GcpNotFound, GoogleCloud

SUFFIX = ".json"
EXISTS = "the {name} list already exists"
CHANGED = "the list '{name}' changed while it was written; try again"
BROKEN = "the list '{name}' cannot be read: its object is not a list"
NEEDS_NAME = "a list needs a name"


def _moment(clock: Callable[[], datetime]) -> str:
    return clock().astimezone().isoformat(timespec="seconds")


class GcsListStore:
    """`ListStore` over one bucket, as the service account."""

    def __init__(
        self,
        cloud: GoogleCloud,
        bucket: str,
        prefix: str,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._cloud = cloud
        self._bucket = bucket
        self._prefix = prefix
        self._clock = clock

    def _object(self, name: str) -> str:
        slug = list_slug(name)
        if not slug:
            raise ListError(NEEDS_NAME)
        return f"{self._prefix}{slug}{SUFFIX}"

    def _read(self, name: str) -> tuple[dict[str, Any], int]:
        """The list's object and its generation; `NoSuchList` when there is none."""
        try:
            data, generation = self._cloud.get_object(self._bucket, self._object(name))
        except GcpNotFound:
            raise NoSuchList(f"there is no {list_key(name)} list") from None
        except GcpError as error:
            raise ListError(str(error)) from None
        try:
            body = json.loads(data.decode("utf-8"))
        except ValueError:
            body = None
        if not isinstance(body, dict) or not isinstance(body.get("items"), list):
            raise ListError(BROKEN.format(name=list_key(name)))
        return body, generation

    def _write(self, name: str, body: dict[str, Any], generation: int) -> None:
        body["changed"] = _moment(self._clock)
        data = json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")
        try:
            self._cloud.put_object(self._bucket, self._object(name), data, generation)
        except GcpConflict:
            raise
        except GcpError as error:
            raise ListError(str(error)) from None

    def _change(self, name: str, change: Callable[[dict[str, Any]], bool]) -> bool:
        """Read, change and write the list; once more when the write lost a race.

        `change` edits the object in place and says whether there is anything
        to write.
        """
        for _ in range(2):
            body, generation = self._read(name)
            if not change(body):
                return False
            try:
                self._write(name, body, generation)
            except GcpConflict:
                continue
            return True
        raise ListError(CHANGED.format(name=list_key(name)))

    # --- the five operations ----------------------------------------------------------

    def names(self) -> tuple[str, ...]:
        try:
            objects = self._cloud.list_objects(self._bucket, self._prefix)
        except GcpError as error:
            raise ListError(str(error)) from None
        names: list[str] = []
        for name in objects:
            if not name.endswith(SUFFIX):
                continue
            slug = name[len(self._prefix) : -len(SUFFIX)]
            try:
                body, _ = self._read(slug)
            except NoSuchList:
                # Gone since it was listed.
                continue
            shown = body.get("name")
            names.append(shown if isinstance(shown, str) and shown else slug)
        return tuple(names)

    def create(self, name: str) -> None:
        shown = " ".join(name.split())
        body: dict[str, Any] = {"name": shown, "items": []}
        try:
            self._write(name, body, 0)
        except GcpConflict:
            raise ListError(EXISTS.format(name=list_key(name))) from None

    def add(self, name: str, item: str) -> None:
        def change(body: dict[str, Any]) -> bool:
            body["items"].append({"text": item, "added": _moment(self._clock)})
            return True

        self._change(name, change)

    def remove(self, name: str, item: str) -> bool:
        wanted = item_key(item)

        def change(body: dict[str, Any]) -> bool:
            items = body["items"]
            for index, entry in enumerate(items):
                text = entry.get("text") if isinstance(entry, dict) else None
                if isinstance(text, str) and item_key(text) == wanted:
                    del items[index]
                    return True
            return False

        return self._change(name, change)

    def items(self, name: str) -> tuple[str, ...]:
        body, _ = self._read(name)
        return tuple(
            entry["text"]
            for entry in body["items"]
            if isinstance(entry, dict) and isinstance(entry.get("text"), str)
        )


def connected(
    connect: Callable[[], GoogleCloud],
    bucket: str,
    prefix: str,
    clock: Callable[[], datetime] = datetime.now,
) -> ListStore:
    """The bucket's store, connected as the service account; `ListError` when it cannot be."""
    try:
        cloud = connect()
    except GcpError as error:
        raise ListError(str(error)) from None
    return GcsListStore(cloud, bucket, prefix, clock)
