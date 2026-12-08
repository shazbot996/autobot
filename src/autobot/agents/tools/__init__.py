"""The tools a model may call, each run on the NUC (IS-21, TK-1 to TK-3).

`registry` holds one `BuiltTool` per tool name, the twin of the agent
registry. Each tool's code is in its own module here, imported when the tool
is first made.
"""
