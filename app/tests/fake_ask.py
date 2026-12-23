#!/usr/bin/env python3
"""A stand-in for ask-<model>: prints a reply, and the chat URL on stderr like the real one."""
import sys
args = sys.argv[1:]
url = args[args.index("--url") + 1] if "--url" in args else "https://fake.chat/c/1"
prompt = args[-1]
if prompt == "FAIL":
    sys.stderr.write("Grok refused: Free tier limit reached\n")
    sys.exit(1)
sys.stderr.write(f"[ask-fake] conversation: {url}\n")
imgs = [args[i + 1] for i, a in enumerate(args[:-1]) if a == "--image"]
print(f"**fake reply** to: {prompt}" + (f" (images: {', '.join(imgs)})" if imgs else ""))
