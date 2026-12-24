# Library settings

- Group settings in `undine/settings.py` into meaningful sections.
- Keep `docs/settings.md` up to date and in alphabetical order.
- When removing a setting, add it to `REMOVED_SETTINGS` mapped to `None`.
- When renaming a setting, add the old name to `REMOVED_SETTINGS` mapped to the new name.
  A user who still sets the old name gets an error at startup that names the new one.
