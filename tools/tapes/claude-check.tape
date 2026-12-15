# Opens Claude Code in the demo folder and takes a screenshot, without sending a prompt (spends no tokens).
# Used by demo-media.yml (which: claude-check) to check the setup before a real take.
Output claude-check.gif
Set Shell bash
Set FontSize 16
Set Width 1280
Set Height 760
Hide
Type "cd ~/my-song && clear" Enter
Show
Type "claude" Enter
Sleep 12s
Screenshot docs/media/claude-check.png
