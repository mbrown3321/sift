# Records the README GIF. From the repo root, after `uv sync`:
#   vhs docs/demo.tape
# Story: live stream -> filter to errors -> count them per service ->
# pause on an error -> jump through its request -> show the whole request.
Output docs/demo.gif
Set Shell "bash"
Set FontSize 13
Set Width 1280
Set Height 720
Set Padding 10
Set Framerate 12
Set Theme "Catppuccin Mocha"
Set TypingSpeed 60ms

Hide
Type "export PATH=$PWD/.venv/bin:$PATH PS1='$ ' && clear"
Enter
Show

Type "sift --demo --rate 40"
Sleep 400ms
Enter
Sleep 5s

# filter to errors
Type "/"
Sleep 300ms
Type "level=error"
Sleep 800ms
Enter
Sleep 2s

# group the errors by service (2nd field in the picker)
Type "b"
Sleep 700ms
Down
Sleep 400ms
Enter
Sleep 2.5s
# back to the table, close the group pane
Escape
Escape
Sleep 400ms

# pause on the newest error, then clear the filter around it
Type "f"
Sleep 400ms
Escape
Sleep 1.5s

# jump to the previous entry of the same request, then show all of it
Type "N"
Sleep 1.2s
Type "R"
Sleep 3s

# back to the live stream
Escape
Sleep 300ms
Type "G"
Sleep 2s
