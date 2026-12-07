"""What the engine needs from whoever runs it, and what it offers them.

ports.py   the Runtime interface (step progress and checkpoints) and an in-memory one for running alone
steps.py   the engine's steps, in order, with their labels
cancel.py  stopping a running job: the backend asks, the engine checks between steps and agent calls
"""
