"""The agent tree: the root, the agents, the commands between them (AG-2). No drawing.

The tree is one model, built from `config/autobot.toml`, and drawn by both
the face's game screen (AG-3) and the Agent editor (AG-9):

- the **root** is the first wake phrase, `autobot`;
- under it stands one **node** per agent, in the order of the agent's first
  rule in `[[routes]]`;
- each rule is an **edge** from the root to its agent, labelled with its
  command, and with its mode in brackets when it carries one (AG-7), so two
  rules to one agent are two edges into one node: aliases;
- a node carries a mark for each confirmation its definition turns on: `?`
  for the one on the way in, `$?` for the one before a request (AG-13);
- the global action keywords, `[words] actions`, are not on the tree: they
  can be said at every level, and the face's Skills panel is where they
  are listed (FS-16, AG-14);
- past the agents stands the **boss**: Mother, the core agent, on a level
  of her own at the end of the map (MO-23). She is reached by two edges
  from the root, which run down past the agents' row: the `mother`
  command's (MO-14), and the default edge `(anything else)`, where what
  no rule and no cascade tier takes goes (IS-17).

`layout` turns the tree into a `Picture`: the text of a top-down flowchart in
the theme's line-drawing characters, or in plain ASCII, with the place of
every box and label, so that a screen colours the node the
protagonist stands on, or the one selected, without reading the text back.
The picture is as wide as the agents need; a screen narrower than that
scrolls it, it never wraps.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field

from autobot.agents.registry import AGENTS
from autobot.config import AGENT_MOTHER, Config
from autobot.tui.ui import Glyphs, Rect

# The levels of the tree, top-down: the wake phrase, the agents, then the
# boss at the end of the map, Mother (MO-23).
LEVEL_ROOT = "root"
LEVEL_AGENTS = "agents"
LEVEL_BOSS = "boss"
LEVELS = (LEVEL_ROOT, LEVEL_AGENTS, LEVEL_BOSS)

# The boss's box is headed with her name in spaced capitals, which stand
# in for the display type a terminal does not have (MO-18).
BOSS_HEADER = "M O T H E R"
# Columns of padding inside the boss's frame, each side of her header.
BOSS_PADDING = 4

# The mark on a node for its confirmation on the way in, and before a request.
MARK_ENTRY = "?"
MARK_REQUEST = "$?"

# Columns between two agents' places on their level.
GAP = 2

# The rows of the picture, top-down.
_ROOT_TOP = 0
_ROOT_NAME = 1
_ROOT_BOTTOM = 2
_BUS = 4
_LABEL = 6
_MERGE = 8
_AGENT_TOP = 9
_AGENT_NAME = 10
_AGENT_BOTTOM = 11
_HEIGHT = 12
# Below the agents: the run that gathers the boss's edges, then her box.
_BOSS_RUN = 13
_BOSS_TOP = 14
_BOSS_NAME = 16
_BOSS_BOTTOM = 18
_BOSS_HEIGHT = 19
_BOSS_ROWS = _BOSS_BOTTOM - _BOSS_TOP + 1

# The joints of the line-drawing set that `Glyphs` does not carry, by the
# directions a joint connects: (up, down, left, right).
_UNICODE_TEES = {
    (False, True, True, True): "┬",
    (True, False, True, True): "┴",
    (True, True, True, True): "┼",
    (True, True, False, True): "├",
    (True, True, True, False): "┤",
}

# What is written on the default edge, the one into the core agent (IS-19).
DEFAULT_COMMAND = "(anything else)"

type Cell = tuple[int, int]
# Writes text into the picture at (row, column).
type _Putter = Callable[[int, int, str], None]
# Writes the joint at (row, column) that connects up, down, left and right.
type _JointDrawer = Callable[[int, int, bool, bool, bool, bool], None]


@dataclass(frozen=True)
class Node:
    """One box of the tree: the root, or an agent."""

    # The wake phrase for the root; the agent's name otherwise.
    name: str
    root: bool = False
    # The confirmations its definition turns on (AG-13).
    confirm_entry: bool = False
    confirm_request: bool = False
    # Whether a language model stands behind the agent, from the registry.
    uses_model: bool = False

    @property
    def marks(self) -> str:
        """The confirmation marks drawn on the box's top edge."""
        marks = [MARK_ENTRY] if self.confirm_entry else []
        if self.confirm_request:
            marks.append(MARK_REQUEST)
        return " ".join(marks)


