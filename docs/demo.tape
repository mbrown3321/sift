# Record with: vhs docs/demo.tape  (run from the repo root after `uv sync`)
Output docs/demo.gif
Set FontSize 15
Set Width 1400
Set Height 760
Set Theme "Catppuccin Mocha"

Type "uv run sift --demo --rate 25"
Enter
Sleep 4s
Type "/"
Sleep 300ms
Type "level>=warn"
Sleep 1.5s
Enter
Sleep 1s
# group by the most common field (level)
Type "b"
Sleep 800ms
Enter
Sleep 2s
Escape
Type "k"
Sleep 500ms
Type "R"
Sleep 2s
Escape
Sleep 300ms
Escape
Type "f"
Sleep 3s
Type "q"
