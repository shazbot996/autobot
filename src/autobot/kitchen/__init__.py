"""The kitchen store: the household, its people, the recipes, the pantry and the week.

The domain model is in `models`, the store and its seam in `store`, the
derived views in `views`, and the one API that changes anything in
`operations`. `python -m autobot.kitchen` imports a seed, exports the files and
prints the store's status.

The package does no drawing, opens no network connection, calls no model and
adds no audio path (KS-27): what it needs of the outside, the clock and the
store, it is given.
"""
