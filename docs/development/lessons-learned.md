# Lessons learned

Lessons that prevent a repeated mistake in this app. Git keeps the history.

## A setup check must cover everything the start needs

Listing installed tools is not readiness: the server also fails on a folder it cannot write or a port
in use, and a CLI without a sign-in fails only at the first message. `bin/setup-check` tests each of
these the way the server uses it, including the sign-in without API keys in the environment. When the
server gains a requirement, add it there.

## The check cannot rely on what it checks

`uv` often shares a folder with a chat CLI, so a `PATH` that loses one loses both. The check is plain
bash for that reason and finishes its list when `uv` is missing.

## Commands change folder

`bin/diet` moves to the repository root before it starts, so a relative `DIET_TRACKER_HOME` means a
folder inside the checkout, whatever folder it was typed in. Use full paths for records.
