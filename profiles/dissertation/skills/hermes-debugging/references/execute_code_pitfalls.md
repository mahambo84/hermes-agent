# execute_code Pitfalls

## Pitfall: `read_file()` inside `execute_code` — KeyError on 'content'

### Symptom

```python
from hermes_tools import read_file

result = read_file("/path/to/file.md")
text = result["content"]  # → KeyError: 'content'
```

### Root Cause

`read_file()` imported via `from hermes_tools import read_file` inside `execute_code` returns a dict with **different keys** than the main `read_file` tool. The dict may lack the `"content"` key, or have it under a different structure. This is a systematic mismatch between `hermes_tools` wrappers and standalone tool calls.

### Workarounds (in order of reliability)

1. **Read files with the standalone `read_file` tool call** (outside execute_code), then pass the text as a string literal or variable into the execute_code script:

   ```
   # Step 1: read_file("/path/to/file.md") → get full text
   # Step 2: execute_code with the text as a Python string
   ```

2. **Use `terminal` commands inside execute_code** — `cat`, `sed`, `grep`, or `python3 -c` to read/process files without `hermes_tools.read_file()`:

   ```python
   from hermes_tools import terminal
   terminal("cat /path/to/file.md")
   ```

3. **Avoid execute_code for file reading entirely** — do all file I/O with standalone tool calls and only use execute_code for pure computation/logic on already-loaded data.

### Detection Pattern

If an execute_code script fails with `KeyError: 'content'` and the stack trace points to a `read_file()` call inside the script → apply workaround #1 or #2.

### Large Document Assembly

For multi-part document assembly (e.g., merging chapters of a thesis), prefer `terminal` commands over `execute_code` + `hermes_tools.read_file`:

```bash
cat part1.md part2.md part3.md > assembled.md
```

This avoids both the `KeyError` issue and output size caps inside `execute_code`. For complex assembly logic, split into:
1. Read parts with standalone `read_file` (outside execute_code)
2. Process/merge in a single `execute_code` script with text passed as string constants
3. Write result with standalone `write_file` (outside execute_code)
