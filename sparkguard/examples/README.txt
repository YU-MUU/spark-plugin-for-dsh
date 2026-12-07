Windows (PowerShell), from the sparkguard folder:

  py sg.py index examples\facts.md
  py sg.py gate examples\good.md      -> exit 0
  py sg.py gate examples\bad.md       -> exit 1, three blocked lines
  py sg.py fetch https://example.com           -> web evidence, UTC timestamp

Linux/macOS:

  python3 sg.py index examples/facts.md
  python3 sg.py gate examples/good.md 
  python3 sg.py gate examples/bad.md 
