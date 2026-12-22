# Keep 0042 and 42 separate in a JSON export

A shop wants a list of open quotes. Two records have different IDs, `0042` and `42`. The old command turned both into `42`. It also reported success when the last line of the file was cut off.

[See the three changed lines](fix.patch) · [Run the seven tests](../test_cli.py)

| Check | [Before](before.py) | [After](quotes.py) |
|---|---|---|
| Which IDs reach the next step? | `["42", "42"]` | `["0042", "42"]` |
| Can a JSON reader use stdout? | Fails on the count printed above the list | Yes. The count goes to stderr. |
| What if line 3 is cut off? | Exit 0 with a partial list | Exit 2 with empty stdout |

This is a fictional example with three deliberate bugs. Both versions take one JSON object per line on standard input. IDs are digit strings and the status is `open` or `closed`. The fixed command reads the whole batch before printing any IDs.

## Replay the export

Run from the repository root using Python 3.10 or later. The commands use only the standard library.

```sh
python3 -B cli/before.py < cli/quotes.jsonl
python3 -B cli/quotes.py < cli/quotes.jsonl | python3 -m json.tool
python3 -B cli/quotes.py < cli/truncated.txt
echo "$?"
python3 -B -m unittest -v test_cli
```

With the [complete file](quotes.jsonl), the second command prints two IDs through the JSON reader. The count stays on the terminal. With the [truncated file](truncated.txt), the third command deliberately fails. The error stream reads `line 3: invalid JSON` and the shell prints `2` for the exit status. A valid export with no open quotes returns `[]` and exits with status 0.

## Apply the patch to a temporary copy

```sh
sample_dir=$(mktemp -d)
cp cli/before.py "$sample_dir/quotes.py"
git -C "$sample_dir" apply "$PWD/cli/fix.patch"
cmp "$sample_dir/quotes.py" cli/quotes.py
```

A successful comparison prints nothing. The tests also compare the patch to the two files and capture both streams in separate pipes.

## Get a patch for your own command

[Order up to three fixes for one Python command or module](https://promotedby.ai/marketplace/fix-three-reproducible-bugs-in-a-python-command--2okf). Share a public repository, commit ID, Python version and a failing command with fictional input and expected output. You get a patch, a regression test per fix and the results of running the same examples before and after the change.