@dataclass(frozen=True)
class Edge:
    """One rule: the command that leads from the root to `node` (AG-2, AG-7)."""

    command: str
    mode: str
    node: Node
    # The edge no rule stands behind: where what no rule takes goes (IS-17).
    default: bool = False

    @property
    def label(self) -> str:
        """What is written on the edge: the command, and its mode when it has one."""
        return f"{self.command} ({self.mode})" if self.mode else self.command


@dataclass(frozen=True)
class Tree:
    """The root, the agents in rule order, an edge per rule, and the boss."""

    root: Node
    agents: tuple[Node, ...]
    edges: tuple[Edge, ...]
    # The boss at the end of the map: Mother (MO-23). None when the
    # configuration defines no core agent.
    boss: Node | None = None

    @property
    def levels(self) -> tuple[tuple[Node, ...], ...]:
        """The rows of nodes, top-down, one per name of `LEVELS`."""
        boss = (self.boss,) if self.boss is not None else ()
        return ((self.root,), self.agents, boss)

    @property
    def nodes(self) -> tuple[Node, ...]:
        """Every node: the root, the agents, then the boss."""
        return tuple(node for level in self.levels for node in level)

    def node(self, name: str) -> Node:
        """The node `name`: an agent, the boss, or the root by its wake phrase; KeyError otherwise."""
        for node in self.nodes:
            if node.name == name:
                return node
        raise KeyError(name)

    def edges_to(self, node: Node) -> tuple[Edge, ...]:
        """The edges into `node`, in rule order; more than one makes aliases."""
        return tuple(edge for edge in self.edges if edge.node == node)


def build_tree(config: Config, without: Collection[str] = ()) -> Tree:
    """The tree of `config`: its first wake phrase, its rules, its agents, its words.

    `without` names agents to leave out, with their rules: what a session
    is not offered is not on its map (the camera on a device, DK-32).
    """
    root = Node(config.wake_phrases[0].phrase, root=True)
    nodes: dict[str, Node] = {}
    edges: list[Edge] = []
    for route in config.routes:
        if route.agent in without:
            continue
        node = nodes.get(route.agent)
        if node is None:
            definition = config.agent(route.agent)
            agent = AGENTS.get(route.agent)
            node = nodes[route.agent] = Node(
                route.agent,
                confirm_entry=definition.confirm_entry,
                confirm_request=definition.confirm_request,
                uses_model=agent.uses_model if agent is not None else False,
            )
        edges.append(Edge(route.command, route.mode, node))
    # The core agent has no rule: it is the default of the level, where what
    # no rule and no tier takes goes (IS-17, IS-19).
    core = AGENTS.get(AGENT_MOTHER)
    boss: Node | None = None
    if core is not None:
        defined = [agent for agent in config.agents if agent.name == AGENT_MOTHER]
        for definition in defined:
            # Mother is taken off the agents' level: she is the boss at
            # the end of the map, reached by the `mother` command's edge
            # and by the default edge (MO-14, MO-23).
            boss = nodes.pop(AGENT_MOTHER, None) or Node(
                AGENT_MOTHER,
                confirm_entry=definition.confirm_entry,
                confirm_request=definition.confirm_request,
                uses_model=core.uses_model,
            )
            edges.append(Edge(DEFAULT_COMMAND, "", boss, default=True))
    return Tree(root, tuple(nodes.values()), tuple(edges), boss)


