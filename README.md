# Persistent CLI Key-Value Store (`hdb0075`)

A command-line key-value store implemented in Python using a custom linear-list index (no standard library `dict` or `set`) and an append-only persistence log (`data.db`).

## Run Locally
```zsh
python3 main.py
