"""All reads and writes of the database, one module per group of tables. No other module talks to the database.

jobs.py          jobs: create, read, change status
steps.py         each job's steps and their progress
artifacts.py     each step's saved output (for resume)
settings.py      small saved values (settings, keys, sign-in state)
chats.py         saved planning chats
publications.py  videos sent to platforms
common.py        timestamps
"""