@dataclass(frozen=True)
class Picture:
    """The tree drawn as text, and where each of its parts stands in it."""

    tree: Tree
    # The rows of text, all of the picture's width.
    rows: list[str]
    # Each node's box, frame included.
    boxes: dict[Node, Rect]
    # Where each edge's label starts: (row, column).
    labels: dict[Edge, Cell]
    # The cells of the line from the root's centre to each agent's centre,
    # and to the boss's, through the node's first edge.
    paths: dict[Node, tuple[Cell, ...]] = field(default_factory=dict)
    # The cells of the boss's two edges below the root's bus: their lines
    # down past the agents' row, and the run that gathers them (MO-23).
    boss_lines: tuple[Cell, ...] = ()

    @property
    def width(self) -> int:
        return len(self.rows[0]) if self.rows else 0

    @property
    def height(self) -> int:
        return len(self.rows)

    def centre(self, node: Node) -> Cell:
        """The cell at the centre of `node`'s box: its name's row, its middle column."""
        box = self.boxes[node]
        return (box.y + box.height // 2, _middle(box.x, box.width))

    def path(self, a: Node, b: Node) -> tuple[Cell, ...]:
        """The cells from `a`'s centre to `b`'s, one step at a time, both ends included.

        Between the root and an agent, or the boss, it is the line of that
        node's first edge; between two of them it goes up through the root.
        """
        if a == b:
            return (self.centre(a),)
        if a.root:
            return self.paths[b]
        if b.root:
            return tuple(reversed(self.paths[a]))
        up = self.path(a, self.tree.root)
        return up + self.path(self.tree.root, b)[1:]


def layout(tree: Tree, glyphs: Glyphs) -> Picture:
    """The tree as a top-down flowchart in `glyphs`: the root, the agents, the boss.

    The boss's edges have a lane of their own, right of the agents: they
    leave the root's bus as every edge does, run down past the agents'
    row, and are gathered into her box, which stands below the agents.
    """
    plain = glyphs.rule.isascii()
    places = [_Place.of(node, tree.edges_to(node)) for node in tree.agents]
    boss = tree.boss
    # The boss's lane: her labels, with no box on the agents' row.
    lane = _Place.of(boss, tree.edges_to(boss), boxed=False) if boss else None
    if lane is not None:
        places.append(lane)
    agents_width = sum(place.width for place in places) + GAP * max(0, len(places) - 1)
    if boss is not None:
        agents_width = max(agents_width, _boss_width())
    root_width = _box_width(tree.root)
    width = max(agents_width, root_width)
    x = (width - agents_width) // 2
    for place in places:
        place.at(x)
        x += place.width + GAP
    drops = [drop for place in places for drop in place.drops]
    root_middle = (drops[0] + drops[-1]) // 2 if drops else _middle(0, width)
    root_box = Rect(
        _ROOT_TOP, max(0, root_middle - (root_width - 1) // 2), 3, root_width
    )

    total = max(width, root_box.right)
    height = _ROOT_BOTTOM + 1
    if places:
        height = _BOSS_HEIGHT if boss is not None else _HEIGHT
    grid = [[" "] * total for _ in range(height)]

    def put(row: int, col: int, text: str) -> None:
        for offset, char in enumerate(text):
            grid[row][col + offset] = char

    def joint(
        row: int, col: int, up: bool, down: bool, left: bool, right: bool
    ) -> None:
        grid[row][col] = _joint(glyphs, plain, up, down, left, right)

    boxes: dict[Node, Rect] = {tree.root: root_box}
    _draw_box(put, joint, glyphs, root_box, tree.root, below=bool(places))

    labels: dict[Edge, Cell] = {}
    paths: dict[Node, tuple[Cell, ...]] = {}
    boss_lines: list[Cell] = []
    if places:
        grid[_BUS - 1][root_middle] = glyphs.panel_vertical
        _draw_run(joint, _BUS, {root_middle}, set(drops))
        for place in places:
            for edge, label_x, drop in zip(
                place.edges, place.label_xs, place.drops, strict=True
            ):
                grid[_BUS + 1][drop] = glyphs.panel_vertical
                put(_LABEL, label_x, edge.label)
                labels[edge] = (_LABEL, label_x)
                grid[_LABEL + 1][drop] = glyphs.panel_vertical
            if place is lane:
                # Hers go on down, past the agents' row, to her own level.
                continue
            _draw_run(joint, _MERGE, set(place.drops), {place.middle})
            box = Rect(_AGENT_TOP, place.box_x, 3, place.box_width)
            boxes[place.node] = box
            _draw_box(put, joint, glyphs, box, place.node, above=True)
            paths[place.node] = _path(
                (_ROOT_NAME, root_middle),
                (_BUS, root_middle),
                (_BUS, place.drops[0]),
                (_MERGE, place.drops[0]),
                (_MERGE, place.middle),
                (_AGENT_NAME, place.middle),
            )
    if boss is not None and lane is not None:
        boss_width = _boss_width()
        boss_middle = _middle(0, width)
        box = Rect(
            _BOSS_TOP,
            max(0, boss_middle - (boss_width - 1) // 2),
            _BOSS_ROWS,
            boss_width,
        )
        boss_middle = _middle(box.x, box.width)
        for drop in lane.drops:
            for row in range(_MERGE, _BOSS_RUN):
                grid[row][drop] = glyphs.panel_vertical
            boss_lines += [(row, drop) for row in range(_BUS + 1, _BOSS_RUN)]
        _draw_run(joint, _BOSS_RUN, set(lane.drops), {boss_middle})
        run = sorted({*lane.drops, boss_middle})
        boss_lines += [(_BOSS_RUN, col) for col in range(run[0], run[-1] + 1)]
        _draw_boss(put, glyphs, plain, box)
        boxes[boss] = box
        paths[boss] = _path(
            (_ROOT_NAME, root_middle),
            (_BUS, root_middle),
            (_BUS, lane.drops[0]),
            (_BOSS_RUN, lane.drops[0]),
            (_BOSS_RUN, boss_middle),
            (_BOSS_NAME, boss_middle),
        )

    rows = ["".join(row) for row in grid]
    return Picture(tree, rows, boxes, labels, paths, tuple(boss_lines))


@dataclass
class _Place:
    """An agent's place on its level: its labels above, its box below."""

    node: Node
    edges: tuple[Edge, ...]
    width: int
    box_width: int
    x: int = 0
    label_xs: list[int] = field(default_factory=list)
    drops: list[int] = field(default_factory=list)

    @classmethod
    def of(cls, node: Node, edges: tuple[Edge, ...], boxed: bool = True) -> _Place:
        """The place of `node`; `boxed` is False for a lane of labels with no box under it."""
        box_width = _box_width(node) if boxed else 0
        return cls(node, edges, max(box_width, _span(edges)), box_width)

    @property
    def middle(self) -> int:
        return _middle(self.x, self.width)

    @property
    def box_x(self) -> int:
        return self.middle - (self.box_width - 1) // 2

    def at(self, x: int) -> None:
        """Place it from column `x`: its labels centred over its box's middle."""
        self.x = x
        label_x = self.middle - (_span(self.edges) - 1) // 2
        for edge in self.edges:
            self.label_xs.append(label_x)
            self.drops.append(_middle(label_x, len(edge.label)))
            label_x += len(edge.label) + GAP


def _span(edges: tuple[Edge, ...]) -> int:
    """The columns the labels of `edges` take side by side."""
    return sum(len(edge.label) for edge in edges) + GAP * max(0, len(edges) - 1)


def _middle(x: int, width: int) -> int:
    return x + (width - 1) // 2


def _box_width(node: Node) -> int:
    """Its name with a space and a frame each side, wide enough for its marks.

    The marks stand right of the middle of the top edge, where the line
    comes in, so a box with marks is at least twice their width wide.
    """
    width = len(node.name) + 4
    if node.marks:
        width = max(width, 2 * len(node.marks) + 5)
    return width


def _joint(
    glyphs: Glyphs, plain: bool, up: bool, down: bool, left: bool, right: bool
) -> str:
    """The character where lines meet, by the directions it connects."""
    if (left or right) and not (up or down):
        return glyphs.rule
    if (up or down) and not (left or right):
        return glyphs.panel_vertical
    corners = {
        (False, True, False, True): glyphs.panel_top_left,
        (False, True, True, False): glyphs.panel_top_right,
        (True, False, False, True): glyphs.panel_bottom_left,
        (True, False, True, False): glyphs.panel_bottom_right,
    }
    key = (up, down, left, right)
    if key in corners:
        return corners[key]
    return "+" if plain else _UNICODE_TEES.get(key, "+")


def _draw_run(joint: _JointDrawer, row: int, ups: set[int], downs: set[int]) -> None:
    """A horizontal run on `row` joining the lines above at `ups` to those below at `downs`."""
    columns = sorted(ups | downs)
    first, last = columns[0], columns[-1]
    for col in range(first, last + 1):
        joint(row, col, col in ups, col in downs, col > first, col < last)


def _draw_box(
    put: _Putter,
    joint: _JointDrawer,
    glyphs: Glyphs,
    box: Rect,
    node: Node,
    *,
    above: bool = False,
    below: bool = False,
) -> None:
    """A box framed in the panel's glyphs, with its name centred and its marks."""
    middle = _middle(box.x, box.width)
    edge = glyphs.rule * (box.width - 2)
    put(box.y, box.x, glyphs.panel_top_left + edge + glyphs.panel_top_right)
    put(box.y + 2, box.x, glyphs.panel_bottom_left + edge + glyphs.panel_bottom_right)
    if above:
        joint(box.y, middle, True, False, True, True)
    if below:
        joint(box.y + 2, middle, False, True, True, True)
    if node.marks:
        put(box.y, box.right - 2 - len(node.marks), node.marks)
    inside = box.width - 2
    name = node.name.center(inside)
    put(box.y + 1, box.x, glyphs.panel_vertical + name + glyphs.panel_vertical)


def _boss_width() -> int:
    """The boss's box: her header, its padding, and the frame."""
    return len(BOSS_HEADER) + 2 * BOSS_PADDING + 2


def _draw_boss(put: _Putter, glyphs: Glyphs, plain: bool, box: Rect) -> None:
    """The boss's box: larger than an agent's, in the double frame, headed with her name.

    The line that reaches her comes in at the middle of its top edge.
    """
    inside = box.width - 2
    edge = glyphs.horizontal * inside
    put(box.y, box.x, glyphs.top_left + edge + glyphs.top_right)
    for row in range(box.y + 1, box.bottom - 1):
        put(row, box.x, glyphs.vertical + " " * inside + glyphs.vertical)
    put(box.bottom - 1, box.x, glyphs.bottom_left + edge + glyphs.bottom_right)
    put(box.y, _middle(box.x, box.width), "+" if plain else "╤")
    put(box.y + box.height // 2, box.x + 1, BOSS_HEADER.center(inside))


def _path(*corners: Cell) -> tuple[Cell, ...]:
    """The cells from the first corner to the last, straight between each two."""
    cells = [corners[0]]
    for row, col in corners[1:]:
        at_row, at_col = cells[-1]
        while (at_row, at_col) != (row, col):
            at_row += (row > at_row) - (row < at_row)
            at_col += (col > at_col) - (col < at_col)
            cells.append((at_row, at_col))
    return tuple(cells)
